// The 3D groove modulated by the chosen test track, a diamond stylus with an exact front profile and the contact patches.
// The geometry is in µm; the group is scaled down 1000× into the millimetre scene.
import * as THREE from 'three';
import * as P from './physics.js';
import { smoothByAngle } from './modelbuilder.js';
import { TOP, stylusShape, stylusRing, stylusLevels, stations, grooveSection } from './groovegeom.js';

const S2 = Math.SQRT1_2;
const CUT_X = 12;                                // the section plane in front of the stylus [µm]
const OUTER = 1300;
const SKIRT = 200;                                              // µm - the height of the lip below the surface
const CAP_N = 11;                                // the section outline points: the edge, the neighbour, the followed groove, the neighbour, the edge
const OWN = 4;                                   // the index of the left-wall segment of the followed groove

export function stylusGeometry(params) {
  const shape = stylusShape(params);
  const levels = stylusLevels(shape);
  const rings = levels.map((z) => stylusRing(shape, z).map(([x, y]) => [x / 1000, y / 1000, (z - shape.zMin) / 1000]));
  const pos = [];
  const tri = (a, b, c) => pos.push(...a, ...b, ...c);
  const n = rings[0].length;
  const apex = [0, 0, 0];
  // the order of the points in the ring runs clockwise (seen from above), so the triangles are turned outwards
  for (let i = 0; i < n; i++) tri(apex, rings[0][i], rings[0][(i + 1) % n]);
  for (let k = 0; k + 1 < rings.length; k++) for (let i = 0; i < n; i++) {
    const a = rings[k][i], b = rings[k][(i + 1) % n], c = rings[k + 1][i], d = rings[k + 1][(i + 1) % n];
    tri(a, c, b); tri(b, c, d);
  }
  const last = rings[rings.length - 1], top = [0, 0, last[0][2]];
  for (let i = 0; i < n; i++) tri(top, last[(i + 1) % n], last[i]);
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  geo.computeVertexNormals();
  smoothByAngle(geo, 32, 2e5);                      // ground surfaces smooth, the edges between them sharp
  return geo;
}

function stripeTexture() {
  const c = document.createElement('canvas');
  c.width = 256; c.height = 4;
  const g = c.getContext('2d');
  g.fillStyle = '#ffffff'; g.fillRect(0, 0, 256, 4);
  g.fillStyle = '#bdbdbd'; g.fillRect(0, 0, 6, 4);               // a mark every 100 µm of the path (the groove travel is visible)
  const t = new THREE.CanvasTexture(c);
  t.wrapS = THREE.RepeatWrapping; t.anisotropy = 16; t.colorSpace = THREE.SRGBColorSpace;
  return t;
}

// A band between two curves (N stations); the positions are rewritten every frame.
function makeStrip(x, material) {
  const N = x.length;
  const pos = new Float32Array(N * 6), uv = new Float32Array(N * 4), idx = [];
  for (let i = 0; i < N; i++) { uv.set([x[i] / 100, 0, x[i] / 100, 1], i * 4); }
  for (let i = 0; i + 1 < N; i++) { const a = 2 * i; idx.push(a, a + 2, a + 1, a + 1, a + 2, a + 3); }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  geo.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
  geo.setIndex(idx);
  const mesh = new THREE.Mesh(geo, material);
  mesh.frustumCulled = false;
  return mesh;
}
function setStrip(mesh, i, x, y0, z0, y1, z1) {
  const p = mesh.geometry.attributes.position.array;
  p[i * 6] = x; p[i * 6 + 1] = y0; p[i * 6 + 2] = z0; p[i * 6 + 3] = x; p[i * 6 + 4] = y1; p[i * 6 + 5] = z1;
}
const done = (mesh) => { mesh.geometry.attributes.position.needsUpdate = true; mesh.geometry.computeVertexNormals(); };

