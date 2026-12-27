"""Main entry point: loading WAV/FLAC, running the analyzer, history, report."""
from .i18n import tl, dec
from .audioio import read_audio
from .analyzers import REGISTRY
from .analyzers.common import AnalysisError
from . import history, guide


def _is_silent_groove(track):
    """Silent groove (rumble/hum) and needle drop: the own noise and vibrations of the system are measured, not a response to a signal from the groove - the level is not adjusted according to the speed."""
    return track.analyzer in ("silent", "needledrop")


def speed_view(audio, track, setup):
    """Recording from 45 rpm -> Audio “as at 33⅓”: the frequencies and times are already stretched (AudioSource.stretch), here the level and the shape of the
    response are adjusted (stylus velocity and RIAA at a 1.35 times higher frequency - see riaa.speed_comp). The original samples stay in `audio.raw`
    (clipping and the peak level are checked on them). At 33⅓ nothing happens."""
    if audio is None or getattr(audio, "stretch", 1.0) == 1.0 or audio.raw is not None:
        return audio
    from dataclasses import replace
    from . import riaa
    if _is_silent_groove(track):
        return replace(audio, raw=audio.x)
    x = riaa.compensate_speed(audio.x, audio.fs, audio.stretch, getattr(setup, "phono_eq", "riaa"))
    return replace(audio, x=x, raw=audio.x)


def speed_note(setup):
    st = dec("%.2f" % setup.stretch)
    return (tl("The recording is from %s rpm and is evaluated “as at 33⅓”: the audio was stretched ×%s (times, track lengths and frequencies "
               "correspond to a 33⅓ recording) and the level was adjusted by the difference of the stylus velocity and the RIAA curve at a %s "
               "times higher real frequency. Things that depend on the real frequency or time (HF resonance of the cartridge, ringing and rise "
               "time of the square wave, mains hum, rumble) are %s times lower, or longer, on the graph axes than in reality; the arm and "
               "cantilever resonances and the mains hum are stated in real Hz in the tables. At 45 rpm the stylus is stressed more (velocity ×%s, "
               "acceleration ×%s at the same excursion in µm), so the tracking is not directly comparable with a measurement at 33⅓.")
            % (("%g" % setup.rpm), st, st, st, st, dec("%.2f" % (setup.stretch ** 2))))


def analyze_raw(audio, track, setup, partner=None, note="", partner_path="", offset_s=0.0, side_label="", detect_note=""):
    """The calculation of the analyzer itself without the history (which is added by compare_and_record / history.compare). Returns a Result.
    With the 45 rpm setting the audio (already stretched - see AudioSource) is corrected to the 33⅓ level and analysed with the setting “as at 33⅓”."""
    fn = REGISTRY[track.analyzer]
    stretched = getattr(audio, "stretch", 1.0) != 1.0
    if stretched:
        audio, partner = speed_view(audio, track, setup), speed_view(partner, track, setup)
        view = setup.analysis_view()
    else:
        view = setup
    res = fn(audio, track, view, partner)
    if stretched:
        res.notes.insert(0, ("info", speed_note(setup)))
        st_ = dec("%.2f" % setup.stretch)
        if _is_silent_groove(track):
            res.edit("stretch", tl("45 rpm: time ×%s") % st_, tl("The recording from %s rpm was stretched ×%s on the time axis (as at 33⅓); the level was not adjusted.") % (("%g" % setup.rpm), st_))
        else:
            res.edit("stretch", tl("45 rpm → as 33⅓"), tl("The recording from %s rpm was stretched ×%s (as at 33⅓) and its level was adjusted by the difference of the stylus velocity and the RIAA curve (details in the notes).") % (
                ("%g" % setup.rpm), st_))
    res.partner_path = partner_path or ""
    res.user_note = note or ""
    res.offset_s = float(offset_s)
    res.side_label = side_label
    res.detect_note = detect_note
    res.geom = setup.geometry_snapshot()
    try:
        res.recheck = guide.recheck_for_result(res)
    except Exception:
        res.recheck = []
    if partner is not None and partner.fs != audio.fs:
        res.notes.append(("info", tl("The main and the supplementary file have different sample rates (%d vs %d Hz) - this does not matter, but record both with the same gain.") %
                          (audio.fs, partner.fs)))
    return res


def analyze_audio(audio, track, setup, partner=None, note="", record_history=True, partner_path="", offset_s=0.0, side_label="", detect_note="", history_since=None):
    """Runs the analyzer on an already loaded Audio (the whole file or a cut-out track). Returns a Result."""
    res = analyze_raw(audio, track, setup, partner, note=note, partner_path=partner_path, offset_s=offset_s, side_label=side_label,
                      detect_note=detect_note)
    if track.analyzer == "imd" and not side_label:
        # standalone Track 9 (since 0.9.1): tangential error of the arm and a recommendation for adjusting the geometry - the radius and the level calibration from a whole side in the history
        try:
            from . import crosscheck
            crosscheck.attach_single_track(res, setup)
        except Exception:
            import sys
            import traceback
            traceback.print_exc(file=sys.stderr)
    history.compare_and_record(res, record=record_history, since=history_since)
    return res


def run_analysis(path, track, setup, partner_path=None, note="", record_history=True, progress=None):
    """Performs the analysis of a single track from a file. Returns a Result. Raises WavError/AnalysisError with a readable text."""
    def say(msg):
        if progress:
            progress(msg)
    say(tl("Loading the file…"))
    audio = read_audio(path, setup.stretch)
    partner = None
    if partner_path:
        say(tl("Loading the supplementary file…"))
        partner = read_audio(partner_path, setup.stretch)
    say(tl("Analysing (%s)…") % track.title)
    return analyze_audio(audio, track, setup, partner, note=note, record_history=record_history, partner_path=partner_path or "")
