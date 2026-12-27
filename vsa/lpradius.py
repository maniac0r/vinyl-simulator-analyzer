"""The real position of a track on the record - the groove radius [mm] (since 0.9.12).

For the analysis of the arm geometry (tangential error from Track 9) and the dependence of the eccentricity on the radius it is necessary to know at what radius of the record the track lies. Up to 0.9.11
the radius was estimated only from the TIME in the recording assuming a constant groove pitch (area linear with time) and the end of the programme was put at 70 mm. The photographs of the
AP Ultimate Analogue Test LP (both sides, 2026-12-16) show, however, that:
  * the programme (modulated) part of side A ends already at ≈ 91 mm and of side B at ≈ 94 mm (further on there is only a fast run-out spiral to the label),
  * the groove pitch differs between the tracks (test tones, sweeps, noise, silence), so the area is not linear with time.
The time model therefore shifted the inner tracks by 8-23 mm towards the centre (Track 9: 93 mm instead of ≈ 101 mm).

The table below was measured directly from the photographs: the dark bands correspond to the tracks (their widths are proportional to the length of the track: 0.045-0.06 mm/s ≈ pitch 80-110 µm), the light
bands between them are fast separation spirals. The photographs were aligned according to the edge of the record and the label (a circle, the same scale), the radius is uncertain by ±1.5 mm
(scale ±1 %, centre ±0.5 mm); the position of a track is a property of the record, not of the recording, so it holds for every measurement of the same title.

Since 0.9.13 there is a table also for the Ortofon Test Record (side 1, photograph 2026-12-16): 4 sweeps (from the outside 147 → 136 mm), then an ≈ 17 mm wide unmodulated “gap” (136 → 119 mm;
the second pass of the cutting, tracks 5-15), 4 reference tones (119 → 95 mm, layered L, R, L, R - the alternation can also be seen in the reflection of light), 6 tracking tracks with visible
hatching (95 → 81 mm, every ≈ 2 mm) and a square wave (81 → 75 mm). It holds also for the other side (both sides carry the same 15 tracks; it was not photographed separately).

For other records there is no table - the old time model with an uncertainty of ±5 mm is used (see `crosscheck.side_radius_mm`)."""
from .i18n import tl
import math

SIGMA_MM = 1.5                  # the radius uncertainty from the photograph
SIGMA_TIME_MODEL_MM = 5.0       # uncertainty of the estimate from the time in the recording

# AP Ultimate Analogue Test LP: (inner edge, outer edge) of the track band [mm]; side A = tracks 1-10 (from the outside inwards), side B = 11-16
AP_BANDS = {
    1: (137.4, 145.3), 2: (133.3, 135.2), 3: (129.0, 131.0), 4: (125.5, 126.8), 5: (121.4, 123.2),
    6: (117.0, 119.0), 7: (111.9, 114.4), 8: (107.5, 109.2), 9: (97.5, 105.1), 10: (91.2, 94.9),
    11: (137.8, 144.0), 12: (129.1, 135.6), 13: (119.7, 126.7), 14: (109.6, 117.2), 15: (102.4, 106.6), 16: (94.1, 100.2),
}
# Ortofon Test Record, side 1 (label “1”): (inner edge, outer edge) of the track band [mm] between the separation lines (after subtracting ≈ 0.35 mm for half a line)
ORTOFON_BANDS = {
    1: (144.2, 146.7), 2: (141.5, 143.6), 3: (138.6, 140.9), 4: (136.0, 138.0),
    5: (113.8, 118.6), 6: (108.0, 113.1), 7: (102.0, 107.4), 8: (95.6, 101.4),
    9: (93.0, 94.9), 10: (90.9, 92.4), 11: (88.6, 90.2), 12: (86.2, 88.0), 13: (83.8, 85.6), 14: (81.6, 83.1),
    15: (74.8, 81.0),
}
ORTOFON_BLANK = (118.9, 135.7)      # unmodulated gap between the sweeps (tracks 1-4) and the tones (5-8), three separation lines: 131.2 and 124.8 mm
TABLES = {"ap": AP_BANDS, "ortofon": ORTOFON_BANDS}
SOURCE = tl("track position measured from a photo of the record")


