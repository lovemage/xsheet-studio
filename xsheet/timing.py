# -*- coding: utf-8 -*-
"""What is on screen at time t — pure logic, no pixels.  editor/js/timing.js is a line-by-line port;
keep the two in sync.

Two clocks:
  t   real time  -> camera, flag, light, slides (`move`), breathing   (smooth at any output fps)
  td  drawing clock = floor(t * fps) / fps  -> which cel is shown       (cels change on the 12 fps grid)"""
import math

from . import motion as M


def clamp(v, a, b):
    return a if v < a else b if v > b else v


def draw_clock(P, t):
    return math.floor(t * P["fps"] + 1e-6) / P["fps"]


# ------------------------------------------------------------------ dialogue -> mouth
def mouth(P, cid, t):
    """-> (mouth, talking)   mouth in closed / half / open"""
    for ln in P["dialogue"]:
        if ln["char"] == cid and ln["t"] - 0.01 <= t <= ln["t"] + ln["dur"] + 0.15:
            m = "closed"
            for rt, mm in ln.get("cues", []):
                if ln["t"] + rt <= t + 1e-6:
                    m = mm
            return m, True
    return "closed", False


def face_key(P, cid, t):
    m, talking = mouth(P, cid, t)
    blink_talk = bool((P["characters"].get(cid, {}).get("blink_auto") or {}).get("talking"))
    if (blink_talk or not talking) and any(b["char"] == cid and b["t"] <= t < b["t"] + b.get("frames", 2) / P["fps"] for b in P["blinks"]):
        return "blink"
    return m


# ------------------------------------------------------------------ clips -> cel
def active_clip(P, cid, td, kind):
    """Last clip of this kind ('action' or 'face') covering td; clips are half-open [t0, t1)."""
    hit = None
    for c in P["clips"]:
        if c["char"] == cid and kind in c and c["t0"] <= td < c["t1"]:
            hit = c
    return hit


def action_frame(P, A, lt):
    """-> (drawing index, tick).  Uniform `hold` by default; an action may also carry its own `rate`
    (e.g. 30 = on ones for a smear / contact / take) and per-drawing `timing` exposures (see motion.exposure)."""
    return M.exposure(A, lt, P["fps"])


def action_time(clip, A, t, td):
    """Seconds into the clip on the action's own clock: the drawing clock (on twos) unless the action sets
    `rate`, in which case the real clock is used so it can change drawings on every output frame."""
    return (t if A.get("rate") else td) - clip["t0"]


def char_state(P, cid, t, td):
    """-> None (not drawn) or dict(cel, align, off=(dx,dy), flip, bob, breath, action, frame)"""
    C = P["characters"][cid]
    show = C.get("show")
    if show and (td < show[0] or (show[1] is not None and td >= show[1])):
        return None
    clip = active_clip(P, cid, td, "action")
    if clip and clip["action"] in C["actions"] and C["actions"][clip["action"]].get("frames"):
        A = C["actions"][clip["action"]]
        lt = action_time(clip, A, t, td)
        k, _ = action_frame(P, A, lt)
        off = move_offset(clip, t)
        bob = 0
        if A.get("bob"):
            bob = round(abs(math.sin(math.pi * lt * P["fps"] / (A.get("hold", 1) * 2))) * A["bob"])
        return {"cel": A["frames"][k], "align": A.get("align", "topleft"), "off": off,
                "flip": bool(clip.get("flip", A.get("flip", False))), "bob": bob,
                "breath": A.get("breath", True), "action": clip["action"], "frame": k, "sy": squash(C, t)}
    faces = C.get("faces") or {}
    hosted = bool((C.get("host") or {}).get("rig")) and C["host"].get("enabled", True) is not False
    if not faces.get("default"):
        if hosted:                                    # layered host without preview cels: the renderer draws the rig anyway
            return {"cel": "", "align": "topleft", "off": (0.0, 0.0), "flip": False, "bob": 0, "breath": True,
                    "action": None, "face": "default", "frame": 0, "sy": squash(C, t), "mouth": "closed"}
        return None                                   # no face set: only visible while a clip plays
    fc = active_clip(P, cid, td, "face")
    fname = face_cycle(C, fc["face"], t) if fc else None
    fs = faces.get(fname) if fc else None
    if hosted and not fc:                             # layered host: the still drawing of the gesture stands in for the rig
        gc = active_clip(P, cid, td, "gesture")
        if gc and "gesture_" + str(gc["gesture"]) in C["cels"]:
            gm = face_key(P, cid, t if mouth_realtime(P) else td)
            return {"cel": "gesture_" + str(gc["gesture"]), "align": "topleft", "off": (0.0, 0.0), "flip": False, "bob": 0, "breath": True,
                    "action": None, "face": "default", "frame": 0, "sy": squash(C, t), "mouth": gm}
    fs = fs or faces["default"]
    m = face_key(P, cid, t if mouth_realtime(P) else td)
    cel = fs.get(m) or fs.get("closed") or faces["default"].get(m) or faces["default"].get("closed")
    return {"cel": cel, "align": "topleft", "off": (0.0, 0.0), "flip": False, "bob": 0, "breath": True,
            "action": None, "face": fc["face"] if fc else "default", "frame": 0, "sy": squash(C, t), "mouth": m}


