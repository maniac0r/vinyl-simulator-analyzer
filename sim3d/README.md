# Turntable 3D - setup simulation

A standalone application (to become a module of the calibrator later): a 3D model of a turntable, tonearm, headshell and cartridge,
a view of the stylus in the groove and a transfer of the calibrator's historical measurements onto the model.

## Running

| system | how |
|---|---|
| macOS | double-click `start.command`, or `./start.command` in a terminal |
| Linux | `./start.sh` |
| Windows | double-click `start.bat` |

Python 3.8+ (no further packages) and a browser with WebGL 2 are enough. The app runs only locally
(`http://127.0.0.1:8642/`) and needs no internet. To quit: Ctrl+C in the terminal window.

Options: `--port 9000`, `--no-browser`, `--host`. Environment variables: `VSA_CONFIG_DIR` (another folder with the calibrator
data), `VSA3D_MODELS` (an additional folder with models), `VSA3D_HOST` and `VSA3D_ALLOWED_HOSTS` (a server behind a proxy), `VSA3D_USER_MODELS` (a writable folder for the models that users publish in the app; see below) and `VSA3D_PUBLISH_PASSWORD` (an optional password for publishing a new model).

**Server / Docker** (e.g. a Raspberry Pi 4 behind nginx): `Dockerfile` + `docker-compose.yaml`, the procedure is in [DOCKER.md](DOCKER.md).

The app **only reads** the calibrator data (`~/.vinyl-setup-analyzer/history.json`, `setup.json`).

## Controls

* **Setup** (the selector in the header) - ready-made combinations of turntable + arm + headshell + cartridge + power supply. After switching, the corresponding 3D model and its
  physics are shown (geometry, anti-skate, arm height, cartridge). The setups: *Pro-Ject Signature 12
  + Hana Umami Blue* (the setup from the calibrator), *Pro-Ject Debut EVO 2 + Pick it MM EVO*, *Technics SL-1200G + Denon DL-110*,
  *Technics SL-DL1 + EPC-P23* (a linear-tracking arm), *Rega Planar 10 + RB3000 + Aphelion 2* and *Pro-Ject Xpression III + Ortofon 2M Black*. A combination can be further changed manually in the **Setup** tab. The measurement history
  and `setup.json` from the calibrator belong only to the calibrator setup (Signature 12) with its original cartridge; the other setups start with the model values.
* **Custom models** (a button in the header) - uploading your own turntable, arm, headshell, cartridge or a whole setup
  (a `.json` file, drag and drop, or text pasted straight from an LLM answer). The app checks the model (structure, units,
  materials, the links between components), shows the errors with the path to the field and lets you “Copy errors for the LLM”. The saved models stay
  **in the browser** (IndexedDB) - the server writes nothing, every user has their own. The tabs **LLM specification** (a complete
  description of the format to copy into ChatGPT/Claude/Gemini, the file `web/docs/model-spec-llm.md`) and **LLM materials** (what to prepare:
  a PDF manual, a dimensioned drawing, photos, a parameter table, a starting prompt). A sample set of five files is in `web/docs/examples/`.
  An administrator can make models available to all users of the server through the `models/` folder or `VSA3D_MODELS`.
  **Publishing on the server:** if `VSA3D_USER_MODELS` is set (in Docker the folder `models-users`, see DOCKER.md), a **Publish on server** button appears for
  a custom model (for a setup together with its components). The model is stored as `<category>/<id>.json` and everybody sees
  and uses it (marked “shared” in the selector). Ownership without logging in: the browser gets a random token (the server keeps only a hash) and only with it
  can the model be updated or removed; the built-in models cannot be replaced. The server checks the shape and the limits (a model ≤ 3 MB, ≤ 300 models),
  and the browsers of other users check a shared model again before use and hide a faulty one.
* **Cartridge** (the second selector in the header) - the same turntable and arm with another cartridge, e.g. *Xpression III + 2M Red* or
  *Signature 12 + 2M Black*. Available are Hana Umami Blue / Red / Black, Denon DL-110, Pro-Ject Pick it MM EVO and Ortofon 2M Red / Blue / Bronze / Black
  (the styli according to the specifications: bonded/nude, elliptical, Fine Line, Shibata). The stylus stays at the same radius (the overhang is kept, the cartridge is
  shifted in the headshell slots if the stylus is elsewhere), the headshell keeps its holes and screws; the physics (weight, compliance, tracking force, stylus)
  is recomputed from the new cartridge. The arm height (VTA) is set in the controls. The swap is remembered after a page reload; when the setup is switched the original cartridge returns.
  The calibrator data are not transferred to another cartridge.
