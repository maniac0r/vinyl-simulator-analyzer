"""Language versions of the application (since 0.11.0).

The translation key is the original English text (as in gettext): `tl("Save")` returns the text in the chosen language and,
when a translation is missing, the English source text is used. Texts with values are written with placeholders (`%s`, `%d`, `{}`)
and the values are substituted only AFTER the translation: `tl("File %s is empty") % name`. A translation must keep the same placeholders
(see tests/i18n_selftest.py). When the same English text needs different translations (grammatical forms, e.g. "high" for a masculine
or a feminine noun), a context is given as the second argument: `tl("high", "f.")` (the key in the dictionaries is then "high@@f.").

The dictionaries are in `assets/lang/<code>.json` ({ "English text": "translation" }; the file `sk.json` holds the Slovak texts the program
was originally written in); the key is looked up without the surrounding whitespace, which is preserved in the answer.

The language is a property of the process: it is chosen at start (environment variable VSA_LANG, otherwise the file `lang.json` in the settings
folder, otherwise English) and changing it in the program window saves the new language and restarts the program (texts in tables and in module
constants therefore do not have to be redrawn at run time).
"""
import json
import os
import re
import sys
import textwrap
import unicodedata
from collections import namedtuple
from pathlib import Path

Lang = namedtuple("Lang", "code name flag comma font")

# code, name in that language, flag (assets/flags/<flag>.png), decimal comma?, bundled font file for the PDF (Chinese and Japanese only)
LANGS = [
    Lang("sk", "Slovenčina", "sk", True, None),
    Lang("en", "English", "gb", False, None),
    Lang("de", "Deutsch", "de", True, None),
    Lang("es", "Español", "es", True, None),
    Lang("hu", "Magyar", "hu", True, None),
    Lang("pl", "Polski", "pl", True, None),
    Lang("uk", "Українська", "ua", True, None),
    Lang("fr", "Français", "fr", True, None),
    Lang("it", "Italiano", "it", True, None),
    Lang("ja", "日本語", "jp", False, "ja"),
    Lang("zh", "中文", "cn", False, "zh"),
    Lang("hr", "Hrvatski", "hr", True, None),
    Lang("sl", "Slovenščina", "si", True, None),
    Lang("bg", "Български", "bg", True, None),
]
SOURCE_LANG = "en"          # language of the source texts in the code
DEFAULT_LANG = "en"         # language for a new user
ASSETS = Path(__file__).resolve().parent / "assets"

_BY_CODE = {l.code: l for l in LANGS}


def _config_file():
    d = Path(os.environ.get("VSA_CONFIG_DIR") or (Path.home() / ".vinyl-setup-analyzer"))
    return d / "lang.json"


def _choose():
    c = os.environ.get("VSA_LANG", "").strip().lower()
    if c in _BY_CODE:
        return c
    try:
        c = json.loads(_config_file().read_text(encoding="utf-8")).get("lang", "")
        if c in _BY_CODE:
            return c
    except Exception:
        pass
    return DEFAULT_LANG


lang = _choose()
info = _BY_CODE[lang]
comma = info.comma
PERIOD = "。" if lang in ("ja", "zh") else "."   # the full stop that the code appends to a translated sentence (Japanese and Chinese have their own)


