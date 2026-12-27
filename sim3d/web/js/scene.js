// The 3D scene: it builds the turntable from the models and sets the positions according to the solution from physics.js.
import * as THREE from 'three';
import { RoomEnvironment } from '../vendor/addons/RoomEnvironment.js';
import { CSS2DRenderer, CSS2DObject } from '../vendor/addons/CSS2DRenderer.js';
import { buildModel, tubeMesh, sectionTubeMesh, textMesh } from './modelbuilder.js';
import { fitWires } from './wirefit.js';
import * as P from './physics.js';
import { ViewManager, presetPose, setSceneHints } from './views.js';
import { InkRenderer } from './ink.js';
import { DiagramOverlay } from './diagram.js';
import { diagramTheme } from './theme.js';
import { taeSweep, taeKey, taeLut } from './taeoverlay.js';
import { Groove3D, stylusGeometry } from './groove3d.js';
import { stylusShape, tipPosition, neighbourPitch } from './groovegeom.js';
import { makeConfig, stateAt, wallAt } from './groovemodel.js';
import { Spin, RPM33 } from './spin.js';
import { STROBE } from './strobe.js';
import { flashHz } from './strobecalc.js';
import { LP_FORMATS, lpFormat, recordMarks, platformHeight, REF_RECORD_MM, shimFootprint } from './accessories.js';
import { t as tl } from './i18n.js';

const DEG = Math.PI / 180;
const NULL_HEX = 0xbe5aeb;                             // the color of the null points (circles in the top view)
const TAE_LUT = { n: 512, r0: 55, r1: 150 };           // the TAE(r) map texture → the color covers the radii r0 … r1 [mm]
const WALL_Y = 560;                                    // mm from the spindle to the back (the face of the wall with the socket)
const V = (a) => new THREE.Vector3(a[0], a[1], a[2]);
const m4 = (m, t = [0, 0, 0]) => new THREE.Matrix4().set(m[0], m[1], m[2], t[0], m[3], m[4], m[5], t[1], m[6], m[7], m[8], t[2], 0, 0, 0, 1);
const setRot = (obj, m) => obj.quaternion.setFromRotationMatrix(m4(m));

export class Scene3D {
  constructor(container) {
    this.container = container;
    this.renderer = new THREE.WebGLRenderer({ antialias: true, logarithmicDepthBuffer: true });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 0.95;
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    this.renderer.localClippingEnabled = true;
    this.renderer.shadowMap.autoUpdate = false;                 // the shadows are computed once per frame, not for every view
    container.appendChild(this.renderer.domElement);
    this.labelRenderer = new CSS2DRenderer();
    this.labelRenderer.domElement.className = 'labels3d';

    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color(0x1b1e24);
    const pm = new THREE.PMREMGenerator(this.renderer);
    this.scene.environment = pm.fromScene(new RoomEnvironment(), 0.04).texture;
    this.scene.environmentIntensity = 0.75;

    this.views = new ViewManager(container, {
      world: () => (this.sol ? this.tipWorld() : null),
      anchor: (kind) => this.anchorPoint(kind),
      surface: () => (this.sol ? this.tipWorld().tip.z : 0),
      raycast: (camera, ndc) => this.zoomTarget(camera, ndc),
      onPreset: () => { this.updateLabels(); document.body.classList.toggle('diag-main', !!this.views?.views[0].diagram); },
    });
    this.views.views[0].el.appendChild(this.labelRenderer.domElement);
    this.camera = this.views.views[0].camera;
    this.controls = this.views.views[0].controls;
    // the shared uniforms of the “TAE on LP” layer: a color LUT by the radius (the record and the grooves read it in the shader), switched on by the view
    // and the position of the groove detail in the chassis frame (from it the shader computes the radius of every groove point)
    const lutTex = new THREE.DataTexture(new Uint8Array(TAE_LUT.n * 4), TAE_LUT.n, 1, THREE.RGBAFormat);
    lutTex.colorSpace = THREE.SRGBColorSpace; lutTex.minFilter = lutTex.magFilter = THREE.LinearFilter; lutTex.generateMipmaps = false; lutTex.needsUpdate = true;
    this.taeU = {
      uTaeLut: { value: lutTex }, uTaeOn: { value: 0 }, uTaeR: { value: new THREE.Vector2(TAE_LUT.r0, TAE_LUT.r1) },
      uTaeO: { value: new THREE.Vector2() }, uTaeT: { value: new THREE.Vector2(1, 0) }, uTaeRh: { value: new THREE.Vector2(0, 1) },
    };
    this.groove = new Groove3D(this.taeU);
    this.ink = new InkRenderer(this.renderer);              // the “Diagram” view (a black-and-white drawing)
    this.diagramOv = new DiagramOverlay();
    this.diagSig = { id: 'silent', latPk: 0 };
    this.roomObjs = [];

    const sun = new THREE.DirectionalLight(0xffffff, 1.3);
    sun.position.set(-350, -420, 800);
    sun.castShadow = true;
    sun.shadow.mapSize.set(2048, 2048);
    Object.assign(sun.shadow.camera, { left: -520, right: 620, top: 480, bottom: -420, near: 100, far: 1800 });
    sun.shadow.bias = -0.0004; sun.shadow.normalBias = 0.6;
    this.scene.add(sun, new THREE.HemisphereLight(0xdfe8ff, 0x30281f, 0.35));

    this.view = { exaggeration: 1, geometry: false, forces: false, kota: false, spin: true, strobe: true };
    this.displayHz = 60;                                   // the screen refresh rate for the strobe (set by main.js)
    this.omega = 0;
    this.recordFmt = LP_FORMATS.lp12;                      // the record format (accessories.js)
    this.matDz = 0;                                        // the part of the chassis shift from the mat [mm]
    this.recT = REF_RECORD_MM;                             // the record thickness in the grooved area [mm] (accessories.js)
    this.dz3d = 0;                                         // the chassis shift relative to the record with a mat / record thickness other than the original [mm]
    this.platformH = 0;                                    // the height of the plinth under the turntable [mm]
    this.accy = { mat: { on: true, kind: 'stock', t: 1, color: '#3a3d44' }, puck: { mode: 'model', spec: null }, platform: null };
    // the record marks on the record (dashed circles in the “TAE and LP” layer): (r, the number of lines, 0, 0) and the color
    this.markU = { uMarkA: { value: Array.from({ length: 6 }, () => new THREE.Vector4(0, 0, 0, 0)) }, uMarkC: { value: Array.from({ length: 6 }, () => new THREE.Color(1, 1, 1)) } };
    this.setTaeMarks('lp12');
    this.phi = -1.0;
    this.time = 0;
    this.root = new THREE.Group();
    this.scene.add(this.root);
    this.labels = [];
    new ResizeObserver(() => this.resize()).observe(container);
    this.resize();
    this.setCamera('overview');
  }

  resize() {
    const w = this.container.clientWidth || 800, h = this.container.clientHeight || 600;
    this.renderer.setSize(w, h);
    this.views.layout();
    const r = this.views.views[0].rect;
    this.labelRenderer.setSize(r[2], r[3]);
  }

  setViewCount(n) { this.views.setCount(n); this.resize(); }