def has_table(lp_id):
    return lp_id in TABLES


def track_span_mm(lp_id, no):
    """(inner, outer) radius of the track band [mm] or None."""
    t = TABLES.get(lp_id)
    if not t or no not in t:
        return None
    return t[no]


def track_radius_mm(lp_id, no):
    """Radius of the middle of the track band [mm] or None (a record/track without a table)."""
    s = track_span_mm(lp_id, no)
    return None if s is None else 0.5 * (s[0] + s[1])


def sigma_mm(lp_id, no=None):
    """Uncertainty of the radius [mm]: from the photograph ±1.5 mm, from the time in the recording ±5 mm."""
    if no is None:
        return SIGMA_MM if has_table(lp_id) else SIGMA_TIME_MODEL_MM
    return SIGMA_MM if track_span_mm(lp_id, no) is not None else SIGMA_TIME_MODEL_MM


def sigma_text(lp_id, no=None):
    """Text for a note: where the radius comes from and with what uncertainty."""
    if sigma_mm(lp_id, no) == SIGMA_MM:
        return tl("track radius measured from a photo of the record ±1.5 mm")
    return tl("radius from the track position in the recording ±5 mm")


# ------------------------------------------------------------------ correction of old history records
def _dev_sign(dabs, pred, dev, tol=0.03):
    """Which sign of δ (±dabs) gave the stored deviation from the setup `dev` = |δ − pred|? 0 if neither."""
    for s in (1.0, -1.0):
        if abs(abs(s * dabs - pred) - dev) <= tol:
            return s
    return 0.0


def migrate_records(recs):
    """Corrects in the history records (in place) the radius of the IMD track and the tangential error values derived from it: the original radius (time model, 0.9.0-0.9.11) is replaced
    by the one from the table. The tangential error from the phase component is proportional to the radius (tg δ ∝ r), so the old |δ| and its uncertainty are multiplied by the ratio of the radii; the deviation from
    the setup is recalculated from the stored geometry. The operation is idempotent (a record with a radius from the table does not change). Returns the number of corrected records."""
    from . import geometry
    n = 0
    for rec in recs:
        try:
            lp, tr = rec.get("lp"), str(rec.get("track", ""))
            if lp not in TABLES or not tr.startswith(lp + ":"):
                continue
            no = int(tr.split(":", 1)[1])
            r_new = track_radius_mm(lp, no)
            k = rec.get("key") or {}
            r_old = k.get("r_mm")
            if r_new is None or r_old is None or abs(float(r_old) - r_new) < 0.05 or float(r_old) <= 1.0:
                continue
            f = r_new / float(r_old)
            k0 = dict(k)
            k["r_mm"] = float(r_new)
            if "tae_hat_deg" in k:
                k["tae_hat_deg"] = math.degrees(math.atan(f * math.tan(math.radians(float(k["tae_hat_deg"])))))
            if "tae_sig_deg" in k and k["tae_sig_deg"] == k["tae_sig_deg"]:
                k["tae_sig_deg"] = math.degrees(math.atan(f * math.tan(math.radians(abs(float(k["tae_sig_deg"]))))))
            if "tae_abs_deg" in k:
                k["tae_abs_deg"] = math.degrees(math.atan(f * math.tan(math.radians(float(k["tae_abs_deg"])))))
            g = rec.get("geom") or {}
            if "tae_dev_deg" in k and k0.get("tae_abs_deg") is not None and g.get("Leff") and g.get("d") is not None and g.get("beta") is not None:
                pred_old = float(geometry.tae_deg(float(r_old), g["Leff"], g["d"], g["beta"]))
                pred_new = float(geometry.tae_deg(r_new, g["Leff"], g["d"], g["beta"]))
                s = _dev_sign(float(k0["tae_abs_deg"]), pred_old, float(k0["tae_dev_deg"]))
                if s != 0.0:
                    k["tae_dev_deg"] = abs(s * float(k["tae_abs_deg"]) - pred_new)
            rec["key"] = k
            rec["r_fix"] = "0.9.12: radius %.1f → %.1f mm" % (float(r_old), r_new)
            n += 1
        except Exception:
            continue
    return n
