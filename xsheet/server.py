# -*- coding: utf-8 -*-
"""Local editor server (127.0.0.1 only).

  /                  the editor (editor/)
  /p/<path>          files of the open project
  GET  /api/project            project.json
  POST /api/project            save project.json (previous version kept in out/backups/)
  GET  /api/files?dir=assets   list media files under a project folder
  GET  /api/variants           templates (variants.json) + how many files each option is still missing
  POST /api/upload?path=...    raw body -> file inside the project (images / audio only)
  POST /api/analyze?path=...   voice line -> {dur, cues}
  POST /api/blinks             regenerate blink track -> list
  POST /api/build              recompute all dialogue cues (+ optional layout=1, blinks=1) -> project.json
  GET  /api/validate           check project.json files, references, timing -> {ok, errors, warnings}
  POST /api/render?fps=30      mix + render in the background;  GET /api/render -> progress

  vlog mode (live-action plate):
  GET  /api/plate-info          {fps, n, w, h, in, rate} of the background video (or {} )
  GET  /api/plate-frame?i=IDX&w=1280   one plate frame (JPEG) by source frame index
  POST /api/vlog/state          the editor's current (unsaved) project -> used by /api/layer and /api/frame
  GET  /api/layer?key=K&t=T&w=1280     one rendered layer (PNG with alpha): text:<id> | mask:<id> | shadow:<char>
  GET  /api/host?char=ID&t=T&w=1280   one layered host (xsheet/host.py) on a full transparent frame, PNG
  GET  /api/frame?t=T&w=1280    the exact Python frame (JPEG) — the editor's "exact preview"
  POST /api/track               run camera tracking (python -m xsheet track) -> summary
  POST /api/mask?mode=sky&id=skyline&region=0,610    make plate masks (python -m xsheet mask)"""
import copy, hashlib, io, json, math, os, re, shutil, threading, time, webbrowser
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, unquote

from . import project as prj

EDITOR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "editor")
MEDIA = {".png", ".jpg", ".jpeg", ".webp", ".wav", ".mp3", ".m4a", ".ogg", ".flac"}


class State:
    root = None
    job = {"running": False, "stage": "", "frame": 0, "total": 0, "file": None, "error": None}
    vlogP = None            # project as the editor currently has it (unsaved edits included)
    rev = ""                # hash of vlogP
    R = None; R_rev = None  # cached Renderer for that project
    layer_cache = {}        # (rev, t-key) -> {key: RGBA}
    lock = threading.Lock()


def vlog_renderer():
    """A Renderer for the editor's current project (rebuilt when the project changes)."""
    from .render import Renderer
    if State.R is not None and State.R_rev == State.rev:
        return State.R
    R = Renderer(State.root, P=State.vlogP)
    State.R, State.R_rev = R, State.rev; State.layer_cache = {}
    return R


def to_bytes(im, fmt, w=None):
    w = min(8192, max(1, int(w))) if w else im.width
    if im.width != w:
        from PIL import Image
        im = im.resize((w, max(1, round(im.height * w / im.width))), Image.BILINEAR)
    b = io.BytesIO()
    if fmt == "JPEG":
        im.convert("RGB").save(b, "JPEG", quality=88)
    else:
        im.save(b, "PNG", compress_level=1)
    return b.getvalue()


def inside(rel):
    """Resolve a project-relative path and refuse anything that escapes the project folder."""
    return prj.inside(State.root, unquote(rel).lstrip("/\\"))


def forget():
    """files or project.json changed on disk: the next preview starts from them"""
    with State.lock:
        State.R = None; State.layer_cache = {}


def run_job(fps, vertical=False):
    J = State.job
    J.update(running=True, stage="render", frame=0, total=0, file=None, error=None)
    try:
        from .render import render

        def prog(msg):
            m = re.match(r"frame (\d+)/(\d+)", msg)
            if m:
                J["frame"], J["total"] = int(m.group(1)), int(m.group(2))
                if J["frame"] >= J["total"]:
                    J["stage"] = "encode"
        mp4 = render(State.root, fps=fps, progress=prog, vertical=vertical)
        J["file"] = os.path.relpath(mp4, State.root).replace("\\", "/"); J["stage"] = "done"
    except Exception as e:
        J["error"] = f"{type(e).__name__}: {e}"; J["stage"] = "failed"
    finally:
        J["running"] = False