  // models: { turntable, tonearm, headshell, cartridge, psu, socket }
  setModels(models) {
    this.models = models;
    this.root.clear();
    this.world = new THREE.Group();                       // the shelf, the wall, the power supply, the socket and the cables: they move with the plinth and the mat
    this.root.add(this.world);
    this.platformG = null; this.customMat = null; this.puckMesh = null;
    this.labels.forEach((l) => l.element.remove());
    this.labels = [];
    this.kotaGroup?.traverse((o) => { if (o.isCSS2DObject) o.element.remove(); });     // the dimension label is outside this.labels, its DOM element would otherwise stay hanging
    const tt = models.turntable.physics;
    setSceneHints(tt.view);
    const built = {};
    for (const k of ['turntable', 'tonearm', 'headshell', 'cartridge', 'psu', 'socket']) if (models[k]) built[k] = buildModel(k === 'headshell' && models.cartridge ? fitWires(models.headshell, models.cartridge) : models[k]);   // the lead clips sit on the cartridge pins
    this.built = built;
    this.buildRoom(tt.floorZ, tt.room || {});

    // the chassis (it tilts as a whole)
    this.table = new THREE.Group();
    this.table.matrixAutoUpdate = false;
    this.root.add(this.table);
    this.root.add(this.groove.group);
    const g = built.turntable.groups;
    for (const name of ['plinth', 'motorPulleys', 'belts']) if (g[name]) this.table.add(g[name]);
    // motors: one shape (the group 'motor') repeated at all positions from physics.motorCenters
    this.motors = (tt.motorCenters || []).map(([x, y]) => {
      const m = new THREE.Group();
      m.position.set(x, y, 0);
      if (g.motor) m.add(g.motor.clone());
      this.table.add(m);
      return m;
    });
    this.flywheel = new THREE.Group();
    const fc = tt.flywheelCenter || [-195, 0];
    this.flywheel.position.set(fc[0], fc[1], 0);
    if (g.flywheel) this.flywheel.add(g.flywheel);
    this.table.add(this.flywheel);

    this.platterTilt = new THREE.Group();
    this.platterSpin = new THREE.Group();
    this.table.add(this.platterTilt);
    this.platterTilt.add(this.platterSpin);
    for (const name of ['platter', 'mat', 'spindle']) if (g[name]) this.platterSpin.add(g[name]);
    this.matGroup = g.mat;
    this.edgeZ = null;
    this.record = this.makeRecord();
    this.platterSpin.add(this.record);
    this.platterParts = [[g.platter, true], [g.mat, true]].filter(([o]) => o).map(([o, ch]) => [o, o.position.z, ch]);   // [the object, z0, belongs to the chassis]
    // the chassis parts that move down/up relative to the record with another mat (the record and the arm base are handled separately)
    this.chassis = [g.plinth, g.motorPulleys, g.belts, g.spindle, ...this.motors, this.flywheel].filter(Boolean).map((o) => [o, o.position.z]);
    if (g.clamp) { this.clamp = g.clamp; this.platterSpin.add(this.clamp); }

    // the arm base
    const a = built.tonearm.groups;
    this.armBase = new THREE.Group();                   // around the arm axis, turned in the direction spindle → axis
    this.armBase.rotation.z = (tt.pivotAzimuthDeg ?? P.PIVOT_AZIMUTH_DEG) * DEG;
    this.table.add(this.armBase);
    if (a.base) this.armBase.add(a.base);
    this.pillar = a.pillar; if (a.pillar) this.armBase.add(a.pillar);
    this.armFixed = new THREE.Group();                  // the lifter and the anti-skate: aligned with the chassis, they move with the arm height
    this.table.add(this.armFixed);
    for (const name of ['lift', 'antiskate']) if (a[name]) this.armFixed.add(a[name]);
    const asp = models.tonearm.physics.antiSkate;
    this.asRotor = new THREE.Group();
    this.asWeight = new THREE.Group();
    // the anti-skate rotary dial (Technics): it sits on a fixed base, it turns according to the position
    this.asDial = null;
    if (asp?.dial && a.asDial) {
      this.asDial = new THREE.Group();
      this.asDial.position.set(...asp.dial.at);
      this.asDial.add(a.asDial);
      this.armBase.add(this.asDial);
    }
    if (asp?.axle) {
      this.asRotor.position.set(...asp.axle);
      if (a.asRotor) this.asRotor.add(a.asRotor);
      if (a.asWeight) this.asWeight.add(a.asWeight);
      this.asRotor.add(this.asWeight);
      this.armFixed.add(this.asRotor);
    }

    // the gimbal: the outer C-frame (the group `frame`) stands fixed on the tower; the inner frame with the bearings (the group `yoke`) turns around the vertical axis together with the arm,
    // the tube tilts in it on horizontal pivots. Arms without the group `frame` have the whole gimbal in `yoke` (it turns with the arm).
    this.frame = new THREE.Group();
    this.table.add(this.frame);
    if (a.frame) this.frame.add(a.frame);
    this.yoke = new THREE.Group();
    this.table.add(this.yoke);
    if (a.yoke) this.yoke.add(a.yoke);

    // the moving part of the arm
    this.arm = new THREE.Group();
    this.table.add(this.arm);
    if (a.pivot) this.arm.add(a.pivot);
    this.cw = a.counterweight; if (this.cw) this.arm.add(this.cw);
    this.tubeGroup = new THREE.Group();
    this.arm.add(this.tubeGroup);
    this.tubeHolder = new THREE.Group();
    this.tubeGroup.add(this.tubeHolder);
    this.hsGroup = new THREE.Group();
    this.shimMesh = null;                                // the shim wedge is created at the first update (updateShim)
    this.tubeGroup.add(this.hsGroup);
    const collarG = a.collar; if (collarG) this.hsGroup.add(collarG);
    const hs = built.headshell.groups;
    if (hs.shell) this.hsGroup.add(hs.shell);
    if (hs.wires) this.hsGroup.add(hs.wires);

    this.cartTwist = new THREE.Group();                 // the cartridge rotation around the vertical through the stylus
    this.hsGroup.add(this.cartTwist);
    this.kotaGroup = new THREE.Group();                 // the dimension cartridge face - headshell face (drawn only on request)
    this.kotaGroup.visible = false;
    this.hsGroup.add(this.kotaGroup);
    this.kota = null; this.kotaSig = null; this.kotaRes = null; this.kotaBuilt = null; this.kotaLabels = [];
    const tip = models.cartridge.physics.mount.tip;
    if (hs.screws) {
      const s = new THREE.Group(); s.add(hs.screws);
      const hp = models.headshell.physics;                                // the screws stay in the headshell holes even with a cartridge other than in the original setup
      s.position.set(-(hp.holeX + tip[0]), 0, -hp.mountingFaceZ - tip[2]);   // the screws move with the cartridge
      this.cartTwist.add(s);
    }
    const c = built.cartridge.groups;
    this.cartBody = new THREE.Group();
    this.cartBody.position.set(-tip[0], -tip[1], -tip[2]);
    if (c.body) this.cartBody.add(c.body);
    this.cartTwist.add(this.cartBody);
    const sus = models.cartridge.physics.suspension;
    this.cantilever = new THREE.Group();
    this.cantilever.position.set(...sus);
    if (c.cantilever) this.cantilever.add(c.cantilever);
    this.cartBody.add(this.cantilever);
    this.stylus = new THREE.Group();                    // the diamond is generated from physics.stylus (the exact profile)
    if (c.stylus) this.stylus.add(c.stylus);
    const dm = built.cartridge.mats.get('diamond') || new THREE.MeshPhysicalMaterial({ color: 0xbfe4ff, roughness: 0.03, transparent: true, opacity: 0.9 });
    dm.side = THREE.DoubleSide; dm.envMapIntensity = 1.4;
    this.diamond = new THREE.Mesh(new THREE.BufferGeometry(), dm);
    this.diamond.userData.noShadow = true;
    this.stylus.add(this.diamond);
    this.cartTwist.add(this.stylus);
    this.stylusKey = '';

    // the lifter piston with the pad (the parts with the name 'cueBar') moves when lowering; the rest frame stands still
    this.cueBars = [];
    this.armFixed.traverse((o) => { if (o.name === 'cueBar') this.cueBars.push([o, o.position.z]); });

    // the lift lever (the parts with the name 'liftLever') turns around its shaft; the model is in the upper position
    this.lever = null;
    const lv = models.tonearm.physics.liftLever;
    const leverParts = [];
    if (lv) for (const g of [a.lift, a.pillar]) if (g) leverParts.push(...g.children.filter((o) => o.name === 'liftLever'));
    if (leverParts.length) {
      this.lever = new THREE.Group();
      this.lever.position.set(...lv.pivot);
      const holder = leverParts[0].parent;
      for (const o of leverParts) { o.position.sub(this.lever.position); this.lever.add(o); }
      holder.add(this.lever);
      this.leverDown = lv.downDeg * DEG;
      this.leverPos = 1;                                   // 0 = up (the arm raised), 1 = down
      this.leverMode = 'static';
      this.leverAt = performance.now();
    }

    // the turntable display: text according to the selected speed
    this.display = null;
    const dsp = tt.display, part = (models.turntable.groups.plinth || []).find((q) => q.name === 'rpmDisplay');
    const holder = this.table.getObjectByName('rpmDisplay');
    if (dsp && part && holder) {
      const make = (text) => { const m = textMesh(text, part.size[0], part.size[1], part.color, { bg: part.bg }); const o = new THREE.Group(); o.add(m); holder.add(o); return o; };
      holder.children[0].visible = false;
      const num = (v) => v.toFixed(1).replace('.', '. ');     // the text for speeds the model does not list (16⅔ → “16. 7”, 78 → “78. 0”)
      this.display = { 16: make(dsp['16'] ?? num(RPM33 / 2)), 33: make(dsp['33']), 45: make(dsp['45']), 78: make(dsp['78'] ?? num(78)) };
      if (dsp.stop) this.display.stop = make(dsp.stop);      // the text with the motor stopped (Signature 12: “STOP”)
    }

    // the motor and the platter: spin-up and coast-down according to physics.spin (the state is kept when the model is swapped)
    const prevSpin = this.spin;
    this.spin = new Spin(tt.spin, prevSpin ? prevSpin.target : RPM33, prevSpin ? prevSpin.running : true);
    if (prevSpin) this.spin.rpm = prevSpin.rpm;
    this.buildMachine(tt, built.turntable);
    this.strobe = null;                                      // the strobe on the platter (a part of the type 'strobe')
    this.table.traverse((o) => { if (o.userData?.strobe) this.strobe = o.userData.strobe; });

    // the anti-skate nylon thread (from the arm to the top of the hub)
    const threadMat = new THREE.LineBasicMaterial({ color: 0xfff6d8 });
    this.thread = new THREE.Line(new THREE.BufferGeometry().setFromPoints(Array.from({ length: 6 }, () => new THREE.Vector3())), threadMat);
    this.thread.frustumCulled = false;
    this.table.add(this.thread);

    // the accessories
    const nAcc = this.world.children.length;
    this.buildAccessories(tt);
    this.accObjs = this.world.children.slice(nAcc);         // the power supply, the socket and the cables (not drawn in the drawing)

    this.overlay = new THREE.Group();
    this.table.add(this.overlay);
    this.forceGroup = new THREE.Group();
    this.table.add(this.forceGroup);

    this.markShadows(this.root);
    this.groove.group.traverse((o) => { o.castShadow = false; o.receiveShadow = false; });
    this.lastTubeKey = null;
    this.lastWarpKey = null;
    this.applyAccessoryState(true);
  }

  // shadows: all opaque bodies cast and receive them unless the part says otherwise (userData.noShadow / noReceive)
  markShadows(obj) {
    obj.traverse((o) => {
      if (o.isMesh && !o.material.transparent) { o.castShadow = true; o.receiveShadow = true; }
      if (o.userData.noShadow) { o.castShadow = false; o.receiveShadow = false; }
      if (o.userData.noReceive) o.receiveShadow = false;
    });
  }

  // room: optional room dimensions for tall stands - floorSize [w, d], floorCenter [x, y], wallHeight, wallCenterZ (relative to floorZ)
  buildRoom(floorZ, room = {}) {
    const wood = new THREE.MeshPhysicalMaterial({ color: 0x3b2a1d, roughness: 0.55, clearcoat: 0.3 });
    const [fw, fd] = room.floorSize || [1040, 620];
    const [fx, fy] = room.floorCenter || [120, 15];
    const shelf = new THREE.Mesh(new THREE.BoxGeometry(fw, fd, 28), wood);
    shelf.position.set(fx, fy, floorZ - 14.2);
    shelf.receiveShadow = true;
    // the wall is a one-sided surface: seen from behind the renderer omits it and it does not get in the way
    const wall = new THREE.Mesh(new THREE.PlaneGeometry(1500, room.wallHeight || 700).rotateX(Math.PI / 2), new THREE.MeshStandardMaterial({ color: 0x8c8a84, roughness: 0.95, side: THREE.FrontSide }));
    wall.position.set(120, WALL_Y, floorZ + (room.wallCenterZ ?? 60));
    wall.receiveShadow = true;
    this.world.add(shelf, wall);
    this.wall = wall;
    this.roomObjs = [shelf, wall];
  }