// The surface coloring by radius (the “TAE on the LP” layer): the color from the LUT (the `shared` uniforms from scene.js) is mixed into the base color before lighting,
// so the shape and the gloss stay. The point radius: the position of the detail in the chassis frame + local coordinates (x along the groove, y across, in µm).
export function taeTint(material, shared, mix) {
  material.onBeforeCompile = (sh) => {
    Object.assign(sh.uniforms, shared, { uTaeMix: { value: mix } });
    sh.vertexShader = 'varying vec3 vTaeL;\n' + sh.vertexShader.replace('#include <begin_vertex>', '#include <begin_vertex>\n  vTaeL = transformed;');
    sh.fragmentShader = 'varying vec3 vTaeL;\nuniform sampler2D uTaeLut;\nuniform float uTaeOn;\nuniform float uTaeMix;\nuniform vec2 uTaeR;\nuniform vec2 uTaeO;\nuniform vec2 uTaeT;\nuniform vec2 uTaeRh;\n'
      + sh.fragmentShader.replace('#include <map_fragment>', `#include <map_fragment>
  if (uTaeOn > 0.5) {
    float tr = length(uTaeO + uTaeT * (vTaeL.x * 0.001) + uTaeRh * (vTaeL.y * 0.001));
    vec4 tl = texture2D(uTaeLut, vec2((tr - uTaeR.x) / (uTaeR.y - uTaeR.x), 0.5));
    diffuseColor.rgb = mix(diffuseColor.rgb, tl.rgb, tl.a * uTaeMix);
  }`);
  };
  material.customProgramCacheKey = () => 'taeTint';
}

export class Groove3D {
  constructor(tae = null) {
    this.tae = tae;
    this.x = stations();
    this.group = new THREE.Group();
    this.group.matrixAutoUpdate = false;
    this.plane = new THREE.Plane(new THREE.Vector3(0, 0, 1), 1e9);          // a section through the groove (for the selected view)
    this.tex = stripeTexture();
    const mat = (color, extra = {}) => new THREE.MeshStandardMaterial({ color, roughness: 0.42, metalness: 0.15, side: THREE.DoubleSide, clippingPlanes: [this.plane], envMapIntensity: 0.55, ...extra });
    this.mWallL = mat(0x2f6fb5, { map: this.tex }); this.mWallR = mat(0xb5474a, { map: this.tex });
    this.mLand = mat(0x1d2027, { roughness: 0.5, envMapIntensity: 0.4 }); this.mSide = mat(0x2a2e38, { envMapIntensity: 0.3 });
    if (tae) {                                                  // the TAE layer: the surface and the neighbouring grooves fully, the followed groove only lightly (30 %)
      taeTint(this.mLand, tae, 0.88); taeTint(this.mSide, tae, 0.88);
      taeTint(this.mWallL, tae, 0.3); taeTint(this.mWallR, tae, 0.3);
    }
    this.landL = makeStrip(this.x, this.mLand);
    this.wallL = makeStrip(this.x, this.mWallL);
    this.wallR = makeStrip(this.x, this.mWallR);
    this.landR = makeStrip(this.x, this.mLand);
    this.group.add(this.landL, this.wallL, this.wallR, this.landR);
    this.neighbours = new THREE.Group();
    this.group.add(this.neighbours);

    // the contact patches (Hertz): semi-axes a along the wall, b along the groove
    this.patches = ['L', 'R'].map(() => {
      const m = new THREE.Mesh(new THREE.SphereGeometry(1, 28, 12), new THREE.MeshBasicMaterial({ color: 0x4cc77a, depthTest: false, transparent: true, opacity: 0.9, toneMapped: false, clippingPlanes: [this.plane] }));
      m.renderOrder = 20;
      m.matrixAutoUpdate = false;
      this.group.add(m);
      return m;
    });

    // the cut surface of the vinyl (only in the “front section” view)
    this.cap = new THREE.Group();
    const capGeo = new THREE.BufferGeometry();
    capGeo.setAttribute('position', new THREE.BufferAttribute(new Float32Array(CAP_N * 2 * 3), 3));
    const idx = [];
    for (let i = 0; i + 1 < CAP_N; i++) { const a = i * 2; idx.push(a, a + 1, a + 2, a + 2, a + 1, a + 3); }
    capGeo.setIndex(idx);
    this.capMesh = new THREE.Mesh(capGeo, new THREE.MeshBasicMaterial({ color: 0x343947, side: THREE.DoubleSide, toneMapped: false }));
    const line = (color) => {
      const g = new THREE.BufferGeometry();
      g.setAttribute('position', new THREE.BufferAttribute(new Float32Array(2 * 3), 3));
      const l = new THREE.Line(g, new THREE.LineBasicMaterial({ color, toneMapped: false }));
      l.frustumCulled = false;
      return l;
    };
    // the section outline: the neighbouring grooves gray, the walls of the followed groove colored
    this.capLines = Array.from({ length: CAP_N - 1 }, (_, i) => line(i === OWN ? 0x5aa9ff : i === OWN + 1 ? 0xff7a7a : 0x9aa1b4));
    this.capMesh.frustumCulled = false;
    this.cap.add(this.capMesh, ...this.capLines);
    this.cap.visible = false;
    this.group.add(this.cap);
    this.neighbourKey = '';
  }

