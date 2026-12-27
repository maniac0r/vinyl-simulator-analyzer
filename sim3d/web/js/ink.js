// A black-and-white “technical drawing” from a 3D scene: the scene is rendered into two targets at once (the normal + the object number + the tone, the depth),
// the second pass finds the edges in them (the outline, the boundary between parts, a sharp edge, a depth jump) and hatches the dark surfaces.
// Without textures with a moving line: only WebGL2 (multiple outputs), which every device that runs Three.js r170 has.
import * as THREE from 'three';

const PACK = `
vec3 packF(float v) { vec3 e = fract(v * vec3(1.0, 255.0, 65025.0)); e -= e.yzz * vec3(1.0 / 255.0, 1.0 / 255.0, 0.0); return e; }
`;

const GEO_VERT = `
#include <common>
#include <logdepthbuf_pars_vertex>
varying vec3 vN;
varying float vZ;
void main() {
  #include <beginnormal_vertex>
  #include <defaultnormal_vertex>
  #include <begin_vertex>
  #include <project_vertex>
  vN = normalize(transformedNormal);
  vZ = -mvPosition.z;
  #include <logdepthbuf_vertex>
}`;

const GEO_FRAG = `
#include <common>
#include <logdepthbuf_pars_fragment>
layout(location = 0) out highp vec4 gA;
layout(location = 1) out highp vec4 gB;
uniform float uId;
uniform float uTone;
varying vec3 vN;
varying float vZ;
${PACK}
void main() {
  #include <logdepthbuf_fragment>
  vec3 n = normalize(vN);
  if (!gl_FrontFacing) n = -n;
  gA = vec4(n.xy * 0.5 + 0.5, uId / 255.0, uTone);
  float t = clamp(log(max(vZ, 1e-3) / 0.05) / log(40000.0), 0.0, 0.9999);
  gB = vec4(packF(t), 1.0);
}`;

const QUAD_VERT = `
varying vec2 vUv;
void main() { vUv = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }`;

const QUAD_FRAG = `
uniform sampler2D tA;
uniform sampler2D tB;
uniform vec2 uRes;
uniform float uLine;
uniform float uPx;
uniform float uTaps;
uniform float uPr;
uniform vec3 uPaper;
uniform vec3 uInk;
varying vec2 vUv;

float unpackF(vec3 c) { return dot(c, vec3(1.0, 1.0 / 255.0, 1.0 / 65025.0)); }
struct S { float cov; float id; vec3 n; float tone; float d; };
S fetch(vec2 uv) {
  vec4 a = texture2D(tA, uv);
  vec4 b = texture2D(tB, uv);
  S s;
  s.cov = b.a; s.id = a.b * 255.0; s.tone = a.a;
  vec2 xy = a.xy * 2.0 - 1.0;
  s.n = vec3(xy, sqrt(max(0.0, 1.0 - dot(xy, xy))));
  s.d = unpackF(b.rgb);
  return s;
}
float stripe(float x, float period, float w) {
  float m = mod(x, period);
  m = min(m, period - m);
  return 1.0 - smoothstep(w * 0.5 - 0.35, w * 0.5 + 0.35, m);
}
// the ink at one point (0 = paper, 1 = black); px = the output pixel position for the hatching
float inkAt(vec2 uv, vec2 px) {
  S c = fetch(uv);
  if (c.cov < 0.5) return 0.0;
  vec2 ex = vec2(uLine / uRes.x, 0.0);
  vec2 ey = vec2(0.0, uLine / uRes.y);
  S n0 = fetch(uv + ex); S n1 = fetch(uv - ex); S n2 = fetch(uv + ey); S n3 = fetch(uv - ey);
  float e = 0.0;
  S nb[4]; nb[0] = n0; nb[1] = n1; nb[2] = n2; nb[3] = n3;
  for (int i = 0; i < 4; i++) {
    S n = nb[i];
    if (n.cov < 0.5) { e = 1.0; continue; }
    if (abs(n.id - c.id) > 0.5) { if (c.d <= n.d + 0.00002) e = 1.0; }
    e = max(e, smoothstep(0.90, 0.72, dot(c.n, n.n)) * 0.85);
  }
  if (n0.cov > 0.5 && n1.cov > 0.5) e = max(e, smoothstep(0.0006, 0.0015, abs(n0.d + n1.d - 2.0 * c.d)));
  if (n2.cov > 0.5 && n3.cov > 0.5) e = max(e, smoothstep(0.0006, 0.0015, abs(n2.d + n3.d - 2.0 * c.d)));
  // the hatching according to the material tone and the surface inclination relative to the light from the upper left
  float lam = clamp(dot(c.n, normalize(vec3(-0.45, 0.55, 0.70))), 0.0, 1.0);
  float v = c.tone * (0.45 + 0.55 * lam);
  float h = 0.0;
  if (v < 0.55) h = stripe(px.x + px.y, 8.0, 1.0);
  if (v < 0.34) h = max(h, stripe(px.x + px.y, 4.5, 1.1));
  if (v < 0.17) h = max(h, stripe(px.x - px.y, 4.5, 1.1));
  return clamp(max(e, h * 0.85), 0.0, 1.0);
}
void main() {
  float k;
  if (uTaps > 0.5) {
    vec2 o = 0.25 * uPx / uRes;
    vec2 px = gl_FragCoord.xy / uPr;
    k = 0.25 * (inkAt(vUv + vec2(-o.x, -o.y), px + vec2(-0.25, -0.25)) + inkAt(vUv + vec2(o.x, -o.y), px + vec2(0.25, -0.25))
              + inkAt(vUv + vec2(-o.x, o.y), px + vec2(-0.25, 0.25)) + inkAt(vUv + vec2(o.x, o.y), px + vec2(0.25, 0.25)));
  } else k = inkAt(vUv, gl_FragCoord.xy / uPr);
  gl_FragColor = vec4(mix(uPaper, uInk, k), 1.0);
}`;