  buildAccessories(tt) {
    const floorZ = tt.floorZ;
    const dcIn = tt.anchors?.dcIn || [235, 226, -140];
    const acIn = tt.anchors?.acIn;                       // the mains input of a turntable with an internal power supply
    const room = tt.room || {};
    const H = this.platformH || 0;                       // the cable end points on the chassis are higher above the shelf by the plinth height
    const cable = new THREE.MeshPhysicalMaterial({ color: 0x0e0e10, roughness: 0.65 });
    const sp = [room.socketX ?? 560, WALL_Y, floorZ + 110];
    let socketG = null;
    if (this.built.socket && (this.built.psu || acIn)) {
      socketG = new THREE.Group();
      for (const gr of Object.values(this.built.socket.groups)) socketG.add(gr);
      socketG.position.set(...sp);
      this.world.add(socketG);
      this.addLabel(socketG, '230 V / 50 Hz', [0, -45, 48], 'acc');
    }
    this.accFocus = [sp[0] - 90, 140, floorZ + 55];
    this.accX = socketG ? sp[0] - 110 : 1e9;
    const psuName = (m) => m.name.replace('Pro-Ject ', '').replace(' (linear power supply)', '');
    if (this.built.psu) {
      const pp = this.models.psu.physics, an = pp.anchors;
      const g = new THREE.Group();
      for (const gr of Object.values(this.built.psu.groups)) g.add(gr);
      let pos;
      if (pp.plugIn && socketG) {
        // an adapter plugged directly into the socket: the back face with the pins sits on the socket plate
        const plug = this.models.socket?.physics?.anchors?.plug || [0, -34, 0];
        pos = [sp[0] + plug[0], sp[1] + plug[1] - pp.plugIn.back, sp[2] + plug[2]];
        this.accFocus = [pos[0] - 60, pos[1] - 60, pos[2] - 50];
        this.accX = Math.min(this.accX, pos[0] - 100);
      } else { pos = [...(room.psuAt || [475, 70]), floorZ]; this.accX = Math.min(this.accX, pos[0] - 100); }
      g.position.set(...pos);
      this.world.add(g);
      const out = [pos[0] + an.dcOut[0], pos[1] + an.dcOut[1], pos[2] + an.dcOut[2]];
      if (pp.plugIn) {
        const end = [dcIn[0], dcIn[1] + 4, dcIn[2] + H];
        this.world.add(tubeMesh([out, [out[0] - 4, out[1] - 14, out[2] - 40], [out[0] - 18, out[1] - 50, floorZ + 6], [(out[0] + dcIn[0]) / 2 + 40, (out[1] + dcIn[1]) / 2 + 60, floorZ + 4],
          [dcIn[0] + 60, dcIn[1] + 60, floorZ + 5], [dcIn[0] + 8, dcIn[1] + 34, Math.max(floorZ + 6, dcIn[2] - 6 + H)], [dcIn[0], dcIn[1] + 16, dcIn[2] + H], end], 1.6, cable));
      } else {
        this.world.add(tubeMesh([out, [out[0] - 6, out[1] + 55, out[2] - 10], [340, 285, floorZ + 8], [270, 268, floorZ + 20], [dcIn[0], dcIn[1] + 28, dcIn[2] - 4 + H], [dcIn[0], dcIn[1] + 4, dcIn[2] + H]], 3, cable));
        if (socketG) {
          const inp = [pos[0] + an.acIn[0], pos[1] + an.acIn[1], pos[2] + an.acIn[2]];
          this.world.add(tubeMesh([inp, [inp[0] + 8, inp[1] + 60, inp[2] - 8], [600, 330, floorZ + 8], [590, WALL_Y - 110, floorZ + 20], [575, WALL_Y - 62, floorZ + 80], [sp[0], sp[1] - 40, sp[2]]], 4, cable));
        }
      }
      this.addLabel(g, psuName(this.models.psu), [0, pp.plugIn ? -pp.plugIn.back - 6 : -20, pp.plugIn ? pp.labelZ ?? 44 : 92], 'acc');
    } else if (socketG && acIn) {
      // a turntable with an internal power supply: the mains cord runs from the back directly to the socket
      const end = [sp[0], sp[1] - 40, sp[2]];
      this.world.add(tubeMesh([[acIn[0], acIn[1] + 4, acIn[2] + H], [acIn[0], acIn[1] + 40, acIn[2] - 4 + H], [acIn[0] + 70, acIn[1] + 110, floorZ + 6], [end[0] - 60, end[1] - 170, floorZ + 8],
        [end[0] - 10, end[1] - 70, floorZ + 40], [end[0], end[1] - 20, end[2] - 8], end], 3.2, cable));
    }
  }

  addLabel(parent, text, at, cls = '') {
    const el = document.createElement('div');
    el.className = 'label3d ' + cls;
    el.textContent = text;
    const o = new CSS2DObject(el);
    o.position.set(...at);
    parent.add(o);
    this.labels.push(o);
    return o;
  }

  // The record texture: grooves and track bands according to the measured radii of the test LP side (lay from diagram_metrics.layout). The tracks are dark, matte;
  // between them are light glossy separation spirals (that is how they look in photographs of records). Without the layout only the grooves are drawn.
  paintRecord() {
    const g = this.recordCtx, R = this.recordR, k = 1024 / R, f = this.recordFmt, lay = f.testBands || this.recordLayout?.custom ? this.recordLayout : null;
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.clearRect(0, 0, 2048, 2048);
    g.translate(1024, 1024);
    const disc = (r, fill) => { g.beginPath(); g.arc(0, 0, r * k, 0, 2 * Math.PI); g.fillStyle = fill; g.fill(); };
    const ring = (r0, r1, fill) => { g.beginPath(); g.arc(0, 0, r0 * k, 0, 2 * Math.PI); g.arc(0, 0, r1 * k, 0, 2 * Math.PI, true); g.fillStyle = fill; g.fill('evenodd'); };
    const bands = lay?.bands || [];
    const inBand = (r) => bands.some((b) => r <= b.r0 && r >= b.r1);
    disc(R, '#0b0b0d');
    // the separation spirals (lead-in, gaps between tracks, lead-out): light, glossy; the band of every track is dark and matte
    const first = bands.length ? bands[0].r0 : 146.5, last = bands.length ? bands[bands.length - 1].r1 : 60.5;
    ring(f.labelR, f.rOut + 2.45, 'rgba(150,160,182,0.22)');
    for (const b of bands) ring(b.r1, b.r0, '#0a0a0c');
    if (lay?.blank) ring(lay.blank[0], lay.blank[1], 'rgba(205,170,90,0.20)');   // the Ortofon unmodulated gap (golden in the reflection)
    // grooves: fine and dark in a track, more pronounced in the separation spirals
    for (let r = f.labelR + 0.5; r < f.rOut + 2.45; r += 0.42) {
      const mod = Math.abs(Math.sin(r * 7.3)), on = inBand(r);
      g.beginPath(); g.arc(0, 0, r * k, 0, 2 * Math.PI);
      g.strokeStyle = on ? `rgba(120,128,142,${0.04 + 0.05 * mod})` : `rgba(200,208,224,${0.10 + 0.12 * mod})`; g.lineWidth = 1.1; g.stroke();
    }
    // a thin dark line at the track boundary
    for (const b of bands) for (const r of [b.r0, b.r1]) { g.beginPath(); g.arc(0, 0, r * k, 0, 2 * Math.PI); g.strokeStyle = 'rgba(0,0,0,0.65)'; g.lineWidth = 1.4; g.stroke(); }
    void first; void last;
    // the label
    const testLabel = f.testBands || lay?.custom;                      // the test LP / custom record label is blue
    disc(f.labelR, testLabel ? '#1d2f63' : '#7a2430');
    g.fillStyle = '#e9edf7'; g.textAlign = 'center';
    g.font = `700 ${lay?.custom ? 40 : 54}px Arial`; g.fillText(lay?.custom ? lay.labelTitle || 'CUSTOM LP' : f.testBands ? 'TEST LP' : f.title, 0, -170);
    g.font = '400 36px Arial'; g.fillText(f.id === 'lp7' ? '45' : '33⅓', 0, 195);
    if (lay?.short) { g.font = '400 30px Arial'; g.fillText(lay.short, 0, 238); }
    g.fillRect(-5, -(f.labelR * k - 9), 10, 90);        // the rotation mark
    disc(3.7, '#000');
  }

  // The test LP side the record shows (the track layout); it is called when a signal is selected
  setRecordLayout(lay) {
    if (!lay || (lay.key === this.recordLayout?.key && lay.ver === this.recordLayout?.ver)) return;
    this.recordLayout = lay;
    if (this.recordCtx) { this.paintRecord(); this.recordTex.needsUpdate = true; }
  }

  // ---------------------------------------------------------------- the record format, the mat, the puck, the plinth
  // The record marks (the “TAE and LP” layer): mode 'lp12' | 'all' | 'off'
  setTaeMarks(mode) {
    const marks = recordMarks(mode);
    this.markU.uMarkA.value.forEach((v, i) => {
      const m = marks[i];
      if (m) { v.set(m.r, m.dashes, 0, 0); this.markU.uMarkC.value[i].set(m.color); } else v.set(0, 0, 0, 0);
    });
  }

  // 12″ / 10″ / 7″: the record is rebuilt (another radius, label and grooves; the test LP track bands exist only on 12″)
  setRecordFormat(id) {
    const f = lpFormat(id);
    if (f === this.recordFmt) return;
    this.recordFmt = f;
    this.rebuildRecord();
  }

  // The record thickness (mm in the grooved area): the surface stays at z = 0, the bottom of the record and the whole chassis shift
  setRecordThickness(t) {
    if (!(t > 0) || t === this.recT) return;
    this.recT = t;
    this.dz3d = this.matDz - (t - REF_RECORD_MM);
    this.rebuildRecord();
    this.applyAccessoryState(false);
  }

  rebuildRecord() {
    if (!this.platterSpin || !this.record) return;
    const old = this.record;
    this.platterSpin.remove(old);
    old.traverse((o) => { o.geometry?.dispose(); if (o.material) { o.material.map?.dispose(); o.material.dispose(); } });
    this.record = this.makeRecord();
    this.platterSpin.add(this.record);
    this.markShadows(this.record);
    this.record.traverse((o) => { if (o.isMesh) o.castShadow = false; });
    this.edgeZ = null; this.lastWarpKey = null;
  }

  // The mat: sel = { on, kind, t (mm, the total thickness under the record), stockT, color, fixed }. A thickness change shifts the chassis relative to the record (dz3d).
  // fixed = the original mat is a fixed part of the platter: it is always drawn and the selected mat (t − stockT) lies on it.
  setMat(sel) {
    const prev = this.accy.mat;
    this.accy.mat = { ...sel, extraT: sel.fixed ? Math.max(0, sel.t - sel.stockT) : sel.t };
    this.matDz = sel.stockT - sel.t;
    this.dz3d = this.matDz - (this.recT - REF_RECORD_MM);
    if (prev.kind !== sel.kind || prev.t !== sel.t || prev.color !== sel.color || prev.on !== sel.on || prev.fixed !== sel.fixed) this.applyAccessoryState(false);
  }

  // The puck / clamp: mode 'none' | 'model' (the clamp from the model) | 'custom' (a spec from accessories.js)
  setPuck(mode, spec = null) {
    this.accy.puck = { mode, spec };
    this.applyAccessoryState(false);
  }

