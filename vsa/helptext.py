"""Help text (also docs/MANUAL.en.txt) - generated from the catalogue of tracks so that it is always consistent with the application."""
from .i18n import tl, fill_text, wrap_text
import textwrap
from . import __version__, APP_NAME
from .catalog import LPS, tracks_with_drop

W = 100


def _p(s, indent=0, bullet=None):
    pre = " " * indent + (bullet + " " if bullet else "")
    sub = " " * (indent + (len(bullet) + 1 if bullet else 0))
    return fill_text(s, W, initial_indent=pre, subsequent_indent=sub)


def build_help():
    out = []
    a = out.append
    a("%s %s" % (APP_NAME, __version__))
    a("=" * W)
    a("")
    a(_p(tl("The application evaluates the setup of the turntable and cartridge from recordings (WAV or FLAC) of two test LPs: 'Ultimate "
            "Analogue Test LP' (Analogue Productions) and 'Ortofon Test Record'. You can analyse a single track, or a whole side of the LP at "
            "once (or both sides) from one long file - the program finds the tracks by itself. The result is always a PDF report that is saved "
            "automatically next to the recording: the file name, the program version, the date and time, the measured values, the waveforms "
            "and the spectrogram, a summary, possible causes and - for tracks intended for a specific setting (azimuth, VTA, anti-skating…) - "
            "also a recommendation on what and how to fine-tune.")))
    a("")
    a(tl("ANALYSIS OF THE WHOLE SIDE (recommended way)"))
    a("-" * W)
    for s in (tl("In the tree on the left click the name of the LP (or its side) and on the right choose: Side A, Side B, Both sides - one file (A "
                 "and B in one recording, side A first) or Both sides - two files."),
              tl("Select a WAV or FLAC file with a recording of the whole side (no cutting needed, the file may also be >1 GB; it is read in parts)."),
              tl("The program goes through the recording, splits it by the pauses between tracks, recognises each section (tone, sweep, noise, "
                 "silence) and assigns it to the expected order of the tracks of the LP. The rotation speed from the Setup is taken into account. "
                 "If a track is missing or the program is not sure, it says so in the summary; if nothing usable is found (e.g. a recording of "
                 "another side/LP, only noise), the program says so and creates no PDF."),
              tl("For each found track its analysis is started (the same as for a single track; pairs - L/R, reference tone - are found "
                 "automatically in the same recording)."),
              tl("PDF report: the first page(s) are the summary - map of the recording, state of each track, the most important findings, "
                 "recommendations and faults of the LP itself; then follow the detailed pages of the individual tracks. The PDF is saved next to "
                 "the recording and (depending on the tick) opened right away."),
              tl("If the L/R channels in the recording are swapped (wiring), the single-channel tracks are recognised by the actual signal and there is a warning in the summary.")):
        a(_p(s, 2, "•"))
    a("")
    a(tl("CHECK AND MANUAL ASSIGNMENT OF TRACKS"))
    a("-" * W)
    for s in (tl("Before the analysis of a side (if 'Before the analysis check and possibly adjust the assignment of tracks manually' is ticked) a "
                 "window opens with a graph of the recording level and a table: which section of the recording the program assigned to which track "
                 "(with the confidence in %). Green sections are assigned, grey ones are found but not assigned. The recording does not have to "
                 "start with the first track or contain all tracks (e.g. if the stylus skips a groove) - the program omits missing tracks and "
                 "assigns the others correctly."),
              tl("If something does not fit: select a track in the left table and (a) click a section in the graph or in the right table and press "
                 "'Assign the selected section to the selected track', or (b) enter the start and end time (m:ss or seconds; the time is visible on "
                 "the axis of the graph) and press 'Set the time', or (c) press 'The track is not in the recording'. The mouse wheel zooms the "
                 "graph, the slider moves it. 'Back to the automatic assignment' restores the original state."),
              tl("If the program joined two tracks into one section (typically two consecutive pink-noise tracks - AP Track 12 and 13), select that "
                 "section and press 'Suggest a cut' (the program finds the most probable place between the tracks), or enter the cut time manually "
                 "or select it by clicking in the graph ('From the graph'), and press 'Split the section'. Then assign the two resulting sections "
                 "to the tracks. Conversely, 'Join with the next' joins two neighbouring sections (e.g. if one track broke apart because of a short "
                 "signal dropout)."),
              tl("The start and end of any track can also be set precisely by hand ('Manual time of the selected track'): enter the start and end "
                 "time and press 'Set the time' - exactly the section you entered is analysed."),
              tl("Manually assigned tracks are marked in the report ('track assigned manually'). You can turn the window off by unticking the box - the program remembers the setting.")):
        a(_p(s, 2, "•"))
    a("")
    a(tl("EDITING TRACKS WITH THE MOUSE IN THE GRAPH"))
    a("-" * W)
    for s in (tl("The selected track has a frame in the graph (it shows the exact clip that is analysed - including the margin at the edges). Grab "
                 "the left and right edge of the frame with the mouse (the cursor changes to arrows) and drag: the start or end of the track "
                 "changes. While dragging the time of the edge is visible; on release it is saved (the track is then 'manual'). The edges cannot be "
                 "crossed (at least ~1 s) or pulled outside the recording."),
              tl("The right mouse button in the graph (on a Mac also Ctrl+click) opens a menu for the place under the cursor: 'Split here' (splits "
                 "the section at the cursor; the left part stays with the original track and the right is assigned to the next unassigned track, if "
                 "there is one), 'Join with the next section', 'Start / End of the track here', 'Assign this section to the selected track' and "
                 "'The track is not in the recording'. If the selected track has no assigned section, you enter its range by dragging the mouse in "
                 "the graph."),):
        a(_p(s, 2, "•"))
    a("")
    a(tl("RETURNING TO THE EDITS AND RECALCULATING ONLY THE CHANGED TRACKS"))
    a("-" * W)
    for s in (tl("After every analysis of a whole side the program saves the found sections, your manual edits and the results of the individual "
                 "tracks (a tuning file '…_detection.npz' next to the PDF and a list in the program settings). If a track is cut out wrongly, select "
                 "the LP (or the side) in the tree and press 'Edit the tracks of the last analysis…' - no new recording or new detection is needed: "
                 "the track check opens with your previous edits (if several analyses are saved, the program asks which one to open)."),
              tl("In the table of tracks there is a column 'Analysis': 'will be recalculated' for a track whose start or end (or assignment) you "
                 "changed, otherwise 'unchanged'. After 'Recalculate the changed tracks' only the changed tracks are analysed; the others (the "
                 "results and their report pages) are taken over from the previous PDF and a new complete PDF with the summary is created. If a "
                 "track belongs to a pair with a supplementary file (e.g. AP Track 2 and 3 - azimuth) or it is tracking (9-14), the related track "
                 "is recalculated too, because its result depends on the changed one. The corrected measurement replaces the original, faulty one "
                 "in the history."),
              tl("The results are not taken over (all tracks are recalculated) if in the meantime the turntable/cartridge setup or the program "
                 "version changed, or if the original PDF no longer exists. The pypdf library is needed for assembling the PDF (it is in "
                 "requirements.txt). If nothing changed, the program warns that there is nothing to recalculate. The program opens the original "
                 "recording again - if you moved it, it asks for it.")):
        a(_p(s, 2, "•"))
    a("")
    a(tl("ORTOFON SWEEPS TRACK 1-4: CONSTANT CUTTING VELOCITY AND RIAA"))
    a("-" * W)
    for s in (tl("The sweeps of the Ortofon Test Record (800 Hz - 50 kHz) are, according to the manual, cut with constant stylus velocity, without "
                 "RIAA pre-emphasis. The phono preamp plays back according to the RIAA curve, which above ~2.1 kHz falls by 6 dB/octave - the "
                 "measured signal therefore falls down to −19.6 dB at 20 kHz and −27 dB at 50 kHz. This is not a cartridge fault."),
              tl("The program removes this fall from the measured sweeps (divides by the RIAA curve), so the graph shows the actual response of the "
                 "cartridge and load relative to 1 kHz. In the Setup ('Phono preamp correction') you can turn the correction off if your preamp "
                 "does not use RIAA. The use of the correction is stated in the report."),
              tl("The level of the track decreases with frequency in these sweeps - the program also takes this into account when looking for the ends of the track.")):
        a(_p(s, 2, "•"))
    a("")
    a(tl("FREQUENCY RESPONSE: WHAT IS REAL AND WHAT IS NOT (since version 0.5.1, extended in 0.5.2)"))
    a("-" * W)
    for s in (tl("The green tolerance band applies only in the band for which the LP is specified (the end of the band is marked in the graph). "
                 "Above it (e.g. 20-50 kHz in the Ortofon sweep) the band does not apply - the response there is only informative."),
              tl("A marked peak around 20-25 kHz (+8 to +12 dB relative to 1 kHz) is a common mechanical resonance of the cantilever with MC "
                 "cartridges, not an error of the program or of the load. It is measured independently on two LPs (Ortofon and AP Track 6) and the "
                 "program reports it separately (frequency, height, width). The load of an MC cartridge changes it only minimally."),
              tl("A separate sweep point that differs from its neighbours by more than 4 dB is marked by the program as isolated (dropout/dirt) and not included in the evaluation of the band."),
              tl("A vertical resonance (arm + cartridge) is reported only if the peak is in the expected range (up to ~20 Hz). A peak above 20 Hz "
                 "is not considered a tonearm resonance and the program marks it accordingly. If the curve is smooth, it is fitted with a damped "
                 "2nd-order resonant system and f0 and Q are stated (since 0.5.2); the origin of the peak can be verified by the spectrum of the "
                 "vertical pink noise (AP Track 13) versus lateral (Track 12) at 20-40 Hz - if the peak appears there as well, it is in the system, "
                 "if not, it belongs to the cut of the sweep on the LP. The expected resonance is calculated from the arm mass, cartridge mass and "
                 "compliance entered in the Setup - these should be filled in accurately."),
              tl("Tracking (Track 9-14): the threshold of a distorted frame is 5 % (or 4× the median, at most 10 %); if the median of the channel "
                 "is above 5 %, the threshold stays at 5 % - so a channel can no longer be marked as 'without distortion' when it is distorted over "
                 "the whole track."),
              tl("Tracking - stylus jumped out (since 0.5.2): if one of the tracks 9-14 is missing and in its place there is only a short loud "
                 "section (less than 1.5 s, then silence), the program evaluates it as a stylus skip - the cartridge does not track this level - "
                 "and states it in the summary instead of 'not found'. Tracks above the specified ability of the cartridge (Setup) have a neutral "
                 "icon ℹ in the summary and an explanation that the failure is expected."),
              tl("Speed: if the same turntable has in the history (within 72 hours) a measurement from another test LP (at least 3 tones) and it "
                 "differs by more than 0.25 %, the program warns. The cause can be twofold: you have meanwhile fine-tuned the rotation speed (the "
                 "later recorded measurement applies; the time in the history is the time of analysis, not of recording, so the program does not "
                 "know the order), or it is the cutting/pressing tolerance of the LP. Therefore it does not recommend changing the speed according "
                 "to a single LP - after the last adjustment repeat the measurement on at least two LPs.")):
        a(_p(s, 2, "•"))
    a("")
    a(tl("FAULTS OF THE TEST LP ITSELF (eccentricity, warp)"))
    a("-" * W)
    for s in (tl("Eccentricity (off-centre of the centre hole) produces a speed variation with a period of one revolution (0.55 Hz) and tracking "
                 "failures with the same period. The program recognises it from the FM spectrum of the tone and subtracts it from the result for "
                 "the speed variation (W&F); in the report it states its size (% and approximately mm)."),
              tl("Warp shows up as vertical subsonic oscillations at multiples of the rotation frequency. The program recognises and states it; its "
                 "influence on level and distortion is not corrected, only marked."),
              tl("Frames in which the distortion of the tone repeats exactly with the period of the rotation are marked as a fault/damage of the LP (not of the turntable setup)."),
              tl("Surface flaws (dust, scratches) and groove noise have little influence on the THD: the median over the frames and a subtraction of the noise background are used.")):
        a(_p(s, 2, "•"))
    a("")
    a("")
    a(tl("STEPPED SWEEPS (Ultimate Analogue Track 6, 7 and 15)"))
    a("-" * W)
    for s in (tl("These sweeps are not continuous: the LP plays them in steps (~12 % of the frequency, each ~1 s, the first step at 1 kHz is "
                 "longer). The program recognises the shape (in the report 'stepped (N steps…)') and measures the level in the middle of each step, "
                 "not during the transitions between steps. Thanks to this, false dropouts and swings that would arise from measuring during the "
                 "transition between steps or from hum (50/100 Hz), which may be stronger than the tone itself at low steps, do not appear."),
              tl("The tone frequency does not stay fixed within a step: the speed variation (LP eccentricity, wow) changes it by ±0.3-0.5 %, at 20 "
                 "kHz that is ±100 Hz. The program therefore tracks the actual peak in short windows in every step (it does not measure at a fixed "
                 "frequency) - otherwise the level in the treble and on the long first step (1 kHz) would come out 6-20 dB lower and false dropouts "
                 "would arise ('−10 dB at 18-20 kHz', 'first point −8 dB')."),
              tl("The low steps (below ~30 Hz, where the arm/cartridge resonance is) are completed by the program from a regular grid of steps and "
                 "each is verified in the spectrum; if the tone is not found at the given place, the step is not used (and nothing is made up)."),
              tl("The resolution of the response is given by the spacing of the steps (~12 % of the frequency, i.e. about 20 steps per decade), so "
                 "the position of the resonance (Track 7, 15) can be determined only approximately - between the steps we do not know the response.")):
        a(_p(s, 2, "•"))
    a("")
    a(tl("TRACK 14 (vertical signal, out of phase) - HOW TO READ THE RESULT"))
    a("-" * W)
    for s in (tl("The signal is cut so that it is equally large in both channels but of opposite phase. If the channels are SUMMED to mono (L+R), "
                 "the signal must cancel. The program compares the residual after summing (L+R) with the signal in the difference channel (L−R) - "
                 "not with the mean. −26.9 dB means that the residual is 22× smaller than the signal."),
              tl("The residual has two causes, which the program decomposes: (1) imbalance of the channel loudness (1 dB ≈ −24.8 dB of residual, "
                 "0.5 dB ≈ −31 dB), (2) deviation of the phase from 180° (1° ≈ −41 dB, 3° ≈ −32 dB, 5° ≈ −27 dB). The report states how much is due "
                 "to which cause and what to do about it (balance / azimuth-vertical error of the cartridge)."),
              tl("Evaluation: −22 dB and better is within the norm, −15 to −22 dB elevated, worse than −15 dB bad. E.g. an imbalance of 0.8 dB alone gives ≈ −26.7 dB, which is within the norm.")):
        a(_p(s, 2, "•"))
    a("")
    a(tl("AZIMUTH: DIRECTION OF ROTATING THE CARTRIDGE"))
    a("-" * W)
    for s in (tl("From Track 2 and 3 (AP; Ortofon 5 and 6) the program estimates the azimuth error angle and with an error above ~0.3° it writes "
                 "which side of the cartridge to raise (the one closer to the centre or to the edge of the record) and by how many degrees (1° ≈ "
                 "0.3 mm of height between the edges of the cartridge body)."),
              tl("When analysing a whole side the estimate is compared with an independent estimate from the balance of the vertical and lateral "
                 "signal (Track 1 vs 14). If both estimates agree, the direction is reliable; if not, the program says so."),
              tl("The direction is derived from the 45/45 stereo groove model, not from a measurement on the specific arm - therefore ALWAYS: after "
                 "a small change repeat Track 2 and 3. If the error decreased, continue; if it increased, rotate the opposite way.")):
        a(_p(s, 2, "•"))
    a("")
    a(tl("RELATIONS BETWEEN TRACKS (when analysing a whole side)"))
    a("-" * W)
    for s in (tl("The summary has a part 'Relations between tracks': findings that can be judged only by comparing several tracks and that "
                 "individual tracks cannot know alone: the real rotation speed (median of all tone tracks - the spread between tracks comes from "
                 "the LP pressing, not from the turntable), systematic channel imbalance (the same in all tracks = cartridge/preamp, not the LP), "
                 "agreement of two azimuth estimates, dependence of eccentricity on the groove radius and the ratio of even/odd harmonics and IMD "
                 "(even and IMD ⇒ rather VTA/SRA; odd and a fall in the treble ⇒ rather tracking/tracking force)."),
              tl("The same finding from several tracks is stated once in the summary ('tracks 1, 4, 5'), not repeatedly. The recommendations are "
                 "merged in the same way and if one recommendation replaces a more detailed one, only the more detailed remains."),
              tl("The comparison with the previous measurement is made only between measurements created with a comparable algorithm (a change of method in a program version does not produce a false 'deterioration').")):
        a(_p(s, 2, "•"))
    a("")
    a(tl("ECCENTRICITY: LP OR TURNTABLE? (Tools → Eccentricity…)"))
    a("-" * W)
    for s in (tl("Eccentricity (speed variation with a period of one revolution, 0.55 Hz) can come from (a) an off-centre hole in the LP, (b) an "
                 "off-centre platter or bearing, (c) a non-round platter/belt/motor. From a single measurement it cannot be told apart, because all "
                 "three give the same signal."),
              tl("A separate tool compares two to four recordings of the same long tone track (AP Track 1, 8 or 10) with the LP rotated on the "
                 "platter: the part of the eccentricity that 'rotates' with the LP (changes phase by the angle of rotation) comes from the LP; the "
                 "part that stays in place from the turntable."),
              tl("RECOMMENDED PROCEDURE: rotate the LP by 180° (take it off and place it again so that you put it on the platter with the centre "
                 "hole at the same place but half a turn different - a marker mark on the label is useful). At 180° the direction of rotation does "
                 "not matter and the result is the most accurate. The program can also handle a rotation by 90°; then the direction "
                 "(counter-clockwise / clockwise) must be entered. If you do not know it, the program evaluates both possibilities and if they "
                 "disagree it says 'not certain' - better that than guessing."),
              tl("The result is 'LP', 'turntable', 'mix' (with an estimate of the size of both components) or 'not certain' (with a reason: weak "
                 "signal, unstable recording, the LP seated differently when placed repeatedly). With three or more measurements the agreement of "
                 "all is compared - if the measurements do not agree, the reason is usually an inaccurate seating of the LP."),
              tl("From a single measurement the eccentricity can also be told apart by the radius: with an off-centre LP the speed deviation is "
                 "proportional to 1/radius (it grows towards the centre of the LP), with a turntable fault it is independent of the radius. The "
                 "program evaluates this dependence when analysing a whole side (section 'Relations between tracks')."),
              tl("Command line:  python3 -m vsa eccrot --lp ap --track 10 --side A --angles 0 180 before.wav after_rotation.wav")):
        a(_p(s, 2, "•"))
    a("")
    a(tl("RECORDING AT 45 RPM (since version 0.6.2)"))
    a("-" * W)
    for s in (tl("The test LPs are pressed for 33⅓ rpm, but they can also be played at 45 rpm. In the main window (above the measurement note) "
                 "there is a switch “Turntable speed during recording”: 33⅓ (default) or 45. The same field is also in the Setup menu; on the "
                 "command line the option --rpm 45 (not saved). At 45 rpm the recording is analysed “as at 33⅓” - the result looks as if you had "
                 "recorded at 33⅓."),
              tl("How it is calculated: the audio is stretched ×1.35 (the samples stay the same, only the sample rate changes, which the program "
                 "takes as fs/1.35 - without resampling, without loss). A 1 kHz tone from the LP that at 45 rpm sounds in the file like 1.35 kHz is "
                 "again 1 kHz; the track lengths, sweeps, finding tracks in a recording of a whole side, rotation speed (0.556 Hz), speed variation "
                 "and eccentricity are evaluated exactly as at 33⅓. The file can have any sample rate (especially 96 and 192 kHz); the times in the "
                 "report are on the stretched axis (they would be the same at 33⅓), in the file they are 1/1.35 shorter."),
              tl("Level: at 45 rpm the stylus velocity is 1.35 times higher (the cartridge gives a voltage proportional to velocity) and a signal "
                 "with frequency f is played back as 1.35·f, so the phono preamp amplifies it with the RIAA curve at a different point. The program "
                 "corrects it (amplitude and phase: C(f) = H(f) / (1.35·H(1.35·f)), H = RIAA), so the sweep response, the shape of the square wave, "
                 "the balance and the distortion match 33⅓. The correction is smooth (−2.5 dB in the bass and midrange, 0 dB above ~5 kHz). "
                 "Clipping and the peak level are judged on the original samples from the file - at 45 rpm the level tends to be ~2.6 dB higher, so "
                 "record with ~3 dB lower gain."),
              tl("What is NOT recalculated, because it is physical: the arm and cartridge resonance in the bass, the subsonic filter and the treble "
                 "resonance are stated in the tables in real Hz (the graph axis is 1.35 times lower, real = displayed × 1.35); mains hum is "
                 "searched at 50/60 Hz (in the graph at 37/44 Hz); rumble and the silent groove are evaluated without level correction. The rise "
                 "time and the ringing of the square wave are on the stretched axis 1.35 times longer than in reality."),
              tl("Tracking: at the same excursion in µm the stylus velocity at 45 rpm is ×1.35 and the acceleration ×1.82 - the cartridge may not "
                 "handle it the same as at 33⅓, so the tracking result at 45 is not directly comparable with a measurement at 33⅓. Therefore the "
                 "measurement history is compared only with measurements at the same speed (and the tracking summary within the side too)."),
              tl("Input resolution: after the stretching the band is 1.35 times narrower (192 kHz → virtually 142 kHz, usable up to ~64 kHz; 96 kHz "
                 "→ 71 kHz, up to ~32 kHz), so the sweeps up to 50 kHz (Ortofon) must be recorded at 45 rpm at 192 kHz.")):
        a(_p(s, 2, "•"))
    a("")
    a(tl("TABLE OF MEASURED QUANTITIES AND COMPARISON OF MEASUREMENTS (since version 0.7.0)"))
    a("-" * W)
    for s in (tl("After the summary of the LP side there is a table “Measured quantities and the change compared with the previous measurement”: "
                 "for each track all numeric quantities (distortion, balance, crosstalk, speed variation, response…) in the columns Before | Now | "
                 "Change | Evaluation. Before = the previous measurement of the same track from the history (the same rotation speed, the same side "
                 "of the LP, a comparable program version - the same rules as the sentence “Compared with the previous measurement” in the track)."),
              tl("Green = a change for the better, red = for the worse, grey = a change within the measurement noise. The arrow ▲/▼ shows the "
                 "direction of the value change and the word in the last column says the same without colours. Direction “better”: lower "
                 "distortion, speed variation and deviations, more negative crosstalk (dB), larger channel separation and agreement of the L and R "
                 "shape, balance, phase and speed deviation closer to zero. Frequencies and the recording level are not evaluated (only the "
                 "difference). The noise threshold is the same as for the main value of the track."),
              tl("Tools → Compare two measurements from the history (or the button “Compare measurements…”): you select the LP, optionally a single "
                 "track and any two measurements from the history (A = older, B = newer; a measurement = one analysis of a side or a track, the "
                 "list shows the time, side, file, number of tracks and your note). The table shows all common tracks; it can be saved as a PDF. It "
                 "is useful for comparing several settings (e.g. three arm heights) - in the field “Measurement note” write for each measurement "
                 "what you set, and the note appears in the list. Measurements at different speeds (33⅓ and 45) are compared by the program, but it "
                 "warns that they are not fully comparable."),
              tl("Both sides at once (since 0.8.1): if you evaluated the sides of the same LP (e.g. side A = 10 tracks and side B = 6 tracks for "
                 "the Test LP from AP) one after another (within 12 hours, the same speed), the list offers next to the individual sides also a "
                 "combined measurement “both sides” with all tracks. By default the latest combined measurement is compared with the previous "
                 "combined one; you can also compare individual sides, or a combined measurement with one side (the common tracks are compared). "
                 "The same side evaluated twice is not combined - only different sides without a common track are combined."),
              tl("Change of behaviour: Ortofon - the same track is on both sides of the LP; side A is now compared with the previous measurement of side A (previously it could be compared with side B).")):
        a(_p(s, 2, "•"))
    a("")
    a(tl("VTA: WHICH DIRECTION? (what can be found out from the measurement)"))
    a("-" * W)
    for s in (tl("From ONE measurement the direction (higher / lower) cannot be reliably determined: IMD and other quantities tell how large the "
                 "error is, not on which side - an arm that is too high and one that is too low give similar distortion. The direction is found out "
                 "by comparing measurements at different heights."),
              tl("Procedure (AP Track 9, IMD 60 Hz + 4 kHz): measure the current setting, then the arm ~0.5 mm higher and ~0.5 mm lower (for each "
                 "write into the note e.g. “VTA +0.5 mm”). In the Compare measurements window compare the pairs: the IMD (mean L/R) should be as "
                 "low as possible; the supporting quantities are “IMD (worse channel)” and “Vertical (L−R) component at 60 Hz and 4 kHz” (with a "
                 "purely lateral signal it should be as small as possible). The best is the height with the lowest IMD; if the minimum is at the "
                 "edge of the tested range, continue in that direction. Keep the changes small (0.25-0.5 mm) and after changing the height ALWAYS "
                 "check the azimuth (Track 2 and 3): the arm with the cartridge is not symmetric about the axis of the arm, so changing the VTA "
                 "tilts the stylus sideways too (AnalogMagik/Richard Mak: “Change the VTA, change the azimuth”). Therefore you tune the VTA with "
                 "the azimuth in a loop: VTA → azimuth → VTA → azimuth, until both stop improving. Since version 0.8.0 the IMD is decomposed into "
                 "an amplitude (AM - VTA, tracking) and a phase (PM - tangential error) component, so the VTA is judged by the AM component and is "
                 "not mistaken for the tonearm geometry."),
              tl("Also check the tracking force and anti-skating after changing the VTA."),
              tl("What the measurement does not tell: the IMD minimum is the SRA that suits this test LP and stylus; the thickness of records, the "
                 "stylus shape and the cutting angle with other LPs differ, so the best-sounding height may be slightly different. The IMD minimum "
                 "is a good objective starting point, not the only judge."),
              tl("The summary of the side in the part “Relations between tracks” compares even and odd harmonics and IMD: a dominance of even "
                 "harmonics together with IMD points rather to VTA/SRA, odd ones to tracking/tracking force. It is an indication of the cause, not "
                 "of the direction.")):
        a(_p(s, 2, "•"))
    a("")
    a(tl("TONEARM GEOMETRY FROM THE RECORDING: MOUNTING DISTANCE AND CARTRIDGE ANGLE (EXTRA, since version 0.8.0)"))
    a("-" * W)
    for s in (tl("What is measured: Track 9 (IMD 60 Hz + 4 kHz) contains a 4 kHz carrier that the 60 Hz groove excursion moves under the stylus. "
                 "When the cartridge is rotated relative to the tangent of the groove by the angle δ (tangential error, tracking angle error), the "
                 "stylus reads the groove with a time shift Y·tg δ / v - the 4 kHz carrier is thereby phase modulated (PM). The amplitude component "
                 "of the IMD (AM) is a different matter: it comes from VTA/SRA and tracking. The program therefore decomposes the IMD into AM and "
                 "PM and from the PM component calculates |δ| at the radius of the track; the PM phase must correspond to the excursion (not the "
                 "velocity), which is a check that it is really a tangential error (with a phase deviation >35° the program warns that the estimate "
                 "is only indicative)."),
              tl("Absolute value: the 60 Hz amplitude is taken from Track 1 (1 kHz, 7 cm/s) of the same side - without it the absolute angle is not "
                 "calculated (the PM is only shown). Groove radius: for the AP Test LP it is taken from a table measured on photos of the record "
                 "(since 0.9.12, ±1.5 mm → angle error ≈ ±1.5 %; Track 9 lies at ≈ 101 mm, not 93 mm as the older estimate from the time gave); for "
                 "other records it is estimated from the position of the track in the recording (±5 mm → angle error ±5 %)."),
              tl("Standalone Track 9 (since 0.9.1): also when analysing only Track 9 (a single track from a file) the program states the angle, the "
                 "comparison with the setup and a recommendation - the radius of Track 9 and the level calibration it takes from the previous "
                 "analysis of the WHOLE side A in the history (Track 1 and Track 9 in one recording). From it the 60 Hz groove velocity is taken (a "
                 "property of the LP and the cartridge, independent of the gain), so a standalone Track 9 may have a different gain than the whole "
                 "side. It is enough to analyse the whole side once (again after changing the cartridge, the phono preamp or the LP). If there is "
                 "no such analysis in the history, the program says so and does not calculate the angle (the PM component is shown anyway). The "
                 "table and the history also store the angle from these standalone measurements, so before/after an adjustment can be compared."),
              tl("Uncertainty: the systematic one (level calibration, radius) is ≈ 10 % of the value; the statistical uncertainty with an ordinary "
                 "recording is ≈ 0.005° (in a simulation at 24 bit/192 kHz, also with noise of −80 dBFS and speed variation, the program hit the "
                 "inserted 0.2°-2° with an error < 0.02° + 2 %)."),
              tl("The goal is NOT δ = 0 - no standard alignment has a zero at all radii. The goal is agreement with the curve of the chosen "
                 "alignment (Baerwald/Löfgren A, Löfgren B, Stevenson or your own d and β) at the radius of Track 9 (according to the position of "
                 "the track on the side roughly 90-120 mm). The program compares the measured value with the curve for the entered geometry (Setup "
                 "→ Tonearm geometry) and shows a graph: the target curve δ(r), the measured point with error bars and how the point would move "
                 "after rotating the cartridge (in parallel) and after shifting the base (slope)."),
              tl("What cannot be done from ONE radius and what follows from it (since 0.9.1): Track 9 is the only IMD track of the LP (side A, ≈ 93 "
                 "mm), so the measurement gives ONE equation. Rotating the cartridge clockwise by ε shifts δ by −ε equally at all radii; changing "
                 "the pivot-to-spindle distance by Δd shifts δ by −k·Δd, where k ≈ 0.62 °/mm at 93 mm (0.96 at 60 mm, 0.40 at 146 mm - more at the "
                 "inner grooves). The deviation “measured − expected” = D at the measuring radius is therefore removed by every pair of "
                 "interventions for which holds: clockwise rotation [°] = D − k × (arm-base shift away from the spindle [mm]). The program states "
                 "it also with three examples: (1) rotation only, (2) distance only, (3) half-half; as a further equivalent the shift of the "
                 "cartridge in the headshell. ONE is enough. Distinguishing “distance, or rotation” is possible only at the other radii, which the "
                 "LP does not have, so it cannot be done electronically. The program does not guess it but gives (a) the smallest, reversible "
                 "intervention - rotation (it does not depend on any assumption about d), (b) a check: measure the distance d with a ruler (centre "
                 "of the arm's rotation axis - centre of the spindle); setting with a protractor is usually accurate to ±0.5 mm, which is only "
                 "±0.3° in δ, so a deviation that the error of d alone would have to explain with a shift larger than ≈ 1 mm is almost certainly a "
                 "rotation (or a difference between the cartridge body and the real direction of the stylus cantilever - the protractor relies on "
                 "the body), (c) how much remains elsewhere in the groove if the split were chosen wrongly (in the example 1.17° at 93 mm: at most "
                 "≈ 0.34° for every mm of error in d, the most at the inner grooves). If you measure d and find that it differs by ε mm, add ε × k° "
                 "to the rotation (the formula above) and rotate the rest."),
              tl("Sign: the polarity of the whole chain (cartridge → phono → ADC) is not known, so |δ| comes out of a single measurement. The "
                 "program selects the sign according to the entered setup (which value is more probable) and says whether it is unambiguous. If it "
                 "is not, make ONE small known step (e.g. rotation by 0.3° or a shift with the micrometer by 0.5 mm), enter it in the Setup and "
                 "repeat Track 9 (since 0.9.1 the track alone is enough) or the whole side: from the difference of the two measurements the program "
                 "determines the sign (the polarity of the chain) and the real sensitivity and verifies that the measured change matches the "
                 "expected one (ratio 0.9-1.1 = fine)."),
              tl("Procedure for the precise setup: (1) in the Setup enter the effective length, the alignment type and any DELIBERATE shifts from "
                 "it; (2) measure the whole side of the AP (once - a standalone Track 9 takes the radius and the calibration from it); (3) if the "
                 "deviation is > 0.25°, make the proposed intervention - first half and repeat only Track 9: the program writes what |δ| is to be "
                 "expected with the correct and with the opposite sign; then finish. Do NOT enter the correction into the fields “relative to this "
                 "setup”: the Setup describes what geometry it should be (starting point + deliberate experiments) and the correction only "
                 "approximates the real state to it - after entering it the program would expect it to measure that much less and the deviation "
                 "would remain the same; (4) repeat - the deviation should fall below ≈ 0.25°. Into the fields “relative to this setup” enter only "
                 "an experiment with which you want to tell the sign (a small known step), or a change that you want to keep as the new intended "
                 "geometry. If the interventions do not reduce the deviation, the mechanics decide (play in the headshell, a bent tube), not the "
                 "setup."),
              tl("An arm with a micrometer on the pivot: shifting the base changes the pivot-to-spindle distance d (and thereby the overhang L − "
                 "d), not only the position of the cartridge, so it changes the shape of the curve δ(r). The sensitivity is ≈ 0.5-0.6° per 1 mm at "
                 "95 mm: if the real d differs by 0.3 mm from the one the program assumes, a deviation of ≈ 0.2° comes out - as large as a typical "
                 "setup error. Therefore with such an arm it pays to enter the real geometry: choose “Custom”, d = length − overhang (the "
                 "manufacturer's sheet or your measurement; e.g. 304.8 − 13.2 = 291.6 mm) and β from the sheet; enter every further intervention "
                 "with the micrometer in the field “Base shift”. A shift that is not entered the program does not know - from a single radius it "
                 "cannot tell it from the rotation of the cartridge, so it shows as a deviation from the curve of the setup (see the three "
                 "equivalent interventions above)."),
              tl("Rotating an S-arm instead of the azimuth: the rotation axis of the arm (the line bearing - headshell) is not parallel to the axis "
                 "of the cartridge but forms the offset angle with it (≈ 18°). Rotating the arm therefore tilts the cartridge mainly sideways "
                 "(azimuth, ≈ 95 % of the angle), but also forward/backward (≈ 30 % of the angle = a change of SRA/VTA) and slightly shifts the "
                 "stylus. It practically does not change the tangential error (only in the second order), so the geometry check above is not "
                 "affected. It can affect the azimuth (Track 2, 3, 14 - it can be set correctly this way) and the VTA/SRA (IMD-AM, Track 9). "
                 "Whether the arm is “parallel to the platter” (pillar height = VTA) cannot be determined from the LP directly, only indirectly "
                 "from the IMD-AM minimum. Practical procedure: set the azimuth after the VTA, then verify the VTA once more; if the azimuth was "
                 "“saved” by rotating the arm, after returning to a headshell with adjustable azimuth (or loosening a seized screw) repeat the "
                 "whole side."),
              tl("Limits (in general): the estimate is verified on synthetic recordings (TAE simulation over time, various radii, noise, speed "
                 "variation), not on real records - a real LP has its own deviations (from cutting and pressing). Therefore the accuracy in "
                 "practice is worse than in the simulation, and therefore the program deliberately states the uncertainty and draws conclusions "
                 "only according to it. Compare the result with the protractor: if they agree, the geometry is good; if not, repetition (a "
                 "differential measurement) decides, not a single number.")):
        a(_p(s, 2, "•"))
    a("")
    a(tl("EVALUATION OF A SETUP CHANGE - ALL IMPROVEMENTS AND DETERIORATIONS TOGETHER (EXTRA, since version 0.8.0)"))
    a("-" * W)
    for s in (tl("After a single change (azimuth, VTA, tracking force, anti-skating, geometry, load) some quantities improve and others worsen. The "
                 "summary and the Compare measurements window therefore evaluate the change as a whole after the table of quantities: the "
                 "quantities are grouped by what they influence (azimuth and crosstalk, VTA/IMD-AM, geometry, groove tracking, response and load, "
                 "tone distortion, balance, speed, noise), each group gets a score −1…+1 and an overall score is made from them."),
              tl("The score of a quantity: the size of the change relative to the measurement noise (3× the noise = almost the full score). Changes "
                 "where both the before and now values are within the norm have little weight (nothing got worse or better in practice); a change "
                 "from a value outside the norm has an increased weight. The same quantity from several tracks is counted once."),
              tl("Verdict: THE CHANGE PROVED GOOD (keep) - the target group improved and nothing important worsened; THE CHANGE WORSENED THINGS "
                 "OVERALL (revert) - the group you changed worsened, or the damage elsewhere outweighed; THE CHANGE IS MIXED - one group improved "
                 "at the expense of another (typically VTA ⇄ azimuth) - and the program explains which parameter to fine-tune next; NO SIGNIFICANT "
                 "CHANGE - the step was too small."),
              tl("What you changed the program takes from (1) the selection in the Compare measurements window (“What you changed between A and "
                 "B”), (2) the measurement note (the words azimuth, VTA, tracking force, anti-skating, micrometer, load…), (3) the change of "
                 "geometry in the Setup between the two measurements. If there is none of these, it estimates it from which group moved the most "
                 "and states it explicitly - the evaluation with a stated change is more accurate."),
              tl("Couplings that the program takes into account (general knowledge, not proof from a single measurement): VTA ⇄ azimuth - changing "
                 "the arm height also tilts the stylus sideways, so after every VTA change verify the azimuth and judge the VTA only after it has "
                 "been fine-tuned again (AnalogMagik/Richard Mak: “Change the VTA, change the azimuth”); tracking force ⇄ response/SRA; "
                 "anti-skating ⇄ azimuth; geometry ⇄ anti-skating. A deterioration in a linked group after a change is therefore not considered a "
                 "reason to revert the change but an instruction to fine-tune the other parameter."),
              tl("Recommended tuning order (also for the “next step”): geometry → tracking force → anti-skating → VTA → azimuth → VTA and azimuth "
                 "once more. Keep the steps small (VTA 0.25-0.5 mm, rotation 0.3°, tracking force 0.05 g) and repeat the measurement after each."),
              tl("Limit: the score is an aid for decisions, not physical proof. The group weights (azimuth, VTA, geometry, tracking full; response "
                 "0.7; noise the smallest) are a choice of the program. A single change may come from noise - with a mixed or unclear result repeat "
                 "the measurement.")):
        a(_p(s, 2, "•"))
    a("")
    a(tl("POSITION OF THE TRACK ON THE RECORD: GROOVE RADIUS (since version 0.9.12)"))
    a("-" * W)
    for s_ in (tl("The groove velocity (v = 2π·r·n/60) depends on the radius, and so do the tangential error from Track 9 (tg δ ∝ r) and the "
                  "eccentricity at a given radius. Up to 0.9.11 the radius of a track was estimated only from its time in the recording (constant "
                  "pitch, the end of the groove at 70 mm). Photos of the AP Test LP (both sides, with a ruler) showed that the programme part ends "
                  "already at ≈ 91 mm (side A) and ≈ 94 mm (side B) and that the groove pitch differs between tracks - the inner tracks were "
                  "therefore shifted by 8-23 mm towards the centre (Track 9: 93 mm instead of ≈ 101 mm)."),
               tl("Since 0.9.12 (AP) and 0.9.13 (Ortofon) the test LPs have a table of radii (the band of each track, inner and outer edge) measured "
                  "from photos: Track 1 ≈ 141 mm, Track 5 ≈ 122 mm, Track 9 ≈ 101 mm, Track 10 ≈ 93 mm; side B: Track 11 ≈ 141 mm, Track 13 ≈ 123 "
                  "mm, Track 16 ≈ 97 mm. Uncertainty ±1.5 mm. It is used by the geometry analysis, the eccentricity by radius, the calibration from "
                  "the history and the synthetic tests."),
               tl("Old history: the IMD track records from the AP Test LP are recalculated on loading (|δ| and its uncertainty proportionally to the "
                  "radius, the deviation from the setup from the saved geometry). On the first write the original file is backed up as "
                  "history.pre-0.9.12.json. Since 0.9.13 there is a table also for the Ortofon Test Record (photo of side 1; it also applies to side "
                  "2, which carries the same 15 tracks): sweeps 1-4 at 147-136 mm, the unmodulated gap 136-119 mm, tones 5-8 at 119-95 mm, tracking "
                  "9-14 at 95-81 mm (about 2 mm each), square wave 15 at 81-75 mm. For other records the time estimate ±5 mm applies.")):
        a(_p(s_, 2, "•"))
    a("")
    a(tl("APP ICON (since version 0.9.14)"))
    a("-" * W)
    for s_ in (tl("The program window, the taskbar (Windows) and the Dock (macOS) have their own icon (vsa/assets/icon.png, icon.ico) instead of the default Python icon (a rocket on macOS). It is set at run time, so it also works when started via run.sh / run.bat / run_mac.command. The Dock on macOS shows the icon only after the window opens (the rocket is visible for a moment before) and its label stays \"Python\" - this can only be changed by a standalone app (build_standalone.sh, which also uses the icon)."),
               tl("A missing icon file or an unsupported system does not crash the program; the icon is simply not set.")):
        a(_p(s_, 2, "•"))
    a("")
    a(tl("WHAT TO FOCUS ON: INFLUENCE OF THE QUANTITIES ON THE SOUND, CROSSTALK AND IMD (since version 0.9.11)"))
    a("-" * W)
    for s_ in (tl("The application measures dozens of quantities, but not all are equally audible. Therefore since 0.9.11 they are divided into "
                  "three levels, and in the summary (the block “What to focus on”), in the tables (the mark ★ before the name, the low level in grey "
                  "font), in the progress report (the column “Influence on the sound”) and in the program window you can see which ones decide: (1) "
                  "★ DECIDES THE SOUND - frequency response and load (tonal balance), groove tracking and IMD/VTA; if outside the norm, it is "
                  "audible. (2) IMPORTANT, BUT WITHIN THE NORM NO FURTHER TUNING IS NEEDED - azimuth and crosstalk, channel balance, tangential "
                  "error (geometry), tone distortion: within the norm they belong, and further improvement by tenths of a degree or decibel is below "
                  "the measurement spread and below the audibility threshold. (3) INFORMATIONAL - DO NOT CHASE IT - speed, eccentricity and LP "
                  "noise, the needle drop, the crosstalk difference in dB: they do not change with the cartridge and arm setup or have hardly any "
                  "influence on the sound."),
               tl("The levels do not override the score or the “weights” of the groups: the weight in the score expresses how important the group is "
                  "when TUNING the setup (and stays the same so that old measurements remain comparable), the level expresses how audible the "
                  "deviation is. The group “Speed and speed variation” has a weight of 0.4, but level 3 - a deviation of −0.27 % is ≈ 5 cents and "
                  "cannot be heard."),
               tl("The evaluation of a setup change (the verdict keep / revert / mixed) counts since 0.9.11 only the groups that are tuned with the "
                  "cartridge and arm. Speed, eccentricity and LP noise and the resonance (needle drop) are listed separately as “outside the change "
                  "evaluation”: they change between two measurements even without any intervention (LP seating, the hand, the motor) and previously "
                  "they turned a change into a “mixed” one although nothing in the setup worsened. “Mixed” now means that something really worsened; "
                  "if nothing worsened and something improved, the verdict is “keep”."),
               tl("Crosstalk is a complex quantity. From Track 2 (L only) and 3 (R only) the program determines the azimuth angle θ from the "
                  "in-phase (real) component of the crosstalk; the quadrature (imaginary) component is not changed by the azimuth - it is determined "
                  "by the cartridge, cable and load. Therefore the crosstalk report has two components: “Crosstalk - azimuth (in-phase) component” "
                  "(it belongs to the azimuth) and “Crosstalk at ideal azimuth (L→R / R→L)” (the best the azimuth can achieve). The goal is |θ| ≲ "
                  "0.5° and better crosstalk in both directions, NOT a zero crosstalk difference in dB: at θ = 0 the dB difference can even be "
                  "larger (e.g. 3.9 dB versus 2.8 dB), and yet the crosstalk is better in both directions. The history keeps θ with its sign (+ top "
                  "of the cartridge towards the edge of the record, − towards the centre), so you can see whether you crossed the azimuth through "
                  "zero."),
               tl("IMD separately in the lateral (L+R) and the vertical (L−R) component (Track 9, EXTRA): the sidebands in a channel are the sum of "
                  "the lateral component m and the vertical component s (L = m + s, R = m − s). If s is larger than m, most of the IMD is vertical "
                  "(VTA/SRA, azimuth, tracking, the cartridge itself) and the tangential error of the arm (zenith, base shift) does not influence "
                  "it; in one channel the two components add, in the other they partly subtract, so L and R differ. Test: swap L/R at the input of "
                  "the preamp/ADC - an error that stays in the same cartridge channel is in the cartridge; if it follows the channel, it is in the "
                  "chain (preamp, cable, ADC)."),
               tl("Warnings (since 0.9.11): (1) if the change of azimuth or geometry is smaller than ≈ 0.25° (the spread of manual setting when "
                  "tightening screws; the measurement noise is ±0.1-0.15°), the program warns that it need not be an effect of the intervention - "
                  "repeat the measurement (Track 2 + 3 twice) or make a larger step (≈ 0.3°, with azimuth ≈ 0.1 mm shim); this is also the main "
                  "reason why fine tuning “goes round in circles”. (2) If the Geometry group comes out outside the norm only because the measured "
                  "tangential error differs from the geometry entered in the Setup (you physically rotated the cartridge but it is not recorded in "
                  "the Setup), the program says so and advises recording the actual rotation.")):
        a(_p(s_, 2, "•"))
    a("")
    a(tl("LISSAJOUS FIGURE (L-R) IN THE REPORT OF TONE TRACKS (since version 0.9.0)"))
    a("-" * W)
    for s_ in (tl("It is a view like on an oscilloscope in X-Y mode: horizontally the left channel (L), vertically the right (R). On the left is the "
                  "MEASURED figure, on the right the same graph from ideal data for the given track (mono = line /, out of phase = line \\, left only "
                  "= horizontal line, right only = vertical line). Both graphs are normalised equally, so they can be compared directly."),
               tl("Deviations from the ideal: the tilt of the line = different level of the channels (imbalance, azimuth); an ellipse = a phase/time "
                  "difference or crosstalk; a thick line = noise and distortion. Below the graphs are the measured numbers: the tilt of the main "
                  "axis, the axis ratio and the level of R relative to L.")):
        a(_p(s_, 2, "•"))
    a("")
    a(tl("NEEDLE DROP AS TRACK 0 (since version 0.9.2)"))
    a("-" * W)
    for s_ in (tl("When analysing a whole side the program itself looks at its start for the moment when the cartridge landed on the record (at most "
                  "90 s before the first track, after the end of the previous side). If it finds it, it appears in the list and in the PDF as a "
                  "separate Track 0 - “Needle drop” - before the other tracks of the side. The drop must be a sharp impact (a pulse above 300 Hz at "
                  "least 30 dB above the noise and above −45 dBFS), followed by a low-frequency decay of the arm (a crackle of the record without a "
                  "decay, the end of music or an impact right before a track is not considered a needle drop). If it is not found, the summary only "
                  "has a note and the analysis of the other tracks does not change. It can also be analysed manually from a separate file (the track "
                  "tree → Needle drop)."),
               tl("What is determined from it: the resonance of the arm with the cartridge f₀ (ideal 8-12 Hz, tolerated 7-14 Hz) and its damping ζ, "
                  "Q = 1/(2ζ) and the attenuation per cycle and the time to −20 dB (Q up to 2.5 is good, above 4 the system is poorly damped); the "
                  "difference of the peaks and of the RMS of the impact between the channels L and R in dB; the share of lateral (L+R) and vertical "
                  "(L−R) motion; whether the stylus landed cleanly or bounced (a second hit after milliseconds) and whether it touched the surface "
                  "first. Graphs: the moment of landing in both channels, the decay with a fit of a damped sinusoid, the attenuation in dB and the "
                  "spectrum of the decay."),
               tl("What it will NOT give: tracking force (VTF), VTA/SRA, azimuth or anti-skating - the impacts are random and these settings are "
                  "measured with the tracks of the test LP. The L − R difference in the impact depends on the direction of the landing, so a single "
                  "drop says nothing about balance; take it seriously only if it repeats with several drops (comparison in the history: f₀, Q, peak "
                  "and RMS difference)."),
               tl("The arm resonance does not depend on the rotation speed, so the needle drop in a recording from 45 rpm is evaluated in real time and frequency (the level is not adjusted).")):
        a(_p(s_, 2, "•"))
    a("")
    a(tl("NOISE AND HUM OF THE CHAIN FROM THE SILENCE BEFORE THE NEEDLE DROP (since version 0.9.5)"))
    a("-" * W)
    for s_ in (tl("While the stylus still hovers over the record, the recording contains only the electrical noise of the chain (the cartridge as a "
                  "source, cable, phono preamp, ADC) and any mains hum. If there are at least 1.5 s of quiet silence before the impact, the program "
                  "evaluates from it by itself: the hum (lines at multiples of the mains frequency from the Setup, 50 or 60 Hz; the exact mains "
                  "frequency is found from the recording) - the level of each component and the sum in dBFS (RMS) separately for L and R; the noise "
                  "without hum in the band 20 Hz - 20 kHz and also A-weighted (dBFS(A)); the total noise including hum; further tonal lines outside "
                  "the hum (e.g. a switched-mode supply). Graphs: the spectrum of the silence with the mains multiples marked and the 1/3-octave "
                  "noise."),
               tl("The quiet section is selected automatically: the silence is divided into blocks of 0.25 s and the longest continuous section "
                  "without disturbance (a click of the lift, a touch, a shock) is used; the disturbed blocks are omitted and are marked with grey "
                  "hatching in the waveform graph. The beginning of the recording (0.3 s) and the last 0.3 s before the impact are also omitted. At "
                  "most 12 s are analysed. When analysing a whole side the silence is taken within 12 s before the impact; for a standalone file "
                  "from what is before the impact. The more silence (3-5 s), the more accurate the spectrum."),
               tl("The hum is NOT filtered out of the recording - its power above the surrounding noise is measured and left out of the value “noise "
                  "without hum”. The levels in dBFS depend on the input gain. The distance from the reference is calculated on the assumption that "
                  "the 5 cm/s reference tone gives ≈ −20 dBFS RMS (a typical setting): hum ≥ 70 dB below the reference is negligible, 55-70 dB "
                  "audible only in quiet passages, < 55 dB disturbing; A-weighted noise ≥ 75 dB below the reference will not exceed the groove noise "
                  "of the LP (of the order of 60-65 dB below the reference), < 65 dB is audible. The numbers are indicative."),
               tl("The history also stores a gain-independent number “hum relative to noise” (hum − noise without hum, dB), which is evaluated "
                  "(lower is better), and the informative hum and noise levels in dBFS (comparing them makes sense only at the same gain). A "
                  "different hum in L and R (≥ 6 dB) points rather to magnetic interference in the cartridge, the same in both channels rather to a "
                  "ground loop.")):
        a(_p(s_, 2, "•"))
    a("")
    a(tl("SIGNAL ADJUSTMENTS BEFORE THE ANALYSIS - HOW THEY ARE MARKED IN THE REPORTS (since version 0.9.2)"))
    a("-" * W)
    for s_ in (tl("The graphs of the waveform and of the spectrogram in the report always show the RAW recording. If the signal was adjusted in any "
                  "way before the calculation, it is marked discreetly: on the right above the analysis graph there is a small grey badge "
                  "“processed: …” (at most three main adjustments), in the waveform graphs there are grey bands on the omitted parts (edges without "
                  "signal, onset, reverberation, omitted edges), in the spectrogram dashed white lines at the limits of the band in which the "
                  "analysis was done. Graphs that show an unfiltered signal (e.g. the moment of the needle drop) do not have the badge."),
               tl("Each adjustment is moreover described by a sentence in the part “Signal adjustments before the analysis” (after the table of "
                  "measured quantities). They are also stored in the session. If nothing was adjusted, the report says so."),
               tl("What the program does: it omits edges without signal and the transitions at the landing and lift-off; it filters to a band around "
                  "the tone or 60-5000 Hz (frame analyses); with THD it subtracts the groove noise; with wow & flutter it omits the first and the "
                  "last second and subtracts the eccentricity only in a separate figure; with sweeps it smooths to 1/6 octave and with stepped "
                  "sweeps it does not count isolated “teeth”; with the silent groove it omits the reverberation after the preceding signal; with the "
                  "square wave it oversamples ×4, averages the periods and with reversed polarity it inverts the R channel; with a recording from 45 "
                  "rpm it stretches the time."),
               tl("What the program does NOT do: it does not filter out mains hum or its harmonics (it only marks them in the spectrum), it does not "
                  "mask individual crackles of the record (it only suppresses their influence by the median, averaging and noise subtraction where "
                  "stated) and it does not remove groove noise from the signal - that is measured.")):
        a(_p(s_, 2, "•"))
    a("")
    a(tl("SQUARE WAVE (ORTOFON TRACK 15): WHEN IS ⚠ (since version 0.9.2)"))
    a("-" * W)
    for s_ in (tl("The warning “Channels differ” is displayed only with a LARGE and SIGNIFICANT difference: a L/R shape agreement below 0.97 or a "
                  "shift of R relative to L above 10 µs that is at the same time statistically significant (larger than 3 standard errors of the "
                  "mean from the spread of the edges and than the oversampling resolution). A shape agreement of 0.97-0.99 or a shift of 5-10 µs is "
                  "only information; above 0.99 and below 5 µs it is fine."),
               tl("The test is not for the azimuth or the tonearm geometry: the square wave is cut laterally and an azimuth error changes only the "
                  "ratio of the L/R amplitudes, the tonearm geometry acts on both channels equally. Look for the L/R difference therefore in the "
                  "electrics (load, cable capacitance, inputs of the interface/preamp) or in the cartridge. If one channel has opposite polarity, "
                  "the program inverts R before the measurement and warns about the wiring.")):
        a(_p(s_, 2, "•"))
    a("")
    a(tl("PARAMETER MENU: WHICH TRACKS FOR WHAT AND WHAT TO MEASURE AGAIN (since version 0.9.0)"))
    a("-" * W)
    for s_ in (tl("The Parameter menu (Geometry, Tracking force, Anti-skating, VTA / SRA, Azimuth, Load / cable, Arm resonance, RIAA / gain, Speed, "
                  "Rumble / hum - in the tuning order) shows which tracks of the selected test LP suit the given parameter. Each track has a role: "
                  "MAIN (shows the parameter directly), CHECK (the parameter also influences it - verify that you have not broken anything), "
                  "INDIRECT and REFERENCE (a comparison track without which the value cannot be judged - e.g. Track 5 needs Track 4, Track 8 needs "
                  "Track 1). By clicking a track the program goes to its description in the main window and reminds you from which parameter you "
                  "came to it. The item “Description, relations and what to measure again…” opens a window with an explanation."),
               tl("What to measure again after an adjustment: in the window tick what you changed (also several parameters at once). The program "
                  "proposes only the tracks that need to be recorded again and gives a reason for each, and also adds CHECK tracks for the "
                  "parameters that the change may influence (VTA changes the azimuth, tracking force changes the response and tracking…). It also "
                  "states the approximate recording time compared with the whole LP. The same recommendation is below every track report, in the "
                  "evaluation of the change and in the summary of the side."),
               tl("A recording with only some tracks: in the field “Recording contains only tracks” (below the Side A/B buttons) write the track "
                  "numbers (e.g. 2, 3, 9 or 11-12); the button “Use in the analysis” in the window fills it in by itself. It is necessary because "
                  "some tracks have the same content (Ortofon 1≡3, 2≡4, 5≡7, 6≡8) and Ultimate Analogue Track 1 and 4 differ only in level - without "
                  "the numbers the program could confuse them in a partial recording. The history then stores the results under the correct track "
                  "numbers."),
               tl("Ortofon - tracking: after the first analysis the program recommends measuring again only the last level that the stylus still "
                  "managed and the first that it did not (not all 6 levels). The Ortofon Test Record has no IMD, no silent groove and no "
                  "low-frequency sweep, so geometry, VTA, arm resonance and rumble are not measured directly on it."),
               tl("Limit: the relations between parameters and the check tracks are general knowledge about turntables, not proof from your "
                  "measurements. The recording times are approximate (length of the tracks + gaps + starting the stylus).")):
        a(_p(s_, 2, "•"))
    a("")
    a(tl("MEASUREMENT HISTORY: NOTES AND PRINTING TO PDF (Tools → Measurement history…, since version 0.9.0)"))
    a("-" * W)
    for s_ in (tl("The window shows all measurements of the selected LP (the latest first) and their tracks with the status and the main value. The "
                  "note of a measurement (applies to all tracks) or of a single track can be added, changed or deleted afterwards (double-click, or "
                  "the buttons below). An edited note is blue in the list; before the first edit a backup history.json.bak is saved."),
               tl("A note is not only a description: the comparison of measurements and the evaluation of a change find out from it WHAT you changed "
                  "(“VTA +0.5 mm”, “azimuth left”, “tracking force 1.9 g”, “anti-skating”, “geometry”, “load”). A note added afterwards is therefore "
                  "used in the next comparison."),
               tl("“Print measurement to PDF…” creates a printable measurement report: notes, tonearm geometry, track overview, measured quantities "
                  "and - if there is a previous comparable measurement - the change compared with it, with an evaluation. The PDF is built from the "
                  "data stored in the history (numbers, status, note); the graphs and long texts are only in the PDF created during the analysis "
                  "(next to the recording).")):
        a(_p(s_, 2, "•"))
    a("")
    a(tl("EXCLUDING AND DELETING MEASUREMENTS FROM THE HISTORY (since version 0.9.3)"))
    a("-" * W)
    for s_ in (tl("If there is a measurement in the history that you do not want in the comparisons (e.g. an analysis of a synthetic ideal LP, a "
                  "spoiled recording, a trial measurement), open Tools → Measurement history…, select it and use the buttons in the bottom row:"),
               tl("“Exclude measurement from comparisons” - REVERSIBLE. The measurement stays in the history and in the window (grey, italic, with "
                  "“[EXCLUDED …]” in the note), but it is not used as the previous measurement when comparing a new measurement, does not appear in "
                  "the setup progress (list, graphs, tables) or in the measurement comparison report and will not be the basis for the evaluation of "
                  "a change. With the same button (“Include measurement again”) you include it again. Only a selected track of a measurement can "
                  "also be excluded."),
               tl("“Delete measurement…” / “Delete selected track…” - IRREVERSIBLE from the program. Before every deletion a separate backup of the "
                  "whole history is saved into the history folder (history.json.<date-time>.before-deletion.bak, never overwritten; you restore it by "
                  "renaming it to history.json). If the backup fails, nothing is deleted."),
               tl("The setup progress report states how many excluded records were not counted. Excluding does not affect a measurement that has already been created (the PDF from the analysis stays as it was).")):
        a(_p(s_, 2, "•"))
    a("")
    a(tl("SETUP PROGRESS OVER TIME (Tools → Setup progress…, since version 0.9.0)"))
    a("-" * W)
    for s_ in (tl("The report shows the measured quantities in the order in which the measurements were made (time = time of the analysis of the "
                  "recording): a list of measurements with numbers, an overview “first → best → last measurement” with an evaluation (green better, "
                  "red worse), graphs (each quantity has its own graph with the bands “within the norm” and “elevated”, the numbers at the points = "
                  "the order of the measurement, ◇ = a measurement with a note), a graph of the geometry setting over time and tables by track (the "
                  "colour of the cell = the change compared with the previous measurement)."),
               tl("Sides: if the history of the LP has measurements of only one side, measurements without a stated side (older records, standalone "
                  "tracks) also belong to one series - the same quantity has one graph and one row (since version 0.9.6). The series are split by "
                  "side only with at least two different sides (A and B), measurements without a side then have their own series."),
               tl("Filters: LP, rotation speed (33⅓ and 45 are not mixed), side, from-to date. The x axis in the graphs: the order of measurements "
                  "(equal spacing - clearer with irregular dates; this is the default) or real time (a cluster of measurements in one day lies close "
                  "together). The graph of a quantity is drawn from two measurements."),
               tl("Note: a change of a quantity between two measurements need not come from your adjustment (measurement noise, a different "
                  "recording, temperature, wear). If you changed several things at once, the cause cannot be assigned from the graph - the notes at "
                  "the points will help you.")):
        a(_p(s_, 2, "•"))
    a("")
    a(tl("SUMMARY “WHICH MEASUREMENT WAS THE BEST” AND THE GEOM. COLUMN IN THE PROGRESS REPORT (since version 0.9.5)"))
    a("-" * W)
    for s_ in (tl("After the list of measurements there are three summaries (also in the Setup progress window): (1) the measurement closest to the "
                  "ideal, when all groups of quantities (azimuth, VTA, tracking, tones, speed, resonance, LP noise …) are equally important; (2) the "
                  "measurement best weighted by importance - the groups have weights as in the evaluation of a setup change (azimuth, VTA, geometry, "
                  "tracking 1.0 … LP noise 0.15), so changes of less important quantities have a smaller weight; (3) the measurement best by the "
                  "setup only (since version 0.9.9). In addition: the score of all measurements (0-100, 100 = ideal), the coverage and the best "
                  "measurement in each group. All three scores are also graphs over time at the beginning of the progress graphs (green circle = "
                  "best measurement, empty point = identical copy or incomplete measurement)."),
               tl("The “setup only” score (since version 0.9.9) is a weighted score only from the groups that are tuned with the cartridge and arm: "
                  "azimuth, VTA, geometry, tracking, tones, balance and response. It omits speed (motor, belt), eccentricity and LP noise (condition "
                  "and seating of the record), the needle drop (depends on the hand when lowering) and values from tracks clipped at 0 dBFS (peak ≥ "
                  "−0.3 dBFS; a clipped signal gives nonsensical numbers, e.g. the rise of the square wave). It serves to decide whether a setup "
                  "change helped - the ordinary score is often influenced by something unrelated to the setup. In the score table such a measurement "
                  "shows “clipped: track N”."),
               tl("Sides A and B of the same recording (the same file and time within 30 minutes, different tracks; e.g. a single Test LP file from "
                  "AP with both sides A and B) are counted in the score as one measurement and are marked “75+76” in the list. Otherwise each side "
                  "would have only part of the quantities (low coverage) and could not be “the best”. In the graphs of the individual quantities and "
                  "in the track tables the measurements stay separate."),
               tl("How the score is calculated: each value gets a deviation from the ideal (0 = ideal, 1 = the “outside the norm” limit; for "
                  "quantities without thresholds the ideal is the best value in the history and differences within the measurement noise are not "
                  "enlarged). A quantity that the measurement does not have (not all tracks were measured) is replaced by the mean deviation of the "
                  "other measurements - so a measurement does not win merely by omitting the difficult tracks; a measurement with coverage below 60 "
                  "% of the best-covered one cannot be “the best”. Levels in dBFS dependent on the input gain (noise, subsonic) are not evaluated. "
                  "The score is indicative and compares only measurements of the same LP with each other."),
               tl("Identical measurements: if the same recording is analysed several times (the same values), the report announces it and in the "
                  "evaluation the group counts as one measurement. Repeated analyses can be excluded in the Measurement history window - the graphs "
                  "then will not have flat sections."),
               tl("The column “Geom. ° | mm | mm” shows what you entered in the Setup: the rotation of the cartridge (°), the shift of the arm base "
                  "(mm) and the shift of the cartridge in the headshell (mm), always as a change relative to the base. “-” = the geometry was not "
                  "entered at the measurement; “+0.00” = entered, without change. The program does not measure the geometry itself, so a physical "
                  "adjustment of the geometry must be recorded in the Setup (or in the measurement note). If all measurements contain only zeros, "
                  "the report warns about it.")):
        a(_p(s_, 2, "•"))
    a("")
    a(tl("VERIFYING THE ROTATION SPEED - TONE FROM THE LP, STROBOSCOPE, COUNTING REVOLUTIONS (since version 0.8.2)"))
    a("-" * W)
    for s in (tl("The “rotation speed deviation” is calculated from the frequency of the reference tone in the groove. The change after adjusting "
                 "the speed is very accurate (≈ 0.05 %: the same LP, the same tracks), but the ABSOLUTE value is only as good as the LP itself: "
                 "tracks of one LP differ from each other by up to ≈ 0.6 % and two LPs can be shifted by ≈ 0.3 %. Therefore the program evaluates "
                 "the median of the tracks and with two LPs it warns about the difference."),
              tl("A stroboscope disc under an LED/bulb at 50 Hz mains is sensitive to the slow drift of the marks (a relative figure), but it "
                 "“stands still” exactly at 33⅓ rpm only when the light flickers at exactly 100 Hz and the ring has exactly 180 marks. LED bulbs "
                 "and power supplies may flicker differently from the mains, so the stroboscope and the tone from the LP can disagree by tenths of "
                 "a percent even with a correctly working turntable. With a difference above ≈ 0.3 % do not trust either blindly."),
              tl("An independent and simple check: counting revolutions over time. At 33⅓ rpm 60 revolutions take exactly 108.0 s (30 revolutions "
                 "54.0 s); 1 % difference is 1.1 s. Mark a radial line on the platter, record a video with a phone and read the time from the video "
                 "(30 frames/s ⇒ accuracy ≈ 0.03 s). A difference of 0.5 % is ≈ 0.5 s during 60 revolutions and can be measured reliably. This way "
                 "you can decide which figure to trust."),
              tl("Sound: a speed deviation up to ±0.3 % is inaudible when listening (≈ 5 cents); more important are the speed variation (wow/flutter) and eccentricity, which the program measures separately.")):
        a(_p(s, 2, "•"))
    a("")
    a(tl("ANALYSIS SPEED - PARALLEL PROCESSING (since version 0.6.1)"))
    a("-" * W)
    for s in (tl("The analysis of a whole side (or of both sides) uses all processor cores: each track is calculated in a separate worker process "
                 "and after finishing the results and the pages of the report are assembled in the original order. The report, the numbers and the "
                 "measurement history are the same as with calculation in a single process - only the time changes. The finding of tracks in the "
                 "recording (blocks of the file) and the drawing of graphs are also calculated in parallel. The worker processes run with a lower "
                 "priority, so the application window stays smooth, and they are closed after the analysis is finished."),
              tl("Number of processes: in the window “Parallel analysis - number of processes” (Auto, 1, 2, 3, 4, 6, 8), on the command line with "
                 "the option --workers N or the environment variable VSA_WORKERS. Auto = the number of cores (at most 8), but it is reduced "
                 "according to the memory: one process with a 120 s stereo track in 24 bit / 192 kHz needs ≈ 1.4 GB and all processes together may "
                 "take at most ≈ 55 % of RAM. If the computer responds slowly during the analysis or the memory fills up, choose a lower number "
                 "(2-3), or 1 = everything in one process as before."),
              tl("The speed-up depends on the number of cores and on the length of the recording: roughly linear for the tracks (an AP side ≈ 10 "
                 "min of audio in 24/192), the fixed overhead ≈ 2-5 s (starting the processes, assembling the PDF) does not change. When analysing "
                 "a single track from a file nothing is calculated in parallel."),
              tl("If the worker processes cannot be started (e.g. system restrictions) or one suddenly dies, the program finishes the remaining "
                 "tracks in the main process - the analysis does not stop, it is only slower. Closing the window during the analysis ends the "
                 "processes immediately.")):
        a(_p(s, 2, "•"))
    a("")
    a(tl("IDEAL TEST LP - REFERENCE RECORDING (Tools → Generate ideal Test LP…)"))
    a("-" * W)
    for s in (tl("It generates a FLAC file in which the test LP is “recorded” perfectly: how the waveforms and spectrograms should look with an "
                 "ideal turntable, cartridge and preamp. It is useful for comparison with your own recording (e.g. side by side in Audacity) and as "
                 "a demonstration of what the report looks like when everything is fine."),
              tl("ONE file is created for each LP: Analogue Productions - both sides (A and B one after the other, 16 tracks, ≈ 19.6 min), Ortofon "
                 "- only side A (15 tracks, ≈ 9.5 min; side B is its copy). The default setting is 24 bit / 192 kHz; in the dialog you can choose "
                 "the sample rate 44.1 - 192 kHz and the resolution 16 or 24 bit. At 24/192 the AP is ≈ 200 MB and the Ortofon ≈ 80 MB, generation "
                 "takes tens of seconds. With a lower sample rate the Ortofon sweeps (up to 50 kHz) stop at ≈ 0.46 × the sample rate (higher "
                 "frequencies cannot be stored in the file)."),
              tl("The signals are clean: without distortion, crosstalk, speed variation, hum and resonances. Nominal speed 33⅓ rpm. Reference "
                 "level: a 1 kHz tone at 5 cm/s RMS (Ortofon) = AP “0 VU” (7 cm/s peak) = −21 dBFS RMS per active channel (according to your "
                 "recordings via a PS Audio Stellar Phono). The AP tracks “−20 dBu” are 24 dB lower (0 VU = +4 dBu). The AP sweeps are cut with "
                 "RIAA pre-equalisation (stepped, step ≈ 12 %, 6 s at the start) - in the recording they are flat. The Ortofon sweeps are cut with "
                 "constant velocity, so after playback through RIAA they fall by 6 dB/octave (−19.6 dB at 20 kHz). The levels of the tracking track "
                 "(315 Hz, 50-100 µm) are calculated from the excursion velocity 2π·f·x through RIAA (50 µm ≈ 0.32 FS, 100 µm ≈ 0.64 FS). The "
                 "Ortofon square wave 2.7 ms, 3:7 has a zero mean value and edges limited to ≈ 50 kHz. The AP pink noise is 1/f in the band 20 Hz - "
                 "20 kHz (−36 dBFS RMS), the vertical one is in antiphase. Silence and gaps are digital silence with dither (TPDF) at the level of "
                 "1 LSB."),
              tl("The layout, track lengths and gaps are based on real recordings (±1 s; e.g. AP Track 1 = 120 s, Track 9 = 120 s, Track 10 = 60 s, "
                 "Ortofon tones 60 s, tracking 12 s). Between the AP sides there are 15 s of silence (run-out, turning over, lead-in). A text file "
                 "of track markers is also saved with the FLAC (Audacity: File → Import → Labels; it can be turned off)."),
              tl("A real LP is not ideal - the pressing has its own deviations (e.g. AP Track 6 has a dropout at 17.9 kHz and a jump at 20 kHz "
                 "already in the cutting), so even perfect equipment will not give exactly these waveforms. The ideal file is a reference for the "
                 "shape and level ratios, not a measure of the quality of the LP."),
              tl("The file can also be analysed in this application (Analyse a whole side): all tracks are found and everything comes out fine (deviations 0 dB, crosstalk at the level of numerical noise)."),
              tl("Command line:  python3 -m vsa synth ap|ortofon|all --out FOLDER [--rate 192000] [--bits 24] [--ref-dbfs -21] [--no-labels]")):
        a(_p(s, 2, "•"))
    a("")
    a(tl("RECORDING MODULE AND LIVE ANALYSIS (Tools → Recording module and live analysis…, since version 0.10.0)"))
    a("-" * W)
    for s in (tl("Directly in the application you can record from an ADC (audio interface / USB ADC / sound card) and already during the recording "
                 "watch the level, the waveform, the spectrogram and the evaluation of the selected track. It needs the library “sounddevice” (part "
                 "of requirements.txt; macOS and Windows have PortAudio in the package, Linux: sudo apt install libportaudio2). On the first "
                 "recording macOS asks for microphone permission for Terminal/Python - allow it. Without hardware the module can be tried with a "
                 "simulated ADC (the tick box at the bottom right): it “plays” the ideal Test LP including the chain noise, hum and the needle drop."),
              tl("ADC: the list of found input devices; the program remembers the last selected one. While the module is not recording (nor has the "
                 "level preview on), it scans the devices every second (adjustable: recorder.json, key rescan_s); when the last selected ADC "
                 "appears, its frame, the text “ADC ready” and the item in the list light up green (on macOS the native list has only the ● mark, "
                 "the frame and the text are green). During the preview/recording the list is not refreshed - PortAudio does not allow it with an "
                 "open stream. If the ADC disappears during recording, the recording is saved and the module warns you."),
              tl("Channels, sample rate and bit depth: only the combinations that the ADC reports as supported are offered (16 / 24 / 32-bit "
                 "integer / 32-bit float; 44.1 to 384 kHz). The choice is remembered. The writing goes in the selected depth without conversion; "
                 "FLAC is 16 or 24 bit (32-bit is saved as 24)."),
              tl("L and R level meters: RMS (≈ 300 ms, like a VU meter) in dBFS, the held peak, the maximum since the start, the channel difference "
                 "L − R in dB (RMS and peaks) and an overload indication (click on a meter resets it). The reference tone of the test LP should "
                 "come out around −21 dBFS RMS; peaks above −3 dBFS are in the red band."),
              tl("Gain: the hardware gain of the ADC cannot be set through PortAudio (set it on the device). The sliders in the window set the "
                 "DIGITAL master gain (±24 dB) and the L/R channel balance (±12 dB), which are applied before the meters, the analysis and the "
                 "writing. At 0 dB the samples do not change by even a bit; after amplification they are rounded to the bit depth of the file. "
                 "Double-click on a slider = 0 dB."),
              tl("Live analysis: select the record and the track (or “Record only”). Every ≈ 2 s the same analyser as in the file analysis is run "
                 "on the last at most 30 s of the track (from its start). The program finds the start of the track by itself (a continuous signal ≥ "
                 "1.5 s after silence); if it is wrong, press “Track started now”. Some analyses need a longer signal (IMD ≥ 5 s, the others ≈ 2 "
                 "s); the needle drop is evaluated only after the decay. The table contains all quantities that can be determined from the track: ▶ "
                 "marks what the track is intended for (highlighted in colour; the primary quantity of the track is first), ★ what decides the "
                 "sound; the text colour is within the norm / elevated / outside the norm. Below the table are the findings. For long tracks (120 "
                 "s) it is a running estimate from the last 30 s; the full evaluation of the whole track (history, PDF) is started after recording "
                 "with the button “Analyse in the main window”."),
              tl("Stylus position: from the time since the start of the track and the table of radii from photos (see “Position of the track on the "
                 "record”) the groove radius is estimated. It is shown as a mark on the tangential error curve of YOUR setup (solid line; the "
                 "dashed one is the baseline geometry, the circles are the null points; the curve is drawn when the effective arm length is entered "
                 "in the Setup) and in the top view of the record (with the arm, if the geometry is known). It is an indicative estimate: the track "
                 "lengths are nominal and the uncertainty of the radius is ±1.5 mm; at 45 rpm the time is recalculated."),
              tl("Views (switched on at the top right): two waveforms with independent range (the whole recording, the last 120 / 30 / 10 / 5 / 1 "
                 "s, an oscilloscope 200 / 50 / 10 ms with a zero-crossing trigger), a spectrogram in the bands 0-200 Hz, 20 Hz-20 kHz (logarithmic "
                 "axis) and 10-50 kHz (requires at least 88.2 kHz) with a choice of channel (L + R, L, R, L − R = vertical component), time range "
                 "and colour scale, and a live FFT spectrum (window 4,096 - 262,144 samples, average + held peaks). All bands of the spectrogram "
                 "are calculated simultaneously for the whole recording, so you can also switch between them retrospectively."),
              tl("Noise: the noise of the recording chain is measured from the silence BEFORE the needle drop (the stylus in the air), the groove "
                 "noise from the quietest 2 s section after the drop (typically the gap between tracks); for each there is the total noise 20 Hz-20 "
                 "kHz, the A-weighted noise without hum and the strongest mains hum. Therefore start recording with the stylus in the air and lower "
                 "the stylus only afterwards; if the recording starts with the stylus in the groove, the chain noise cannot be measured (the module "
                 "says so)."),
              tl("Recording: Record starts the recording (and the live analysis), Pause pauses it (the meters keep running, the writing stops), "
                 "STOP ends it. The level preview opens the ADC without writing so that you can set the level. The file is written continuously (it "
                 "stays usable even if the program crashes) into the selected folder as <lp>_track<no.>_<date>.wav (or .flac) and next to it goes "
                 "<file>.vsa.json with a summary (ADC, parameters, gain, the time of the drop and of the start of the signal, noise, dropouts). "
                 "Without ticking “Save to file” only the live analysis runs."),
              tl("Editing after recording: the recording is shown as a single “track”. Mark a section with the mouse (drag; Shift = move the edge; "
                 "exact times in the fields), the wheel zooms in. “Mark intro” / “Mark outro” selects the section before the start / after the end "
                 "of the signal; the point where the LP was turned from A to B mark with the mouse. “Save selection” writes the selection to a new "
                 "file, “Cut out selection” removes it from the recording (non-destructive, several cuts, Undo), “Save recording” writes the edited "
                 "recording to a new WAV/FLAC; the original file is not changed. “Analyse in the main window” sends the recording (saved after "
                 "editing) for the analysis of the selected track (history + PDF)."),
              tl("Limits: real ADCs must be tried on your device (the module is verified with a simulated ADC and a substitute sounddevice "
                 "interface); digital gain does not replace a correct hardware setting (an overload of the ADC is not removed by it); at high "
                 "sample rates and many views at once the window may be less smooth on a slower computer - turn off the unneeded views, recording "
                 "is not affected.")):
        a(_p(s, 2, "•"))
    a("")
    a(tl("FURTHER PROCEDURES FOR FINDING THE SOURCE OF A PROBLEM"))
    a("-" * W)
    for s in (tl("Speed: if only one track is outside the norm and the others are fine, it is the pressing of the LP, not the turntable - therefore the program judges the speed by the median over the tracks."),
              tl("The same fault in both channels vs. only in one: common = mechanics/LP; only one channel = cartridge, cable, contacts, preamp. "
                 "Swapping the channels (swapping the L/R cables during recording) shows whether the fault 'stayed' with the channel (electronics) "
                 "or 'moved' with the cartridge/LP."),
              tl("The same fault when repeating the same track: repeatable = setup; random = dust, static, unstable tracking force."),
              tl("Hum (50/100 Hz): changing the position of the phono preamp, the cable or the power supply shows the source; if the hum grows when "
                 "the cartridge is above the motor, it is magnetic stray field of the motor, not the LP."),
              tl("A fault present only on one side of the LP: damage or pressing of the LP; the same on both sides: turntable/cartridge."),
              tl("For further distinction use a second (different) test LP or another well-known LP - a fault that stays is not in the LP.")):
        a(_p(s, 2, "•"))
    a("")
    a(tl("TRACK EDGES AND REVERBERATION"))
    a("-" * W)
    for s in (tl("The tone tracks (1 kHz, 10 kHz, 100 Hz, 3150 Hz, the vertical signal) are evaluated only in the section where the tone is really "
                 "present (the envelope in a narrow band around the tone above −6 dB from the median), without 0.3 s at the edges. A crackly "
                 "lead-in and run-out of the groove therefore do not create swings in the graph of the instantaneous speed."),
              tl("Anti-skating: the graphs do not draw the initial onset (the first 0.5 s) nor the run-down after the end of the track, where the level falls to noise and the THD+N would jump to 100 %."),
              tl("Silent groove: after the preceding track (especially after the sweep to 10 Hz) the arm and cartridge ring for several seconds. "
                 "This initial part is omitted from the measurement of rumble and the number of clicks (the report has a note on how many seconds).")):
        a(_p(s, 2, "•"))
    a("")
    a(tl("THE 'EXTRA' MARK"))
    a("-" * W)
    a(_p(tl("For some tracks the application also performs analyses that are NOT in the original instructions of the LP. They are always "
            "marked with the word EXTRA (in the track description in the application, in this text and in the report in the part 'Analyses in "
            "addition to the original LP instructions').")))
    a("")
    a(tl("LAUNCH AND INSTALLATION (macOS, Linux and Windows)"))
    a("-" * W)
    for s in (tl("1. Install Python 3.10 or newer (python.org; it contains Tk for the graphical interface). Windows: in the installer turn on “Add "
                 "python.exe to PATH” and leave “tcl/tk and IDLE” on. Linux (Debian/Ubuntu): sudo apt install python3 python3-venv python3-pip "
                 "python3-tk."),
              tl("2. Libraries (since version 0.9.10 by a script): macOS and Linux ./install.sh, Windows install.bat (double-click). The script "
                 "checks numpy, scipy, matplotlib, soundfile and pypdf from requirements.txt; if something is missing or old, it installs it into "
                 "the .venv folder in the application folder (the system Python is not changed, the internet is needed). If everything is "
                 "installed, it does nothing."),
              tl("3. Launch: macOS and Linux ./run.sh (or by double-clicking run_mac.command), Windows run.bat (double-click). If libraries are "
                 "missing, the script first calls the installation itself. The .venv is used if it exists, otherwise the system Python. Parameters "
                 "are passed to the program, e.g. ./run.sh list or run.bat side --lp ap --sides AB both.wav (relative paths to files apply from the "
                 "place where you run the script). A specific Python on macOS/Linux: PYTHON=/usr/bin/python3.12 ./run.sh. If macOS blocks "
                 "double-clicking on run_mac.command, run ./run.sh from the Terminal."),
              tl("4. Manually without scripts:  python3 -m pip install -r requirements.txt  and then  python3 -m vsa   (on Windows py instead of python3)."),
              tl("5. Without graphics (a single track directly to PDF):  python3 -m vsa analyze --lp ap --track 10 file.wav --out report.pdf   (or ./run.sh analyze …)"),
              tl("6. Without graphics (a whole side):  python3 -m vsa side --lp ap --sides A side_A.flac   or   --sides AB both.wav   or   --sides AB a.wav b.wav"),
              tl("7. List of tracks:  python3 -m vsa list"),
              tl("FLAC: the library soundfile is needed (it is in requirements.txt; on Linux possibly apt install libsndfile1). The recalculation of only the changed tracks uses pypdf (also in requirements.txt).")):
        a(_p(s, 2))
    a("")
    a(tl("LANGUAGE OF THE PROGRAM AND OF THE REPORTS (since version 0.11.0)"))
    a("-" * W)
    a(_p(tl("The program and all PDF reports (including the texts of findings, recommendations and the summary) are available in 14 languages: Slovak, English, German, Spanish, Hungarian, Polish, Ukrainian, French, Italian, Japanese, Chinese (Simplified), Croatian, Slovenian and Bulgarian. The default language for a new user is English. The language is changed in the top right corner of the main window (flag and language name next to the label \"Language:\"); after you confirm, the program saves the choice and restarts itself. A report is created in the language selected at the time it is made; the measurement history is stored language-neutrally, so older measurements are shown and printed in the language currently selected."), 2))
    a("")
    a(_p(tl("For Japanese and Chinese the program bundles the fonts \"VSA Sans JP\" and \"VSA Sans SC\" (a subset of Noto Sans CJK, SIL OFL 1.1 license; the license text is in the folder vsa/assets/fonts/), so the PDF displays correctly even on a computer without Japanese and Chinese fonts. The text of this help is translated into English and Slovak only (other languages show it in English); the command line (python3 -m vsa …) is in English only. The language can also be set with the environment variable VSA_LANG (e.g. VSA_LANG=de) or with the file lang.json in the folder ~/.vinyl-setup-analyzer/."), 2))
    a("")
    a(tl("HOW TO RECORD THE TEST TRACKS"))
    a("-" * W)
    for s in (tl("The simplest: record the whole side of the LP at once into a single WAV/FLAC (stereo, 16 or 24 bit, 44.1 to 384 kHz) and have it "
                 "analysed as a side. Or save each track into a separate file; before and after the signal leave 1-2 s of silent groove, the "
                 "program finds the section with the signal by itself."),
              tl("Do not start the recording too early before the needle drop and do not leave long sections off the LP in it (noisy silence); do not change the input level setting during the recording."),
              tl("Level: we recommend peaks around −12 to −6 dBFS. Clipping (full scale) ruins the distortion measurement; a signal that is too quiet worsens the signal-to-noise ratio."),
              tl("Do NOT change the gain between files that are compared with each other (Track 4 ↔ 5, Track 1 ↔ 8, the L/R pairs). The application "
                 "prompts you for the complementary file in these cases."),
              tl("Record through a phono preamp with RIAA correction (the instructions of both LPs assume it)."),
              tl("Sweeps above 20 kHz (Ortofon tracks 1-4 reach up to 50 kHz) require a sample rate of at least 96 kHz (better 192 kHz). We also "
                 "recommend 96 kHz or more for the square wave (Ortofon 15)."),
              tl("For the measurement of speed and speed variation (wow & flutter) record at least 10-20 s (several revolutions of the LP).")):
        a(_p(s, 2, "•"))
    a("")
    a(tl("RECOMMENDED SETUP PROCEDURE (iterative - the settings influence each other)"))
    a("-" * W)
    for s in (tl("Speed and speed variation: Ultimate Analogue Track 10."),
              tl("Balance and phase: Ultimate Analogue Track 1 (then Track 4 + 5 for the treble, Track 8 for the bass)."),
              tl("Azimuth: Ultimate Analogue Track 2 + 3 (or Ortofon 5 + 6)."),
              tl("VTA/SRA: Ultimate Analogue Track 9 - try the arm height in small steps and compare the IMD (the application compares with the previous measurement)."),
              tl("Tracking force and anti-skating: Ultimate Analogue Track 11 and Ortofon tracks 9-14."),
              tl("Arm/cartridge resonance: Ultimate Analogue Track 7 and 15 (enter the mass and the compliance in the Setup)."),
              tl("Cartridge load and treble response: Ultimate Analogue Track 5/6, Ortofon 1-4 and 15."),
              tl("Isolation and noise: Ultimate Analogue Track 16."),
              tl("After every change repeat the relevant track. In the field 'Measurement note' write what you changed (e.g. 'VTA +0.5 mm', 'anti-skate 1.2').")):
        a(_p(s, 2, "•"))
    a("")
    a(tl("WHAT THE PROGRAM NEEDS TO KNOW ABOUT YOUR TURNTABLE (Setup menu)"))
    a("-" * W)
    for s in (tl("Speed (33⅓ / 45; at 45 the recording is evaluated as at 33⅓ - see above) and the mains frequency (50 Hz in Europe) - for recognising the speed and the hum."),
              tl("Cartridge type (MM / MI / MC) - the recommendations for the treble load differ according to the type."),
              tl("Effective arm mass, cartridge mass, mass of the screws/headshell and the compliance of the cartridge (in 10⁻⁶ cm/dyn = µm/mN, at "
                 "10 or 100 Hz) - from them the expected arm/cartridge resonance is calculated and compared with the measurement (Ultimate Analogue "
                 "Track 7 and 15)."),
              tl("Recommended and set tracking force (VTF) and the stated ability of the cartridge to track the groove @315 Hz (µm) - for the evaluation of tracking."),
              tl("Load (kΩ / pF), the name of the arm and cartridge and the effective arm length - for now they are only written into the report "
                 "(none of the implemented analyses requires them; these LPs do not measure the tonearm geometry)."),
              tl("Platter mat (name, thickness in mm), puck/clamp (name, mass in g) and the support under the turntable (name) - since version "
                 "0.10.1. They are written into the reports and into the measurement history, so when comparing measurements you can see what mat "
                 "or support they were measured with. The 3D simulation (sim3d) reads them from setup.json: the thickness of the mat determines how "
                 "much higher or lower the arm is relative to the record than with the original mat; it draws the puck and the support. They do not "
                 "yet enter the audio analyses (vibration damping and the influence of the puck on a warped record will come later).")):
        a(_p(s, 2, "•"))
    a("")
    for lp in LPS:
        a(lp.name.upper())
        a("=" * W)
        for t in tracks_with_drop(lp):
            a("")
            a((tl("Track %d (side %s) - %s") % (t.no, t.side, t.label)) if t.no else tl("Track 0 (the start of each side) - %s") % t.label)
            a("-" * W)
            a(_p(tl("What it is for: ") + t.purpose, 2))
            a(_p(tl("What we evaluate: ") + t.does, 2))
            if t.partner:
                a(_p(tl("Supplementary file: ") + t.partner[1] + (tl(" (required)") if t.partner[2] else tl(" (optional)", "m.")), 2))
            if t.extras:
                a(_p(tl("EXTRA (not in the LP instructions):"), 2))
                for e in t.extras:
                    a(_p(e, 6, "-"))
        a("")
    a(tl("METHODS AND LIMITATIONS"))
    a("=" * W)
    for s in (tl("Crosstalk (channel crosstalk) is the ratio of the signal level in the non-playing channel to the playing one; a larger number in "
                 "dB = better separation (typically 20-35 dB). The values are stated as positive dB of separation (e.g. 30.3 dB)."),
              tl("Level, balance, crosstalk and phase: amplitudes from the analytic signal band-filtered around the tone (robust against speed "
                 "variation); crosstalk is calculated coherently (noise is not counted). The tone frequency from a linear regression of the phase "
                 "(accuracy of the order of ppm)."),
              tl("THD: the sum of harmonics 2-8 (Blackman-Harris, median over the frames) with subtraction of the noise background (groove/ADC "
                 "noise and small imperfections of the LP are not counted into the THD; if a harmonic is below the noise, only an upper limit '<' "
                 "is stated). THD+N (80 Hz-20 kHz) includes the noise as well and serves as a supplement - a high THD+N with a low THD means mainly "
                 "groove noise, not cartridge distortion."),
              tl("Azimuth: the angle estimate from the real parts of the complex crosstalks L→R (Track 2) and R→L (Track 3): θ ≈ ½·(Re c₃ − Re c₂). "
                 "A symmetric intrinsic crosstalk of the cartridge is assumed; it is an INDICATIVE estimate and the direction of rotation must be "
                 "verified by the first trial (after a change the application compares the measurement with the previous one)."),
              tl("Sweeps: from the ridge in the spectrogram (robust RANSAC assignment) the sweep law (logarithmic/linear) and the direction are "
                 "determined; the duration is not compared with the signal if the LP does not state it exactly. The amplitude is calculated in a "
                 "band around the instantaneous frequency (window ~8 periods, for the treble at least 1024 samples). The response is relative to 1 "
                 "kHz, smoothing 1/6 octave for the statistics."),
              tl("IMD: Welch's method, the 4 kHz carrier and sidebands ± n·60 Hz (n = 1…3), the RSS sum relative to the carrier, taking the noise background into account."),
              tl("Wow & flutter: FM demodulation of the 3150 Hz tone. Wow = 0.5-6 Hz, flutter = 6-200 Hz, drift < 0.25 Hz. The weighted WRMS is an "
                 "APPROXIMATION (a band filter with a peak at 4 Hz), NOT calibrated to IEC 386 / DIN 45507 - it is suitable for comparing between "
                 "measurements, not for certification."),
              tl("Anti-skating and tracking: frame analysis at 315 Hz (window 0.1 s) - an LS fit of a sinusoid, THD+N per frame. The thresholds for "
                 "the onset of distortion (2 % / 3× baseline; tracking: 5 % / 4× median or an amplitude drop > 3 dB) are INITIAL ESTIMATES and may "
                 "require fine-tuning on real recordings."),
              tl("The ratings 'within the norm / elevated' (e.g. THD 2 %/5 %, IMD 2 %/5 %, channel separation 22/15 dB, WRMS 0.15/0.30 %, speed "
                 "0.5/1.5 %, balance 1.2/2.5 dB, azimuth 1°/2°, vertical rumble above lateral 12 dB) are INDICATIVE and deliberately moderate: an "
                 "ordinary turntable with a good cartridge should reach ~90-95 % of the optimum, not laboratory perfection. When tuning, the "
                 "comparison of two measurements is more important than the absolute value."),
              tl("The speed from the tone frequency includes the accuracy of the LP pressing and of the clock of the audio interface (typically < 0.01 %)."),
              tl("All levels are in dBFS (relative to the full scale of the WAV); absolutely calibrated values (cm/s) are not available without calibration."),
              tl("A note on the texts of the original instructions of the Ultimate Analogue Test LP: the track list states '1 kHz-20 kHz' for Track "
                 "7 and '1 kHz-10 kHz' for Track 15, whereas the description states a descent to 20 Hz and 10 Hz respectively. The application "
                 "determines the direction and range of the sweep from the data.")):
        a(_p(s, 2, "•"))
    a("")
    a(tl("FILES"))
    a("=" * W)
    a(_p(tl("The setup and the measurement history are saved into the folder ~/.vinyl-setup-analyzer/ (setup.json, history.json). The history "
            "serves for comparison with the previous measurement of the same track; before editing a note a backup history.json.bak is saved, "
            "before deleting a measurement a separate backup history.json.<time>.before-deletion.bak; the history keeps the last 3000 records "
            "(one record = one track of one analysis, a whole AP side ≈ 10-16 records). Self-test: python3 tests/run_selftest.py (it generates "
            "synthetic WAVs with known imperfections and verifies that the analysers find them).")))
    a("")
    a(tl("FUTURE DEVELOPMENT (proposals)"))
    a("=" * W)
    for s in (tl("The evaluation thresholds and the finding of tracks in a whole recording are verified on synthetic recordings; on real recordings "
                 "they will need fine-tuning (send a few small real recordings, or the PDF reports)."),
              tl("Calibration of the thresholds on real recordings; a calibrated weighting filter for wow & flutter according to IEC 386."),
              tl("Standalone packages (PyInstaller) for macOS, Linux and Windows.")):
        a(_p(s, 2, "•"))
    return "\n".join(out) + "\n"
