# Model format (`vsa3d-model/1`)

One component = one `.json` file in this folder (subfolders are free). After adding one, reload the page;
it appears in the selector in the **Setup** tab. A faulty file is skipped and reported in the same place.

A new model: tell Claude the exact component type (ideally with photographs, a drawing, the manual) and upload the resulting file here.

**Users' custom models** are not uploaded to this folder but via the **Custom models** button in the app (they are stored in the browser; if the server sets `VSA3D_USER_MODELS`, they can also be published for everybody).
The full specification for an LLM (to copy) is in `web/docs/model-spec-llm.md`, a guide on what materials to prepare is in
`web/docs/model-materials.md`; examples are in `web/docs/examples/`. The file is checked by `web/js/modelcheck.js` (the same rules apply also to
the models in this folder - `tests/modelcheck.test.mjs` checks them all).

## Common fields

| field | meaning |
|---|---|
| `format` | `"vsa3d-model/1"` |
| `category` | `setup`, `turntable`, `tonearm`, `headshell`, `cartridge`, `accessory` |
| `id`, `name` | a unique id and the displayed name |
| `role` | accessories only: `psu` or `socket` |
| `notes`, `sources`, `specs` | notes, sources, a table of parameters to display |
| `physics` | the numbers the simulation computes with (below) |
| `materials` | `{name: {color, metalness, roughness, clearcoat, specular, emissive, opacity}}`; veneer: `{texture: "wood", base, grain}`, metallic flake: `{texture: "flake"}`; 2/2 carbon fabric `{texture: "carbon", base, hi, tile (mm), bump}` (UV on a tube cylinder along the length and the circumference, otherwise by the dominant normal axis, fibers diagonal); marbled resin `{texture: "marble", base, light, dark, tile}` |
| `groups` | `{group: [parts]}` |

The units are millimeters and degrees. Axes: `z` is up.

## Categories

### setup
A ready-made setup = a choice in the app header; after switching, the corresponding 3D model is shown with its physics. The file has no `physics` or
`groups`: `id, name, summary` (the text under the selector), `default: true` (the setup loaded on the first start; exactly one),
`calibrator: true` (the setup to which the calibrator data belong - the measurement history and `setup.json`; the other setups do not use them
and start with the values from the models), `slots {turntable, tonearm, headshell, cartridge, psu, socket}` - the `id`s of the models;
`psu`/`socket` can be `"none"` (a turntable with its own power supply). The individual components can be changed further in the **Setup** tab
(the setup is then called a “custom combination”).

### turntable
The coordinate system: the origin on the spindle axis at the record surface, `x` to the right, `y` to the rear.
`physics`: `platterDiameter, platterRadius, matThickness, matFixed` (optional; `true` = the original mat is part of the platter and cannot be removed, other mats lie on it on top - Signature 12), `floorZ` (the bottom of the feet), `tiltCenter [x,y]` (the chassis center about
which it tilts), `flywheelCenter [x,y], flywheelRadius` (the belt groove onto the platter), `flywheelDriveRadius` (the belt step
from the motors), `motorCenters [[x,y],…], motorPulleyRadius, anchors.dcIn`,
`display {"33": "text", "45": "text", "stop": "text"}` (optionally also `"16"` and `"78"`; without them the display at 16⅔ and 78 rpm shows “16. 7” and “78. 0”) - what the display shows at the given speed (it overwrites the `text` part with `name: "rpmDisplay"`); `stop` (optional, at most 12 characters) is shown when the platter is still.
`spin {up33, up45, curve, stop}` - the seconds from standstill to full speed at 33⅓ and 45 (`up33`, `up45`), `curve` `"linear"` (direct drive, constant acceleration) or `"soft"` (belt, exponential approach), `stop` = the seconds to a stop after switching off. Without it 3 / 5 s, soft, 10 s are used.
`controls {buttons, leds}` - the parts that react to the state: `buttons [{names: [parts], press: mm, when}]` (the named parts of the `plinth` group are pressed in by `press` mm) and `leds [{name, on, off, when}]` (the material of the part is switched between the material names `on` and `off`); `when` is `running`, `stopped`, `spinning`, `rpm16`, `rpm33`, `rpm45` or `rpm78` (the selected speed 16⅔, 33⅓, 45 or 78 rpm).
Other fields: `pivotAzimuthDeg` (the spindle → pivot direction, 27° by default), `drive` (`"belt-direct"` = a single belt from the motor straight onto the
sub-platter with the radius `hubRadius`; `"direct"` = direct drive, the motor is not drawn; otherwise a belt via the middle pulley `flywheel`),
`anchors.acIn` (the mains input of a turntable with its own power supply - the cable goes straight to the socket), `room {socketX, psuAt, floorSize [w, h], floorCenter [x, y], wallHeight, wallCenterZ}`
(the position of the socket and the power supply in the room; for tall stands the floor and the wall can be enlarged - by default 1040 × 620 mm centered at [120, 15], a wall 700 mm high at the height `floorZ + 60`), `view {overview {eye, target}, top {target, height}}` (the “Overview” and “Top view” views
for turntables of different sizes). The groups `flywheel`, `motor`, `belts`, `clamp` and `display` are optional.
Groups: `plinth, flywheel` (the origin on the axis), `motor` (a pattern with the origin on the axis, drawn at each point of `motorCenters`),
`belts, platter, mat, spindle, clamp`.