  // The plinth under the turntable (a model accessory with the role "platform") or null
  setPlatform(model) {
    const h = platformHeight(model);
    this.accy.platform = model || null;
    const changed = h !== this.platformH;
    this.platformH = h;
    this.applyAccessoryState(false);
    if (changed) this.rebuildAccessories();
  }

  applyAccessoryState(initial) {
    if (!this.world || !this.platterSpin) return;
    const a = this.accy, tt = this.models?.turntable?.physics || {};
    // the mat: the original from the model, otherwise a simple disc; without a mat nothing is drawn
    if (this.matGroup) this.matGroup.visible = !!a.mat.fixed || (a.mat.on && a.mat.kind === 'stock');
    if (this.customMat) { this.platterSpin.remove(this.customMat); this.customMat.geometry.dispose(); this.customMat.material.dispose(); this.customMat = null; }
    if (a.mat.on && a.mat.kind !== 'stock' && a.mat.extraT > 0.05) {
      const R = Math.min((tt.platterRadius ?? (tt.platterDiameter || 330) / 2) - 3, 149), t = a.mat.extraT;
      const pts = [[4, -t], [R, -t], [R, 0], [4, 0], [4, -t]].map(([r, z]) => new THREE.Vector2(r, z));
      const geo = new THREE.LatheGeometry(pts, 120).rotateX(Math.PI / 2);
      const m = new THREE.Mesh(geo, new THREE.MeshPhysicalMaterial({ color: a.mat.color || '#3a3d44', roughness: 0.92, metalness: 0, specularIntensity: 0.25 }));
      m.position.z = -this.recT;                           // the bottom of the record; the mat reaches under it by t mm
      m.castShadow = false; m.receiveShadow = true;
      this.customMat = m;
      this.platterSpin.add(m);
    }
    // the puck: the model has its own clamp (the group clamp); otherwise a generic puck is drawn
    if (this.clamp) this.clamp.visible = a.puck.mode === 'model';
    if (this.puckMesh) { this.platterSpin.remove(this.puckMesh); this.puckMesh.traverse((o) => { o.geometry?.dispose(); o.material?.dispose(); }); this.puckMesh = null; }
    if (a.puck.mode === 'custom' && a.puck.spec) this.puckMesh = this.buildPuck(a.puck.spec);
    if (this.puckMesh) { this.platterSpin.add(this.puckMesh); }
    // the plinth
    if (this.platformG) { this.root.remove(this.platformG); this.platformG.traverse((o) => { o.geometry?.dispose(); }); this.platformG = null; }
    const pm = a.platform;
    if (pm) {
      const built = buildModel(pm);
      const g = new THREE.Group();
      for (const gr of Object.values(built.groups)) g.add(gr);
      const c = tt.tiltCenter || [45, 5];
      g.position.x = c[0]; g.position.y = c[1];
      this.platformZ0 = tt.floorZ ?? -100;
      this.platformG = g;
      this.root.add(g);
      this.markShadows(g);
    }
    void initial;
  }

  // the puck: a disc with chamfered edges and a hole for the spindle (spec = { d, h, color, metal, knob })
  buildPuck(spec) {
    const R = spec.d / 2, h = spec.h, c = 1.6;
    const pts = [[3.9, 0], [R - c, 0], [R, c], [R, h - c], [R - c, h], [R * 0.34, h], [R * 0.34, h - 3], [3.9, h - 3], [3.9, 0]].map(([r, z]) => new THREE.Vector2(r, z));
    const geo = new THREE.LatheGeometry(pts, 96).rotateX(Math.PI / 2);
    const mat = new THREE.MeshPhysicalMaterial({ color: spec.color || '#b9bdc6', metalness: spec.metal ?? 0.9, roughness: 0.28 });
    const m = new THREE.Mesh(geo, mat);
    const grp = new THREE.Group();
    grp.add(m);
    if (spec.knob) {                                        // a threaded clamp: a knurled head on top
      const kr = Math.min(R * 0.62, 20), kh = 14;
      const k = new THREE.Mesh(new THREE.CylinderGeometry(kr, kr, kh, 40).rotateX(Math.PI / 2), new THREE.MeshPhysicalMaterial({ color: '#16171a', metalness: 0.6, roughness: 0.45 }));
      k.position.z = h + kh / 2 - 3;
      grp.add(k);
    }
    grp.position.z = 0.02;
    this.markShadows(grp);
    return grp;
  }

  // after the plinth (height) changes the power supply, the socket and the cables are rebuilt: the cable end on the chassis must sit at its new height
  rebuildAccessories() {
    if (!this.models || !this.world) return;
    for (const o of this.accObjs || []) { this.world.remove(o); o.traverse((x) => { x.geometry?.dispose(); }); }
    this.labels = this.labels.filter((l) => { if (l.element.classList.contains('acc')) { l.element.remove(); return false; } return true; });
    const n = this.world.children.length;
    this.buildAccessories(this.models.turntable.physics);
    this.accObjs = this.world.children.slice(n);
    for (const o of this.accObjs) this.markShadows(o);
  }

  makeRecord() {
    const R = this.recordFmt.R;
    const c = document.createElement('canvas');
    c.width = c.height = 2048;
    this.recordCtx = c.getContext('2d');
    this.recordR = R;
    this.paintRecord();
    const tex = new THREE.CanvasTexture(c);
    tex.anisotropy = 16; tex.colorSpace = THREE.SRGBColorSpace;
    this.recordTex = tex;
    const group = new THREE.Group();
    const top = new THREE.RingGeometry(3.7, R, 240, 40);
    const uv = top.attributes.uv, p = top.attributes.position;
    for (let i = 0; i < p.count; i++) uv.setXY(i, 0.5 + p.getX(i) / (2 * R), 0.5 + p.getY(i) / (2 * R));
    const mat = new THREE.MeshPhysicalMaterial({ map: tex, roughness: 0.34, metalness: 0, specularIntensity: 0.4 });
    // under the groove detail cut-out the record surface is not drawn so that it cannot cover it
    this.hole = { uHoleInv: { value: new THREE.Matrix4() }, uHoleOn: { value: 0 } };
    mat.onBeforeCompile = (sh) => {
      Object.assign(sh.uniforms, this.hole, this.taeU, this.markU);
      sh.vertexShader = 'uniform mat4 uHoleInv;\nvarying vec2 vHole;\nvarying vec2 vTae;\n' + sh.vertexShader.replace('#include <project_vertex>', '#include <project_vertex>\n  vHole = (uHoleInv * modelMatrix * vec4(transformed, 1.0)).xy;\n  vTae = transformed.xy;');
      // the “TAE on LP” layer: the record surface is colored by the radius (the LUT from taeoverlay.js), the light and gloss stay
      sh.fragmentShader = 'uniform float uHoleOn;\nvarying vec2 vHole;\nvarying vec2 vTae;\nuniform sampler2D uTaeLut;\nuniform float uTaeOn;\nuniform vec2 uTaeR;\nuniform vec4 uMarkA[6];\nuniform vec3 uMarkC[6];\n'
        + sh.fragmentShader.replace('#include <clipping_planes_fragment>', '#include <clipping_planes_fragment>\n  if (uHoleOn > 0.5 && abs(vHole.x) < 2700.0 && abs(vHole.y) < 1100.0) discard;')
          .replace('#include <map_fragment>', '#include <map_fragment>\n  if (uTaeOn > 0.5) { vec4 tl = texture2D(uTaeLut, vec2((length(vTae) - uTaeR.x) / (uTaeR.y - uTaeR.x), 0.5)); diffuseColor.rgb = mix(diffuseColor.rgb, tl.rgb, tl.a * 0.88);\n'
          // dashed circles: where the recording on the record starts and ends (12″, optionally 10″ and 7″); the line width is at least ~1 px
          + '    float mRad = length(vTae); float mFw = fwidth(mRad); float mAng = atan(vTae.y, vTae.x);\n'
          + '    for (int mi = 0; mi < 6; mi++) { vec4 mk = uMarkA[mi]; if (mk.y < 1.0) continue;\n'
          + '      float hw = max(0.2, 1.4 * mFw); float ln = 1.0 - smoothstep(hw * 0.55, hw, abs(mRad - mk.x));\n'
          + '      float dash = step(fract(mAng * mk.y / 6.2831853 + 0.5), 0.58);\n'
          + '      diffuseColor.rgb = mix(diffuseColor.rgb, uMarkC[mi], ln * dash * 0.95); }\n  }');
    };
    const topMesh = new THREE.Mesh(top, mat);
    topMesh.position.z = -0.05;
    topMesh.userData.inkTone = 0.95;                      // in the drawing the record is white (the track ranges are drawn by the Diagram layer)
    const edge = new THREE.Mesh(new THREE.CylinderGeometry(R, R, this.recT, 240, 1, true).rotateX(Math.PI / 2), new THREE.MeshPhysicalMaterial({ color: 0x0b0b0d, roughness: 0.4, specularIntensity: 0.4, side: THREE.DoubleSide }));
    edge.position.z = -this.recT / 2;
    edge.userData.inkTone = 0.3;
    group.add(topMesh, edge);
    this.recordTop = topMesh;
    this.recordEdge = edge;
    return group;
  }

  // The TAE(r) → color map: a LUT texture read by the record and groove shaders
  paintTae(sweep) {
    const tex = this.taeU.uTaeLut.value;
    tex.image.data.set(taeLut(sweep, TAE_LUT.r0, TAE_LUT.r1, TAE_LUT.n));
    tex.needsUpdate = true;
  }

  // The TAE(r) curve is recomputed only when the layer is on somewhere and the parameters changed (at most once per ~90 ms)
  refreshTae() {
    if (!this.taeParams) return;
    const key = taeKey(this.taeParams), now = performance.now();
    if (key === this.taeKeyDone || now - (this.taeT || 0) < 90) return;
    this.taeKeyDone = key; this.taeT = now;
    this.taeSweep = taeSweep(this.taeParams);
    this.paintTae(this.taeSweep);
  }

  updateWarp(warp, count, thetaStylus) {
    const key = `${warp.toFixed(3)}|${count}|${thetaStylus.toFixed(3)}`;
    if (key === this.lastWarpKey) return;
    this.lastWarpKey = key;
    // over the whole grooved area (even at r = 60 mm) the full amplitude as in the calculation; it fades towards the label
    const height = (x, y) => (warp ? warp * Math.min(1, Math.max(0, (Math.hypot(x, y) - 44) / 14)) * Math.sin(count * (thetaStylus - Math.atan2(y, x))) : 0);
    const p = this.recordTop.geometry.attributes.position;
    for (let i = 0; i < p.count; i++) p.setZ(i, height(p.getX(i), p.getY(i)));
    p.needsUpdate = true;
    this.recordTop.geometry.computeVertexNormals();
    const e = this.recordEdge.geometry.attributes.position;
    this.edgeZ ||= Array.from({ length: e.count }, (_, i) => e.getZ(i));
    for (let i = 0; i < e.count; i++) e.setZ(i, this.edgeZ[i] + height(e.getX(i), e.getY(i)));
    e.needsUpdate = true;
  }

