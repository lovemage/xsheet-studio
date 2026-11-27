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
  POST /api/render?fps=30      mix + render in the background;  GET /api/render -> progress"""
import json, os, re, shutil, threading, time, webbrowser
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, unquote

from . import project as prj

EDITOR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "editor")
MEDIA = {".png", ".jpg", ".jpeg", ".webp", ".wav", ".mp3", ".m4a", ".ogg", ".flac"}


class State:
    root = None
    job = {"running": False, "stage": "", "frame": 0, "total": 0, "file": None, "error": None}


def inside(rel):
    """Resolve a project-relative path and refuse anything that escapes the project folder."""
    p = os.path.realpath(os.path.join(State.root, unquote(rel).lstrip("/\\")))
    if p != State.root and not p.startswith(State.root + os.sep):
        raise ValueError("path outside project")
    return p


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
        p = os.path.realpath(os.path.join(EDITOR, rel))
        return p if p.startswith(os.path.realpath(EDITOR)) else os.path.join(EDITOR, "__nope__")

    def _json(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code); self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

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
        if u.path == "/api/variants":
            V = prj.load_variants(State.root)
            for sl in V["slots"]:
                for o in sl["options"]:
                    o["missing"] = sum(not os.path.exists(os.path.join(State.root, f)) for f in prj.patch_files(o.get("patch", {})))
            return self._json(V)
        return super().do_GET()

    def do_POST(self):
        u = urlparse(self.path); q = parse_qs(u.query)
        try:
            if u.path == "/api/project":
                P = json.loads(self._body().decode("utf-8"))
                if not isinstance(P, dict) or "characters" not in P:
                    return self._json({"ok": False, "error": "not a project"}, 400)
                bk = os.path.join(State.root, "out", "backups"); os.makedirs(bk, exist_ok=True)
                src = os.path.join(State.root, "project.json")
                if os.path.exists(src):
                    shutil.copy2(src, os.path.join(bk, time.strftime("project_%Y%m%d_%H%M%S.json")))
                prj.save(State.root, P)
                return self._json({"ok": True})
            if u.path == "/api/upload":
                dst = inside(q["path"][0])
                if os.path.splitext(dst)[1].lower() not in MEDIA:
                    return self._json({"ok": False, "error": "only images / audio"}, 400)
                if os.path.exists(dst) and q.get("overwrite", ["0"])[0] != "1":
                    return self._json({"ok": False, "error": "exists", "path": q["path"][0]}, 409)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                with open(dst, "wb") as f:
                    f.write(self._body())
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
                P = audio_build(State.root, auto_layout=layout, lead=lead, gap=gap, tail=tail, blinks=blinks)
                return self._json({"ok": True, "project": P})
            if u.path == "/api/render":
                if State.job["running"]:
                    return self._json({"ok": False, "error": "busy"}, 409)
                threading.Thread(target=run_job, args=(int(q.get("fps", ["60"])[0]), q.get("vertical", ["0"])[0] == "1"), daemon=True).start()
                return self._json({"ok": True})
        except (ValueError, KeyError) as e:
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