* **TAE on LP** - a checkbox in the bar of every view (independently in each, also in the Diagram; off by default since 0.10.1): the record surface is coloured by |tangential error|
  at the given radius like a traffic light - green at 0° (ideal), through yellow and orange to red/purple at |TAE| ≥ 2° (bad). It is the TAE(r) curve from the right panel spread over the LP,
  so you can see which bands of the record have what distortion; it is recomputed on every geometry change. At a large magnification (Stylus, the groove detail) the neighbouring grooves and the inter-groove areas
  are coloured with the same map too (fully) and the followed groove is covered by it only lightly (30 %) so that the L/R walls stay readable.
* **Diagram - the dark/light theme:** the drawing follows the system theme (dark = light ink on a dark background). The ☀/☾ button in the header (next to “Hide panels”;
  it appears only when some view is a Diagram) flips the theme against the system (it is remembered in the browser; another click returns the theme to the system one).
* **The 3D scene** - drag to rotate, right button to pan; ready-made views are at the top.
* **Zoom** (the wheel, a touchpad pinch, or a **two-finger pinch on a touch screen**) is smooth and pauses for a moment at
  the levels: overall → arm → cartridge → stylus in the groove. If you aim at the pivot: overall → arm →
  arm base. When you keep zooming, it continues. With `Shift` or `Alt` it does not pause (on touch it always pauses).
  On touch: one finger rotates, two fingers zoom by spreading/pinching and pan by dragging; this applies to each
  view separately (a pinch in a small window changes only that window).
* **Hide panels** (a header button, the “panels” checkbox in the upper right corner of the 3D view, the `F` key) - hides both the left and
  the right panel and the 3D view gets the whole window width; the choice is remembered. After hiding, the panels can be slid out via
  **Parameters** / **Values** (✕ or `Esc` closes them). The **Full screen** button turns on the browser's full screen
  (where the browser supports it; not on iPhone).
* **Mobile and a tablet in portrait** (width up to 900 px, or a touch display with a height up to 520 px) - the panels are always slide-out only
  (Parameters / Values), the force meters start collapsed, the header and the playback controls are a single scrollable
  row and with 2-3 views in portrait the main view is on top and the others below it.
* **Rotating below the record** - at the record level the rotation stops for a moment; if you keep dragging, it lets you below it.
* **Multiple views** (the buttons `1 2 3` at the bottom) - the main view and one or two others, each with its own preset
  (by default the stylus in the groove and the pivot). With **follow** (in every window including the main one) the view keeps to
  the stylus or the pivot; when it is turned off the camera stays put.
* **The groove in 3D** - up close you see the groove modulated by the selected track, the stylus on its walls and the contact places.
  The presets “Groove section from the front / from the side” cut the groove through. “Groove slow-down” changes the speed of the modulation.
* **Record warp** - with a nonzero warp or runout a small window with a wireframe
  model of the record (the height magnified, the dot = the stylus) and the course of the height and the tracking force during one revolution appears at the groove detail; below them
  the current height, slope, force and its range. The force in the window is the tracking force + the effect of the warp; the vertical meter adds
  the groove modulation to it, so the numbers differ. The groove detail
  tilts with the warp and the record does not cover it. `▾` collapses the window.
* **Force meters** next to the level (instantaneous values with a trace):
  horizontal (a top view: skating, anti-skate, the friction change, the resulting lateral force) and vertical (a groove section:
  the dot position = the force split between the walls and the vertical force against the set tracking force; a red wedge = the stylus leaves a wall).
  The triangle `▾` hides them.
  * *resulting* is the lateral force **at this moment**: skating − anti-skate plus the force from the groove modulation.
    **← toward the spindle** = the stylus leans more on the inner (left) wall, **toward the edge →** = on the outer (right) one,
    *balanced* = less than 0.05 mN, *pk.* = the largest value in the trace.
  * Judge the anti-skate by the average (*Residual lateral force H* in the Values tab), not by the instantaneous direction.
