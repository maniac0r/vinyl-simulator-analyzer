#!/usr/bin/env python3
"""The local server of the 3D turntable simulation (only the Python standard library, Mac / Windows / Linux).

    python3 server.py                  starts the server and opens the browser
    python3 server.py --no-browser --port 8642
    python3 server.py --no-browser --host 0.0.0.0     (server / Docker, see DOCKER.md)

By default it listens only on 127.0.0.1. Environment variables for a server behind a reverse proxy:
VSA3D_HOST (the address it listens on), VSA3D_ALLOWED_HOSTS (further allowed names in the Host header, separated by commas,
* = any). The app has no login - access from outside has to be protected in the proxy.

The calibrator data (~/.vinyl-setup-analyzer, or the variable VSA_CONFIG_DIR) are only READ.
The component models: the models/ folder next to this file (+ optionally a folder in the variable VSA3D_MODELS).

Shared user models (optional): if the variable VSA3D_USER_MODELS is set (a writable folder), a user can "publish" a model
in the app - it is stored there as <category>/<id>.json and everybody sees it. The server runs nothing, a model is only
JSON; it checks the shape, the size and the quotas. Ownership without logging in: when publishing, the browser gets a random token (the server
keeps only its hash) and only with it can a model be changed or removed. VSA3D_TRUST_FORWARDED_HOST=1 (optional) = when checking the origin of a write use X-Forwarded-Host instead of Host (a proxy that changes Host). VSA3D_PUBLISH_PASSWORD (optional) = a password for publishing a new
model. The built-in models and the models from VSA3D_MODELS always take precedence and a shared model cannot replace them.
"""
import argparse
import hashlib
import hmac
import json
import mimetypes
import os
import re
import secrets
import signal
import sys
import tempfile
import threading
import time
import webbrowser
from urllib.parse import urlparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WEB = ROOT / "web"
VERSION = "0.18.3"
CATEGORIES = ("turntable", "tonearm", "headshell", "cartridge", "accessory", "setup")


LOCAL_HOSTS = ("127.0.0.1", "localhost", "[::1]")


def allowed_hosts():
    extra = os.environ.get("VSA3D_ALLOWED_HOSTS", "")
    return set(LOCAL_HOSTS) | {h.strip().lower().rstrip(".") for h in extra.split(",") if h.strip()}


def public_host(headers) -> str:
    """The Host under which the browser sees the app (to compare with Origin on a write). By default the Host header. If
    VSA3D_TRUST_FORWARDED_HOST=1 is set (a proxy that changes Host - e.g. Apache without ProxyPreserveHost), the first name from X-Forwarded-Host is used."""
    host = (headers.get("Host") or "").strip().lower()
    if os.environ.get("VSA3D_TRUST_FORWARDED_HOST", "").strip().lower() in ("1", "true", "yes", "on"):
        fwd = (headers.get("X-Forwarded-Host") or "").split(",")[0].strip().lower()
        if fwd:
            return fwd
    return host


def host_name(header: str) -> str:
    """The name from the Host header without the port (also for [IPv6]:port)."""
    h = (header or "").strip().lower()
    if h.startswith("["):
        return h.split("]", 1)[0] + "]"
    return h.split(":", 1)[0].rstrip(".")


def config_dir() -> Path:
    return Path(os.environ.get("VSA_CONFIG_DIR") or (Path.home() / ".vinyl-setup-analyzer"))


def model_dirs():
    dirs = [ROOT / "models"]
    extra = os.environ.get("VSA3D_MODELS")
    if extra:
        dirs.append(Path(extra))
    return dirs


# ---------------------------------------------------------------- shared user models
SHARE_FORMAT = "vsa3d-model/1"
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
PATH_RE = re.compile(r"^/api/user-models/([a-z]+)/([a-z0-9][a-z0-9-]{0,63})$")
SLOT_CATEGORY = {"turntable": "turntable", "tonearm": "tonearm", "headshell": "headshell", "cartridge": "cartridge",
                 "psu": "accessory", "socket": "accessory"}
PART_TYPES = {"box", "cylinder", "sphere", "torus", "lathe", "ring", "extrude", "tube", "knurl", "screw", "belt", "wall",
              "scallop", "frustum", "mesh", "dots", "text"}