def mouth_realtime(P):
    """lipsync.rate (e.g. 30): mouths change on the real clock, not on the 12 fps drawing grid"""
    return bool((P.get("lipsync") or {}).get("rate"))


def face_cycle(C, name, t):
    """"face_cycle": {"wave": {"sets": ["wave", "wave_a", "wave", "wave_b"], "hold": 4, "rate": 30}} — a face set
    that loops through drawings (a waving hand) while keeping lip-sync: each set has its own mouths."""
    cy = (C.get("face_cycle") or {}).get(name)
    if not cy or not cy.get("sets"):
        return name
    k = int(t * float(cy.get("rate", 30)) / max(1, int(cy.get("hold", 4))))
    return cy["sets"][k % len(cy["sets"])]


def idle_pose(P, cid, t):
    """30 fps 'acting' on top of the drawing (export renderer): weight shift sway, voice-accent squash + the nod,
    a bounce when the pose changes.  -> (deg, dx, sy) about the pivot, or None.
    "idle": {"sway_deg": 1.2, "sway_px": 4, "period": 4.2, "pivot_y": 830, "accent": 0.022, "pose_bounce": 0.035}"""
    C = P["characters"][cid]; I = C.get("idle")
    if not I:
        return None
    per = float(I.get("period", 4.2)); w = 2 * math.pi * t / per
    deg = float(I.get("sway_deg", 1.2)) * math.sin(w)
    dx = float(I.get("sway_px", 4)) * math.sin(w * 0.5 + 0.7)
    sy = 1.0
    acc = float(I.get("accent", 0.0))
    if acc and C.get("nod"):
        for te in nod_events(P, cid):
            if te <= t < te + 0.36:
                sy *= M.keys([[0.0, 1.0], [0.1, 1 + acc, "out"], [0.22, 1 - acc * 0.36, "inOut"], [0.36, 1.0, "inOut"]], t - te, 1.0)
                break
            if te > t:
                break
    pb = float(I.get("pose_bounce", 0.0))
    if pb:
        for c in P["clips"]:
            if c.get("char") == cid and "face" in c and c["t0"] > 0.05 and c["t0"] <= t < c["t0"] + 0.18:
                sy *= M.keys([[0.0, 1 - pb, "out"], [0.08, 1 + pb * 0.45, "inOut"], [0.18, 1.0, "inOut"]], t - c["t0"], 1.0)
                break
    return deg, dx, sy


def prev_face(P, cid, t, frames, out_fps):
    """the face set shown just before a pose change at most `frames` output frames ago -> (name, alpha) or None"""
    for c in P["clips"]:
        if c.get("char") == cid and "face" in c and c["t0"] <= t < c["t0"] + frames / out_fps:
            before = [d for d in P["clips"] if d.get("char") == cid and "face" in d and d["t0"] < c["t0"] - 1e-6 and d["t1"] >= c["t0"] - 1e-6]
            if before and before[-1]["face"] != c["face"]:
                k = int((t - c["t0"]) * out_fps + 1e-6)
                return before[-1]["face"], 1.0 - (k + 1) / (frames + 1)
    return None