* **The left panel** - geometry, arm, mounting errors, stylus sample, drive, display.
  Anti-skate: the *roller position* slider moves the weight along the rod (groove 1 at the hub = the smallest, 3 at the end = the largest),
  the weight can also be removed. *Force calibration* (the section Stylus, cantilever and calibration) does not move the roller.
  A yellow caption = changed relative to the measurement (if none is used, relative to the calibrator setting). Next to a slider there are two return buttons:
  **↺F** (amber) restores the *model's factory setting*, **↺M** (blue) the value from the *measurement* (from the applied measurement from the history, otherwise from the calibrator setting);
  they show only when they have something to restore (M does not show if it would lead to the same place as F). A double-click on a slider = ↺M. The stylus position *r* returns to the initial position.
  When you change a parameter, all the readouts in the *Values* panel and the controls in the left panel that changed because of it are highlighted for a moment (the name and the value).
* **Angular error highlighting** (×5/×10/×20) exaggerates the tilts only in the 3D image; the numbers stay real.
* **Values** - azimuth, SRA, VTA, tangential error, forces, resonance, groove tracking and graphs over the radius.
* **Measurement history** - you select a recording and the model is set according to the measured quantities (median / min / max).
* **View into the groove** - a separate window: from the front, from the side, a contact magnifier and a time course; test LP signals,
  pause (the space bar), stepping (the arrows), slow-down. It follows the setting of the main window; the selected track is
  transferred both ways.
* **Save state / Load** - the parameters to a JSON file.
* **Language** - the flag at the top left (after the logo) opens a choice of 14 languages: Slovak, English, German, Spanish,
  Hungarian, Polish, Ukrainian, French, Italian, Japanese, Chinese, Croatian, Slovenian and Bulgarian.
  A new visitor gets English; the choice is remembered in the browser and can also be forced by the address `?lang=de`. After a change the
  page reloads (the groove window too), but the settings, the selected setup and the views stay.

## Playback

* **Drop needle** - the lift lowers the arm from the edge (r 146 mm) or from the current position; the stylus drops, bounces
  and rings out at the arm-cartridge resonance. The drop can be slowed down (1× / 5× / 20×).
* Then the arm advances towards the spindle at the speed *groove pitch × revolutions per second* (it can be accelerated ×10 / ×60 / ×300),
  while the tangential error, skating and the other quantities keep changing. Eccentricity and warp make the arm oscillate.
* **Pause** (the space bar), **Raise / Lower lift**, **End** (the stylus stays at the given radius).
  At the end of the recording (r 60.3 mm) the arm raises itself. When raising and lowering, the lift lever flips too:
  with the arm raised it points slightly towards the pivot, with the arm lowered it lies along the arm rest away from the pivot.
  The arm is lifted by a black piston that passes through the perforated arm rest; the rest frame does not move.
* **A raised arm** stands on the lift: it follows neither the groove nor the eccentricity, warp or runout - the record moves
  under it. On the drop the stylus lets the groove guide it only from the contact. The views that follow the stylus (cartridge, stylus in the groove,
  sections) go with the real stylus even in the air: with the arm raised they show the stylus and when lowering they accompany it
  to the groove (not the point on the record under it).
* **Forces at the stylus** (Display) - the arrows start together from the stylus at the height of the contact points and stay attached to it.
  Their lengths are steady-state values; the instantaneous fluctuation from the modulation is shown by the meters. Without contact with the groove
  only the tracking force and the anti-skate remain.
* **Cartridge face dimensions against the headshell face** (Display, optional) - three dimension lines on the front of the headshell:
  at the **left corner, in the middle and at the right corner** of the cartridge face (the corners are 1 mm from the edge because they are often rounded). Each has a number
  in mm; the sign **+** = the cartridge protrudes in front of the headshell face (the stylus goes forward → a larger overhang), **−** = it is pulled in.
  The cartridge face is measured in the upper 1 mm layer of its front face (near the top surface, where a caliper is placed), the headshell face
  is its most forward edge (the dashed guide line). The difference between the left and right corner reveals
  the cartridge rotation in the headshell: the label **cartridge rotation** shows the angle (+ = clockwise from above, like the
  “Cartridge angle” slider); when all three values are equal the cartridge is straight. The dimensions follow the cartridge shift in the headshell, its
  angle and the shim wedge. For the Pro-Ject Signature 12 at zero shift it is exactly 0.00 mm everywhere (the cartridge face is flush with the headshell
  face), for the other setups it depends on the accuracy of the headshell and cartridge model (the manufacturer does not state it).
  The dimensions are also in the **Diagram** view: green lines, the letters L / C / R at the measuring points and a block with the values and the rotation at
  the cartridge face (shown when the option is on).
* The impact parameters are in the left panel (the section “Playback and the stylus drop”). After applying a measurement with *needle-drop*
  the damping, the vertical resonance and which wall the stylus hits first are taken from it.

## Signs