const lum = (c) => Math.sqrt(Math.max(0, 0.2126 * c.r + 0.7152 * c.g + 0.0722 * c.b));

export class InkRenderer {
  constructor(renderer) {
    this.r = renderer;
    this.rts = new Map();
    this.nextId = 0;
    this.base = new THREE.ShaderMaterial({
      glslVersion: THREE.GLSL3, vertexShader: GEO_VERT, fragmentShader: GEO_FRAG, side: THREE.DoubleSide,
      uniforms: { uId: { value: 1 }, uTone: { value: 0.5 } },
    });
    this.quadMat = new THREE.ShaderMaterial({
      vertexShader: QUAD_VERT, fragmentShader: QUAD_FRAG, depthTest: false, depthWrite: false,
      uniforms: {
        tA: { value: null }, tB: { value: null }, uRes: { value: new THREE.Vector2(1, 1) }, uLine: { value: 2 }, uPx: { value: 2 }, uTaps: { value: 1 }, uPr: { value: 1 },
        uPaper: { value: new THREE.Color(1, 1, 1) }, uInk: { value: new THREE.Color(0.055, 0.06, 0.07) },
      },
    });
    const quad = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), this.quadMat);
    quad.frustumCulled = false;
    this.quadScene = new THREE.Scene();
    this.quadScene.add(quad);
    this.quadCam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
    this.clear = new THREE.Color();
  }

  // the drawing dark mode: light ink on a dark background (the colors in the same (non-converted) space as the original white/black)
  setDark(dark) {
    const u = this.quadMat.uniforms;
    if (dark) { u.uPaper.value.setRGB(0.074, 0.082, 0.102); u.uInk.value.setRGB(0.86, 0.885, 0.925); }
    else { u.uPaper.value.setRGB(1, 1, 1); u.uInk.value.setRGB(0.055, 0.06, 0.07); }
  }

  // a material for one mesh: its own number (the boundaries between parts) and the tone (the hatching)
  inkFor(mesh) {
    let m = mesh.userData.inkMat;
    if (m) return m;
    const src = Array.isArray(mesh.material) ? mesh.material[0] : mesh.material;
    const tone = mesh.userData.inkTone ?? (src?.color && !src.map ? lum(src.color) : src?.map ? 0.75 : 0.6);
    m = this.base.clone();
    m.uniforms.uId.value = (this.nextId++ % 250) + 1;
    m.uniforms.uTone.value = Math.min(1, tone);
    mesh.userData.inkMat = m;
    return m;
  }

  target(i, w, h) {
    let rt = this.rts.get(i);
    if (!rt) {
      rt = new THREE.WebGLRenderTarget(w, h, { count: 2, type: THREE.UnsignedByteType, format: THREE.RGBAFormat, minFilter: THREE.NearestFilter, magFilter: THREE.NearestFilter, depthBuffer: true, generateMipmaps: false });
      this.rts.set(i, rt);
    } else if (rt.width !== w || rt.height !== h) rt.setSize(w, h);
    return rt;
  }

  // Renders the scene from the view `camera` as a drawing into the current canvas viewport (the viewport/scissor is set by the caller).
  // rect: { i, w, h } the view size in CSS px; hide: the objects that are not drawn in the drawing
  render(scene, camera, rect, hide = []) {
    const r = this.r;
    const pr = r.getPixelRatio();
    let S = pr < 1.5 ? pr * 2 : pr;
    S = Math.min(S, 3, r.capabilities.maxTextureSize / Math.max(rect.w, rect.h));
    const w = Math.max(2, Math.round(rect.w * S)), h = Math.max(2, Math.round(rect.h * S));
    const rt = this.target(rect.i, w, h);

    const restore = [];
    const hidden = new Set(hide);
    const visit = (o) => {
      if (!o.visible) return;
      if (hidden.has(o) || o.isLine || o.isPoints || o.isSprite || o.userData.noInk) { o.visible = false; restore.push(() => { o.visible = true; }); return; }
      if (o.isMesh) {
        const src = Array.isArray(o.material) ? o.material[0] : o.material;
        if (!src || src.transparent || src.colorWrite === false || src.visible === false) { o.visible = false; restore.push(() => { o.visible = true; }); return; }
        const orig = o.material;
        o.material = this.inkFor(o);
        restore.push(() => { o.material = orig; });
      }
      for (const c of o.children) visit(c);
    };
    visit(scene);

    const bg = scene.background;
    r.getClearColor(this.clear);
    const clearA = r.getClearAlpha();
    const prevRT = r.getRenderTarget();
    scene.background = null;
    r.setClearColor(0x000000, 0);
    r.setRenderTarget(rt);
    r.render(scene, camera);
    r.setRenderTarget(prevRT);
    r.setClearColor(this.clear, clearA);
    scene.background = bg;
    for (let i = restore.length - 1; i >= 0; i--) restore[i]();

    const u = this.quadMat.uniforms;
    u.tA.value = rt.textures[0]; u.tB.value = rt.textures[1];
    u.uRes.value.set(w, h);
    const S2 = w / rect.w;
    u.uLine.value = 1.15 * S2;
    u.uPx.value = S2 / pr;
    u.uTaps.value = S2 / pr >= 1.5 ? 1 : 0;
    u.uPr.value = pr;
    r.render(this.quadScene, this.quadCam);
  }
}
