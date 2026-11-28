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
    if not talking and any(b["char"] == cid and b["t"] <= t < b["t"] + b.get("frames", 2) / P["fps"] for b in P["blinks"]):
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
    if not faces.get("default"):
        return None                                   # no face set: only visible while a clip plays
    fc = active_clip(P, cid, td, "face")
    fs = faces.get(fc["face"]) if fc else None
    fs = fs or faces["default"]
    m = face_key(P, cid, td)
    cel = fs.get(m) or fs.get("closed") or faces["default"].get(m) or faces["default"].get("closed")
    return {"cel": cel, "align": "topleft", "off": (0.0, 0.0), "flip": False, "bob": 0, "breath": True,
            "action": None, "face": fc["face"] if fc else "default", "frame": 0, "sy": squash(C, t)}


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