MAX_MODEL_BYTES = 3_000_000          # identical to the validator limit in the browser (web/js/modelcheck.js)
MAX_SHARED = 300                     # the number of shared models
MAX_SHARED_BYTES = 150_000_000       # the sum of the sizes
MAX_PARTS, MAX_VERTS, MAX_FACES, MAX_NODES, MAX_DEPTH, MAX_STR, MAX_ABS = 4000, 30000, 60000, 600_000, 40, 20000, 1e6
_share_lock = threading.Lock()


def user_dir():
    p = os.environ.get("VSA3D_USER_MODELS")
    return Path(p) if p else None


def share_status():
    """Whether models can be published (the folder is set and writable) and with what limits - it is sent to the browser."""
    d = user_dir()
    st = {"enabled": False, "reason": "", "passwordRequired": bool(os.environ.get("VSA3D_PUBLISH_PASSWORD")),
          "maxBytes": MAX_MODEL_BYTES, "maxModels": MAX_SHARED}
    if d is None:
        st["reason"] = "the variable VSA3D_USER_MODELS is not set on the server"
        return st
    try:
        d.mkdir(parents=True, exist_ok=True)
        if not os.access(d, os.W_OK | os.X_OK):
            raise PermissionError("the folder %s is not writable for the process user (uid %s)" % (d, getattr(os, "getuid", lambda: "?")()))
        st["enabled"] = True
    except OSError as e:
        st["reason"] = str(e)
    return st


def _walk_check(obj, problems):
    """An iterative check of the whole tree: the depth, the node count, finite numbers, the text length."""
    stack, nodes = [(obj, 1)], 0
    while stack:
        o, depth = stack.pop()
        nodes += 1
        if nodes > MAX_NODES:
            problems.append("the model is too large (more than %d values)" % MAX_NODES)
            return
        if depth > MAX_DEPTH:
            problems.append("nesting too deep (max %d levels)" % MAX_DEPTH)
            return
        if isinstance(o, bool) or o is None:
            continue
        if isinstance(o, (int, float)):
            if o != o or abs(o) > MAX_ABS:
                problems.append("a number out of range (±%g)" % MAX_ABS)
                return
        elif isinstance(o, str):
            if len(o) > MAX_STR:
                problems.append("a text too long (max %d characters)" % MAX_STR)
                return
        elif isinstance(o, list):
            stack.extend((v, depth + 1) for v in o)
        elif isinstance(o, dict):
            stack.extend((v, depth + 1) for v in o.values())
        else:
            problems.append("an unsupported value type")
            return


def clean_model(raw):
    """A copy of a model without the fields starting with '_' and without the calibrator flags (a foreign model must not take over the calibrator data)."""
    m = {k: v for k, v in raw.items() if not str(k).startswith("_")}
    m.pop("calibrator", None)
    m.pop("default", None)
    if m.get("category") == "setup":
        m["calibrator"] = False
        m["default"] = False
    return m


def check_model_light(m):
    """A light check on the server (the full check is done by the browser): the shape, id, part types, ranges, limits. It returns a list of errors."""
    p = []
    if not isinstance(m, dict):
        return ["the model must be a JSON object"]
    if m.get("format") != SHARE_FORMAT:
        p.append("format must be %r" % SHARE_FORMAT)
    cat = m.get("category")
    if cat not in CATEGORIES:
        p.append("invalid category (valid: %s)" % ", ".join(CATEGORIES))
    mid = m.get("id")
    if not isinstance(mid, str) or not ID_RE.match(mid):
        p.append("id may contain only lowercase letters without diacritics, digits and '-' (max 64 characters, must not start with a hyphen)")
    name = m.get("name")
    if not isinstance(name, str) or not name.strip() or len(name) > 160:
        p.append("the name is missing (name, max 160 characters)")
    if cat == "accessory" and m.get("role") not in ("psu", "socket", "platform"):
        p.append("an accessory needs the role psu, socket or platform")
    if cat == "setup":
        slots = m.get("slots")
        if not isinstance(slots, dict) or not slots:
            p.append("a setup needs slots")
        else:
            for k, v in slots.items():
                if k not in SLOT_CATEGORY or not isinstance(v, str):
                    p.append("invalid slot %r" % k)
    else:
        groups = m.get("groups")
        if groups is not None and not isinstance(groups, dict):
            p.append("groups must be an object")
        elif isinstance(groups, dict):
            parts = 0
            for gname, lst in groups.items():
                if not isinstance(lst, list):
                    p.append("groups.%s must be an array of parts" % gname)
                    continue
                parts += len(lst)
                for i, part in enumerate(lst):
                    if not isinstance(part, dict) or part.get("type") not in PART_TYPES:
                        p.append("groups.%s[%d]: unknown part type" % (gname, i))
                        if len(p) > 20:
                            return p
                        continue
                    if part["type"] == "mesh":
                        v, f = part.get("v"), part.get("f")
                        if not isinstance(v, list) or not isinstance(f, list) or len(v) > MAX_VERTS or len(f) > MAX_FACES:
                            p.append("groups.%s[%d]: the mesh has too many vertices or triangles" % (gname, i))
            if parts > MAX_PARTS:
                p.append("too many parts (%d, max %d)" % (parts, MAX_PARTS))
        if m.get("physics") is not None and not isinstance(m.get("physics"), dict):
            p.append("physics must be an object")
    if not p:
        _walk_check(m, p)
    return p