  buildTube(params) {
    const arm = this.models.tonearm.physics;
    const key = JSON.stringify([params.L, params.pivotHeight, params.betaHeadshell, params.collarToTip, params.collarZ]);
    if (key === this.lastTubeKey) return;
    this.lastTubeKey = key;
    const hs = P.Rz(-params.betaHeadshell * DEG);
    const Cc = P.sub([params.L, 0, -params.pivotHeight], P.mv(hs, [params.collarToTip, 0, -params.collarZ]));
    const pts = arm.tube.nodes.map((n) => (n.ref === 'collar' ? P.add(Cc, P.mv(hs, n.p)) : n.p));
    this.tubeHolder.clear();
    const mat = this.built.tonearm.mats.get(arm.tube.mat || 'polished');
    const t = arm.tube.sections
      ? sectionTubeMesh(pts, arm.tube.sections, mat, { seg: 260, radial: 40 })        // a tube with a variable cross-section (e.g. an inflated Cobra)
      : tubeMesh(pts, arm.tube.radius, mat, { seg: 220, radial: 32, taper: arm.tube.taper });
    t.traverse((o) => { if (o.isMesh) { o.castShadow = true; } });
    this.tubeHolder.add(t);
    this.Cc = Cc;
  }

  buildStylus(params) {
    const key = `${params.stylusType}|${params.rScan}|${params.rSide}|${params.shankW || 0}|${params.shankD || 0}|${params.shankLen || 0}`;
    if (key === this.stylusKey) return;
    this.stylusKey = key;
    this.diamond.geometry.dispose();
    this.diamond.geometry = stylusGeometry(params);
    this.shape = stylusShape(params);
  }

  // params: the physical parameters; it returns the solution used for the display (with the angles exaggerated).
  // opts: { skipOverlay, dyn (the output of playback.js), groove: { comps, t, latPk } }
  update(params, view = this.view, opts = {}) {
    Object.assign(this.view, view);
    this.skipOverlay = !!opts.skipOverlay;
    this.dyn = opts.dyn || null;
    this.grooveIn = opts.groove || null;
    this.buildStylus(params);
    const k = this.view.exaggeration || 1;
    const vp = { ...params };
    if (k !== 1) for (const key of ['tiltLR', 'tiltFB', 'platterTiltLR', 'platterTiltFB', 'wobble', 'hsAzimuth', 'tubeRoll', 'stylusAzErr', 'stylusSraErr', 'stylusYawErr', 'ecc', 'warp']) vp[key] = params[key] * k;
    this.vparams = vp;
    this.buildTube(vp);
    const sol = P.solve(vp, { phi: this.view.spin ? this.phi : 0 });
    // the labels and the force sizes always from the real (non-exaggerated) values, in the same revolution phase as the table (φ = 0)
    if (!this.skipOverlay) this.real = { p: params, s: P.solve(params, { phi: 0 }) };
    this.applyPose(vp, sol);
    this.sol = sol;
    this.taeParams = params;
    return sol;
  }