* `deckZ` is the chassis surface under the record (a negative number): the record + the mat + `platterHeight` + the gap + `platterBaseHeight`.
  The parts of the groups `flywheel`, `motor`, the standing platter base and the strip under the arm must start at the same height.
* Each motor has its own `belt` part in the `belts` group (one groove each on the middle pulley).
  With `round` (the cross-section diameter) the belt is round, otherwise flat (`h` × `t`).
* The axis-spindle scale (the ticks and the numbers) is part of the chassis: the value `v` lies at a distance of `v` mm from the spindle in the direction of 27°.
  The mark for it is carried by the arm's `base` group, which slides along the strip with the set distance.

### tonearm
The base coordinate system: the origin on the pivot axis (xy), `x` from the spindle to the pivot; the heights relative to the record surface.
`physics`: `effLength, mountingDistance, overhang, offsetDeg, effMass_g, pivotHeight, collarToTip, collarZ, kappa`,
`counterweight {mass_g, xAtZeroVtf}`, `antiSkate {…}` (according to `mode`, below),
`tube {radius, nodes:[{ref:"pivot"|"collar", p:[x,y,z]}], mat, taper [r0, r1]}` (`mat` = the tube material, `taper` = the radius
at the start and at the end for a conical tube; `sections [{s|e, a, b, n, dz}]` instead of a circular cross-section defines the tube shape along its length:
`s` = the position in mm from the start, `e` = from the end, `a` = the half width, `b` = the half height, `n` = the superellipse shape exponent
(2 = an ellipse, higher = a rounded rectangle), `dz` = the cross-section shift up; between the cross-sections the course is smooth, with zero slope at the ends -
this is how the “inflated” Cobra is made), `manufacturer {name, d, beta}` (the geometry according to the manufacturer; shown in the geometry
setup selector), `bearing` (`unipivot` = self-balancing, `gimbal` = a fixed axis), `vtaAdjustable` (false = the arm has no
height adjustment).

**A linear (tangential) arm** (`physics.linear: true`, e.g. the Technics SL-DL1): the arm does not rotate about the pivot, but its carriage
(the `base` group) slides along a rail parallel to the `x` axis of the turntable model and the arm always stays parallel to the `y` axis.
`mountingDistance` is then the distance of the **rail** from the spindle axis (the ideal = `effLength`, overhang 0), `overhang = effLength − mountingDistance`
(a possible overhang ≠ 0 gives the error δ = asin(overhang / r) − β), `offsetDeg` is a small rotation of the stylus relative to the arm axis (β; the ideal 0).
`physics.pivotAzimuthDeg` in the turntable must be 0 (the arm base is in the world axes, the carriage is at `y = mountingDistance`). The arm
has no skating, so it has `antiSkate.mode: "none"` (nothing is set, the force is 0) and the null points are not computed. The app moves the whole arm model (the origin = the carriage point)
along the rail so that the stylus lies at the selected radius; the rail and the slot in which the arm travels are drawn by the turntable model
(the rail at `y = mountingDistance`).

* `antiSkate.mode` is `"weight"` (a roller on a rod with the positions 1 - 3: `axle [x,y,z]` - the disc axis at the end of a fixed rod,
  `discRadius`, `grooves [d1,d2,d3]`, `attach [x,y,z]`, optionally `eq_mN [3 forces]`), `"dial"` (a rotary dial 0 - 3 g:
  `dial {at [x,y,z], zeroDeg, sweepDeg, max, default}`, the `asDial` group rotates about its own z axis; the force = the dial reading × g)
  or `"auto"` (self-acting/adaptive: the force follows the set tracking force, there is nothing to set). `grooveLabels` is the text under the slider.

* `antiSkate.grooves` - the distances of the pin grooves from the disc axis towards the spindle (the weight slides between them smoothly according to the
  *roller position* parameter), `attach` - the attachment of the nylon thread on the arm (the arm coordinate system, the origin at the pivot).
* The `asDial` group (only `mode: "dial"`) has its origin at the center of the dial (`dial.at`); the fixed scale is drawn by the `base` group.

Groups:

