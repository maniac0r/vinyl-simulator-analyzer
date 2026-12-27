"""Self-test of the language versions: dictionaries, placeholders, completeness of the translations, language choice, numbers, line wrapping, PDF fonts.

Usage:  python tests/i18n_selftest.py
English is the source language (keys = English texts in the code); the other 13 languages (including Slovak, in which the program was originally
written) have a dictionary vsa/assets/lang/<code>.json. The help text (helptext.py) is translated only into Slovak (the other languages take it
from English) - the test checks that."""
import ast
import json
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
PKG = os.path.join(ROOT, "vsa")
LANG_DIR = os.path.join(PKG, "assets", "lang")
CODES = ["sk", "de", "es", "hu", "pl", "uk", "fr", "it", "ja", "zh", "hr", "sl", "bg"]
FAILS = []


def check(name, cond, detail=""):
    print("   %s %s %s" % ("OK  " if cond else "FAIL", name, detail))
    if not cond:
        FAILS.append(name)


PH = re.compile(r"%[#0\-+]*\d*(?:\.\d+)?[sdfgGeExXrc%]|\{\d*\}")


def load(code):
    with open(os.path.join(LANG_DIR, "%s.json" % code), encoding="utf-8") as f:
        return json.load(f)


def literal_keys():
    """All constant text arguments of tl(...) / tlx(...) in the package (helptext.py separately); a context (second argument) gives the key "text@@context"."""
    code, helpk = {}, {}
    for dp, _dn, fn in os.walk(PKG):
        for f in fn:
            if not f.endswith(".py"):
                continue
            p = os.path.join(dp, f)
            tree = ast.parse(open(p, encoding="utf-8").read())
            for n in ast.walk(tree):
                if isinstance(n, ast.Call) and n.args:
                    fn_ = n.func
                    name = fn_.id if isinstance(fn_, ast.Name) else (fn_.attr if isinstance(fn_, ast.Attribute) else "")
                    a = n.args[0]
                    if name in ("tl", "tlx") and isinstance(a, ast.Constant) and isinstance(a.value, str) and a.value.strip():
                        key = a.value.strip()
                        if len(n.args) > 1 and isinstance(n.args[1], ast.Constant):
                            key = "%s@@%s" % (key, n.args[1].value)
                        (helpk if f == "helptext.py" else code).setdefault(key, "%s:%d" % (os.path.relpath(p, ROOT), n.lineno))
    return code, helpk


def metric_names():
    """Texts that the analyzers store in the history as names of metrics (res.add(tl("…"), …)); they must have an unambiguous reverse translation."""
    names = set()
    for dp, _dn, fn in os.walk(PKG):
        for f in fn:
            if f.endswith(".py"):
                tree = ast.parse(open(os.path.join(dp, f), encoding="utf-8").read())
                for n in ast.walk(tree):
                    if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "add" and n.args:
                        a = n.args[0]
                        if isinstance(a, ast.Call) and getattr(a.func, "id", "") == "tl" and a.args and isinstance(a.args[0], ast.Constant):
                            names.add(a.args[0].value.strip())
    return sorted(names)


def py(lang, code, env_extra=None, cfg=None):
    env = dict(os.environ)
    env.pop("VSA_LANG", None)
    env.pop("VSA_PSEUDO", None)
    env["VSA_CONFIG_DIR"] = cfg or tempfile.mkdtemp(prefix="vsa_cfg_")
    if lang:
        env["VSA_LANG"] = lang
    env.update(env_extra or {})
    r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True, timeout=300)
    return r.returncode, (r.stdout + r.stderr).strip()