  buildNeighbours(pitch, r) {
    const key = `${pitch}|${Math.round(r)}`;
    if (key === this.neighbourKey) return;
    this.neighbourKey = key;
    for (const m of this.neighbours.children) m.geometry.dispose();
    this.neighbours.clear();
    const x = this.x.filter((_, i) => i % 4 === 0 || i === this.x.length - 1);
    const strip = (mat, y0, z0, y1, z1) => {
      const m = makeStrip(x, mat);
      for (let i = 0; i < x.length; i++) { const yc = -(x[i] * x[i]) / (2 * r * 1000); setStrip(m, i, x[i], y0 + yc, z0, y1 + yc, z1); }
      done(m);
      this.neighbours.add(m);
    };
    for (const s of [-1, 1]) {
      let k = 1;
      for (; k * pitch + TOP < OUTER; k++) {
        const c = s * k * pitch;
        strip(this.mSide, c - TOP, TOP, c, 0);
        strip(this.mSide, c, 0, c + TOP, TOP);
        const next = Math.min(OUTER, (k + 1) * pitch - TOP);
        strip(this.mLand, s * (k * pitch + TOP), TOP, s * next, TOP);
      }
      if (k === 1) strip(this.mLand, s * (pitch - TOP), TOP, s * OUTER, TOP);
    }
    // A vertical lip around the perimeter of the detail: with a warped record the detail is flat, the record under it curved,
    // and without the lip a gap would remain at the edge through which one could see into the cut-out.
    for (const s of [-1, 1]) strip(this.mLand, s * OUTER, TOP, s * OUTER, TOP - SKIRT);
    for (const end of [x[0], x[x.length - 1]]) {
      const yc = -(end * end) / (2 * r * 1000);
      const m = makeStrip([end, end], this.mLand);
      setStrip(m, 0, end, -OUTER + yc, TOP, -OUTER + yc, TOP - SKIRT);
      setStrip(m, 1, end, OUTER + yc, TOP, OUTER + yc, TOP - SKIRT);
      done(m);
      this.neighbours.add(m);
    }
  }

  // the group matrix in the chassis frame: o = the contact point (the bottom of the stylus) [mm], zMin = the height of the bottom above the groove bottom [µm]
  place(tableMatrix, tHat, rHat, n, o, zMin) {
    const k = 0.001, O = o.map((v, i) => v - n[i] * zMin * k);
    const m = new THREE.Matrix4().set(tHat[0] * k, rHat[0] * k, n[0] * k, O[0], tHat[1] * k, rHat[1] * k, n[1] * k, O[1], tHat[2] * k, rHat[2] * k, n[2] * k, O[2], 0, 0, 0, 1);
    this.group.matrix.multiplyMatrices(tableMatrix, m);
    this.group.matrixWorldNeedsUpdate = true;
    if (this.tae) { this.tae.uTaeO.value.set(O[0], O[1]); this.tae.uTaeT.value.set(tHat[0], tHat[1]); this.tae.uTaeRh.value.set(rHat[0], rHat[1]); }
  }