def _load(code):
    if code == SOURCE_LANG:
        return {}
    try:
        with open(ASSETS / "lang" / ("%s.json" % code), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


class _Pseudo(dict):
    """Helper for tests (VSA_PSEUDO=1): every text gets the prefix "§", so everything that did not pass through tl() can be found."""
    def get(self, k, d=None):
        return "§" + k.split("@@")[0]


_dict = _Pseudo() if os.environ.get("VSA_PSEUDO") else _load(lang)
_memo = {}
_rev = None


def tl(s, ctx=None):
    """Translation of the English text `s` into the chosen language (placeholders stay; values are substituted only after the translation).
    `ctx` tells apart identical English texts that need different translations (the dictionary key is then "s@@ctx")."""
    if lang == SOURCE_LANG or not s:
        return s
    mk = (s, ctx)
    r = _memo.get(mk)
    if r is not None:
        return r
    core = s.strip()
    tr = _dict.get(core if not ctx else "%s@@%s" % (core, ctx))
    if core == s:
        r = tr or s
    else:
        i = s.index(core) if core else len(s)
        r = s[:i] + (tr or core) + s[i + len(core):]
    _memo[mk] = r
    return r


_SIDE_RE = re.compile(r"side [AB] \([12]\)|side [AB]|both sides|(\d+) sides")
_SIDE_LEGACY_RE = re.compile(r"strana ([AB])|obe strany|(\d+) strany")


def tl_side(label):
    """Translation of a side label stored in the history ("side A (1)", "both sides (side A (1) + side B (2))"…)."""
    if lang == SOURCE_LANG or not label:
        return label
    return _SIDE_RE.sub(lambda m: (tl("%d sides") % int(m.group(1))) if m.group(1) else tl(m.group(0)), label)


_leg = None


def _no_endash(s):
    """The source texts use the ASCII hyphen; texts stored earlier may still contain the en dash (U+2013)."""
    return s.replace("\u2013", "-")


def from_legacy(text):
    """Text stored by versions up to 0.11.1 (the program was written in Slovak then) → English source text, which `tl()` can translate.
    Texts that are not known (e.g. a user's own notes) stay unchanged. The en dash and the hyphen are treated as the same character."""
    global _leg
    if not isinstance(text, str) or not text:
        return text
    if _leg is None:
        _leg = {}
        try:
            with open(ASSETS / "lang" / "sk.json", encoding="utf-8") as f:
                for k, v in json.load(f).items():
                    k = k.split("@@")[0]
                    _leg.setdefault(_no_endash(v), k)
                    _leg.setdefault(_no_endash(k), k)
        except Exception:
            pass
    r = _leg.get(_no_endash(text.strip()))
    if r is not None:
        return r
    return _SIDE_LEGACY_RE.sub(lambda m: ("side " + m.group(1)) if m.group(1) else ("both sides" if m.group(0) == "obe strany" else "%s sides" % m.group(2)), text)


class Note(str):
    """Translated text carrying its kind (e.g. "warn"): the program then does not have to guess the kind from the (translated) wording of the sentence."""
    kind = ""

    def __new__(cls, text, kind=""):
        o = super().__new__(cls, text)
        o.kind = kind
        return o


_NOTE_PREFIXES = ("Note:", "Note (")
_note_pre = None


def is_note(a):
    """Is `a` a note (in a list of steps), i.e. a text made from a key starting with "Note"? Works in every language (by the prefix before the first placeholder)."""
    global _note_pre
    a = str(a)
    if a.startswith(_NOTE_PREFIXES):
        return True
    if lang == SOURCE_LANG:
        return False
    if _note_pre is None:
        pre = set()
        for k in _dict:
            if k.startswith(_NOTE_PREFIXES):
                p = (_dict.get(k) or k).split("%")[0]
                if len(p.strip()) >= 3 or (len(p.strip()) >= 2 and has_wide(p)):
                    pre.add(p)
        _note_pre = tuple(pre)
    return bool(_note_pre) and a.startswith(_note_pre)


def tlx(s):
    """Marker for a text that is translated only when used (in a module constant it is left in English and translated by `tl(...)` when displayed)."""
    return s


def src(text):
    """Reverse translation: for a text made by `tl()` in the current language returns the English source (otherwise the text unchanged).
    Used when texts are stored in the history, so that they are shown in the new language after the language is changed."""
    global _rev
    if lang == SOURCE_LANG or not isinstance(text, str):
        return text
    if _rev is None:
        _rev = {}
        for k, v in _dict.items():
            if v:
                _rev[v] = k.split("@@")[0]
    return _rev.get(text, text)


# ------------------------------------------------------------------ numbers
def dec(s):
    """Decimal separator according to the language: in a text with a number formatted with a point ('1.25') it puts a comma where the language uses it."""
    return s.replace(".", ",") if comma else s


_NUM_COMMA = re.compile(r"(?<=\d),(?=\d)")
_NUM_DOT = re.compile(r"(?<=\d)\.(?=\d)")


def localize_numbers(text):
    """Text stored with a Slovak decimal comma (history) → the decimal separator of the current language."""
    if not isinstance(text, str):
        return text
    if comma:
        return text
    return _NUM_COMMA.sub(".", text)


def canon_numbers(text):
    """The opposite of `localize_numbers`: a text with numbers in the decimal notation of the current language → the Slovak notation with a comma (that is how it is stored in the history)."""
    if not isinstance(text, str) or comma:
        return text
    return _NUM_DOT.sub(",", text)


# ------------------------------------------------------------------ text wrapping (Chinese and Japanese have no spaces)
def _is_wide(ch):
    return unicodedata.east_asian_width(ch) in ("W", "F")


_NO_LINE_START = set("，。、．：；！？）］｝〕〉》」』】〗%,.:;!?)]}»”’…ー々ゝゞ")
_NO_LINE_END = set("（［｛〔〈《「『【〖([{«“‘")


def has_wide(s):
    return any(_is_wide(c) for c in s)


def _wrap_wide_line(line, width, first, rest, wid=None, slack=2.0):
    """Wraps a line regardless of whether it contains spaces. The width is counted in columns (a wide character = 2) or - if a function `wid` is given - in the units it measures."""
    measured = wid is not None
    if not measured:
        def wid(t):
            return sum(2 if _is_wide(c) else 1 for c in t)
        sp, b_first, b_rest = 1, len(first), len(rest)
    else:
        sp, b_first, b_rest = wid(" "), 0, 0
    out, cur, cw = [], first, b_first
    tokens = []
    buf = ""
    for ch in line:
        if _is_wide(ch):
            if buf:
                tokens.append(buf)
                buf = ""
            tokens.append(ch)
        elif ch == " ":
            if buf:
                tokens.append(buf)
                buf = ""
            tokens.append(" ")
        else:
            buf += ch
    if buf:
        tokens.append(buf)
    if measured:                                          # a too long “word” (a path to a file…) is split by characters so that it does not overflow
        tt = []
        for tk in tokens:
            if len(tk) > 1 and wid(tk) > width:
                part = ""
                for c in tk:
                    if part and wid(part + c) > width:
                        tt.append(part)
                        part = ""
                    part += c
                tt.append(part)
            else:
                tt.append(tk)
        tokens = tt
    for tk in tokens:
        w = wid(tk)
        if tk == " ":
            if cw > (b_first if not out else b_rest) and cw + sp <= width:
                cur += " "
                cw += sp
            continue
        if cw + w > width and cw > (b_first if not out else b_rest):
            if tk[0] in _NO_LINE_START and cur and cw + w <= width + slack:
                cur += tk
                cw += w
                continue
            if cur and cur[-1] in _NO_LINE_END and len(cur) > 1:          # a quotation mark at the end of a line is carried over
                last = cur[-1]
                cur = cur[:-1]
                out.append(cur.rstrip())
                cur = rest + last + tk
                cw = b_rest + wid(last) + w
            else:
                out.append(cur.rstrip())
                cur, cw = rest + tk, b_rest + w
        else:
            cur += tk
            cw += w
    out.append(cur.rstrip())
    return out


_meas = None
_wcache = {}


def text_width_in(s, size=9.0, bold=False):
    """Width of the text `s` in inches at the font size `size` (pt) according to the real metrics of the font that matplotlib uses in the PDF (with a small reserve)."""
    global _meas
    key = (s, size, bold)
    r = _wcache.get(key)
    if r is None:
        if _meas is None:
            setup_fonts()
            from matplotlib.figure import Figure
            from matplotlib.backends.backend_agg import FigureCanvasAgg
            fig = Figure(dpi=720)                 # large dpi: no rounding of the character widths as with small fonts (the PDF uses exact widths)
            FigureCanvasAgg(fig)
            _meas = fig.canvas.get_renderer()
        from matplotlib.font_manager import FontProperties
        w = _meas.get_text_width_height_descent(s, FontProperties(size=size, weight="bold" if bold else "normal"), False)[0]
        r = _wcache[key] = w / _meas.dpi * 1.02
    return r


def fit_lines(s, width_in, size=9.0, bold=False):
    """Wraps the text `s` into lines at most `width_in` inches wide at the font size `size` pt (measures the real width of the characters, so it fits in every language, also with bold type)."""
    def wid(t):
        return text_width_in(t, size, bold)
    out = []
    for para in str(s).split("\n"):
        out.extend(_wrap_wide_line(para, width_in, "", "", wid=wid, slack=size / 72.0))
    return out or [""]


def fit_size(s, width_in, size=9.0, bold=False, smallest=7.0):
    """Font size (at most `size`) at which a single-line text `s` fits into `width_in` inches."""
    while size > smallest and text_width_in(s, size, bold) > width_in:
        size -= 0.5
    return size


def fill_in(s, width_in, size=9.0, bold=False):
    return "\n".join(fit_lines(s, width_in, size, bold))


def wrap_text(s, width, initial_indent="", subsequent_indent="", **kw):
    """textwrap.wrap() that also understands text without spaces (Chinese, Japanese): a wide character takes 2 columns and a line may be broken between them."""
    if not has_wide(s):
        return textwrap.wrap(s, width, initial_indent=initial_indent, subsequent_indent=subsequent_indent, **kw)
    lines = []
    for k, para in enumerate(s.split("\n")):
        lines.extend(_wrap_wide_line(para, width, initial_indent if not lines else subsequent_indent, subsequent_indent))
    return lines


def fill_text(s, width, **kw):
    return "\n".join(wrap_text(s, width, **kw))


# ------------------------------------------------------------------ flags and fonts
def flag_path(code):
    return ASSETS / "flags" / ("%s.png" % _BY_CODE[code].flag)


_fonts_done = False


def setup_fonts():
    """Sets the matplotlib font (graphs and PDF): DejaVu Sans for the Latin and Cyrillic scripts, for Chinese and Japanese the bundled font in addition.
    It is embedded as TrueType (pdf.fonttype 42), so the text in the PDF stays searchable and copyable."""
    global _fonts_done
    if _fonts_done:
        return
    _fonts_done = True
    try:
        import matplotlib
        from matplotlib import font_manager as fm
        matplotlib.rcParams["pdf.fonttype"] = 42
        fam = ["DejaVu Sans"]
        if info.font:
            d = ASSETS / "fonts"
            name = {"ja": "VSA Sans JP", "zh": "VSA Sans SC"}[info.font]
            for f in sorted(d.glob("%s-*.ttf" % name.replace(" ", "-"))):
                try:
                    fm.fontManager.addfont(str(f))
                except Exception:
                    pass
            fam.append(name)
        matplotlib.rcParams["font.family"] = fam
        matplotlib.rcParams["axes.unicode_minus"] = True
    except Exception:
        pass


# ------------------------------------------------------------------ window size
_UI_W = {"de": 1.14, "fr": 1.10, "hu": 1.10, "uk": 1.10, "es": 1.08, "pl": 1.08, "bg": 1.08, "it": 1.06, "hr": 1.04, "sl": 1.04}


def fit_geometry(win, w, h):
    """Sets the window size: the width is slightly enlarged according to the language (German and others have longer texts), but never exceeds the screen."""
    sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
    w2 = min(int(w * _UI_W.get(lang, 1.0)), max(600, sw - 60))
    win.geometry("%dx%d" % (w2, min(h, max(400, sh - 90))))


# ------------------------------------------------------------------ changing the language
def save_lang(code):
    if code not in _BY_CODE:
        raise ValueError(code)
    p = _config_file()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"lang": code}, ensure_ascii=False), encoding="utf-8")


def restart_command():
    """The command with which the program was started (for restarting after a change of the language)."""
    oa = getattr(sys, "orig_argv", None)
    if oa:
        return list(oa)
    return [sys.executable] + list(sys.argv)