def move_offset(clip, t):
    """`move` slides the character from `from` to `to` over the clip.  Optional:
      ease:   "linear" (default — right for walk cycles, the feet stay planted) | "inOut" | "out" | "outBack" ...
      ease_x / ease_y: a different ease per axis (a jump: x "linear", the arc does the vertical)
      arc:    px the path rises at mid-clip, a parabola in time (rise slows, fall speeds up: hang time)."""
    mv = clip.get("move")
    if not mv:
        return (0.0, 0.0)
    p = clamp((t - clip["t0"]) / max(1e-6, clip["t1"] - clip["t0"]), 0, 1)
    return M.path(mv.get("from", [0, 0]), mv.get("to", [0, 0]), p, mv.get("ease"), mv.get("ease_x"),
                  mv.get("ease_y"), mv.get("arc", 0.0))


def squash(C, t):
    """Character squash & stretch: "squash": [[t, sy], [t, sy, ease], ...]  (sy < 1 squashed, > 1 stretched;
    the width follows as 1 / sy).  1.0 when there is no track."""
    return M.keys(C.get("squash"), t, 1.0)


_NODS = {}


def nod_events(P, cid):
    """Accent moments of a character's speech: the start of each line and each mouth that opens wide after
    a calmer stretch (min_gap s).  Cached per project object."""
    key = (id(P), cid, len(P["dialogue"]), tuple(round(ln.get("t", 0), 3) for ln in P["dialogue"]))
    if key not in _NODS:
        N = P["characters"][cid].get("nod") or {}
        gap = float(N.get("min_gap", 0.9)); ev = []
        react = N.get("react_to") or []                 # listening: nod along while a partner speaks
        dl = float(N.get("react_delay", 0.35))
        for ln in P["dialogue"]:
            if ln.get("char") in react:
                d = float(ln.get("dur", 0))
                ev += [ln["t"] + dl] + ([ln["t"] + d * 0.6] if d > 2.2 else [])
                continue
            if ln.get("char") != cid:
                continue
            last = -1e9
            for rt, m in [[0.0, "start"]] + list(ln.get("cues", [])):
                if (m in ("start", "open")) and rt - last >= gap:
                    ev.append(ln["t"] + rt); last = rt
        _NODS.clear() if len(_NODS) > 64 else None
        _NODS[key] = sorted(ev)
    return _NODS[key]


def nod(P, cid, t):
    """Small downward head-and-shoulders dip on speech accents ("nod": {"amp": 4, "dur": 0.36}) -> px (+ = down)."""
    N = P["characters"][cid].get("nod")
    if not N or not N.get("amp"):
        return 0
    dur = float(N.get("dur", 0.36)); amp = float(N["amp"])
    for te in nod_events(P, cid):
        if te <= t < te + dur:
            p = (t - te) / dur
            return round(amp * math.sin(math.pi * p) * (1 - 0.35 * p))
        if te > t:
            break
    return 0


def breath(C, t):
    b = C.get("breath")
    if not b or not b.get("amp"):
        return 0
    return round(math.sin(2 * math.pi * t / b.get("period", 3.6) + b.get("phase", 0)) * b["amp"])


def base_cel(C):
    d = (C.get("faces") or {}).get("default") or {}
    return d.get("closed") or next(iter(C["cels"]), None)


# ------------------------------------------------------------------ camera / subtitles
def camera(P, t):
    W, H = P["size"]
    z, cx, cy = 1.0, W / 2, H / 2
    for k in P["camera"]:
        if k["t0"] <= t:
            p = min(1.0, (t - k["t0"]) / max(1e-6, k["t1"] - k["t0"])); e = 1 - (1 - p) ** 3
            z, cx, cy = z + (k["zoom"] - z) * e, cx + (k["cx"] - cx) * e, cy + (k["cy"] - cy) * e
    return z, cx, cy


def subtitle(P, t):
    for ln in P["dialogue"]:
        if ln.get("text") and ln["t"] - 0.05 <= t <= ln["t"] + ln["dur"] + 0.25:
            return ln
    return None


def smooth(p):
    p = clamp(p, 0, 1); return p * p * (3 - 2 * p)


