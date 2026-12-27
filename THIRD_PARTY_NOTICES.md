# Third-party notices

Vinyl Setup Analyzer itself is released under the [MIT License](LICENSE). The components below are **bundled** in this
repository and keep their own licenses.

| Component | Where | License |
|---|---|---|
| [three.js](https://threejs.org/) r170 (core and the `OrbitControls`, `CSS2DRenderer`, `RoomEnvironment`, `RoundedBoxGeometry` add-ons) | `sim3d/web/vendor/` | MIT - © 2010-2024 three.js authors - text in `sim3d/web/vendor/THREE-LICENSE.txt` |
| [flag-icons](https://github.com/lipis/flag-icons) | `vsa/assets/flags/` (PNG), `sim3d/web/flags/` (SVG) | MIT - © 2013 Panayiotis Lipiridis - text next to the files (`LICENSE-flag-icons.txt`) |
| *VSA Sans JP* and *VSA Sans SC* fonts - subsets of [Noto Sans CJK](https://github.com/notofonts/noto-cjk) (© 2014-2021 Adobe), renamed as the license requires | `vsa/assets/fonts/` | SIL Open Font License 1.1 - text in `vsa/assets/fonts/OFL-LICENSE.txt`. The fonts are used only for embedding into the Japanese and Chinese PDF reports. |

## Libraries that are *not* bundled

These are installed from PyPI by `install.sh` / `install.bat` (see `requirements.txt`) and are not part of this repository.
Licenses as known at the time of writing - please check the upstream projects.

| Library | License |
|---|---|
| NumPy, SciPy | BSD-3-Clause |
| Matplotlib | Matplotlib License (PSF-based, BSD-compatible) |
| SoundFile (uses the system library libsndfile, LGPL-2.1+, loaded dynamically) | BSD-3-Clause |
| pypdf | BSD-3-Clause |
| sounddevice (uses PortAudio) | MIT (PortAudio: MIT-style) |
| Tcl/Tk (via Python's `tkinter`) | Tcl/Tk license (BSD-style) |
| PyInstaller (only for `build_standalone.sh`) | GPL-2.0-or-later with an exception that allows distributing the built application under any license |

## Trademarks and test records

Analogue Productions, Ortofon, Technics, Rega, Pro-Ject, Wilson Benesch, Continuum, Denon, Lyra, Hana and all other product
and company names are trademarks of their respective owners and are used only to identify the records and equipment the
software works with. This project is not affiliated with or endorsed by any of them. The test LPs are not included in
this repository, and no audio from them is distributed.