* azimuth + = the top of the cartridge tilted towards the record edge
* SRA 92° = the top of the stylus tilted forward (in the groove travel direction); raising the arm increases SRA
* tangential error δ + = needs to be turned clockwise
* H + = the residual force loads the left (inner) wall; a weak anti-skate → at large excursions the **right** channel fails first

## What is transferred from a measurement

| measurement | in the model |
|---|---|
| azimuth from crosstalk (AP 2/3, Ortofon 5-8) | turning the headshell screw |
| tangential error (AP 9) at a given radius | the cartridge rotation, or the pivot-spindle distance, or a shift (a choice) |
| the resonance from a stylus drop | compliance |
| the stylus drop (needle-drop) | the damping ζ, the vertical resonance (if it differs from the lateral one by at most 2.5 Hz), the first wall hit |
| tracking (Ortofon 9-14) | the residual force H → anti-skate (only a rough estimate) |
| speed, wow/flutter, eccentricity | the record rotation |
| record warp | only the information whether the calibrator detected it in the recording; the height in mm cannot be determined from a recording, a manual value stays |
| VTF | only if it is in the note or the file name |
| IMD (AP 9), notes about VTA | only displayed - they cannot be converted to SRA degrees |

## Assumptions (the manufacturers do not state them - verify / adjust)

* the pivot height above the record 24 mm; the stylus ≈ 50 mm in front of the collar and ≈ 10 mm below the tube axis (from photographs)
* the cantilever 6 mm, VTA 20°, SRA 92° with a horizontal arm
* the MicroLine stylus: the radius along the groove 2.5 µm, along the wall 75 µm; the contact 25 µm from the groove bottom
* the cartridge styli (3D and the profile in the groove): **Denon DL-110** nude special elliptical (a whole diamond, a rectangular shank 0.1 × 0.2 mm according to the manual, ≈ 8/18 µm is an estimate from forums,
  ≈ 0.2 - 0.3 × 0.7 mil), **Pro-Ject Pick it MM EVO** bonded special elliptical 8/18 µm (a small diamond on a metal pin under a rigid aluminum cantilever),
  **Ortofon 2M Black** nude Shibata 6/50 µm (a line contact; the shank dimension is taken from the DL-110 as an estimate),
  **2M Red** bonded elliptical 8/18 µm, **2M Blue** nude elliptical 8/18 µm, **2M Bronze** nude Fine Line 8/40 µm (according to Ortofon;
  all the 2M share a common body, black with a coloured stylus unit; the Bronze and Black have a glossy piano-black body)
* the stylus-vinyl friction μ = 0.30; the anti-skate force in grooves 1/2/3 is derived from the tracking force ranges in the manual
* a unipivot balances itself according to gravity (freedom 1.0)
* the groove width 56 µm, 90°; the groove pitch 100 µm (≈ 56 µm/s of advance at 33⅓)
* the lift descends 3 mm/s from 6 mm; at contact the stylus is 30 µm laterally off the groove centre (it cannot be determined by measurement)

### Estimates in the added setups (data the manufacturer does not state)

* **Debut EVO 2 + Pick it MM EVO:** the arm offset 24.9° (derived from an inner null point ≈ 65 mm), the Pick it compliance
  ≈ 20 µm/mN, the stylus distance in front of the mounting holes 9.5 mm and the stylus height 18 mm, the motor and pivot layout. The look (walnut veneer, a black platter, 3 black feet, a black arm with a glossy carbon fabric that smoothly widens into a one-piece flat arrow-shaped headshell plate with a finger-lift corner for moving the arm on the side farther from the spindle, a clear Pick it body with a black upper block) follows the product photographs. The hanging anti-skate weight is only the look (according to the manual it is a weight on a wire), the physics stays adaptive.
  The effective arm mass 10.0 g (according to the manufacturer; some retailers state 7 g). The anti-skate is adaptive (in the simulation the force follows the tracking force).
* **Technics SL-1200G + Denon DL-110:** the effective arm mass ≈ 12 g (Technics does not state it), the DL-110 stylus radii (8/18 µm),
  the cantilever, the stylus height 17.5 mm and the shape of the cartridge body (the body follows detailed photographs: a marbled red resin, a stepped shape, a rear plate with coloured squares and gold-plated pins; the transparent stylus guard folds away during playing, so it is not modelled), the arm position (azimuth ≈ 25°). The chassis, the platter with a strobe, the controls, the arm base and the headshell follow photographs; the arm rest is not modelled.