# ------------------------------------------------------------------ sound effects tied to drawings
def sfx_events(P):
    """Every action may carry sfx: {src, frames: [frame indices], every: n cycles, gain_db, jitter_db, pitch}.
    -> [(time, cid, src, gain_db, rate)] in time order. Deterministic (same in editor and export)."""
    from .prng import mulberry32
    r = mulberry32(99)
    out = []
    for c in P["clips"]:
        if "action" not in c:
            continue
        C = P["characters"].get(c["char"]); A = C and C["actions"].get(c["action"])
        if not A or not A.get("sfx") or not A.get("frames"):
            continue
        S = A["sfx"]; every = max(1, S.get("every", 1))
        for dt, idx, cyc in M.drawing_starts(A, P["fps"], c["t1"] - c["t0"]):
            if idx in S.get("frames", [0]) and cyc % every == 0:
                jit = S.get("jitter_db", 0) * (r() - 1.0)
                rate = 1 + S.get("pitch", 0) * (r() * 2 - 1)
                out.append((c["t0"] + dt, c["char"], S["src"], S.get("gain_db", 0) + jit, rate))
    return sorted(out, key=lambda e: e[0])


def fx_events(P):
    """2D ink-line effects: explicit project["effects"]["fx"] events plus the ones an action fires on its
    drawings — action "fx": [{frames: [i], type: "puff" | "shock" | "sweat" | "impact", dx, dy, scale}] with
    dx/dy relative to the character's top-left.  -> [dict(t, type, char?, dx, dy, x?, y?, scale, ...)]"""
    out = [dict(e) for e in (P.get("effects") or {}).get("fx") or []]
    for c in P["clips"]:
        if "action" not in c:
            continue
        C = P["characters"].get(c["char"]); A = C and C["actions"].get(c["action"])
        if not A or not A.get("fx") or not A.get("frames"):
            continue
        for dt, idx, _ in M.drawing_starts(A, P["fps"], c["t1"] - c["t0"]):
            for F in A["fx"]:
                if idx in F.get("frames", [0]):
                    e = {k: v for k, v in F.items() if k != "frames"}
                    e.update(t=c["t0"] + dt, char=c["char"]); out.append(e)
    return sorted(out, key=lambda e: e.get("t", 0))


# ------------------------------------------------------------------ vertical 9:16: camera follows the speaker
VERTICAL_DEFAULT = {"zoom": 1.0, "ease": 0.35, "lead": 0.15, "react": True, "offset_x": 0, "sub_y": 0.74, "sub_size": 64}


def vertical(P):
    return {**VERTICAL_DEFAULT, **P.get("vertical", {})}


def vfocus_events(P):
    """(time, character) moments the vertical camera re-frames: each line (slightly early) and each face clip
    (a reaction, e.g. the speechless smile), so the punch-line reaction gets its own shot."""
    V = vertical(P)
    ev = [(ln["t"] - V["lead"], ln["char"]) for ln in P["dialogue"] if ln["char"] in P["characters"]]
    if V["react"]:
        ev += [(c["t0"] - 0.05, c["char"]) for c in P["clips"] if "face" in c and c["char"] in P["characters"]]
    return sorted(ev, key=lambda e: e[0])


def vcam(P, t, focus):
    """-> (cx, cy, zoom) of the 9:16 window inside the full frame.  focus(cid) -> (x, y) point to keep centred."""
    W, H = P["size"]; V = vertical(P)
    z = V["zoom"] * camera(P, t)[0]
    ev = vfocus_events(P)
    if not ev:
        return W / 2, H / 2, z
    k = -1
    for i, (te, _) in enumerate(ev):
        if te <= t:
            k = i
    if k < 0:
        x, y = focus(ev[0][1])
    else:
        cx, cy = focus(ev[k][1])
        px, py = focus(ev[k - 1][1]) if k > 0 else (cx, cy)
        p = smooth((t - ev[k][0]) / max(1e-6, V["ease"]))
        x, y = px + (cx - px) * p, py + (cy - py) * p
    return x + V["offset_x"], y, z


def vwindow(P, t, focus):
    """crop box (x0, y0, w, h) of the 9:16 window in full-frame pixels"""
    W, H = P["size"]
    cx, cy, z = vcam(P, t, focus)
    h = H / max(1.0, z); w = h * 9 / 16
    return clamp(cx - w / 2, 0, W - w), clamp(cy - h / 2, 0, H - h), w, h
