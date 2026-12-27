# Vinyl Setup Analyzer

**Record, analyse and simulate your turntable and cartridge setup - with the help of a test LP.**

Vinyl Setup Analyzer (VSA) evaluates how well your turntable, tonearm and cartridge are set up. You play a test LP
(the Analogue Productions *Ultimate Analogue Test LP* or the *Ortofon Test Record*), record it,
and the program measures what is wrong (azimuth, VTA/SRA, anti-skating, speed stability, tracking, channel balance, noise …),
tells you **what to adjust and how**, and keeps a history so you can see whether each change really made things better.
A 3D simulator lets you see *why* - from the whole turntable down to the stylus in the groove.

It runs on **macOS, Linux and Windows**, the interface and the PDF reports are available in **14 languages** (English by default).

![The recording module with live analysis](docs/images/vsa-recorder.png)

## What is inside

| | Part | What it does |
|---|---|---|
| 🎙 | **[Recorder](#1-recorder)** | Records the test LP from your ADC / audio interface and analyses the track live while it plays |
| 📊 | **[Analyzer](#2-analyzer)** | Analyses a recording (one track or a whole LP side), writes a PDF report with findings and recommendations, keeps a measurement history |
| 🧊 | **[Simulator (`sim3d`)](#3-simulator-sim3d)** | Browser-based 3D model of the turntable, arm, headshell and cartridge with a physics model of the stylus in the groove |

The three parts share the same data: the analyzer stores each measurement in its history, the simulator reads it and
sets the model to the values you actually measured.

### 1. Recorder

*Tools → Recording module and live analysis…*

- Records directly from any input that your OS exposes (USB ADC, audio interface, sound card) - 44.1 to 384 kHz,
  16 / 24 / 32-bit, **WAV or FLAC**, written continuously (a crash still leaves a usable file).
- Level meters (RMS, peak hold, L−R difference, overload), two waveform views, spectrogram (0-200 Hz, 20 Hz-20 kHz, 10-50 kHz)
  and a live FFT. Digital gain and L/R balance trim.
- **Live analysis:** pick the test-LP track and the same analyzer that is used for files runs every ~2 seconds on the
  last 30 s of signal. A table shows every quantity that can be measured from that track, marks the ones the track is
  meant for (▶) and the ones that decide the sound (★), and colours them *normal / elevated / out of norm*.
  Adjust the screw, watch the number.
- Measures the **noise floor** of the recording chain (needle in the air) and of the groove, and mains hum.
- Estimates the **stylus position on the record** (groove radius) from the time since the start of the track and marks it on the tangential-error curve of your arm.
- Trim and cut the recording afterwards (non-destructive), then send it to the analyzer.
- A **simulated ADC** lets you try the whole module without any hardware.

### 2. Analyzer

![Main window](docs/images/vsa-main-window.png)

- Works with recordings (WAV / FLAC, files over 1 GB are fine) of **one track or a whole LP side** - or both sides in one
  file. The program splits the recording by itself, recognises every track (tone, sweep, noise, silence) and lets you
  review and correct the assignment with the mouse before the analysis.
- Supports both test records: **Analogue Productions - Ultimate Analogue Test LP** (16 tracks + needle drop) and
  **Ortofon Test Record** (15 tracks + needle drop).
- Measures, among others: frequency response and channel balance (RIAA-aware sweeps), azimuth and crosstalk,
  THD and **IMD for VTA/SRA**, wow & flutter and speed (incl. 45 rpm), tracking ability, anti-skating, noise / rumble / hum,
  vertical component, square-wave response (cartridge resonance), needle drop, **LP eccentricity and warp**,
  and an estimate of **tonearm geometry** (mounting distance, cartridge angle) from the recording itself.
- Understands the *test LP's own defects* and the limits of what a recording can tell you - the report says what is
  real and what is not.
- **PDF report** per recording: overall impression, *what to focus on first* (ordered by how audible each quantity is),
  detailed pages for every track with graphs, possible causes, **what to adjust and what to re-measure afterwards**.
- **History:** every measurement is stored, can be annotated, compared (before / after a change) and printed;
  the *setup progress* report shows how your setup evolved over time.
- Extras: generator of an **ideal Test LP** (a perfect reference recording to compare with yours), printable
  **alignment protractors** (PDF, 1:1), eccentricity analysis (is it the LP or the turntable?), parallel processing.
- Command-line mode for scripts and batch work (see below).

![PDF report: summary page and frequency-response graphs](docs/images/vsa-pdf-report.png)

### 3. Simulator (`sim3d`)

![3D simulator - overview](docs/images/sim3d-overview.jpg)

A standalone web application (Python standard-library server + Three.js, **no packages to install**) that models the
whole playback chain:

- **3D models** of turntables, tonearms (gimbal and unipivot pivoted arms, plus a linear-tracking arm), headshells and cartridges.
  Eight ready-made setups and 20+ cartridges are included; every part can be swapped.
- **Physics:** overhang, offset angle and null points, azimuth, SRA / VTA, **tangential tracking error** (also painted
  onto the record as a heat map), skating and anti-skating forces, arm-cartridge resonance, groove tracking.
- **Zoom from the whole turntable to the stylus sitting in the modulated groove**, with the forces on both groove
  walls, a separate *groove view* window and a technical *diagram* view with dimension lines.
- **Playback:** drop the needle, the arm travels across the record; eccentricity and warp move the arm; the signal of the
  test track is played back as sound - either ideal, or *with the defects of your current setup* so you can hear them.
- **Connected to the analyzer:** select a measurement from the history and the model is set to the measured
  azimuth, VTA, overhang … - then try what a correction would do before you touch the real arm.
- **Your own models:** describe any turntable / arm / cartridge in a simple JSON format (a specification written for
  LLMs is included, so ChatGPT, Claude or Gemini can build a model from a manual and photos).
  Can run on a home server (Docker + nginx) so the family can use it too.

![Close-up of the cartridge and headshell](docs/images/sim3d-cartridge.jpg)
*Zoom level "cartridge" - every view (up to three at once) has its own camera preset.*

![Technical diagram view](docs/images/sim3d-diagram.png)
*Diagram view - a black-and-white technical drawing with live dimensions, track ranges on the record and the current values compared with the ideal.*

![The stylus in the groove](docs/images/sim3d-groove-view.png)
*Groove view - the stylus in the groove walls from the front and from the side, with contact forces and pressure.*

## Quick start

You need: **Python 3.10+ with Tk** for the recorder and analyzer (python.org installers include Tk; on Debian/Ubuntu
`sudo apt install python3-tk python3-venv`), and one of the two test LPs (not included) plus a way to record it.

```bash
git clone https://github.com/<your-user>/vinyl-setup-analyzer.git
cd vinyl-setup-analyzer

./install.sh        # macOS / Linux - creates .venv and installs the libraries (Windows: install.bat)
./run.sh            # starts the GUI                                           (Windows: run.bat)
```

No turntable at hand? Use *Tools → Generate ideal Test LP…* to generate a perfect reference recording and analyse it,
or open the recording module and tick *Simulated ADC*.

**Command line**

```bash
./run.sh list                                          # LPs and their tracks
./run.sh analyze --lp ap --track 10 take.wav --out report.pdf    # one track  (--lp ap | ortofon)
./run.sh side --lp ap --sides A side_a.flac            # a whole side
./run.sh side --lp ap --sides AB both_sides.wav        # both sides in one file
python3 -m vsa synth all --out ./ideal                 # generate the ideal test LPs
```

**Simulator**

```bash
cd sim3d
./start.sh                   # macOS: start.command · Windows: start.bat
# or:  python3 server.py --port 8642
```

It opens `http://127.0.0.1:8642/` in your browser (needs WebGL 2) and works offline. Docker / reverse-proxy setup: [`sim3d/DOCKER.md`](sim3d/DOCKER.md).
The simulator only *reads* the analyzer's data (`~/.vinyl-setup-analyzer/`).

## Documentation

| | |
|---|---|
| [`docs/MANUAL.en.txt`](docs/MANUAL.en.txt) | Complete user manual of the recorder and analyzer (English) - the same text as the in-app *Help* |
| [`docs/MANUAL.sk.txt`](docs/MANUAL.sk.txt) | The same manual in Slovak |
| [`sim3d/README.md`](sim3d/README.md) | Simulator documentation |
| [`sim3d/CHANGELOG.md`](sim3d/CHANGELOG.md) | Simulator changelog |
| [`sim3d/web/docs/model-spec-llm.md`](sim3d/web/docs/model-spec-llm.md) | Model file format (English) - also usable as a prompt for an LLM |

## Repository layout

```
vsa/            analyzer, recorder (vsa/rec), report generator, i18n - Python package, run with  python -m vsa
tools/          helper scripts (test-signal generator, printable alignment protractors, dependency check)
tests/          self-tests: synthetic recordings with *known* defects must be found again by the analyzers
sim3d/          3D simulator (web/ = front end, models/ = turntable, arm, cartridge … in JSON, server.py)
```

## Status and limitations

- The numbers are **estimates for comparing measurements and finding problems**, not a calibrated laboratory instrument
  (for example the wow & flutter weighting is an approximation of the standard filter, not a certified implementation).
- The recording module has been verified with a simulated ADC and a stand-in audio back end; real converters should be
  tried on your own hardware - please report problems.
- The standalone-app build script (`build_standalone.sh`, PyInstaller) has not been tested yet.
- In the simulator, the track positions on the LP are estimates (manufacturers do not publish them), and the 3D models of
  real products are approximate reconstructions from public specifications and photographs.

## Development

```bash
python3 tests/run_selftest.py                 # analyzers vs. synthetic recordings with known defects
python3 tests/i18n_selftest.py                # translation dictionaries
cd sim3d && node --test tests/*.test.mjs      # simulator physics and models (needs Node.js)
```

Most other `tests/*_selftest.py` scripts cover individual modules; the `tests/gui_*.py` scripts drive the Tk interface and need a display.
Translations live in `vsa/assets/lang/*.json` and `sim3d/web/lang/*.json`.

> **A note on language:** the source code, its comments, the command-line help and the documentation are in English. The
> author is Slovak, so Slovak is the reference translation: the original Slovak wording of the interface is kept in
> `vsa/assets/lang/sk.json` and `sim3d/web/lang/sk.json` (the translation key is always the English text), and
> [`docs/MANUAL.sk.txt`](docs/MANUAL.sk.txt) is the Slovak manual. Translations and improvements are welcome.

## License

Released under the [MIT License](LICENSE). Bundled third-party components (Three.js, flag icons, the CJK report fonts
derived from Noto Sans CJK) keep their own licenses - see [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).

*Vinyl Setup Analyzer is an independent project. Analogue Productions, Ortofon, Technics, Rega, Pro-Ject, Wilson Benesch,
Continuum, Denon, Lyra and all other product and company names are trademarks of their respective owners; they are used here
only to identify the records and equipment the program works with, and no affiliation or endorsement is implied.
The test LPs are not included and no audio from them is distributed.*