* **Ortofon 2M (Red / Blue / Bronze / Black):** the body according to the dimensional drawing from the 2M manual (fig. 5) and the Ortofon table of mounting dimensions - 24.0 × 18.5 mm (27.5 mm with the pins), the upper plate 3.0 mm, 2 × M2.5 with a spacing of 12.7 mm, the stylus 9.5 mm in front of the hole centre and 18.0 mm below the seating surface (the stylus protrudes 0.8 mm below the bottom edge of the body), an inclined face, a V cut-out in front of the stylus, a coloured stylus unit up to a vertical break on the side, pins 2 × 2 (spacing ≈ 3 mm, protruding 3.5 mm). The inscription “ortofon” is on the face, “2M” on the sides. The cantilever length, SRA and the diamond dimensions are an estimate.
* **Pro-Ject Pick it MM EVO:** the body has the same geometry as the Ortofon 2M (the same platform: 24.0 × 18.5 mm, plate 3.0 mm, stylus 9.5 / −18.0 mm, an inclined face, a V cut-out, pins). The look follows the manufacturer's photograph: a black upper plate and side walls with “MM / EVO” in two lines, a milky white translucent front and side part (plastic) with a black core inside and a round P logo on the face. Pro-Ject does not publish its own drawing, the dimensions are taken from the 2M.
* **Xpression III + 2M Black:** the effective length 218.5 mm; the overhang 18.5 mm and the weight 8.7 g according to the retailers (the brochure states 22.0 mm
  and 8.0 g), the offset from the null points, the anti-skate forces in the rod grooves (≈ 10 / 15 / 20 mN), the layout of the feet and the motor. The look (black piano lacquer, a milky acrylic platter, feet with a conical tip, a round arm base, a carbon tube, a black metal headshell that smoothly continues the tube, with a finger lift of black sheet metal (thickness 1 mm) inserted under the heads of both screws) follows the product photographs. The finger lift for moving the arm on the Pro-Ject models is on the headshell side farther from the spindle (on the right seen from the front). The tube is straight from the pivot up to the headshell plate and the headshell surface is its direct continuation (one line, without a bend). The physical offset of the head (≈ 25° relative to the pivot-stylus line) does not change by this: the pivot lies on the tube axis, so the cartridge under the plate is rotated relative to the tube by ≈ 29° (the offset + the direction of the tube from the pivot to the collar ≈ 4°; computed by `kappa_deg()` in `gen_projects.py`). The plate thus looks in plan like a wedge that widens from the tube towards the spindle, the cartridge hangs from its inner side and the finger-lift corner is the continuation of the outer edge of the tube. The straight arms have the same offset as the curved ones (Pro-Ject states 24° for the straight 9″ arms too). Seen along the tube (as in the detailed photographs) everything looks “in one line”. The Technics SL-1200G finger lift is a thin bent corner on the side of the headshell farther from the spindle. The axis of the Technics S-tube is traced from a photograph from above (a straight exit from the gimbal, a deflection of ≈ 30 mm at 55 % of the length, a sharper arc into the knurled collar); the points are in `s_nodes()` in `gen_technics.py`.