  applyPose(p, s) {
    const tt = this.models.turntable.physics;
    // the chassis tilt around the center of the bottom surface
    const c = [...(tt.tiltCenter || [45, 5]), tt.floorZ];
    const R = P.tableMatrix(p);
    const t = P.sub(c, P.mv(R, c));
    this.table.matrix.copy(m4(R, t));
    this.table.matrixWorldNeedsUpdate = true;

    setRot(this.platterTilt, P.mm(P.Rx(p.platterTiltFB * DEG), P.Ry(-p.platterTiltLR * DEG)));
    const phi = this.view.spin ? this.phi : 0;
    if (p.wobble) {
      const w = p.wobble * DEG;
      const q = new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 0, 1), V([Math.sin(w) * Math.cos(phi), Math.sin(w) * Math.sin(phi), Math.cos(w)]).normalize());
      this.platterTilt.quaternion.premultiply(q);
    }
    this.platterSpin.rotation.z = phi;
    this.record.position.set(p.ecc, 0, 0);
    if (this.clamp) this.clamp.position.set(0, 0, 0);
    const tipTheta = Math.atan2(s.arm.tip[1], s.arm.tip[0]);
    this.updateWarp(p.warp, p.warpCount, tipTheta);
    // with a large warp the record dips would sink below the mat - it is drawn that much lower
    const sink = Math.max(0, p.warp - 1.5);
    const dz = this.dz3d;
    for (const [o, z0, ch] of this.platterParts) o.position.z = z0 - sink + (ch ? dz : 0);
    for (const [o, z0] of this.chassis) o.position.z = z0 + dz;
    if (this.customMat) this.customMat.position.z = -this.recT - sink;
    if (this.platformG) this.platformG.position.z = this.platformZ0 + dz - this.platformH;
    this.world.position.z = dz - this.platformH;
    this.spinDrive(tt, phi);

    let piv = s.arm.P;                                   // a pivoted arm: a fixed pivot; a linear one: the carriage under the stylus (it changes with the radius)
    // the dynamics: the arm lift and the body deflection sideways (the oscillation at the resonance)
    const dyn = this.dyn;
    let A = s.arm.A;
    let yaw = s.arm.gamma;                               // the rotation around the vertical (the gimbal frame moves only with it)
    this.anchorTip = s.arm.tip;                          // the point the cameras follow
    this.grooveSol = s;                                  // where the groove cut-out is drawn
    if (dyn && dyn.air) {
      // On the lift the record has no effect on the arm: the position is computed as above a flat centered record.
      const still = { ...p, ecc: 0, warp: 0, wobble: 0 };
      const ref = P.solve(still, { r: p.r });
      const high = dyn.z + dyn.surf;                     // the height above the record mid-plane
      A = P.mm(P.Rz(ref.arm.gamma), P.Ry(ref.arm.pitch - high / ref.Leff), P.Rx(ref.arm.roll));
      yaw = ref.arm.gamma;
      if (p.linear) piv = ref.arm.P;
      // the cameras follow the real stylus even in the air (the exact position is added by poseStylus), not the point on the record under it
      const [x, y] = ref.arm.tip;
      this.anchorTip = ref.arm.tip;
      // an eccentric groove moves under a stationary stylus; just before the contact the cut-out settles where the stylus will drop
      const landing = dyn.mode === 'lowering' ? -(p.ndWall || 1) * (p.ndOffsetUm || 0) / 1000 : 0;
      const slide = ((p.ecc || 0) * Math.cos(phi - Math.atan2(y, x)) + landing) * (1 - Math.min(1, dyn.tip / 0.5));
      if (slide) this.grooveSol = P.solve(p, { r: p.r - slide, phi });
    } else if (dyn && (dyn.z || dyn.u)) {
      const lever = P.sub(s.arm.tip, s.arm.P);
      const perRad = P.dot(P.cross([0, 0, 1], lever), s.rHat);       // the stylus shift towards the edge per radian of the arm rotation
      const dg = perRad ? dyn.u / 1000 / perRad : 0;
      A = P.mm(P.Rz(s.arm.gamma + dg), P.Ry(s.arm.pitch - dyn.z / s.Leff), P.Rx(s.arm.roll));
      yaw = s.arm.gamma + dg;
    }
    if (this.cueBars.length) {
      const cue = dyn ? dyn.cue : -2;                                // the stylus lift above the record [mm]; negative = the lift goes even lower
      // gap = the gap under the tube with the lift lowered, radius = the piston distance from the arm axis
      const lp = this.models.tonearm.physics.liftPiston || { radius: 88, gap: 3.3 };
      const lift = cue >= 0 ? lp.gap + cue * lp.radius / p.L : Math.max(0, lp.gap * (1 + cue / 2));
      for (const [o, z0] of this.cueBars) o.position.z = z0 + lift;
    }
    this.updateMachine(0);
    this.armBase.position.set(piv[0], piv[1], dz);                  // the arm base is on the chassis, the pillar is from the base by the arm height above the record
    if (this.pillar) this.pillar.position.z = p.pillar - dz;
    this.armFixed.position.set(piv[0], piv[1], p.pillar);

    this.arm.position.set(...piv);
    setRot(this.arm, A);
    this.yoke.position.set(...piv);
    this.yoke.rotation.set(0, 0, yaw);
    // the fixed C-frame: the position follows the pivot (the arm height), the orientation is given by the chassis - the arm axis at the center of the recording (physics.frameYawDeg = the angle between the arm direction and the pivot → spindle line)
    this.frame.position.set(...piv);
    this.frame.rotation.set(0, 0, ((p.pivotAz ?? P.PIVOT_AZIMUTH_DEG) + 180 + (this.models.tonearm.physics.frameYawDeg ?? 0)) * DEG);
    const cwm = this.models.tonearm.physics.counterweight;
    if (this.cw) this.cw.position.x = cwm.xAtZeroVtf + (p.vtf * p.L) / cwm.mass_g;
    this.tubeGroup.quaternion.setFromAxisAngle(new THREE.Vector3(1, 0, 0), -p.tubeRoll * DEG);
    this.hsGroup.position.set(...this.Cc);
    setRot(this.hsGroup, P.mm(P.Rz(-p.betaHeadshell * DEG), P.Rx(-p.hsAzimuth * DEG)));
    this.cartTwist.position.set(p.collarToTip + p.shift, 0, -(p.collarZ + (p.shimT || 0)));
    this.cartTwist.rotation.order = 'ZYX';                            // first the shim tilt (around the stylus), then the cartridge rotation in the headshell
    this.cartTwist.rotation.set(-(p.shimAz || 0) * DEG, (p.shimAngle || 0) * DEG, -(p.beta - p.betaHeadshell) * DEG);
    this.updateShim(p);
    this.updateKota();

    if (this.lever) this.moveLever(dyn);
    this.poseStylus(p, s);

    this.updateAntiskate(p, A === s.arm.A ? s : { ...s, arm: { ...s.arm, A } }, piv);
    if (!this.skipOverlay) this.updateOverlay(p, s, piv);
  }

  // The corrective shim: a wedge between the headshell surface and the cartridge top surface (drawn only when the shim is on)
  updateShim(p) {
    const on = (p.shimT || 0) > 0 || Math.abs(p.shimAngle || 0) > 1e-6 || Math.abs(p.shimAz || 0) > 1e-6;
    if (!this.shimMesh) {
      this.shimMesh = new THREE.Mesh(new THREE.BufferGeometry(), new THREE.MeshPhysicalMaterial({ color: 0x2b2d33, roughness: 0.55, metalness: 0, specularIntensity: 0.4, flatShading: true, side: THREE.DoubleSide }));
      this.shimMesh.castShadow = false;                    // a thin wedge would cause flickering shadows on the cartridge
      this.hsGroup.add(this.shimMesh);
    }
    this.shimMesh.visible = on;
    if (!on) return;
    this.cartTwist.updateMatrix();
    const mf = this.models.headshell.physics.mountingFaceZ, mount = this.models.cartridge.physics.mount, tip = mount.tip;
    const fp = shimFootprint(mount), hw = fp.wid / 2, hl = fp.len / 2;
    // the wedge faces reach 0.04 mm into the cartridge and the headshell so that they do not coincide with their faces (otherwise they would flicker - z-fighting)
    const EPS = 0.04, bot = [], top = [];
    for (const [x, y] of [[-hl, -hw], [hl, -hw], [hl, hw], [-hl, hw]]) {
      const v = new THREE.Vector3(x - tip[0], y - tip[1], -tip[2] - EPS).applyMatrix4(this.cartTwist.matrix);   // the corner of the cartridge top surface in the headshell frame
      bot.push(v);
      top.push(new THREE.Vector3(v.x, v.y, mf + EPS));
    }
    const q = (a, b, c, d) => [a, b, c, a, c, d];
    const faces = [...q(top[0], top[3], top[2], top[1]), ...q(bot[0], bot[1], bot[2], bot[3])];
    for (let i = 0; i < 4; i++) { const j = (i + 1) % 4; faces.push(...q(top[i], top[j], bot[j], bot[i])); }
    const pos = new Float32Array(faces.length * 3);
    faces.forEach((v, i) => { pos[i * 3] = v.x; pos[i * 3 + 1] = v.y; pos[i * 3 + 2] = v.z; });
    const g = this.shimMesh.geometry;
    g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
    g.computeVertexNormals();
    g.computeBoundingSphere();
  }

  // The cantilever deflection, the stylus seating between the (modulated) walls and the contact patches.
  poseStylus(p, s) {
    const dyn = this.dyn, gi = this.grooveIn;
    const d = [0, s.defl.lat, s.defl.vert];
    const contact = !dyn || dyn.contact;
    let cfg = null, st = null;
    if (gi) { cfg = makeConfig(gi.comps, s, p); st = stateAt(cfg, gi.t); }
    const pos = tipPosition(this.shape, s.azimuth, st ? st.cLeff : 0, st ? st.cReff : 0);
    const zMin = this.shape.zMin;

    setRot(this.stylus, P.stylusLocal(p, s.defl));
    const local = V(d);
    if (contact) {
      // the stylus sits in the groove: the target position in the chassis frame, converted to the cartridge frame
      const target = V(P.add(s.arm.tip, P.add(P.scale(s.rHat, pos.y / 1000), P.scale(s.n, (pos.z - zMin) / 1000))));
      target.applyMatrix4(this.table.matrix);
      this.table.updateMatrixWorld(true);
      this.cartTwist.updateWorldMatrix(true, false);
      this.cartTwist.worldToLocal(target);
      local.copy(target);
    } else { local.z += dyn.tip - dyn.z; local.y = 0; }             // in the air: the cantilever free, without the lateral force of the groove
    this.stylus.position.copy(local);

    // the common start of the force arrows: the stylus axis at the height of the contact points, in every frame
    this.stylus.updateWorldMatrix(true, false);
    const at = this.table.worldToLocal(this.stylus.getWorldPosition(new THREE.Vector3()));
    if (dyn && dyn.air) this.anchorTip = [at.x, at.y, at.z];       // the lift / the arm raised: the stylus views show the stylus, not the record under it
    const rise = ((pos.seat.contactL[1] + pos.seat.contactR[1]) / 2 - pos.z) / 1000;
    this.forceGroup.position.copy(at).addScaledVector(V(s.n), rise);
    for (const part of this.forceGroup.children) part.visible = contact || !part.userData.contactOnly;

    const tip = this.models.cartridge.physics.mount.tip, sus = this.models.cartridge.physics.suspension;
    const nominal = V(P.sub(tip, sus)), bent = nominal.clone().add(local);
    this.cantilever.quaternion.setFromUnitVectors(nominal.clone().normalize(), bent.normalize());

    // the groove under the stylus
    const g = this.grooveSol || s;
    // the groove cut-out lies on the warped surface, so with its slope in the travel direction too
    const m = P.warpSlope(p, g.r, g.phi);
    const t = m ? P.unit(P.add(g.tHat, P.scale(g.n, m))) : g.tHat;
    const up = m ? P.unit(P.sub(g.n, P.scale(g.tHat, m))) : g.n;
    this.groove.place(this.table.matrix, t, g.rHat, up, g.arm.tip, zMin);
    if (cfg) {
      this.groove.update(cfg, gi.t, g.r, neighbourPitch(gi.latPk || 0));
      const contacts = contact ? [['L', st.NL, st.uL, pos.seat.contactL, st.cLeff, 1], ['R', st.NR, st.uR, pos.seat.contactR, st.cReff, -1]].map(([ch, N, u, c, eff, side]) => {
        const extra = wallAt(cfg, ch, gi.t, u) - eff;                // the real wall at the contact point against the envelope on the axis
        const yc = -(u * u) / (2 * s.r * 1000);
        return { u, y: c[0] + side * Math.SQRT1_2 * extra + yc, z: c[1] + Math.SQRT1_2 * extra, N };
      }) : [null, null];
      this.groove.setContacts(contacts, p);
      this.grooveState = { cfg, st, pos, contacts };
    }
  }

  spinOnly() {
    if (!this.models) return;
    const tt = this.models.turntable.physics;
    const phi = this.view.spin ? this.phi : 0;
    this.platterSpin.rotation.z = phi;
    this.spinDrive(tt, phi);
  }

  // The lever flips quickly (as by hand), the lift piston then descends damped at its own speed.
  moveLever(dyn) {
    const mode = dyn?.mode || 'static';
    const now = performance.now();
    const step = Math.min(0.05, (now - this.leverAt) / 1000) / 0.4;
    this.leverAt = now;
    if (mode === 'lowering' && (this.leverMode === 'static' || this.leverMode === 'playing')) this.leverPos = 0;   // a new lowering from above
    this.leverMode = mode;
    const goal = mode === 'raising' || mode === 'raised' ? 0 : 1;
    this.leverPos += Math.max(-step, Math.min(step, goal - this.leverPos));
    const k = this.leverPos * this.leverPos * (3 - 2 * this.leverPos);
    this.lever.rotation.x = this.leverDown * k;
  }

  // the middle pulley and the motors turn in the ratio of the diameters
  spinDrive(tt, phi) {
    if (tt.drive === 'belt-direct') {                     // one belt from the motor directly to the sub-platter
      const m = (phi * tt.hubRadius) / (tt.motorPulleyRadius || 1);
      for (const q of this.motors || []) q.rotation.z = m % (2 * Math.PI);
      return;
    }
    if (tt.drive === 'direct') return;                    // direct drive: the motor is under the platter and is not visible
    const fly = (phi * (tt.platterRadius || 150)) / (tt.flywheelRadius || 32);
    this.flywheel.rotation.z = fly % (2 * Math.PI);
    const motor = (fly * (tt.flywheelDriveRadius || tt.motorPulleyRadius || 1)) / (tt.motorPulleyRadius || 1);
    for (const m of this.motors || []) m.rotation.z = motor % (2 * Math.PI);
  }

  // The weight sits on the rod according to the anti-skate setting; the hub turns by as much as the arm pulls out the thread.
  updateAntiskate(p, s, piv) {
    const as = this.models.tonearm.physics.antiSkate;
    if (this.asDial) {
      const dl = as.dial, k = Math.max(0, Math.min(3, p.asPos)) / 3;
      this.asDial.visible = true;
      this.asDial.rotation.set(0, 0, (dl.zeroDeg || 0) * DEG - k * (dl.sweepDeg ?? 270) * DEG);
    }
    if (!as?.axle) { this.thread.visible = false; return; }
    this.thread.visible = true;
    this.asWeight.visible = p.asOn > 0;
    this.asWeight.position.set(-P.asByGroove(p.asPos, as.grooves), 0, 0);

    const attach = P.add(piv, P.mv(s.arm.A, as.attach));
    const mid = P.solve(p, { r: 100 });                 // at r = 100 mm the rod is horizontal
    const attachMid = P.add(piv, P.mv(mid.arm.A, as.attach));
    const turn = Math.max(-1, Math.min(1, (attach[0] - attachMid[0]) / as.discRadius));
    this.asRotor.rotation.y = turn;

    const axle = [piv[0] + as.axle[0], piv[1] + as.axle[1], p.pillar + as.axle[2]];
    const R = as.discRadius;
    const onRim = (deg) => P.add(axle, [-R * Math.sin(deg * DEG), 0, R * Math.cos(deg * DEG)]);
    this.thread.geometry.setFromPoints([attach, onRim(0), onRim(25), onRim(50), onRim(75), onRim(100)].map(V));
  }

  updateOverlay(p, s, piv) {
    const ov = this.overlay, fg = this.forceGroup;
    for (const g of [ov, fg]) g.traverse((o) => { if (o.isCSS2DObject) o.element.remove(); });
    ov.clear(); fg.clear();
    if (this.view.geometry) this.drawGeometry(ov, p, s, piv);
    if (this.view.forces) {
      this.drawForces(fg, p, s);
      for (const part of fg.children) part.visible = !this.dyn || this.dyn.contact || !part.userData.contactOnly;
    }
  }

  line(group, pts, color, dashed = false) {
    const geo = new THREE.BufferGeometry().setFromPoints(pts.map(V));
    const mat = dashed ? new THREE.LineDashedMaterial({ color, dashSize: 5, gapSize: 3, depthTest: false }) : new THREE.LineBasicMaterial({ color, depthTest: false });
    const l = new THREE.Line(geo, mat);
    if (dashed) l.computeLineDistances();
    l.renderOrder = 10;
    group.add(l);
    return l;
  }

  label(group, text, at, cls) {
    const el = document.createElement('div');
    el.className = 'label3d ' + (cls || '');
    el.textContent = text;
    const o = new CSS2DObject(el);
    o.position.set(...at);
    group.add(o);
    return o;
  }

  drawGeometry(g, p, s, piv) {
    const z = 0.6;
    const tip = [s.arm.tip[0], s.arm.tip[1], z];
    const O = [0, 0, z], Pp = [piv[0], piv[1], z];
    const circle = (r, color, dashed) => {
      const pts = [];
      for (let i = 0; i <= 180; i++) { const a = (i / 180) * 2 * Math.PI; pts.push([r * Math.cos(a), r * Math.sin(a), z]); }
      this.line(g, pts, color, dashed);
    };
    const { p: rp, s: rs } = this.real;
    const eg = P.effectiveGeometry(rp);
    if (rp.linear) this.line(g, [[-170, rp.d, z], [170, rp.d, z]], 0xffc14d, true);       // the carriage rail
    else this.line(g, [O, Pp], 0xffc14d, true);
    this.line(g, [Pp, tip], 0x6fd3ff);
    this.line(g, [O, tip], 0x888f9c, true);
    circle(s.r, 0x8892a3, false);
    if (eg.nulls) for (const rn of eg.nulls) circle(rn, NULL_HEX, true);
    const f = P.mv(s.cartW, [1, 0, 0]);
    const fh = P.unit([f[0], f[1], 0]), th = P.unit([s.tHat[0], s.tHat[1], 0]);
    const along = (d, len) => P.add(tip, P.scale(d, len));
    this.line(g, [along(th, -70), along(th, 90)], 0xffffff, true);
    this.line(g, [along(fh, -70), along(fh, 90)], 0xff5f7a);
    if (rp.linear) this.label(g, tl('rail-spindle {0} mm', rp.d.toFixed(2)), [-100, rp.d, z], 'ov amber');
    else this.label(g, tl('pivot-spindle {0} mm', rp.d.toFixed(2)), P.scale(P.add(O, Pp), 0.5), 'ov amber');
    this.label(g, tl('eff. length {0} mm, overhang {1} mm', rs.Leff.toFixed(2), rs.overhang.toFixed(2)), P.add(tip, P.scale(P.sub(Pp, tip), 0.55)), 'ov blue');
    this.label(g, tl('TAE {0}{1}° (r = {2} mm)', rs.tae >= 0 ? '+' : '', rs.tae.toFixed(2), rs.r.toFixed(1)), along(fh, 96), 'ov red');
    this.label(g, tl('groove tangent'), along(th, -76), 'ov');
    if (eg.nulls) this.label(g, tl('null points {0} mm', eg.nulls.map((x) => x.toFixed(1)).join(' / ')), [-eg.nulls[1] * 0.7, eg.nulls[1] * 0.72, z], 'ov purple');
  }

  // ---- the dimensions cartridge face - headshell face: for checking the overhang and the cartridge angle with a calliper (a depth gauge)
  // It is measured at three places of the cartridge face: at the left and right corner (1 mm from the edge, the corners are often rounded) and in the middle. The cartridge face is taken in the upper
  // layer up to 1 mm from its top surface (below it the face may be bevelled or rounded), the headshell face is its front edge (the largest x).
  // The number = by how much the cartridge face protrudes in front of the headshell face (+) or is behind it (−). The difference between the left and right corner reveals the cartridge rotation.
  // The coordinates are in the headshell frame: x forward (to the stylus), y to the left, z up.
  kotaData() {
    if (this.kota) return this.kota;
    const shell = this.hsGroup.children.find((c) => c.name === 'shell');
    const body = this.cartBody.children.find((c) => c.name === 'body');
    if (!shell || !body) return (this.kota = { none: true });
    const walk = (group, ref, cb) => {
      ref.updateWorldMatrix(true, true);
      const inv = new THREE.Matrix4().copy(ref.matrixWorld).invert(), m = new THREE.Matrix4(), v = new THREE.Vector3();
      group.traverse((o) => {
        const pos = o.isMesh && o.geometry?.attributes?.position;
        if (!pos) return;
        m.multiplyMatrices(inv, o.matrixWorld);
        for (let i = 0; i < pos.count; i++) { v.fromBufferAttribute(pos, i).applyMatrix4(m); cb(v); }
      });
    };
    let xh = -Infinity, zMax = -Infinity;
    walk(shell, this.hsGroup, (v) => { if (v.x > xh) xh = v.x; if (v.z > zMax) zMax = v.z; });
    const all = [];
    let zTop = -Infinity, xFront = -Infinity;
    walk(body, body, (v) => { all.push(v.x, v.y, v.z); if (v.z > zTop) zTop = v.z; });
    for (let i = 0; i < all.length; i += 3) if (all[i + 2] >= zTop - 1 && all[i] > xFront) xFront = all[i];
    const keep = [];                                   // only the points near the face (the cartridge rotation shifts them by a few mm at most)
    let yHi = -Infinity, yLo = Infinity;
    for (let i = 0; i < all.length; i += 3) {
      if (all[i + 2] < zTop - 1 || all[i] < xFront - 5) continue;
      keep.push(all[i], all[i + 1], all[i + 2]);
      if (all[i] >= xFront - 1) { if (all[i + 1] > yHi) yHi = all[i + 1]; if (all[i + 1] < yLo) yLo = all[i + 1]; }   // the side edges of the cartridge face
    }
    const w = yHi - yLo, inset = Math.min(1, w * 0.15);
    return (this.kota = { xh, zMax, zTop, xFront, pts: Float32Array.from(keep), body, ys: [yHi - inset, (yHi + yLo) / 2, yLo + inset] });
  }

  // the three measuring places in the headshell frame at the current cartridge pose (cached by the cartridge position and rotation)
  kotaState() {
    const d = this.kotaData();
    if (d.none) return null;
    const ct = this.cartTwist, cb = this.cartBody;
    const sig = [ct.position.x, ct.position.y, ct.position.z, ct.rotation.x, ct.rotation.y, ct.rotation.z].map((n) => n.toFixed(5)).join();
    if (sig === this.kotaSig && this.kotaRes) return this.kotaRes;
    ct.updateMatrix(); cb.updateMatrix(); d.body.updateMatrix();
    const M = new THREE.Matrix4().multiplyMatrices(ct.matrix, cb.matrix).multiply(d.body.matrix);
    const v = new THREE.Vector3();
    const items = ['L', 'S', 'P'].map((k, n) => {
      let xl = -Infinity;                                   // the most forward face around the measuring place (±0.6 mm)
      for (let i = 0; i < d.pts.length; i += 3) if (Math.abs(d.pts[i + 1] - d.ys[n]) <= 0.6 && d.pts[i] > xl) xl = d.pts[i];
      if (!Number.isFinite(xl)) xl = d.xFront;
      v.set(xl, d.ys[n], d.zTop).applyMatrix4(M);
      return { k, x: v.x, y: v.y, z: v.z, gap: v.x - d.xh };
    });
    const [L, S, R] = items;
    const dy = L.y - R.y;
    const angle = Math.abs(dy) > 1e-6 ? Math.atan2(L.gap - R.gap, dy) / DEG : 0;       // + = clockwise (from above), like the “Cartridge angle” slider
    this.kotaSig = sig;
    return (this.kotaRes = { xh: d.xh, zMax: d.zMax, items, angle, width: Math.hypot(L.x - R.x, dy), sig });
  }

  // the points for the Diagram view: in the table frame (x, y) and the sizes in mm; null when the dimension is off
  kotaForDiagram() {
    if (!this.view.kota || !this.hsGroup) return null;
    const r = this.kotaState();
    if (!r) return null;
    this.hsGroup.updateWorldMatrix(true, false);
    this.table.updateWorldMatrix(true, false);
    const conv = (x, y, z) => this.table.worldToLocal(this.hsGroup.localToWorld(new THREE.Vector3(x, y, z)));
    const items = r.items.map((it) => { const a = conv(r.xh, it.y, it.z), b = conv(it.x, it.y, it.z); return { k: it.k, gap: it.gap, a: [a.x, a.y], b: [b.x, b.y] }; });
    const pad = 3;                                             // the headshell face guide line extends beyond the end points by a few mm
    const r0 = conv(r.xh, r.items[2].y - pad, r.items[2].z), r1 = conv(r.xh, r.items[0].y + pad, r.items[0].z);
    const f0 = conv(r.xh, r.items[1].y, r.items[1].z), f1 = conv(r.xh + 1, r.items[1].y, r.items[1].z);
    return { items, ref: [[r0.x, r0.y], [r1.x, r1.y]], fwd: [f1.x - f0.x, f1.y - f0.y], angle: r.angle };
  }

  kotaText(it) {
    const sg = (it.gap >= 0 || Math.abs(it.gap) < 0.005 ? '+' : '−') + Math.abs(it.gap).toFixed(2);
    return it.k === 'L' ? tl('L {0}', sg) : it.k === 'S' ? tl('C {0}', sg) : tl('R {0}', sg);
  }

  updateKota() {
    const g = this.kotaGroup;
    if (!g) return;
    if (!this.view.kota) { g.visible = false; return; }
    const r = this.kotaState();
    if (!r) { g.visible = false; return; }
    g.visible = true;
    if (r.sig === this.kotaBuilt) return;
    this.kotaBuilt = r.sig;
    g.traverse((o) => { if (o.isCSS2DObject) o.element.remove(); o.geometry?.dispose(); o.material?.dispose(); });
    g.clear();
    this.kotaLabels = [];
    const col = 0xffc14d, [L, S, R] = r.items, xh = r.xh, z = (L.z + S.z + R.z) / 3;
    this.line(g, [[xh, R.y - 3, z], [xh, L.y + 3, z]], col, true);          // the headshell face (the guide line)
    this.line(g, [[L.x, L.y, z], [S.x, S.y, z], [R.x, R.y, z]], col);       // the cartridge face between the measuring places
    for (const it of r.items) {
      this.line(g, [[xh, it.y, z], [it.x, it.y, z]], col);                  // the dimension line (at zero distance at least the end stops remain)
      for (const x of [xh, it.x]) this.line(g, [[x, it.y - 1.1, z], [x, it.y + 1.1, z]], col);
    }
    const lab = (txt, at, cls) => { const m = this.label(g, txt, at, cls); if (m) this.kotaLabels.push(m); };
    for (const it of r.items) lab(this.kotaText(it), [Math.max(xh, it.x) + (it.k === 'S' ? 7 : 2.5), it.y, z], 'ov amber');
    lab(tl('cartridge rotation {0}°', (Math.abs(r.angle) < 0.005 ? '' : r.angle > 0 ? '+' : '−') + Math.abs(r.angle).toFixed(2)), [Math.max(xh, S.x) + 11.5, S.y, z], 'ov amber');
  }

  // the dimension labels are shown only in a close view (in an overall view the three labels would overlap) and not in the Diagram (it has its own 2D layer)
  updateKotaLabels() {
    if (!this.kotaLabels?.length) return;
    let show = !!this.view.kota && !this.views.views[0].diagram;
    if (show && this.sol) show = this.camera.position.distanceTo(this.tipWorld().tip) < 140;
    for (const l of this.kotaLabels) l.visible = show;
  }

  drawForces(g, p, s) {
    const tip = [0, 0, 0];                                 // the group is placed on the stylus by poseStylus, scaled according to the camera
    const k = 3.2;                                         // mm per 1 mN (in an overall view)
    const arrow = (dir, mag, color, text, lift = 0, contactOnly = false) => {
      const len = Math.abs(mag) * k;
      if (len < 0.8) return;
      const d = P.unit(P.scale(dir, Math.sign(mag)));
      const a = new THREE.ArrowHelper(V(d), V(tip), len, color, Math.min(5, len * 0.3), Math.min(3, len * 0.18));
      a.traverse((o) => { if (o.material) { o.material.depthTest = false; o.renderOrder = 11; } });
      const part = new THREE.Group();
      part.userData.contactOnly = contactOnly;             // the forces from the groove vanish when the stylus is not in the groove
      g.add(part);
      part.add(a);
      this.label(part, `${text} ${Math.abs(mag).toFixed(2)} mN`, P.add(P.add(tip, P.scale(d, len + 3)), [0, 0, lift]), 'ov force');
    };
    const rs = this.real.s;
    arrow(s.gP, rs.vtf_mN, 0xffd24a, tl('tracking force'));
    arrow(s.tHat, rs.forces.friction, 0xff8a3d, tl('friction'), 0, true);
    arrow(P.scale(s.rHat, -1), rs.forces.skate, 0xff4d6d, 'skating', 11, true);
    arrow(s.rHat, rs.forces.antiskate, 0x4dd0ff, 'anti-skate', -9);
    arrow(s.rHat, rs.forces.H, 0x7dff8a, tl('residual on the wall'), 22, true);
  }

  // the points for the cameras in the world frame
  tipWorld() {
    const s = this.sol;
    const toW = (v) => V(v).applyMatrix4(this.table.matrix);
    const dir = (v) => V(v).transformDirection(this.table.matrix);
    return {
      tip: toW(this.anchorTip || s.arm.tip),
      fwd: dir(P.mv(s.cartW, [1, 0, 0])),
      left: dir(P.mv(s.cartW, [0, 1, 0])),
      up: new THREE.Vector3(0, 0, 1),
      pivot: toW(s.arm.P),
      linear: !!P.LIN.on,                                         // a linear arm: “left” of the cartridge is out of the chassis (behind the cover wall)
      acc: V(this.accFocus || [475, 140, -175]).add(new THREE.Vector3(0, 0, this.dz3d - this.platformH)),
    };
  }

  // the point the view follows
  anchorPoint(kind) {
    if (!this.sol) return null;
    const w = this.tipWorld();
    if (kind === 'tip') return w.tip;
    if (kind === 'pivot') return w.pivot;
    if (kind === 'mid') return w.tip.clone().lerp(w.pivot, 0.5);
    return null;
  }

  // what the cursor is over when zooming: 'tip' (the record, the cartridge), 'base' (the pivot) or 'psu'
  zoomTarget(camera, ndc) {
    if (!this.sol) return 'tip';
    const ray = new THREE.Raycaster();
    ray.setFromCamera(ndc, camera);
    const shown = (o) => { for (; o; o = o.parent) if (!o.visible) return false; return true; };
    const hit = ray.intersectObjects(this.root.children, true).find((h) => h.object.isMesh && shown(h.object) && h.object !== this.wall);
    if (!hit) return 'tip';
    const w = this.tipWorld();
    if (Math.hypot(hit.point.x - w.pivot.x, hit.point.y - w.pivot.y) < 90) return 'base';
    if (hit.point.x > (this.accX ?? 385)) return 'psu';
    return 'tip';
  }

  updateLabels() {
    const show = ['overview', 'top', 'psu'].includes(this.views.views[0].preset);
    for (const l of this.labels) l.visible = show;
  }

  setCamera(name, i = 0) {
    this.views.setPreset(i, this.sol ? name : 'overview');
  }

  // dt: the simulation time (0 when paused), dtUi: the real time (the button animation also when paused)
  tick(dt, params, dtUi = dt) {
    const sp = this.spin;
    if (sp && params) { sp.setTarget(params.rpm); sp.step(dt); }
    if (this.view.spin && params && sp) {
      const wow = (params.wow / 100) * Math.sin(2 * Math.PI * 0.555 * this.time);
      const fl = (params.flutter / 100) * Math.sin(2 * Math.PI * 11 * this.time);
      const w = (sp.rpm / 60) * 2 * Math.PI * (1 + params.speedErr / 100 + wow + fl);
      this.phi -= w * dt;
      this.omega = w;
    } else this.omega = 0;
    this.time += dt;
    this.updateMachine(dtUi);
  }

  // the controls according to physics.controls: the buttons are pressed into the chassis (press mm), the LEDs change the material; the part names are the key `name` in groups
  buildMachine(tt, built) {
    this.ctl = { buttons: [], leds: [] };
    const c = tt.controls || {};
    for (const b of c.buttons || []) {
      const objs = (b.names || []).map((n) => this.table.getObjectByName(n)).filter(Boolean).map((o) => [o, o.position.z]);
      if (objs.length) this.ctl.buttons.push({ objs, press: b.press, when: b.when, cur: 0 });
    }
    for (const l of c.leds || []) {
      const o = this.table.getObjectByName(l.name);
      const meshes = [];
      o?.traverse((m) => { if (m.isMesh) meshes.push(m); });
      if (meshes.length) this.ctl.leds.push({ meshes, on: null, matOn: built.mats.get(l.on) || meshes[0].material, matOff: built.mats.get(l.off) || meshes[0].material, when: l.when });
    }
  }

  machineState() {
    const sp = this.spin;
    const t = sp.target;                                      // the selected speed: 16⅔ (< 25), 33⅓ (25 - 40), 45 (40 - 60), 78 (≥ 60)
    return { running: sp.running, stopped: !sp.running, spinning: sp.rpm > 0.05, rpm16: t < 25, rpm33: t >= 25 && t < 40, rpm45: t >= 40 && t < 60, rpm78: t >= 60 };
  }

  updateMachine(dt) {
    if (!this.spin) return;
    const st = this.machineState();
    for (const b of this.ctl?.buttons || []) {
      const to = st[b.when] ? b.press : 0;
      b.cur = Math.abs(to - b.cur) < 0.005 ? to : b.cur + (to - b.cur) * Math.min(1, dt * 28);
      for (const [o, z0] of b.objs) o.position.z = z0 - b.cur;
    }
    for (const l of this.ctl?.leds || []) {
      const on = !!st[l.when];
      if (on === l.on) continue;
      l.on = on;
      for (const m of l.meshes) m.material = on ? l.matOn : l.matOff;
    }
    const d = this.display;
    if (d) {
      const tg = this.spin.target, key = tg < 25 ? 16 : tg < 40 ? 33 : tg < 60 ? 45 : 78, stopped = !!d.stop && !this.spin.running;
      for (const k of [16, 33, 45, 78]) d[k].visible = k === key && !stopped;
      if (d.stop) d.stop.visible = stopped;
    }
  }

  // the strobe before drawing a frame: the flashes according to the screen Hz and the real platter speed
  updateStrobe() {
    if (!this.strobe || !this.spin) return;
    STROBE.F = flashHz(this.strobe, this.spin.target);
    STROBE.frame({ t: this.time, w: Math.abs(this.omega), S: this.displayHz || 60, on: this.view.strobe !== false });
  }

  render() {
    const r = this.renderer;
    this.updateStrobe();
    this.views.update();
    const [W, H] = this.views.size || [1, 1];
    r.setScissorTest(false);
    r.setClearColor(0x2a2f3a);
    r.clear();
    r.setScissorTest(true);
    const diagViews = [];
    for (let i = 0; i < this.views.count; i++) if (this.views.views[i].diagram) diagViews.push(i);
    this.ink.setDark(diagramTheme.dark);
    if ((diagViews.length > 0) !== this.hasDiagram) { this.hasDiagram = diagViews.length > 0; document.body.classList.toggle('has-diagram', this.hasDiagram); }
    if (this.views.views.some((v, i) => i < this.views.count && v.tae)) this.refreshTae();
    r.shadowMap.needsUpdate = diagViews.length < this.views.count;       // the drawing does not need shadows
    const tip = this.sol ? this.tipWorld().tip : null;
    let detail = null;
    for (let i = 0; i < this.views.count; i++) {
      const view = this.views.views[i];
      if (view.diagram) continue;                                       // the drawings are drawn last (they must not change the shadows)
      const [x, y, w, h] = view.rect;
      r.setViewport(x, H - y - h, w, h);
      r.setScissor(x, H - y - h, w, h);
      const dist = tip ? view.camera.position.distanceTo(tip) : 1000;
      this.groove.group.visible = !!this.grooveState && dist < 45 && (!this.dyn || this.dyn.mode !== undefined);
      this.groove.setCut(this.groove.group.visible ? view.cut : null);
      this.hole.uHoleOn.value = this.groove.group.visible ? 1 : 0;
      if (this.groove.group.visible) {
        this.groove.group.updateMatrixWorld(true);
        this.hole.uHoleInv.value.copy(this.groove.group.matrixWorld).invert();
        if (detail === null) detail = i;                       // the first view in which the groove detail is visible
      }
      if (this.forceGroup) this.forceGroup.scale.setScalar(Math.max(0.006, Math.min(2.2, dist / 520)));
      this.taeU.uTaeOn.value = view.tae && this.taeSweep ? 1 : 0;
      r.render(this.scene, view.camera);
    }
    for (const i of diagViews) {
      const view = this.views.views[i];
      const [x, y, w, h] = view.rect;
      r.setViewport(x, H - y - h, w, h);
      r.setScissor(x, H - y - h, w, h);
      this.groove.group.visible = false;
      this.hole.uHoleOn.value = 0;
      this.taeU.uTaeOn.value = 0;
      this.ink.render(this.scene, view.camera, { i, w, h }, [this.overlay, this.forceGroup, this.kotaGroup, this.groove.group, ...this.roomObjs, ...(this.accObjs || []), ...(this.platformG ? [this.platformG] : [])]);
      this.diagramOv.draw(view, { scene: this, sig: this.diagSig });
    }
    for (let i = 0; i < 3; i++) { const v = this.views.views[i]; if (!v.diagram || i >= this.views.count) this.diagramOv.hide(v); }
    this.updateKotaLabels();
    this.labelRenderer.render(this.scene, this.camera);
    this.detailView = detail;
  }
}

export { textMesh, presetPose };