  // cfg from groovemodel, t the groove time [s], r the radius [mm], pitch the neighbour spacing [µm]
  update(cfg, t, r, pitch) {
    const x = this.x;
    for (let i = 0; i < x.length; i++) {
      const s = grooveSection(cfg, t, x[i], r);
      setStrip(this.landL, i, x[i], -(pitch - TOP) + s.yc, TOP, s.eL[0], s.eL[1]);
      setStrip(this.wallL, i, x[i], s.eL[0], s.eL[1], s.b[0], s.b[1]);
      setStrip(this.wallR, i, x[i], s.b[0], s.b[1], s.eR[0], s.eR[1]);
      setStrip(this.landR, i, x[i], s.eR[0], s.eR[1], pitch - TOP + s.yc, TOP);
    }
    [this.landL, this.wallL, this.wallR, this.landR].forEach(done);
    this.buildNeighbours(pitch, r);
    this.tex.offset.x = -(((cfg.V * 1000 * t) / 100) % 1);       // the marks move with the material in the +x direction

    const s = grooveSection(cfg, t, CUT_X, r);
    const yc = s.yc;
    const nb = (c) => [[c - TOP + yc, TOP], [c + yc, 0], [c + TOP + yc, TOP]];
    const pts = [[-OUTER, TOP], ...nb(-pitch), s.eL, s.b, s.eR, ...nb(pitch), [OUTER, TOP]];
    const p = this.capMesh.geometry.attributes.position.array;
    pts.forEach(([y, z], i) => p.set([CUT_X, y, z, CUT_X, y, -500], i * 6));
    this.capMesh.geometry.attributes.position.needsUpdate = true;
    this.capLines.forEach((l, i) => {
      l.geometry.attributes.position.array.set([CUT_X + 0.2, pts[i][0], pts[i][1], CUT_X + 0.2, pts[i + 1][0], pts[i + 1][1]]);
      l.geometry.attributes.position.needsUpdate = true;
    });
  }

  // The contact patches. contacts: [{u [µm against the travel], y, z, N [mN]}] for the L and the R wall.
  setContacts(contacts, params) {
    contacts.forEach((c, i) => {
      const m = this.patches[i];
      if (!c || !(c.N > 0)) { m.visible = false; return; }
      m.visible = true;
      const hz = P.hertz(c.N, params.rScan, params.rSide);
      const side = i === 0 ? 1 : -1;                             // left wall: normal (+y,+z), right (−y,+z)
      const ax = new THREE.Vector3(Math.max(0.6, hz.b), 0, 0);
      const ay = new THREE.Vector3(0, -side * S2, S2).multiplyScalar(Math.max(1, hz.a));
      const nz = new THREE.Vector3(0, side * S2, S2).multiplyScalar(1.1);      // thickness so that it is visible in the section too
      m.matrix.makeBasis(ax, ay, nz).setPosition(-c.u, c.y + side * S2 * 0.15, c.z + S2 * 0.15);
      m.matrixWorldNeedsUpdate = true;
      m.material.color.set(hz.p < 600 ? 0x4cc77a : hz.p < 900 ? 0xe8b53f : 0xef6a6a);
    });
  }

  // The section setting before the view is drawn: null | 'front' | 'side'
  setCut(mode) {
    this.cap.visible = mode === 'front';
    if (!mode) { this.plane.constant = 1e9; return; }
    const e = this.group.matrixWorld.elements;
    const o = new THREE.Vector3(e[12], e[13], e[14]);
    const axis = mode === 'front' ? new THREE.Vector3(e[0], e[1], e[2]) : new THREE.Vector3(e[4], e[5], e[6]);
    axis.normalize();
    o.addScaledVector(axis, (mode === 'front' ? CUT_X + 0.5 : 0) / 1000);
    this.plane.normal.copy(axis).negate();                       // what is behind the plane remains
    this.plane.constant = axis.dot(o);
  }
}