class H(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def translate_path(self, path):
        u = urlparse(path).path
        if u.startswith("/p/"):
            try:
                return inside(u[3:])
            except ValueError:
                return os.path.join(State.root, "__nope__")
        if u.startswith("/editor/"):          # also reachable at /editor/
            u = u[len("/editor"):]
        rel = unquote(u).lstrip("/") or "index.html"
        try:
            return prj.inside(EDITOR, rel)
        except ValueError:
            return os.path.join(EDITOR, "__nope__")

    def _json(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code); self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def _bin(self, data, ctype):
        self.send_response(200); self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)

    def _body(self):
        return self.rfile.read(int(self.headers.get("Content-Length") or 0))

    def do_GET(self):
        u = urlparse(self.path); q = parse_qs(u.query)
        if u.path == "/api/project":
            return self._json(prj.load(State.root))
        if u.path == "/api/files":
            try:
                base = inside(q.get("dir", ["assets"])[0])
            except ValueError as e:
                return self._json({"error": str(e)}, 400)
            out = []
            for d, _, files in os.walk(base):
                for f in sorted(files):
                    if os.path.splitext(f)[1].lower() in MEDIA:
                        out.append(os.path.relpath(os.path.join(d, f), State.root).replace("\\", "/"))
            return self._json(out)
        if u.path == "/api/render":
            return self._json(State.job)
        if u.path == "/api/validate":
            return self._json(prj.validate(State.root))
        if u.path == "/api/plate-info":
            from . import plate as PL
            P = State.vlogP or prj.load(State.root)
            sp = PL.bg_spec(prj.normalize(copy.deepcopy(P)))
            if not sp or not os.path.exists(os.path.join(State.root, sp["src"])):
                return self._json({})
            fps, n, w, h = PL.probe(os.path.join(State.root, sp["src"]))
            return self._json({"fps": fps, "n": n, "w": w, "h": h, "in": sp["in"], "rate": sp["rate"], "src": sp["src"]})
        if u.path == "/api/plate-frame":
            with State.lock:
                R = vlog_renderer()
                if R.plate is None:
                    return self._json({"error": "no plate"}, 404)
                i = max(0, min(R.plate.n - 1, int(q.get("i", ["0"])[0])))
                from PIL import Image
                data = to_bytes(Image.fromarray(R.plate.array(i)), "JPEG", q.get("w", [None])[0])
            return self._bin(data, "image/jpeg")
        if u.path == "/api/layer":
            key = q.get("key", [""])[0]; t = float(q.get("t", ["0"])[0])
            with State.lock:
                R = vlog_renderer()
                ck = (State.rev, round(t * 30))
                if ck not in State.layer_cache:
                    if len(State.layer_cache) > 90:
                        State.layer_cache.clear()
                    State.layer_cache[ck] = {L["key"]: L["img"] for L in R.layers(t)} if R.vlog else {}
                im = State.layer_cache[ck].get(key)
                if im is None:
                    from PIL import Image
                    im = Image.new("RGBA", (R.W, R.H), (0, 0, 0, 0))
                data = to_bytes(im, "PNG", q.get("w", [None])[0])
            return self._bin(data, "image/png")
        if u.path == "/api/host":
            cid = q.get("char", [""])[0]
            try:
                t = float(q.get("t", ["0"])[0])
                if not math.isfinite(t):
                    raise ValueError("t is not a number")
                with State.lock:
                    R = vlog_renderer()
                    if cid not in R.P["characters"] or not R.host(cid):
                        return self._json({"ok": False, "error": f"no layered host '{cid}'"}, 404)
                    from PIL import Image
                    from . import timing as T
                    im = Image.new("RGBA", (R.W, R.H), (0, 0, 0, 0)); s = T.char_state(R.P, cid, t, T.draw_clock(R.P, t))
                    if s and s.get("action") is None:
                        R.draw_host(im, cid, t, s)
                    data = to_bytes(im, "PNG", q.get("w", [None])[0])
            except (ValueError, KeyError, TypeError, OSError, ImportError) as e:
                return self._json({"ok": False, "error": f"{type(e).__name__}: {e}"}, 400)
            return self._bin(data, "image/png")
        if u.path == "/api/frame":
            t = float(q.get("t", ["0"])[0])
            with State.lock:
                R = vlog_renderer()
                data = to_bytes(R.frame(t), "JPEG", q.get("w", [None])[0])
            return self._bin(data, "image/jpeg")
        if u.path == "/api/variants":
            V = prj.load_variants(State.root)
            for sl in V["slots"]:
                for o in sl["options"]:
                    o["missing"] = sum(not os.path.exists(os.path.join(State.root, f)) for f in prj.patch_files(o.get("patch", {})))
            return self._json(V)
        return super().do_GET()

    def do_POST(self):
        u = urlparse(self.path); q = parse_qs(u.query); origin = self.headers.get("Origin")
        if origin and urlparse(origin).netloc != self.headers.get("Host"):      # another web page must not drive the editor
            return self._json({"ok": False, "error": "cross-site request refused"}, 403)
        try:
            if u.path == "/api/project":
                P = json.loads(self._body().decode("utf-8"))
                if not isinstance(P, dict) or "characters" not in P:
                    return self._json({"ok": False, "error": "not a project"}, 400)
                bk = os.path.join(State.root, "out", "backups"); os.makedirs(bk, exist_ok=True)
                src = os.path.join(State.root, "project.json")
                if os.path.exists(src):
                    shutil.copy2(src, os.path.join(bk, time.strftime("project_%Y%m%d_%H%M%S.json")))
                prj.save(State.root, P); State.vlogP = None; forget()
                return self._json({"ok": True})
            if u.path == "/api/vlog/state":
                P = json.loads(self._body().decode("utf-8"))
                if not isinstance(P, dict) or not isinstance(P.get("characters"), dict):
                    return self._json({"ok": False, "error": "not a project"}, 400)
                stamp = []                                    # layers retouched or rebuilt while the editor is open
                for C in P["characters"].values():
                    ho = C.get("host") if isinstance(C, dict) else None; rig = ho.get("rig") if isinstance(ho, dict) else None
                    if rig and isinstance(rig, str):
                        d = os.path.dirname(inside(rig))
                        stamp += [(e.name, e.stat().st_mtime_ns) for e in sorted(os.scandir(d), key=lambda e: e.name)] if os.path.isdir(d) else []
                with State.lock:
                    State.vlogP = P
                    State.rev = hashlib.md5((json.dumps(P, sort_keys=True) + str(stamp)).encode()).hexdigest()[:12]
                return self._json({"ok": True, "rev": State.rev})
            if u.path == "/api/track":
                from .track import run as track_run
                logs = []
                tr = track_run(State.root, sigma=float(q.get("sigma", ["0.8"])[0]), log=logs.append)
                with State.lock:
                    State.R = None
                return self._json({"ok": True, "log": logs, "frames": len(tr["frames"]), "min_inliers": tr["min_inliers"]})
            if u.path == "/api/mask":
                from .mask import make
                logs = []
                reg = [float(v) for v in q["region"][0].split(",")] if q.get("region") else None
                rel = make(State.root, q.get("mode", ["sky"])[0], q.get("id", [None])[0], None,
                           float(q.get("thresh", ["0.72"])[0]), reg, log=logs.append)
                with State.lock:
                    State.R = None
                return self._json({"ok": True, "src": rel, "log": logs[-3:]})
            if u.path == "/api/upload":
                dst = inside(q["path"][0])
                if os.path.splitext(dst)[1].lower() not in MEDIA:
                    return self._json({"ok": False, "error": "only images / audio"}, 400)
                if os.path.exists(dst) and q.get("overwrite", ["0"])[0] != "1":
                    return self._json({"ok": False, "error": "exists", "path": q["path"][0]}, 409)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                with open(dst, "wb") as f:
                    f.write(self._body())
                forget()
                return self._json({"ok": True, "path": os.path.relpath(dst, State.root).replace("\\", "/")})
            if u.path == "/api/analyze":
                from .audio import analyze
                P = prj.load(State.root)
                return self._json(analyze(inside(q["path"][0]), P["fps"]))
            if u.path == "/api/blinks":
                from .audio import make_blinks
                P = prj.normalize(json.loads(self._body().decode("utf-8")))
                return self._json(make_blinks(P, seed=int(q.get("seed", ["7"])[0])))
            if u.path == "/api/build":
                from .audio import build as audio_build
                layout = q.get("layout", ["0"])[0] == "1"
                blinks = q.get("blinks", ["0"])[0] == "1"
                lead = float(q.get("lead", ["1.0"])[0])
                gap = float(q.get("gap", ["0.35"])[0])
                tail = float(q.get("tail", ["1.5"])[0])
                P = audio_build(State.root, auto_layout=layout, lead=lead, gap=gap, tail=tail, blinks=blinks); State.vlogP = None; forget()
                return self._json({"ok": True, "project": P})
            if u.path == "/api/render":
                if State.job["running"]:
                    return self._json({"ok": False, "error": "busy"}, 409)
                threading.Thread(target=run_job, args=(int(q.get("fps", ["60"])[0]), q.get("vertical", ["0"])[0] == "1"), daemon=True).start()
                return self._json({"ok": True})
        except (ValueError, KeyError, OSError) as e:
            return self._json({"ok": False, "error": str(e)}, 400)
        self.send_error(404)


def serve(project_dir, port=8765, open_browser=True):
    State.root = os.path.realpath(project_dir)
    if not os.path.exists(os.path.join(State.root, "project.json")):
        raise SystemExit(f"no project.json in {project_dir} (create one: python -m xsheet new {project_dir})")
    url = f"http://127.0.0.1:{port}/"
    print(f"xsheet-studio  {State.root}\n  -> {url}   (Ctrl+C to stop)", flush=True)
    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    srv.serve_forever()