| group | coordinate system / motion |
|---|---|
| `base` | fixed, rotated in the spindle → pivot direction (the strip, the post) |
| `pillar` | like `base`, moves with the arm height |
| `lift`, `antiskate` | the axes as in the world (`x` to the right, `y` to the rear), the origin on the pivot axis, `z` from the record surface; they move with the arm height |
| `asRotor` | the origin on the anti-skate disc axis, rotates according to the arm position |
| `asDial` | the anti-skate rotary dial (the origin at `antiSkate.dial.at`, rotates according to the setting) |
| `asWeight` | the weight, the origin at the center; moves into the selected groove |
| `yoke` | the inner gimbal frame: it rotates about the vertical axis together with the arm (the arm yaw); the origin on the pivot axis, `x` towards the stylus, `z` up; the pins of the horizontal axis (`y`) belong here too |
| `frame` | optional: the fixed outer gimbal frame (a C-frame, a pin from above and below, washers) - it does not move with the arm, it stands on the tower; the origin on the pivot axis, the height follows the pivot (VTA), the `x` axis points from the pivot to the spindle and is rotated by `physics.frameYawDeg` (0° by default, typically the arm angle at the middle of the recording). If the arm does not have it, the whole gimbal belongs to `yoke` |
| `pivot`, `counterweight`, `collar` | they move with the arm (yaw and tilt): the tube sleeve in the frame, the counterweight, the collar |

The parts in the `lift` group with `name: "cueBar"` (the lift piston with a pad) move vertically when lowering and raising; the model
has them in the lowered position. `physics.liftPiston`: `radius` = the distance of the piston from the arm axis [mm], `gap` = the gap between
the pad and the tube with the lift lowered [mm].
The parts in the `lift` group (aligned with the chassis) with `name: "liftLever"` form the lift lever: the model has them in the upper position
(slightly tilted toward the pivot) and when lowered they rotate about the x axis through the point `physics.liftLever.pivot`
by `physics.liftLever.downDeg` degrees (a positive angle = the tip of the lever goes away from the pivot, toward −y).

### headshell
The coordinate system: the center of the collar face, `x` forward, `y` toward the record edge.
`physics`: `mountingFaceZ` (the height of the cartridge seating surface above the collar axis; positive = the plate is above the axis),
`holeX` (the distance of the mounting holes from the collar), `holeSpacing, slotTravel_mm, mass_g`.
Groups: `shell, screws, wires`.
The optional `wiresFollowPins: true` - the wire clips in the `wires` group (four triples: a colored sleeve `cylinder` with the x axis, a gold clip `cylinder` with the x axis and `mat: "gold"`, a `tube` wire in the same color) move at run time to the rear ends of the pins of the actually mounted cartridge (the gold cylinders with the x axis in its `body` group, `|y| > 0.5`); the positions in the file are only defaults for the original cartridge. A cartridge without four pins leaves the layout unchanged. A wire can also be bare (without a clip - it starts directly on the pin); `wireClipOverlap` (mm, 1.5 by default; negative for bare wires) = how far the front end of the clip reaches onto the rear end of the pin; the order of the pins is determined from the position of the original clip (the ±y side, upper/lower). A wire can start with a clip at either end (determined by the sleeve of the same color).

### cartridge
The coordinate system: the center between the mounting holes on the seating surface, `x` forward, `y` toward the edge.
`physics`: `mass_g, compliance` (µm/mN), `vtfRec_g, trackability_um, separation_db, vtaDeg, sraDeg, cantileverLen`,
`stylus {type: microline|elliptical|spherical, r_scan_um, r_side_um}` (the diamond shape in 3D is generated from them; `microline` = a line contact,
the Shibata is drawn this way too), optionally `form` (`special-elliptical|elliptical|fine-line|shibata`, a description only), `mounting` (`nude` = a whole diamond, `bonded` = a small
diamond on a metal pin), `shank_w_um` / `shank_d_um` (the shank width across the groove and the thickness along the groove; for a nude diamond a rectangle,
e.g. 200 × 100 µm), `shank_len_um` (the height of the diamond above the stylus tip), `shank_published` (the shank dimension is from the specification, not an estimate); without shank data
the original shank 88 × 88 µm (Hana) is drawn,
`mount {tip:[x,y,z], ...}` (the stylus position), `suspension [x,y,z]` (the cantilever hinge).
Groups: `body`, `cantilever` (the origin at the hinge), `stylus` (the origin at the stylus tip; only the additional parts, the diamond itself
is generated from `physics.stylus`; with a bonded stylus the metal pin `stylusPin` lies here).

### accessory
An anti-vibration platform `role: "platform"`: `physics {height, footprint [width, depth], mass_kg, isolation {points [{hz, transmissibility_pct, db}], source}}` - `height` (mm, required; the whole scene is raised by it), the others are informative (`isolation` is an optional attenuation table, for now it is only displayed). The origin: x, y at the center of the footprint, z = 0 is the bottom of the feet; all the parts lie in z = 0…`height` (the top surface is at z = `height`), the turntable stands on it; see the existing models in `models/accessory/`. It is selected in the “Record, mat, puck and stand” panel, it is not part of a setup.

