# -*- coding: utf-8 -*-
"""NoteBridge: one local page where a person reviews a film or a game with an AI agent. Python 3.9+, no packages.

  python board.py new    <folder> [--game]        make a starter board.json for a film, or for a game
  python board.py serve  <folder> [--port 8770]   open the page (127.0.0.1 only)
  python board.py wait   <folder> [--timeout S]   sleep until the person presses "Finish notes", then print what they said
  python board.py status <folder> [--json]        what the person said: open notes, approvals, what still waits
  python board.py reply  <folder> <note> "text"   answer note number <note> and mark it done
  python board.py check  <folder>                 missing files, unknown steps, repeated ids

The agent writes board.json. The page writes board.state.json (notes and approvals); never edit that by hand."""
import argparse, contextlib, datetime, hashlib, json, mimetypes, os, re, sys, time, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse

PAGE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "board")
PAGE_FILES = {"/": "index.html", "/board.css": "board.css", "/board.js": "board.js", "/i18n.js": "i18n.js"}
MEDIA = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".mp4", ".webm", ".mov", ".wav", ".mp3", ".m4a", ".ogg"}
STEPS = ["storyboard", "prompt", "video", "final"]
STATES = ("todo", "work", "review", "ok")
BLOCKS = ("text", "images", "video", "audio", "prompt", "table", "link")
NOTE_KEYS = ("id", "scene", "step", "src", "snip", "quote", "tag", "x", "y", "w", "h", "t", "text")
mimetypes.add_type("text/javascript", ".js"); mimetypes.add_type("image/webp", ".webp"); mimetypes.add_type("audio/mp4", ".m4a")


def inside(root, rel):
    root = os.path.realpath(root); p = os.path.realpath(os.path.join(root, rel.lstrip("/\\")))
    if os.path.commonpath([os.path.normcase(root), os.path.normcase(p)]) != os.path.normcase(root):
        raise ValueError("path is outside the board folder")
    return p


