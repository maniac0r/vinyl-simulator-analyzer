// The strobe at the platter edge (Technics SL-1200G): rows of dots that “stand still” under a flickering light at the correct speed.
//
// Physics: the light flickers at the frequency F (on a Technics from a crystal; other turntables have the mains 2 × 50/60 Hz). A row with n dots at the revolutions
// f [rev/s] appears to stand still if n·f = F. If the platter is faster, the dots move forward between flashes (in the rotation direction), if slower, backwards.
// During spin-up and coast-down the familiar “wheel effect” (aliasing) arises.
//
// On the screen it is done the way the eye sees it: a frame lasts 1/S (S = the display refresh rate) and the eye sums in it all the flashes
// that fall into it (F/S ≈ 2-4 per frame). Every flash lights the dots as they stand at its instant, so the speed can be read exactly as
// on a real platter; the dots that merely turn with the platter (ambient light) are smeared along the path the platter covers during a frame.
import * as THREE from 'three';
import { MAX_FLASH, MAX_AMB, MAX_ROWS, flashPlan, strobeSpec } from './strobecalc.js';

// The shared uniforms of all the strobe rings in the scene
export const STROBE = {
  uniforms: {
    uSRows: { value: Array.from({ length: MAX_ROWS }, () => new THREE.Vector4(0, 0, 0, 0)) },
    uSFlash: { value: new Float32Array(MAX_FLASH) },
    uSFlashN: { value: 1 },
    uSAmb: { value: new Float32Array(MAX_AMB) },
    uSLight: { value: new THREE.Color(1, 0.16, 0.1) },
    uSLit: { value: 1 },
    uSDot: { value: new THREE.Color(0.84, 0.87, 0.91) },
  },
  F: 0,
  // the update before a frame is rendered
  frame({ t, w, S, on = true }) {
    const u = this.uniforms;
    const plan = flashPlan(t, this.F, S, w);
    u.uSFlash.value.fill(0);
    plan.flashes.forEach((v, i) => { u.uSFlash.value[i] = v; });
    u.uSFlashN.value = plan.flashes.length;
    plan.amb.forEach((v, i) => { u.uSAmb.value[i] = v; });
    u.uSLit.value = on ? 1 : 0;
    return plan;
  },
  setRows(rows) {
    const arr = this.uniforms.uSRows.value;
    arr.forEach((v) => v.set(0, 0, 0, 0));
    rows.slice(0, MAX_ROWS).forEach((r, i) => arr[i].set(r.r, r.n, r.d, 0));
  },
};

export function strobeMesh(part, baseMat) {
  const spec = strobeSpec(part);
  const geo = new THREE.RingGeometry(part.r1, part.r2, 360, 1);
  const mat = baseMat.clone();
  mat.transparent = true; mat.depthWrite = false; mat.polygonOffset = true; mat.polygonOffsetFactor = -2; mat.polygonOffsetUnits = -2;
  mat.userData = { ...mat.userData, strobe: spec };
  mat.onBeforeCompile = (sh) => {
    Object.assign(sh.uniforms, STROBE.uniforms);
    sh.vertexShader = 'varying vec2 vSxy;\n' + sh.vertexShader.replace('#include <begin_vertex>', '#include <begin_vertex>\n  vSxy = position.xy;');
    sh.fragmentShader = `
varying vec2 vSxy;
uniform vec4 uSRows[${MAX_ROWS}];
uniform float uSFlash[${MAX_FLASH}];
uniform int uSFlashN;
uniform float uSAmb[${MAX_AMB}];
uniform vec3 uSLight;
uniform float uSLit;
uniform vec3 uSDot;
const float TAU = 6.28318530718;
float sDots(vec2 q, float shift) {
  float rad = length(q);
  float ang = atan(q.y, q.x) + shift;
  float m = 0.0;
  for (int i = 0; i < ${MAX_ROWS}; i++) {
    vec4 R = uSRows[i];
    if (R.y < 1.0) continue;
    float dr = rad - R.x;
    if (abs(dr) > R.z) continue;
    float pitch = TAU * R.x / R.y;
    float du = (fract(ang * R.y / TAU + 0.5) - 0.5) * pitch;
    float dist = length(vec2(du, dr));
    float aa = 0.02 + 0.7 * length(vec2(dFdx(dist), dFdy(dist)));
    m = max(m, 1.0 - smoothstep(R.z * 0.5 - aa, R.z * 0.5 + aa, dist));
  }
  return m;
}
` + sh.fragmentShader
      .replace('#include <map_fragment>', `#include <map_fragment>
  float sAmb = 0.0;
  for (int a = 0; a < ${MAX_AMB}; a++) sAmb += sDots(vSxy, uSAmb[a]);
  sAmb /= float(${MAX_AMB});
  float sLit = 0.0;
  for (int j = 0; j < ${MAX_FLASH}; j++) { if (j >= uSFlashN) break; sLit += sDots(vSxy, uSFlash[j]); }
  sLit = uSLit * sLit / float(max(uSFlashN, 1));
  diffuseColor.rgb = uSDot;
  diffuseColor.a = clamp(max(sAmb * 0.75, sLit), 0.0, 1.0);`)
      .replace('#include <emissivemap_fragment>', `#include <emissivemap_fragment>
  totalEmissiveRadiance += uSLight * sLit * 1.6;`);
  };
  mat.customProgramCacheKey = () => 'strobe-' + MAX_ROWS + '-' + MAX_FLASH + '-' + MAX_AMB;
  STROBE.setRows(spec.rows);
  STROBE.uniforms.uSLight.value.set(spec.light);
  STROBE.uniforms.uSDot.value.set(spec.dot);
  const mesh = new THREE.Mesh(geo, mat);
  mesh.userData.strobe = spec;
  mesh.userData.noShadow = true;
  return mesh;
}