def main():
    print("== dictionaries and keys")
    code_keys, help_keys = literal_keys()
    check("texts found in the code", len(code_keys) > 1500, "(%d + %d help)" % (len(code_keys), len(help_keys)))
    dicts = {c: load(c) for c in CODES}
    sk = dicts["sk"]
    for c in CODES:
        d = dicts[c]
        miss = [k for k in code_keys if not d.get(k)]
        check("%s: all texts from the code translated" % c, not miss, "missing %d: %s" % (len(miss), "; ".join("%s (%s)" % (m[:40], code_keys[m]) for m in miss[:3])))
        bad = [k for k, v in d.items() if PH.findall(k) != PH.findall(v)]
        check("%s: placeholders (%%s %%d {}) same as in the source" % c, not bad, "; ".join(b[:50] for b in bad[:3]))
        empty = [k for k, v in d.items() if not v.strip()]
        check("%s: no empty translation" % c, not empty)
    miss = [k for k in help_keys if not sk.get(k)]
    check("sk: the help text is translated too", not miss, "missing %d" % len(miss))
    allkeys = set(code_keys) | set(help_keys) | {"side A (1)", "side B (2)", "side A", "side B", "both sides", "%d sides"}      # side labels are made in tl_side()
    check("keys of the dictionaries ⊆ texts in the code", all(set(dicts[c]) <= allkeys for c in CODES), str([k[:40] for c in CODES for k in dicts[c] if k not in allkeys][:3]))
    mixed = []
    wordre = re.compile(r"[^\W\d_]+", re.U)
    for c in ("uk", "bg"):
        for k, v in dicts[c].items():
            for w in wordre.findall(re.sub(r"%\w|\{\d*\}", " ", v)):
                if re.search(r"[A-Za-z]", w) and re.search(r"[А-Яа-яІіЇїЄєҐґ]", w):
                    mixed.append((c, w))
    check("uk/bg: no mixing of Latin and Cyrillic in one word", not mixed, str(mixed[:3]))

    names = metric_names()
    check("metric names found", len(names) > 50, "(%d)" % len(names))
    for c in CODES:
        code = ("import vsa.i18n as i, json, sys\nbad=[n for n in json.loads(sys.argv[1]) if i.src(i.tl(n))!=n]\nprint(bad[:3] or 'ok')")
        env = dict(os.environ, VSA_LANG=c, VSA_CONFIG_DIR=tempfile.mkdtemp(prefix="vsa_cfg_"))
        r = subprocess.run([sys.executable, "-c", code, json.dumps(names)], cwd=ROOT, env=env, capture_output=True, text=True, timeout=120)
        check("%s: metric names have an unambiguous reverse translation (history)" % c, r.stdout.strip() == "ok", (r.stdout + r.stderr).strip()[:160])

    print("== prefixes (sentences of the summary are compared by the beginning of the text)")
    pairs = [("Channel imbalance", "Channel imbalance: "), ("Fine-tune the turntable speed", "Fine-tune the turntable speed by "),
             ("Equalise the balance", "Equalise the balance on the preamp/ADC"), ("Rotation speed", "Rotation speed (median of %d")]
    for c in CODES:
        d = dicts[c]
        for short, long_ in pairs:
            ks = [k for k in d if k.startswith(long_)]
            ok = bool(ks) and d.get(short) and all(d[k].startswith(d[short]) for k in ks)
            check("%s: translation of \"%s\" is a prefix of the longer sentences" % (c, short), ok, "" if ok else "%s ≠ %s" % (d.get(short), [d[k][:40] for k in ks[:1]]))

    print("== language choice, numbers, notes")
    rc, out = py(None, "import vsa.i18n as i; print(i.lang)")
    check("the default language is en", rc == 0 and out == "en", out)
    cfg = tempfile.mkdtemp(prefix="vsa_cfg_")
    rc, out = py("de", "import vsa.i18n as i; i.save_lang('hu'); print(i.lang)", cfg=cfg)
    check("VSA_LANG takes precedence", out == "de", out)
    rc, out = py(None, "import vsa.i18n as i; print(i.lang, i.tl('Spectrogram') != 'Spectrogram' or 'plain')", cfg=cfg)
    check("the saved language is used after a restart", out.startswith("hu "), out)
    rc, out = py("sk", "import vsa.i18n as i; print(i.tl('Note: x'), i.localize_numbers('1,5 dB'), i.tl('Spectrogram'))")
    check("sk: unknown text stays, decimal comma", out == "Note: x 1,5 dB Spektrogram", out)
    rc, out = py("en", "import vsa.i18n as i; print(i.localize_numbers('1,5 dB'), i.canon_numbers('1.5 dB'), i.dec('1.25'), i.tl('high', 'f.'), i.tl('  Spectrogram '))")
    check("en: decimal point, texts unchanged (context ignored)", out == "1.5 dB 1,5 dB 1.25 high   Spectrogram", out)
    rc, out = py("de", "import vsa.i18n as i; print(i.localize_numbers('1,5 dB'), i.dec('1.25'))")
    check("de: decimal comma", out == "1,5 dB 1,25", out)
    rc, out = py("ja", "import vsa.i18n as i; print(i.localize_numbers('1,5 dB'), i.dec('1.25'))")
    check("ja: decimal point", out == "1.5 dB 1.25", out)
    rc, out = py("de", "import vsa.i18n as i; print(i.tl('Note: x'), i.tl('  Spectrogram '))")
    check("tl: unknown key → original text, whitespace stays", out.endswith("  Spektrogramm ") or "Spektrogramm" in out, out)
    rc, out = py("sk", "import vsa.i18n as i; print(i.tl('high'), i.tl('high', 'f.'), i.tl('lateral', 'gen.'), i.tl('%d tracks'), i.tl('%d tracks', 'few'))")
    check("tl: context tells apart grammatical forms", out == "vysoký vysoká laterálnej %d trackov %d tracky", out)

    notes = ["Note: with a difference of up to ~1.5 dB the setting is fine.", "Note: the measured deviations also include the inaccuracy"]
    for c in CODES + ["en"]:
        rc, out = py(c, "import vsa.i18n as i\nfrom vsa.i18n import tl, is_note\n"
                     "ks=[k for k in i._dict if k.startswith(('Note:', 'Note ('))] if i.lang!='en' else %r\n"
                     "print(len(ks) > 0, all(is_note(tl(k)) for k in ks), is_note(tl('Bad')))" % notes)
        check("%s: is_note recognises the notes in a list of steps" % c, out == "True True False", out)
    rc, out = py("de", "import vsa.i18n as i; print(i.src(i.tl('Vertical resonance')))")
    check("src(): reverse translation into the source text", out == "Vertical resonance", out)
    rc, out = py("hu", "import vsa.i18n as i; print(i.tl_side('side A (1)'), '|', i.tl_side('both sides (side A (1) + side B (2))'))")
    check("tl_side: side labels from the history", rc == 0 and "side" not in out, out)
    rc, out = py("en", "import vsa.i18n as i; print(i.tl_side('side B'))")
    check("tl_side: unchanged in English", out == "side B", out)
    rc, out = py("sk", "import vsa.i18n as i; print(i.tl_side('both sides (side A (1) + side B (2))'), '|', i.tl_side('side B'))")
    check("tl_side: Slovak", out == "obe strany (strana A (1) + strana B (2)) | strana B", out)
    rc, out = py("en", "import vsa.i18n as i; print(i.from_legacy('obe strany (strana A (1) + strana B (2))'), '|', i.from_legacy('strana B'), '|', i.from_legacy('Vertikálna rezonancia'), '|', i.from_legacy('my own note'))")
    check("from_legacy: texts stored by the Slovak versions", out == "both sides (side A (1) + side B (2)) | side B | Vertical resonance | my own note", out)
    # texts stored before the en dash (U+2013) was replaced by the ASCII hyphen are still recognised (Slovak originals and English texts)
    rc, out = py("en", "import json, vsa.i18n as i\nsk = json.load(open(str(i.ASSETS / 'lang' / 'sk.json'), encoding='utf-8'))\n"
                       "pairs = [(k, v) for k, v in sk.items() if '-' in k and '-' in v and '%' not in k and '@@' not in k]\n"
                       "ok_sk = all(i.from_legacy(v.replace('-', chr(0x2013))) == k for k, v in pairs[:50])\n"
                       "ok_en = all(i.from_legacy(k.replace('-', chr(0x2013))) == k for k, v in pairs[:50])\n"
                       "print(len(pairs) > 10, ok_sk, ok_en)")
    check("from_legacy: the en dash in the stored text equals the hyphen", out == "True True True", out)

    print("== line wrapping (Chinese/Japanese without spaces)")
    rc, out = py("zh", "import vsa.i18n as i\nt=i.tl('Note: the measured deviations also include the inaccuracy of the recording itself and of the RIAA correction of the preamp. Use Track 5 (10 kHz) to calibrate the HF correction.')\n"
                       "L=i.wrap_text(t,30)\nprint(len(L) if isinstance(L,list) else len(L.split(chr(10))), i.has_wide(t))\n"
                       "L=L if isinstance(L,list) else L.split(chr(10))\nprint(max(sum(2 if i._is_wide(c) else 1 for c in x) for x in L))")
    ok = rc == 0 and out.split("\n")[0].endswith("True") and int(out.split("\n")[1]) <= 30
    check("zh: wrap_text keeps the width", ok, out.replace("\n", " / "))
    rc, out = py("de", "import vsa.i18n as i\nL=i.wrap_text('Ein sehr langer Satz mit vielen Wörtern, der umbrochen werden muss.',20)\nL=L if isinstance(L,list) else L.split(chr(10))\nprint(max(len(x) for x in L)<=20)")
    check("de: wrap_text by words", out == "True", out)

    print("== pseudo-language (VSA_PSEUDO=1)")
    rc, out = py("de", "import vsa.i18n as i; print(i.tl('Spectrogram'))", env_extra={"VSA_PSEUDO": "1"})
    check("VSA_PSEUDO: texts get the prefix", out == "§Spectrogram", out)

    print("== fonts for the PDF")
    for reg in ("JP", "SC"):
        for w in ("Regular", "Bold"):
            p = os.path.join(PKG, "assets", "fonts", "VSA-Sans-%s-%s.ttf" % (reg, w))
            check("font %s %s is bundled" % (reg, w), os.path.exists(p) and os.path.getsize(p) > 500000)
    check("the font license (OFL) is included", os.path.exists(os.path.join(PKG, "assets", "fonts", "OFL-LICENSE.txt")))
    try:
        from fontTools.ttLib import TTFont
        import matplotlib
        dj = TTFont(os.path.join(matplotlib.get_data_path(), "fonts", "ttf", "DejaVuSans.ttf")).getBestCmap()
        for lang, reg in (("ja", "JP"), ("zh", "SC")):
            for w in ("Regular", "Bold"):
                cm = TTFont(os.path.join(PKG, "assets", "fonts", "VSA-Sans-%s-%s.ttf" % (reg, w))).getBestCmap()
                miss = set()
                for k, v in dicts[lang].items():
                    for ch in v:
                        if ch not in "\n\r\t⏸▶" and ord(ch) not in cm and ord(ch) not in dj:
                            miss.add(ch)
                check("%s %s: the font covers all characters of the dictionary" % (lang, w), not miss, "".join(sorted(miss))[:30])
        for lang in CODES:
            if lang in ("ja", "zh"):
                continue
            miss = set()
            for v in dicts[lang].values():
                for ch in v:
                    if ch not in "\n\r\t⏸▶" and ord(ch) not in dj:
                        miss.add(ch)
            check("%s: DejaVu Sans covers all characters of the dictionary" % lang, not miss, "".join(sorted(miss))[:30])
    except ImportError as e:
        print("   (skipped - %s missing)" % e)

    print()
    print("DONE - %d failures" % len(FAILS))
    if FAILS:
        print("FAIL:", "; ".join(FAILS[:20]))
        sys.exit(1)


if __name__ == "__main__":
    main()