`physics.anchors` (`dcOut`, `acIn` for a power supply), arbitrary groups. A power supply plugged directly into the socket (an adapter): `physics.plugIn {back}`
(the depth of the body behind the pin axis; the group origin is at the center of the pins, `y` from the socket) and `labelZ` (the height of the socket label).

## Part types

Common: `type`, `mat`, `at [x,y,z]`, `rot [rx,ry,rz]`, `name`.

| type | parameters |
|---|---|
| `box` | `size [x,y,z]`, `radius` (rounding) |
| `cylinder` | `r`, `r2` (the upper), `h`, `axis` (x, y, z), `segments`, `open` |
| `sphere` | `r`, `scale [x,y,z]` |
| `torus` | `R`, `r`, `axis`, `arc` |
| `lathe` | `profile [[r,z],…]`, `segments`, `axis`, `flat`, `angle` (from what break in ° the edge stays sharp, 35 by default) |
| `ring` | `r1`, `r2`, `h`, `axis` |
| `extrude` | `outline [[x,y],…]`, `holes [{circle:[x,y,r]}, {ellipse:[x,y,rx,ry,deg]}, {slot:[x,y,length,width,deg]}, {poly:[…]}]`, `depth`, `bevel`, `plane` (xy, xz, yz) |
| `tube` | `points [[x,y,z],…]`, `r`, `straight`, `caps` (closed ends even for a thin tube, e.g. a cantilever) |
| `knurl` | `r`, `h`, `n`, `depth`, `axis` (a knurled cylinder) |
| `sweep` | a smooth transition between cross-sections (a tube flattens into the headshell plate, the arm and the headshell are one piece): `path [[x,y,z],…]` (the cross-section centers, the absolute coordinates of the group - `at` is not used), `secs [[a, b, n],…]` (the same count as `path`: the semi-axes in mm and the shape exponent), `steps` (48 by default), `radial` (36 by default); the cross-section stays horizontal (the lateral axis = Z × the path direction). The end of the tube (`tube.nodes` ends with the `collar` node) and the start of the transition are at the same point, the end of the transition has the thickness of the plate (`b` = half of `depth`) and the center in the plane of the plate |
| `screw` | `r`, `axis` |
| `wall` | a side wall with a relief (the cartridge body): `side` ±1, `inner`, `outer` (\|y\|), `top`, `bottom` (polylines `[[x,z],…]`), `facets {front,rear: {from,slope}, topEdge,bottomEdge: {width,slope}, barrel {x,R}, taper {from,k}}` (`barrel`: the side wall is an arc in plan with the radius R and the vertex at x - a barrel; `taper`: below the height `from` the wall narrows downward by k·(from−z)²; the front facet `front` then diverges from the arc), `dish {x, top, mid, halfWidth, flare, skew, depth, soft, round, shade}` - a rounded recess open to the bottom edge |
| `belt` | `a [x,y,r]`, `b [x,y,r]`, `z`, `h`, `t`, `round` (the diameter of a round cross-section) |
| `scallop` | `r`, `h`, `n` (the number of dimples), `depth`, `w` (width), `dh` (height), `zc`, `chamfer` - a cylinder with rounded finger dimples |
| `frustum` | `top [x0,x1,y0,y1]`, `bottom [x0,x1,y0,y1]`, `z [upper, lower]` - a truncated cuboid (a cartridge body tapering towards the stylus) |
| `mesh` | `v [[x,y,z],…]`, `f [[i,j,k],…]` - a free triangle surface with sharp facets (the outer side = counterclockwise); the generator `lib.hull()` makes it from the convex hull of points; the optional `smooth` (an angle in °) softens the normals between faces that enclose a smaller angle |
| `dots` | `rows [{r, n, d0, d1, k, ph}]`, `h`, `seg` - dots on circles (a strobe ring): n dots at the radius r, the diameter changes along the circumference from d0 to d1 (k periods, phase ph); static, the real strobe is done by `strobe` |
| `strobe` | `r1`, `r2` (the inner and outer radius of the ring), `light` (the color of the strobe lamp), `dot` (the color of the dots), `rows [{r, n, d, nominal, label}]` - n dots of the diameter d mm at the radius r; the row with `nominal: true` (n = 330 at 50 Hz) stands still at the correct speed, the rows with another n drift (311, 319, 341 = +6 %, +3.3 %, −3.3 %). The strobe flashes according to the screen refresh rate, which the application detects by itself (or you enter it), so there is no animation to set. At most 6 rows |
| `text` | `text`, `size [width,height]`, `color`, `bg`, `face` ("+x", "+y" or "-y", otherwise it faces up), `weight` (the font weight) |