def _model_path(cat, mid):
    d = user_dir()
    return d / cat / (mid + ".json"), d / cat / (mid + ".meta")


def load_user_models():
    """The shared models from the folder VSA3D_USER_MODELS (<category>/<id>.json). A faulty or foreign file is skipped."""
    d = user_dir()
    models, errors = [], []
    if d is None or not d.is_dir():
        return models, errors
    for cat in CATEGORIES:
        for p in sorted((d / cat).glob("*.json")) if (d / cat).is_dir() else []:
            try:
                m = json.loads(p.read_text(encoding="utf-8"))
                bad = check_model_light(m)
                if bad or m.get("category") != cat or m.get("id") != p.stem:
                    raise ValueError(bad[0] if bad else "the category or id does not match the file name")
                m = clean_model(m)
                m["_shared"] = True
                m["_added"] = int(p.stat().st_mtime * 1000)
                m["_file"] = "%s/%s" % (cat, p.name)
                models.append(m)
            except Exception as e:
                errors.append("shared %s/%s: %s" % (cat, p.name, e))
    return models, errors


def _atomic_write(path: Path, data: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp-")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o644)
        os.replace(tmp, str(path))
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _read_meta(cat, mid):
    try:
        return json.loads(_model_path(cat, mid)[1].read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def builtin_keys():
    """The models that a shared model must not replace (the built-in ones and those from VSA3D_MODELS)."""
    keys = set()
    for base in model_dirs():
        if not base.is_dir():
            continue
        for p in base.rglob("*.json"):
            try:
                m = json.loads(p.read_text(encoding="utf-8-sig"))
                keys.add((m.get("category"), m.get("id")))
            except Exception:
                pass
    return keys


def shared_stats():
    d = user_dir()
    n = total = 0
    for cat in CATEGORIES:
        for p in ((d / cat).glob("*.json") if d and (d / cat).is_dir() else []):
            n += 1
            total += p.stat().st_size
    return n, total


def shared_setups_using(cat, mid):
    """The ids of the shared setups that use the given component (removing it would break them)."""
    out = []
    d = user_dir()
    for p in ((d / "setup").glob("*.json") if d and (d / "setup").is_dir() else []):
        try:
            slots = json.loads(p.read_text(encoding="utf-8")).get("slots") or {}
        except (OSError, ValueError):
            continue
        if any(SLOT_CATEGORY.get(k) == cat and v == mid for k, v in slots.items()):
            out.append(p.stem)
    return out


def load_models():
    """All *.json models; a later folder overwrites a model with the same id (the shared models have the lowest precedence).
    A faulty file is reported, the others are loaded."""
    models, errors = {}, []
    shared, shared_errors = load_user_models()
    errors.extend(shared_errors)
    for m in shared:
        models[(m["category"], m["id"])] = m
    for base in model_dirs():
        if not base.is_dir():
            continue
        for p in sorted(base.rglob("*.json")):
            try:
                m = json.loads(p.read_text(encoding="utf-8-sig"))
                if not str(m.get("format", "")).startswith("vsa3d-model/"):
                    raise ValueError("the 'format' field is missing or different (vsa3d-model/1 is expected)")
                if m.get("category") not in CATEGORIES or not m.get("id") or not m.get("name"):
                    raise ValueError("'category', 'id' or 'name' is missing")
                m["_file"] = p.name
                models[(m["category"], m["id"])] = m
            except Exception as e:  # a faulty model must not crash the app
                errors.append("%s: %s" % (p.name, e))
    return {"models": list(models.values()), "errors": errors, "dirs": [str(d) for d in model_dirs()], "publish": share_status()}


def _read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default
    except Exception as e:
        print("Cannot read %s: %s" % (path, e), file=sys.stderr)
        return default


def load_history():
    d = config_dir()
    recs = _read_json(d / "history.json", [])
    out = []
    if isinstance(recs, list):
        for r in recs:
            if not isinstance(r, dict) or r.get("excluded"):
                continue
            f = str(r.get("file", "")).replace("\\", "/")
            out.append({
                "ts": r.get("ts", ""), "lp": r.get("lp", ""), "track": r.get("track", ""),
                "file": "/".join(f.split("/")[-2:]), "note": r.get("note", ""), "side": r.get("side", ""),
                "key": r.get("key", {}), "stretch": r.get("stretch", 1.0), "geom": r.get("geom") or None,
            })
    try:
        found = (d / "history.json").is_file()
    except OSError:
        found = False
    return {"records": out, "setup": _read_json(d / "setup.json", None), "dir": str(d), "found": found}


class Handler(SimpleHTTPRequestHandler):
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".js": "text/javascript", ".mjs": "text/javascript",
                      ".css": "text/css", ".json": "application/json", ".html": "text/html; charset=utf-8",
                      ".webmanifest": "application/manifest+json", ".ico": "image/x-icon", ".md": "text/markdown; charset=utf-8"}

    def _json(self, obj, code=200):
        # NaN is not valid JSON - it can occur in the history
        def clean(o):
            if isinstance(o, float) and (o != o or o in (float("inf"), float("-inf"))):
                return None
            if isinstance(o, dict):
                return {k: clean(v) for k, v in o.items()}
            if isinstance(o, list):
                return [clean(v) for v in o]
            return o
        data = json.dumps(clean(obj), ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _host_ok(self):
        # only requests for the own computer or for an explicitly allowed name (protection against DNS rebinding)
        ok = allowed_hosts()
        host = host_name(self.headers.get("Host"))
        if "*" in ok or host in ok:
            return True
        print("Request rejected for Host %r - if this is your server name, add it to VSA3D_ALLOWED_HOSTS" % host, file=sys.stderr, flush=True)
        self.send_error(403)
        return False

    # ------------------------------------------------------------ writing shared models
    def _client(self):
        return self.headers.get("X-Forwarded-For", "").split(",")[0].strip() or self.client_address[0]

    def _fail(self, code, error, msg, **extra):
        self._json({"ok": False, "error": error, "message": msg, **extra}, code)

    def _write_guard(self):
        """The common write checks. It returns True if it can continue (otherwise the response has already been sent)."""
        if not self._host_ok():
            return False
        # protection against a write from a foreign page (CSRF): a custom header triggers a preflight, which the server never allows,
        # and a request with a foreign Origin is rejected
        origin = self.headers.get("Origin")
        pub = public_host(self.headers)
        if origin and urlparse(origin).netloc.lower() != pub:
            print("Write rejected: Origin %r ≠ Host %r%s - the proxy must forward the original Host (nginx: proxy_set_header Host $http_host; "
                  "Apache: ProxyPreserveHost On) or set VSA3D_TRUST_FORWARDED_HOST=1" % (
                      origin, pub, " (from X-Forwarded-Host)" if pub != (self.headers.get("Host") or "").strip().lower() else ""), file=sys.stderr, flush=True)
            self._fail(403, "origin", "The request from a foreign page was rejected (Origin %s ≠ Host %s). If there is a proxy in front of the app, it must forward the original Host "
                       "(Apache: ProxyPreserveHost On) or the administrator sets VSA3D_TRUST_FORWARDED_HOST=1." % (origin, pub))
            return False
        if self.headers.get("X-VSA3D") != "1":
            self._fail(403, "header", "The header X-VSA3D: 1 is missing.")
            return False
        st = share_status()
        if not st["enabled"]:
            self._fail(403, "disabled", "Publishing models is not enabled on this server: " + st["reason"])
            return False
        return True

    def _read_model_body(self):
        """Reads the request body {"model": {...}}; on an error it sends a response and returns None."""
        if not (self.headers.get("Content-Type") or "").lower().startswith("application/json"):
            self._fail(415, "type", "The body must be application/json.")
            return None
        try:
            n = int(self.headers.get("Content-Length") or "")
        except ValueError:
            self._fail(411, "length", "Content-Length is missing.")
            return None
        if n < 0 or n > MAX_MODEL_BYTES + 4096:
            self._fail(413, "size", "The model is too large (max %.1f MB)." % (MAX_MODEL_BYTES / 1e6))
            return None
        raw = self.rfile.read(n)

        def bad_const(c):
            raise ValueError("invalid value " + c)
        try:
            body = json.loads(raw.decode("utf-8"), parse_constant=bad_const)
        except (ValueError, RecursionError) as e:
            self._fail(400, "json", "The body is not valid JSON: %s" % e)
            return None
        if not isinstance(body, dict) or not isinstance(body.get("model"), dict):
            self._fail(400, "json", 'Expected {"model": {...}}.')
            return None
        return clean_model(body["model"])

    def _check_publishable(self, m, replacing=False):
        """The model checks before a write. It returns True or sends a response and returns False."""
        problems = check_model_light(m)
        if problems:
            self._fail(422, "invalid", "The model is not valid.", problems=problems[:30])
            return False
        key = (m["category"], m["id"])
        if key in builtin_keys():
            self._fail(409, "builtin_id", "The id %s/%s belongs to a built-in model - choose another." % key)
            return False
        if m["category"] == "setup":
            have = builtin_keys() | {(x["category"], x["id"]) for x in load_user_models()[0]}
            missing = ["%s/%s" % (SLOT_CATEGORY[k], v) for k, v in m["slots"].items() if v != "none" and (SLOT_CATEGORY[k], v) not in have]
            if missing:
                self._fail(422, "missing", "The setup refers to models that are not on the server: %s. Publish them first." % ", ".join(missing), missing=missing)
                return False
        return True

    def _owner_ok(self, cat, mid):
        token = self.headers.get("X-Owner-Token") or ""
        meta = _read_meta(cat, mid)
        if not (meta and token and hmac.compare_digest(str(meta.get("owner", "")), _hash_token(token))):
            self._fail(403, "owner", "This model is not yours (the owner token is missing or does not match). It can be removed by the server administrator.")
            return False
        return True

    def _store(self, m, owner_hash, created):
        mp, metap = _model_path(m["category"], m["id"])
        data = json.dumps(m, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(data) > MAX_MODEL_BYTES:
            raise ValueError("size")
        _atomic_write(mp, data)
        now = int(time.time() * 1000)
        _atomic_write(metap, json.dumps({"owner": owner_hash, "created": created or now, "updated": now}).encode("utf-8"))
        return now, len(data)

    def do_POST(self):
        if urlparse(self.path).path != "/api/user-models":
            return self.send_error(404)
        if not self._write_guard():
            return
        pw = os.environ.get("VSA3D_PUBLISH_PASSWORD")
        if pw and not hmac.compare_digest(pw.encode("utf-8"), (self.headers.get("X-Publish-Password") or "").encode("utf-8")):
            return self._fail(401, "password", "The password for publishing models is missing or does not match.")
        m = self._read_model_body()
        if m is None:
            return
        with _share_lock:
            if not self._check_publishable(m):
                return
            if _model_path(m["category"], m["id"])[0].exists():
                return self._fail(409, "exists", "The model %s/%s is already published on the server. Only its author can change it (the token in his browser), or choose another id." % (m["category"], m["id"]))
            n, total = shared_stats()
            if n >= MAX_SHARED or total > MAX_SHARED_BYTES:
                return self._fail(507, "quota", "The shared model storage is full (%d models, %.0f MB)." % (n, total / 1e6))
            token = secrets.token_hex(16)
            try:
                added, size = self._store(m, _hash_token(token), None)
            except (OSError, ValueError) as e:
                return self._fail(500, "write", "The model could not be saved: %s" % e)
        print("Published model %s/%s (%d B) from %s" % (m["category"], m["id"], size, self._client()), file=sys.stderr, flush=True)
        self._json({"ok": True, "key": "%s/%s" % (m["category"], m["id"]), "token": token, "added": added}, 201)

    def _item_path(self):
        mt = PATH_RE.match(urlparse(self.path).path)
        if not mt or mt.group(1) not in CATEGORIES:
            self.send_error(404)
            return None
        return mt.group(1), mt.group(2)

    def do_PUT(self):
        item = self._item_path()
        if item is None or not self._write_guard():
            return
        cat, mid = item
        m = self._read_model_body()
        if m is None:
            return
        if (m.get("category"), m.get("id")) != (cat, mid):
            return self._fail(400, "mismatch", "The category and id in the model must match the address.")
        with _share_lock:
            if not _model_path(cat, mid)[0].exists():
                return self._fail(404, "missing", "The model is not on the server.")
            if not self._owner_ok(cat, mid) or not self._check_publishable(m, replacing=True):
                return
            meta = _read_meta(cat, mid) or {}
            try:
                added, size = self._store(m, meta.get("owner"), meta.get("created"))
            except (OSError, ValueError) as e:
                return self._fail(500, "write", "The model could not be saved: %s" % e)
        print("Updated model %s/%s (%d B) from %s" % (cat, mid, size, self._client()), file=sys.stderr, flush=True)
        self._json({"ok": True, "key": "%s/%s" % (cat, mid), "added": added})

    def do_DELETE(self):
        item = self._item_path()
        if item is None or not self._write_guard():
            return
        cat, mid = item
        with _share_lock:
            mp, metap = _model_path(cat, mid)
            if not mp.exists():
                return self._fail(404, "missing", "The model is not on the server.")
            if not self._owner_ok(cat, mid):
                return
            used = shared_setups_using(cat, mid)
            if used:
                return self._fail(409, "in_use", "The model is used by shared setups: %s. Remove them first." % ", ".join(used), by=used)
            try:
                mp.unlink()
                metap.unlink()
            except FileNotFoundError:
                pass
            except OSError as e:
                return self._fail(500, "write", "The model could not be removed: %s" % e)
        print("Removed model %s/%s from %s" % (cat, mid, self._client()), file=sys.stderr, flush=True)
        self._json({"ok": True})

    def list_directory(self, path):          # directory contents are not listed
        self.send_error(404)
        return None

    def do_HEAD(self):
        if self._host_ok():
            super().do_HEAD()

    def do_GET(self):
        if not self._host_ok():
            return
        path = self.path.split("?", 1)[0]
        if path == "/api/models":
            return self._json(load_models())
        if path == "/api/history":
            return self._json(load_history())
        if path == "/api/version":
            return self._json({"version": VERSION})
        return super().do_GET()

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, fmt, *args):
        if os.environ.get("VSA3D_DEBUG"):
            super().log_message(fmt, *args)


def make_server(port: int, host: str = "127.0.0.1"):
    mimetypes.add_type("text/javascript", ".js")
    handler = partial(Handler, directory=str(WEB))
    last = None
    # on a server (an address other than localhost) the port is not changed silently - it must match the proxy setting
    ports = [port] if port == 0 or host != "127.0.0.1" else range(port, port + 20)
    for p in ports:
        try:
            return ThreadingHTTPServer((host, p), handler)
        except OSError as e:
            last = e
    raise last


def main(argv=None):
    ap = argparse.ArgumentParser(description="3D turntable simulation")
    ap.add_argument("--port", type=int, default=8642)
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--host", default=os.environ.get("VSA3D_HOST") or "127.0.0.1", help="the address the server listens on")
    a = ap.parse_args(argv)
    srv = make_server(a.port, a.host)
    url = "http://127.0.0.1:%d/" % srv.server_address[1]
    print("3D turntable simulation %s is running at %s  (stop: Ctrl+C)" % (VERSION, url), flush=True)
    hist, models = load_history(), load_models()
    print("Measurements: %s - %s" % (hist["dir"], "%d records" % len(hist["records"]) if hist["found"] else "history.json was not found"), flush=True)
    print("Models: %d (%s)%s" % (len(models["models"]), ", ".join(models["dirs"]), "".join("\n  faulty model " + e for e in models["errors"])), flush=True)
    st = share_status()
    if st["enabled"]:
        print("Shared models: enabled in %s (%d models)%s" % (user_dir(), shared_stats()[0], ", a password is required to publish" if st["passwordRequired"] else ""), flush=True)
    elif os.environ.get("VSA3D_USER_MODELS"):
        print("Shared models: DISABLED - %s" % st["reason"], flush=True)
    if a.host != "127.0.0.1":
        print("Listening on %s:%d, allowed names: %s" % (a.host, srv.server_address[1], ", ".join(sorted(allowed_hosts()))), flush=True)
    if threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))      # docker stop: exit immediately
    if not a.no_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
