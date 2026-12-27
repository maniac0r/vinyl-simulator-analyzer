// A custom record from an uploaded file: a side with one track whose band has the real length on the record (the file length × the groove advance
// per second). Pure logic without the DOM (tested in Node, tests/customlp.test.mjs).
//
// Radius ↔ time in the track: the band [r0 (start, outside) … r1 (end, inside)] corresponds to the time 0 … duration; before r0 there is the lead-in (time < 0),
// after r1 the run-out (time > duration). A stylus that travels inwards at the speed of the arm advance is therefore always at the exact place of the file.
export const LEAD_IN_MM = 2.0;                       // the unmodulated lead-in groove before the track [mm]
export const RUN_OUT_MM = 2.0;                       // the run-out after the track to the end of the usable area [mm]
export const MIN_PITCH_UM = 30;                      // the largest groove compression so that a long track fits on the side
export const DROP_LEAD_S = 0.75;                     // the needle drop before the start of the track [s] (0.5 - 1 s)
export const CUSTOM_KEY = 'custom';

const clean = (name) => String(name || '').replace(/\.[A-Za-z0-9]{1,5}$/, '').trim();

// def: { durS, name, fmt: { rOut, rIn, labelR }, pitchUm [µm per revolution], rpm [rpm at the record cutting] }
export function makeCustomLP({ durS, name, fmt, pitchUm = 100, rpm = 100 / 3, titles }) {
  const r0 = fmt.rOut - LEAD_IN_MM;
  const room = Math.max(0.5, r0 - (fmt.rIn + RUN_OUT_MM));            // the area for the band [mm]
  const dur = Math.max(0.1, durS);
  let pitch = pitchUm;
  let vT = (pitch / 1000) * (rpm / 60);                               // mm per second of the track
  let playS = dur;
  if (dur * vT > room) {                                              // a long track: the groove is compressed (as on the long sides of real records)
    pitch = Math.max(MIN_PITCH_UM, Math.floor((room / (dur * (rpm / 60))) * 1000));
    vT = (pitch / 1000) * (rpm / 60);
    if (dur * vT > room) playS = room / vT;                           // even that is not enough: the end of the side ends the track
  }
  const r1 = r0 - playS * vT;
  const nm = clean(name) || 'track';
  const band = { n: 1, name: nm.length > 28 ? `${nm.slice(0, 27)}…` : nm, sigs: ['file'], r0, r1, mid: (r0 + r1) / 2 };
  const t = titles || {};
  return {
    key: CUSTOM_KEY, custom: true,
    title: t.title ?? 'Custom LP', short: t.short ?? nm, labelTitle: t.labelTitle ?? 'CUSTOM LP',
    tracks: [{ n: 1, name: band.name, s: dur, sigs: ['file'] }], bands: [band],
    durS: dur, playS, r0, r1, vT, pitchUm: pitch, rpm, truncated: playS < dur - 1e-6, pitchChanged: pitch !== pitchUm,
    rEnd: Math.max(fmt.rIn, r1 - RUN_OUT_MM),                         // where the arm lifts at the end of the side
  };
}

// the time in the track [s] at the radius r [mm] (negative = the lead-in groove, above the duration = the run-out)
export const timeAtRadius = (lp, r) => (lp.r0 - r) / lp.vT;
export const radiusAtTime = (lp, t) => lp.r0 - t * lp.vT;
// the stylus is in the track band (the sound plays)
export const inTrack = (lp, r) => { const t = timeAtRadius(lp, r); return t >= 0 && t < lp.playS; };
// the needle-drop radius: DROP_LEAD_S before the start of the track
export const dropRadius = (lp, leadS = DROP_LEAD_S) => radiusAtTime(lp, -leadS);