* **Technics SL-DL1 + EPC-P23:** the chassis dimensions 430 × 88 × 350 mm (the manufacturer), the platter Ø 312 mm, direct drive, fully automatic; a **linear (tangential) tracking arm** with an effective length of 105 mm, an effective mass of 9 g with the cartridge (of which the arm ≈ 3 g - derived), the resonance according to the manufacturer 12 Hz, the tracking error ≤ ±0.1°, a dynamic balance, a gimbal bearing. The EPC-P23 cartridge (MM, T4P, SmCo magnet, 6 g, tracking force 1.25 ± 0.25 g, compliance 12 µm/mN, the EPS-23ES stylus elliptical 0.3 × 0.7 mil ≈ 8 × 18 µm, bonded, an aluminum cantilever). **Estimates from photographs and dimensions (not from a drawing):** the spindle position 184 mm from the front edge, the rear cover with a rail and a carriage protrudes above the platter (the total height 88 mm, the rail at a height of ≈ 22 mm above the record), a smoked cover above the platter, the shape and dimensions of the P23 body (≈ 26 × 17 mm), the stylus height 17.3 mm below the mounting face. Adjustable is only what the real device has and the model can do (the tracking force, the rail distance from the spindle as a deviation from the ideal 105 mm).
* **Rega Planar 10 + RB3000 + Aphelion 2:** the dimensions 420 × 115 × 350 mm with the cover and 4.7 kg (the manufacturer), a belt drive with two round belts, a 24 V synchronous motor with an external power supply 218 × 80 × 320 mm (the speed 33⅓ / 45 is selected on the power supply), a ceramic platter ≈ 2.3 kg, a lightweight skeleton plate with a ceramic brace, three non-adjustable feet; the **RB3000** arm: the mounting distance 222 mm, the effective length 236.5 mm, the overhang 14.5 mm, the offset 21.55°, the effective mass 11 g, the 3-point cartridge mounting, a tungsten counterweight, the bias (anti-skate) by a slider. The Rega cartridges (in the list of alternatives): **Aphelion 2** (MC, a boron cantilever, nude Vital, 350 µV, 1.9 g, 6 g, ≥ 29 dB), **Apheta 3** (MC, an aluminum cantilever, nude fine-line, 350 µV, 1.9 - 2.0 g, ≥ 29 dB), **Ania** (MC, a PPS body, an elliptical stylus, 350 µV, 1.75 - 2.0 g), **Ania Pro** (MC, red protective plates, nude Vital, 350 µV, 1.75 - 2.0 g; measured 90 µm tracking, 22 dB, VTA 21°) and **Carbon** (MM, 2.5 mV, 2 - 3 g, a conical stylus, 5 g, two ½″ screws). **Estimates (the manufacturer does not publish them):** the platter diameter and thicknesses (≈ 300 mm), the dimensions and shape of the lightweight plate (the outline, the three windows and the brace are derived from the manufacturer's photograph and the manual: ≈ 364 × 347 mm, the thickness ≈ 18 mm, the three brace openings ≈ 49 / 55 / 61 mm), the sub-platter diameter (≈ 112 mm), the motor position and the arm direction (27°), the arm axis height (26 mm), the shape of the gimbal and the bias block (the slider is a rotary dial 0 - 3 in the model), the counterweight mass (120 g), the cartridge compliances (12 - 15 µm/mN), the stylus radii (nude Vital / fine-line 5 × 40 µm, Ania elliptical bonded 8 × 18 µm, Carbon conical 15 µm), the cantilever lengths and the body shapes; the plate is in the black variant, the dust cover is not drawn.
* All these values can be changed in the controls; after refining them (photographs, your own measurement) they are adjusted in `models/`.

## Simplifications

* the forces from the groove modulation are quasi-static: without the stylus inertia and the elastic deformation of the vinyl
* the arm drop and oscillation: one mass (the effective mass of the arm and cartridge) on a damped cantilever spring,
  vertically and sideways independently; the impact is indicative, not a measurement
* the record warp is a sine wave with a chosen number of waves per revolution, the same over the whole recording area; the groove
  detail is planar (it tilts with the record slope, it does not curve)
* the groove motion in 3D is strongly slowed down (a real 1 kHz would not be seen by the eye); the marks in the groove are 100 µm apart
* the crosstalk and the distortion are estimates from formulas, not a simulation of the electrical signal
* the effect of the power supply (Power Box) on wow/flutter is not simulated; only the measured values are shown
* the look of the 3D models follows photographs and drawings; the dimensions measured from photographs have an accuracy of the order of millimetres,
  small parts are approximate

## For development

    node --test tests/*.test.mjs                      # the physics tests (optional, Node.js needed)
    VSA_HISTORY=~/.vinyl-setup-analyzer/history.json node --test tests/history.test.mjs

* `web/js/physics.js` - the arm kinematics, forces, contact (without a DOM dependency)
* `web/js/signals.js`, `groovemodel.js` - the test LP signals and the stylus in the groove
* `web/js/playback.js` - the lift, the stylus drop, the oscillation and the advance towards the spindle
* `web/js/groovegeom.js`, `groove3d.js` - the stylus and groove geometry in 3D
* `web/js/views.js`, `monitors.js` - multiple views, zoom and rotation with holds, the force meters
* `web/js/history.js` - transferring the measurements to the parameters
* `web/js/i18n.js`, `web/lang/<code>.json`, `web/flags/` - the language versions (the translation key is the original English text;
  a missing translation falls back to English; `lang/sk.json` holds the Slovak wording of the original author; static texts are translated by `translateDom`)
* `web/js/warpview.js` - the record warp window
* `web/js/scene.js`, `modelbuilder.js` - the 3D display (Three.js 0.170, bundled in `web/vendor`, MIT licence)
* `models/` - the component descriptions, the format in `models/MODELS.md`

## Changelog

The version history is in [CHANGELOG.md](CHANGELOG.md).