def read(path, default=None):
    if default is not None and not os.path.exists(path):
        return default
    with open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def write(path, obj):
    with open(path + ".tmp", "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    for i in range(20):                                   # Windows refuses while another program is reading the file
        try:
            return os.replace(path + ".tmp", path)
        except PermissionError:
            if i == 19: raise
            time.sleep(.05)


@contextlib.contextmanager
def state(folder):
    """Read, change and save board.state.json; the page and the command line never write at the same time."""
    lock = os.path.join(folder, "board.state.lock"); end = time.time() + 5
    while True:
        try:
            os.close(os.open(lock, os.O_CREAT | os.O_EXCL)); break
        except (FileExistsError, PermissionError):
            with contextlib.suppress(OSError):
                if time.time() - os.path.getmtime(lock) > 30:
                    os.remove(lock); continue
            if time.time() > end:
                raise RuntimeError("board.state.json is busy, try again")
            time.sleep(.05)
    try:
        p = os.path.join(folder, "board.state.json")
        s = read(p, {}); s.setdefault("notes", []); s.setdefault("approved", {})
        yield s
        write(p, s)
    finally:
        with contextlib.suppress(OSError):
            os.remove(lock)


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


# ---- the bell: the page rings it, `wait` hears it ----
QUIET = 45      # seconds without a new approval before approvals alone ring the bell
BEAT = 8        # an agent whose last sign of life is older than this is not listening


def fresh(s):
    """What the person did since the bell last rang: (notes, approvals)."""
    return ([n for n in s["notes"] if n.get("sent") is False and not n.get("deleted")],
            [a for a in s["approved"].values() if a.get("sent") is False])


def ring(folder):
    """Close a round of review. Returns how many notes and approvals are new; nothing new means no bell."""
    with state(folder) as s:
        notes, oks = fresh(s)
        if notes or oks:
            s["round"] = s.get("round", 0) + 1; s["round_at"] = now()
            for x in notes + oks: x["sent"] = True
        return {"notes": len(notes), "approvals": len(oks)}


def agent(folder, s):
    """What the page may honestly say about the agent: listening now, has the last round, or neither."""
    with contextlib.suppress(OSError):
        if time.time() - os.path.getmtime(os.path.join(folder, "board.agent")) < BEAT: return "listening"
    return "" if not s.get("round") else "got" if s.get("read", 0) >= s["round"] else "away"


def wait(folder, timeout=0, quiet=QUIET, every=1.0):
    """Block until a round is closed that no agent has read yet. True = there is news, False = time is up."""
    load(folder); beat = os.path.join(folder, "board.agent"); end = time.time() + timeout if timeout else None
    try:
        while True:
            with contextlib.suppress(OSError):
                with open(beat, "w") as f: f.write(str(os.getpid()))
            try:
                s = read(os.path.join(folder, "board.state.json"), {"notes": [], "approved": {}})
            except (OSError, ValueError):
                s = None                                  # being written right now
            if s is not None:
                s.setdefault("notes", []); s.setdefault("approved", {}); notes, oks = fresh(s)
                if s.get("round", 0) > s.get("read", 0):
                    with state(folder) as w: w["read"] = w.get("round", 0)
                    return True
                if oks and not notes:                     # approved without opening the notes: ring once the person pauses
                    last = max(datetime.datetime.fromisoformat(a["at"]).timestamp() for a in oks)
                    if time.time() - last >= quiet:
                        ring(folder); continue
            if end and time.time() >= end: return False
            time.sleep(every)
    finally:
        with contextlib.suppress(OSError): os.remove(beat)


def sources(block):
    if block.get("type") == "images":
        return [i.get("src", "") for i in block.get("items", [])]
    return [block["src"]] if block.get("type") in ("video", "audio") and block.get("src") else []


def stamp(folder, scene, step):
    """Fingerprint of what the person sees in one step. A changed picture or word makes an old approval invalid."""
    h = hashlib.sha256()
    for b in scene.get("blocks", []):
        if b.get("step") not in (None, step):
            continue
        h.update(json.dumps(b, ensure_ascii=False, sort_keys=True).encode())
        for f in sources(b) + ([b["file"]] if b.get("file") else []):
            with contextlib.suppress(OSError, ValueError):
                st = os.stat(inside(folder, f)); h.update(f"{f}{st.st_size}{st.st_mtime_ns}".encode())
    return h.hexdigest()[:16]


def codes(b):
    """Short names for talking about scenes: group letter + number (A1, A2, B1). A scene can set its own, e.g. "code": "A0"."""
    r = {}; sc = {str(x.get("id")): x for x in b.get("scenes", [])}
    for i, g in enumerate(b.get("groups") or [{"scenes": list(sc)}]):
        n = 0; letter = chr(65 + i % 26) * (i // 26 + 1)
        for k in g.get("scenes", []):
            if k not in sc: continue
            own = sc[k].get("code"); n += not own
            r[k] = str(own or f"{letter}{n}")
    return r


def load(folder):
    """board.json plus prompt files, valid approvals and notes: exactly what the page shows."""
    b = read(os.path.join(folder, "board.json")); s = read(os.path.join(folder, "board.state.json"), {"notes": [], "approved": {}})
    b.setdefault("steps", STEPS)
    cd = codes(b)
    for sc in b.get("scenes", []):
        sc["code"] = cd.get(str(sc.get("id")), ""); sc["stamps"] = {k: stamp(folder, sc, k) for k in b["steps"]}
        given = sc.get("steps", {}); sc["steps"] = {}; sc["by_user"] = []; sc["fresh_ok"] = []
        for k in b["steps"]:
            v = given.get(k, "todo"); a = s["approved"].get(f"{sc['id']}/{k}")
            if a and v in ("review", "ok"):               # the person decided on this step: only what they saw is approved
                same = a["stamp"] == sc["stamps"][k]
                if same: sc["by_user"].append(k)
                if same and v == "review": sc["fresh_ok"].append(k)
                v = "ok" if same else "review"
            sc["steps"][k] = v
        for bl in sc.get("blocks", []):
            if bl.get("file"):
                try:
                    with open(inside(folder, bl["file"]), encoding="utf-8-sig") as f:
                        bl["text"] = f.read()
                except (OSError, ValueError):
                    bl["text"] = f"[missing file: {bl['file']}]"
    # the page offers a reload when this changes; the person's own approvals do not count as a new version
    seen = [[x["id"], x["stamps"], x["code"], x.get("title"), x.get("thumb"), x.get("sec"),
             {k: "review" if k in x["by_user"] else v for k, v in x["steps"].items()}] for x in b.get("scenes", [])]
    b["rev"] = hashlib.sha256(json.dumps([b.get("title"), b.get("groups"), b["steps"], b.get("stepNames"), seen], ensure_ascii=False).encode()).hexdigest()[:12]
    return b, s


def check(folder):
    bad = []
    try:
        b = read(os.path.join(folder, "board.json"))
    except (OSError, ValueError) as e:
        return [f"board.json: {e}"]
    steps = b.get("steps", STEPS); seen = set()
    for i, sc in enumerate(b.get("scenes", [])):
        n = sc.get("id") or f"scene {i + 1}"
        if not re.fullmatch(r"[A-Za-z0-9_-]+", str(sc.get("id", ""))):
            bad.append(f"{n}: id must use letters, digits, - or _")
        if n in seen:
            bad.append(f"{n}: id is used twice")
        seen.add(n)
        for k, v in sc.get("steps", {}).items():
            if k not in steps: bad.append(f"{n}: unknown step '{k}'")
            if v not in STATES: bad.append(f"{n}: state '{v}' is not one of {', '.join(STATES)}")
        files = [sc["thumb"]] if sc.get("thumb") else []
        for bl in sc.get("blocks", []):
            if bl.get("type") not in BLOCKS: bad.append(f"{n}: unknown block type '{bl.get('type')}'")
            t = bl.get("type")
            if t == "images" and not isinstance(bl.get("items"), list): bad.append(f"{n}: images block needs items")
            if t == "table" and not isinstance(bl.get("rows"), list): bad.append(f"{n}: table block needs rows")
            if t in ("video", "audio") and not bl.get("src"): bad.append(f"{n}: {t} block needs src")
            if t == "link" and not re.match(r"https?://", str(bl.get("href", ""))): bad.append(f"{n}: link href must start with http:// or https://")
            if bl.get("step") and bl["step"] not in steps: bad.append(f"{n}: a block uses unknown step '{bl['step']}'")
            files += sources(bl) + ([bl["file"]] if bl.get("file") else [])
        for f in files:
            try:
                ok = os.path.isfile(inside(folder, f))
            except ValueError:
                ok = False
            if not ok: bad.append(f"{n}: missing file {f}")
    named = {}
    for k, c in codes(b).items():
        if c in named: bad.append(f"{k}: code '{c}' is also used by {named[c]}")
        named[c] = k
    if b.get("groups"):
        listed = [i for g in b["groups"] for i in g.get("scenes", [])]
        bad += [f"groups: unknown scene '{i}'" for i in listed if i not in seen] + [f"groups: scene '{i}' is in no group" for i in seen if i not in listed]
    return bad


def make_handler(folder, host):
    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def out(self, code, body=b"", ctype="application/json; charset=utf-8", **head):
            if not isinstance(body, bytes):
                body = json.dumps(body, ensure_ascii=False).encode()
            self.send_response(code); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store"); self.send_header("X-Content-Type-Options", "nosniff")
            for k, v in head.items(): self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD": self.wfile.write(body)

        def do_GET(self):
            if self.headers.get("Host") != host:          # stops other sites that point their name at 127.0.0.1
                return self.out(403, {"error": "host"})
            p = unquote(urlparse(self.path).path)
            try:
                if p in PAGE_FILES:
                    with open(os.path.join(PAGE, PAGE_FILES[p]), "rb") as f:
                        return self.out(200, f.read(), (mimetypes.guess_type(PAGE_FILES[p])[0] or "text/plain") + "; charset=utf-8")
                if p == "/api/board":
                    b, s = load(folder)
                    return self.out(200, {"board": b, "notes": [n for n in s["notes"] if not n.get("deleted")], "agent": agent(folder, s)})
                if p.startswith("/m/"):
                    return self.media(inside(folder, p[3:]))
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
                return self.out(500 if p == "/api/board" else 404, {"error": f"{type(e).__name__}: {e}"})
            self.out(404, {"error": "not found"})
        do_HEAD = do_GET

        def media(self, f):
            if os.path.splitext(f)[1].lower() not in MEDIA or not os.path.isfile(f):
                return self.out(404, {"error": "not found"})
            size = os.path.getsize(f); a, z = 0, size - 1; m = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
            part = bool(m and (m[1] or m[2]))
            if part:                                      # video players ask for pieces of the file
                a, z = (int(m[1]), min(int(m[2] or z), z)) if m[1] else (max(0, size - int(m[2])), z)
                if a > z: return self.out(416, b"", **{"Content-Range": f"bytes */{size}"})
            self.send_response(206 if part else 200); self.send_header("Content-Type", mimetypes.guess_type(f)[0] or "application/octet-stream")
            self.send_header("Accept-Ranges", "bytes"); self.send_header("Content-Length", str(z - a + 1)); self.send_header("Cache-Control", "no-cache")
            if part: self.send_header("Content-Range", f"bytes {a}-{z}/{size}")
            self.end_headers()
            if self.command == "HEAD": return
            with open(f, "rb") as fh, contextlib.suppress(ConnectionError):
                fh.seek(a); left = z - a + 1
                while left > 0 and (d := fh.read(min(1 << 18, left))):
                    self.wfile.write(d); left -= len(d)

        def do_POST(self):
            self.close_connection = True
            if self.headers.get("Host") != host or self.headers.get("Origin") != "http://" + host:
                return self.out(403, {"error": "origin"})
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if not 0 <= n <= 200_000: return self.out(413, {"error": "length"})
                x = json.loads(self.rfile.read(n)); p = urlparse(self.path).path
                if p == "/api/note":
                    if not x.get("deleted") and not (isinstance(x.get("text"), str) and x["text"].strip()):
                        return self.out(400, {"error": "text"})
                    with state(folder) as s:
                        old = next((o for o in s["notes"] if o["id"] == x["id"]), None)
                        new = {k: x[k] for k in NOTE_KEYS if k in x}
                        if old is None:
                            old = {"n": max([o["n"] for o in s["notes"]], default=0) + 1, "created": now()}; s["notes"].append(old)
                        old.update(new, status="open", updated=now(), sent=False)
                        if x.get("deleted"): old["deleted"] = True
                    return self.out(200, {"ok": True})
                if p == "/api/approve":
                    b, _ = load(folder); sc = next(c for c in b["scenes"] if c["id"] == x["scene"]); k = f"{sc['id']}/{x['step']}"
                    if x["on"] and (sc["stamps"][x["step"]] != x["stamp"] or sc["steps"][x["step"]] not in ("review", "ok")):
                        return self.out(409, {"error": "changed"})    # the page is older than the files
                    with state(folder) as s:
                        s["approved"][k] = {"stamp": x["stamp"] if x["on"] else "", "at": now(), "sent": False}    # "" = taken back
                    return self.out(200, {"ok": True})
                if p == "/api/done":                      # "Finish notes": wake the agent
                    r = ring(folder); s = read(os.path.join(folder, "board.state.json"), {})
                    return self.out(200, {**r, "agent": agent(folder, s)})
                self.out(404, {"error": "not found"})
            except (KeyError, StopIteration, ValueError, TypeError) as e:
                self.out(400, {"error": f"{type(e).__name__}: {e}"})
            except (OSError, RuntimeError) as e:
                self.out(500, {"error": str(e)})
    return H


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):      # a browser that closes a video early is not an error
        if not isinstance(sys.exc_info()[1], ConnectionError):
            super().handle_error(request, client_address)


def serve(folder, port=8770, open_browser=True):
    folder = os.path.abspath(folder)
    for m in check(folder): print("WARN:", m)
    try:
        srv = Server(("127.0.0.1", port), make_handler(folder, f"127.0.0.1:{port}"))
    except OSError as e:
        sys.exit(f"port {port} is in use ({e}). Try --port {port + 1}")
    url = f"http://127.0.0.1:{port}/"; print(url, flush=True)
    if open_browser: webbrowser.open(url)
    with contextlib.suppress(KeyboardInterrupt): srv.serve_forever()


def status(folder, as_json=False):
    b, s = load(folder); sc = b.get("scenes", [])
    cd = {x["id"]: x["code"] for x in sc}
    r = {"codes": cd, "open_notes": [n for n in s["notes"] if n.get("status") != "done" and not n.get("deleted")],
         "approved_by_user": [f"{x['id']}/{k}" for x in sc for k in x["fresh_ok"]],
         "waiting_for_user": [f"{x['id']}/{k}" for x in sc for k, v in x["steps"].items() if v == "review"]}
    if as_json: return print(json.dumps(r, ensure_ascii=False, indent=2))
    for n in r["open_notes"]:
        at = " ".join(str(v) for v in (cd.get(n.get("scene")), n.get("scene"), n.get("step"), n.get("src") or n.get("quote") or n.get("snip"), f"@{n['t']}s" if n.get("t") is not None else "") if v)
        area = " area x{x:.2f} y{y:.2f} w{w:.2f} h{h:.2f}".format(**n) if n.get("w") else (" at x{x:.2f} y{y:.2f}".format(**n) if n.get("src") and "x" in n and "y" in n else "")
        print(f"NOTE {n['n']} [{at}{area}] {n['text']}")
    print("CODES   ", ", ".join(f"{c}={k}" for k, c in cd.items()))
    print("APPROVED", ", ".join(r["approved_by_user"]) or "-"); print("WAITING ", ", ".join(r["waiting_for_user"]) or "-")


def reply(folder, num, text):
    with state(folder) as s:
        n = next((n for n in s["notes"] if n["n"] == num and not n.get("deleted")), None)
        if n is None: raise LookupError(f"no note {num}")
        n.update(status="done", reply=text, updated=now())


GAME = {"steps": ["plan", "visual", "build", "final"], "stepNames": {
    "plan": {"en": "Plan", "zh-TW": "計畫", "zh-CN": "计划"}, "visual": {"en": "Visuals", "zh-TW": "畫面", "zh-CN": "画面"},
    "build": {"en": "Build", "zh-TW": "製作", "zh-CN": "制作"}}}


def new(folder, game=False):
    p = os.path.join(folder, "board.json")
    if os.path.exists(p): sys.exit(f"{p} already exists")
    os.makedirs(folder, exist_ok=True)
    if game:
        b = {"title": {"en": "My game", "zh-TW": "我的遊戲", "zh-CN": "我的游戏"}, **GAME}
        first = ("plan", {"en": "Core loop", "zh-TW": "核心玩法", "zh-CN": "核心玩法"},
                 {"en": "What the player does, how they win, and what makes them play again.", "zh-TW": "玩家要做什麼、怎麼過關、為什麼會想再玩一次。", "zh-CN": "玩家要做什么、怎么过关、为什么会想再玩一次。"})
    else:
        b = {"title": {"en": "My film", "zh-TW": "我的影片", "zh-CN": "我的短片"}}
        first = ("storyboard", {"en": "Opening", "zh-TW": "開場", "zh-CN": "开场"},
                 {"en": "What happens, and what the viewer should feel.", "zh-TW": "發生什麼事，觀眾要有什麼感覺。", "zh-CN": "发生什么事，观众要有什么感觉。"})
    step, title, text = first
    b["scenes"] = [{"id": "s01", "title": title, **({} if game else {"sec": 10}), "steps": {step: "review"}, "blocks": [{"type": "text", "step": step, "text": text}]}]
    write(p, b); print("created", p)


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"): sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="board", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for c in ("new", "serve", "wait", "status", "reply", "check"):
        q = sub.add_parser(c); q.add_argument("folder")
        if c == "new": q.add_argument("--game", action="store_true", help="steps for a game: plan, visuals, build, final")
        if c == "serve": q.add_argument("--port", type=int, default=8770); q.add_argument("--no-browser", action="store_true")
        if c == "wait": q.add_argument("--timeout", type=float, default=0, metavar="S", help="stop after S seconds with exit code 3 (0 = no limit)")
        if c in ("wait", "status"): q.add_argument("--json", action="store_true", dest="as_json")
        if c == "reply": q.add_argument("note", type=int); q.add_argument("text")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "new": new(a.folder, a.game)
        elif a.cmd == "serve": serve(a.folder, a.port, not a.no_browser)
        elif a.cmd == "wait":
            if not wait(a.folder, a.timeout): print("NOTHING YET: the person is still reviewing. Run wait again."); sys.exit(3)
            status(a.folder, a.as_json)
        elif a.cmd == "status": status(a.folder, a.as_json)
        elif a.cmd == "reply": reply(a.folder, a.note, a.text); print("done", a.note)
        else:
            bad = check(a.folder); print("\n".join(bad) or "OK"); sys.exit(1 if bad else 0)
    except (OSError, ValueError, LookupError, RuntimeError) as e:
        sys.exit(f"{type(e).__name__}: {e}")
    except KeyboardInterrupt:
        sys.exit(130)


if __name__ == "__main__":
    main()
