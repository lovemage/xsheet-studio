# -*- coding: utf-8 -*-
"""Motion audit — measure a rendered video and flag motion that will read as stiff ("BEFORE") animation.

    python -m xsheet audit out/scene_30fps.mp4 [--crop x,y,w,h] [--plot out/audit.png] [--json]

Per frame it measures how much of the picture changed (motion energy).  Then it reports:
  plateaus     the moving subject keeps the same velocity vector  -> a linear slide (no slow-in / slow-out, no arc);
               a jump on a gravity arc is not flagged because its vertical speed keeps changing
  short holds  a pose held for less than ~0.4 s between two big moves -> no time to read it
  dead holds   long pauses with exactly zero change -> the character froze (no breath, no settle)
Background effects (rain, ripples, dapple light) also move: crop to the acting area with --crop."""
import json, math, subprocess

import numpy as np
from PIL import Image, ImageDraw


def probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height,r_frame_rate", "-of", "json", path], capture_output=True, text=True, check=True)
    s = json.loads(out.stdout)["streams"][0]
    n, d = s["r_frame_rate"].split("/")
    return int(s["width"]), int(s["height"]), float(n) / float(d)


def best_shift(f, prev, r=3):
    """Whole-frame (camera) shift between two frames, searched within ±r px on a half-size copy."""
    a, b = f[::2, ::2], prev[::2, ::2]
    best, bs = None, (0, 0)
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            A = a[r + dy:a.shape[0] - r + dy, r + dx:a.shape[1] - r + dx]
            B = b[r:b.shape[0] - r, r:b.shape[1] - r]
            e = np.abs(A - B).mean()
            if best is None or e < best - 0.05:
                best, bs = e, (dx * 2, dy * 2)
    return bs


def energy(path, crop=None, width=320, thresh=18, deshake=False):
    """-> (motion per frame, fps, camera shift per frame).  With deshake the previous frame is moved by the
    whole-frame shift first, so camera shake is not counted as character motion."""
    W, H, fps = probe(path)
    vf = []
    if crop:
        x, y, w, h = crop; vf.append(f"crop={w}:{h}:{x}:{y}"); W, H = w, h
    h2 = max(2, round(H * width / W / 2) * 2)
    vf.append(f"scale={width}:{h2}:flags=area")
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-i", path, "-vf", ",".join(vf), "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                         stdout=subprocess.PIPE)
    prev, m, sh, small = None, [], [], []
    size = width * h2
    while True:
        b = p.stdout.read(size)
        if len(b) < size:
            break
        f = np.frombuffer(b, np.uint8).astype(np.int16).reshape(h2, width)
        small.append(f[::2, ::2].astype(np.uint8))
        if prev is None:
            m.append(0.0); sh.append((0, 0))
        else:
            dx, dy = best_shift(f, prev) if deshake else (0, 0)
            sh.append((dx, dy))
            pv = np.roll(prev, (dy, dx), axis=(0, 1)) if (dx or dy) else prev
            mg = 8                                          # ignore the rolled-in border
            m.append(float((np.abs(f - pv)[mg:-mg, mg:-mg] > thresh).mean() * 100))
        prev = f
    p.wait()
    return np.array(m), fps, sh, small


def velocity(small, shifts, thresh=30, min_area=0.002):
    """Track the moving subject: the background is the per-pixel median of the clip, the subject is whatever
    differs from it.  -> array of (vx, vy) per frame in half-res px (NaN where nothing is on screen).
    A velocity *vector* tells a ballistic arc (vy keeps changing) from a linear slide (both constant)."""
    st = np.stack(small[::max(1, len(small) // 300)])
    bg = np.median(st, axis=0).astype(np.int16)
    cs = []
    for f in small:
        fg = np.abs(f.astype(np.int16) - bg) > thresh
        if fg.mean() < min_area:
            cs.append((np.nan, np.nan)); continue
        ys, xs = np.nonzero(fg); cs.append((xs.mean(), ys.mean()))
    cs = np.array(cs)
    v = np.vstack([[np.nan, np.nan], np.diff(cs, axis=0)])
    sh = np.array(shifts, float) / 2.0                     # camera shift measured at full res -> half res
    return v - sh


def runs(mask):
    out, s = [], None
    for i, v in enumerate(mask):
        if v and s is None:
            s = i
        if not v and s is not None:
            out.append((s, i - 1)); s = None
    if s is not None:
        out.append((s, len(mask) - 1))
    return out


def analyse(m, fps, vel=None, still=0.05, plateau_s=0.33, plateau_tol=0.15, min_speed=0.6, hold_min_s=0.4, big=None):
    """plateaus: the subject's velocity vector stays the same (both vx and vy within plateau_tol of the speed)
    for plateau_s or longer — a linear slide.  A jump on a gravity arc is not flagged: its vy keeps changing.
    short holds: a settle between two big moves that is shorter than hold_min_s.
    dead holds: a full second or more with zero change."""
    n = len(m)
    moving = m > still
    big = big if big is not None else max(1.0, 0.5 * float(np.percentile(m[moving], 95)) if moving.any() else 1.0)
    rep = {"fps": fps, "frames": n, "seconds": round(n / fps, 2), "mean_motion": round(float(m.mean()), 3),
           "moving_share": round(float(moving.mean()), 3), "plateaus": [], "short_holds": [], "dead_holds": []}
    if vel is not None:
        w = max(3, int(round(plateau_s * fps)))
        flag = np.zeros(n, bool)
        for i in range(1, n - w + 1):
            seg = vel[i:i + w]
            if np.isnan(seg).any():
                continue
            sp = np.hypot(seg[:, 0], seg[:, 1])
            if sp.min() < min_speed:
                continue
            tol = plateau_tol * sp.mean() + 0.35                # + half-res pixel rounding
            if seg[:, 0].std() < tol and seg[:, 1].std() < tol and np.ptp(sp) < 3 * tol:
                flag[i:i + w] = True
        for a, b in runs(flag):
            v = vel[a:b + 1]
            rep["plateaus"].append({"t0": round(a / fps, 2), "t1": round((b + 1) / fps, 2), "frames": b - a + 1,
                                    "speed": round(float(np.hypot(v[:, 0], v[:, 1]).mean() * 2), 1)})
    settled = m < max(still, 0.1 * big)
    for a, b in runs(settled):
        if a == 0 or b >= n - 1:
            continue
        L = b - a + 1
        before = m[max(0, a - int(fps * 0.5)):a]; after = m[b + 1:b + 1 + int(fps * 0.3)]
        if L >= 2 and len(before) and len(after) and before.max() >= big and after.max() >= big and L < hold_min_s * fps:
            rep["short_holds"].append({"t0": round(a / fps, 2), "frames": L, "seconds": round(L / fps, 2)})
    for a, b in runs(~moving):
        if b - a + 1 >= 1.0 * fps and a > 0 and b < n - 1:
            rep["dead_holds"].append({"t0": round(a / fps, 2), "seconds": round((b - a + 1) / fps, 2)})
    return rep


def plot(m, fps, rep, path, wpx=1600, hpx=360):
    im = Image.new("RGB", (wpx, hpx), (24, 26, 32)); d = ImageDraw.Draw(im)
    n = len(m); top = max(1e-6, float(np.percentile(m, 99)) * 1.15)
    X = lambda i: 40 + (wpx - 60) * i / max(1, n)
    Y = lambda v: hpx - 30 - (hpx - 50) * min(1.0, v / top)
    for p in rep["plateaus"]:
        d.rectangle((X(p["t0"] * fps), 10, X(p["t1"] * fps), hpx - 30), fill=(90, 40, 40))
    for h in rep["short_holds"]:
        x = X(h["t0"] * fps); d.rectangle((x, 10, x + max(2, X(h["frames"]) - X(0)), hpx - 30), fill=(90, 80, 30))
    for i, v in enumerate(m):
        d.line((X(i), hpx - 30, X(i), Y(v)), fill=(240, 180, 40))
    for s in range(0, int(n / fps) + 1):
        x = X(s * fps); d.line((x, hpx - 30, x, hpx - 24), fill=(160, 160, 160)); d.text((x + 2, hpx - 22), f"{s}s", fill=(160, 160, 160))
    d.text((44, 12), "motion per frame   red = constant-speed plateau   yellow = hold too short after a big move", fill=(220, 220, 220))
    im.save(path)


def audit(path, crop=None, plot_path=None, deshake=False):
    m, fps, sh, small = energy(path, crop, deshake=deshake)
    rep = analyse(m, fps, velocity(small, sh))
    if deshake:
        rep["camera_moves"] = [{"t": round(i / fps, 2), "dx": dx, "dy": dy} for i, (dx, dy) in enumerate(sh) if dx or dy]
    if plot_path:
        plot(m, fps, rep, plot_path); rep["plot"] = plot_path
    rep["verdict"] = ("stiff: constant-speed stretches found" if rep["plateaus"] else
                      "check holds" if rep["short_holds"] else "ok")
    return rep


# ------------------------------------------------------------------ project-level code checks
def audit_project(project_dir, times=None):
    """The checks KANA ran in code, on project.json itself:
      area     every squash pose keeps the area (sx * sy == 1) unless squash_area is off on purpose
      arcs     every jump (`move.arc` / `motion.arc_y`) is a real curve with gravity: it rises, peaks once,
               falls, and the vertical speed changes at a constant rate (screen y'' > 0)
      determinism  the same frames rendered twice are byte-identical (seeded shake / tremor / fx, springs)"""
    import hashlib
    from . import project as prj, timing as T, motion as M
    from .render import Renderer
    P = prj.load(project_dir)
    rep = {"area": [], "arcs": [], "determinism": [], "ok": True}
    for kind, objs in (("character", list(P["characters"].items())), ("prop", [(pr.get("id", i), pr) for i, pr in enumerate(P["props"])])):
        for oid, O in objs:
            for k in O.get("squash") or []:
                sx, sy = M.squash_scale(k[1], O.get("squash_area", True))
                ok = abs(sx * sy - 1.0) <= 1e-6 or O.get("squash_area") is False
                rep["area"].append({"who": f"{kind}:{oid}", "t": k[0], "sy": k[1], "sx": round(sx, 4), "ok": ok})
    arcs = [(f"clip[{i}]", c["move"], c["t0"], c["t1"]) for i, c in enumerate(P["clips"]) if (c.get("move") or {}).get("arc")]
    arcs += [(f"prop:{pr.get('id', i)}", {"from": [0, 0], "to": [pr["motion"].get("dx", 0), pr["motion"].get("dy", 0)],
              "arc": pr["motion"].get("arc_y"), "ease": pr["motion"].get("ease"), "ease_x": pr["motion"].get("ease_x"),
              "ease_y": pr["motion"].get("ease_y")}, 0, 1) for i, pr in enumerate(P["props"]) if (pr.get("motion") or {}).get("arc_y")]
    for who, mv, t0, t1 in arcs:
        ys = [M.path(mv.get("from", [0, 0]), mv.get("to", [0, 0]), j / 40, mv.get("ease"), mv.get("ease_x"),
                     mv.get("ease_y"), mv.get("arc"))[1] for j in range(41)]
        vy = np.diff(ys); ay = np.diff(vy)
        peaks = int(((vy[:-1] < 0) & (vy[1:] >= 0)).sum())     # rising (y decreasing) then falling
        lin_y = M.ease_name(mv.get("ease_y") if mv.get("ease_y") is not None else mv.get("ease")) == "linear"
        grav = bool((ay > -1e-6).all()) if lin_y else True
        rep["arcs"].append({"who": who, "single_peak": peaks == 1, "gravity": grav, "ok": peaks == 1 and grav})
    ts = times or [round(P["duration"] * f, 2) for f in (0.2, 0.5, 0.8)]
    for t in ts:
        hs = []
        for _ in range(2):
            R = Renderer(project_dir); hs.append(hashlib.sha256(R.frame(t).tobytes()).hexdigest()[:16])
        rep["determinism"].append({"t": t, "hash": hs[0], "ok": hs[0] == hs[1]})
    rep["ok"] = all(x["ok"] for k in ("area", "arcs", "determinism") for x in rep[k])
    return rep


def describe_project(rep):
    L = [f"area kept in squash: {sum(x['ok'] for x in rep['area'])}/{len(rep['area'])} poses"]
    L += [f"  ! {x['who']} at {x['t']}s sy={x['sy']} sx={x['sx']} does not keep the area" for x in rep["area"] if not x["ok"]]
    L.append(f"jump arcs: {sum(x['ok'] for x in rep['arcs'])}/{len(rep['arcs'])} rise-peak-fall with gravity")
    L += [f"  ! {x['who']} single_peak={x['single_peak']} gravity={x['gravity']}" for x in rep["arcs"] if not x["ok"]]
    L.append("determinism: " + ", ".join(f"{x['t']}s {'same' if x['ok'] else 'DIFFERENT'}" for x in rep["determinism"]))
    L.append("OK" if rep["ok"] else "FAILED")
    return "\n".join(L)


def describe(rep):
    L = [f"{rep['seconds']} s, {rep['frames']} frames @ {rep['fps']:.3g} fps, mean motion {rep['mean_motion']}",
         f"verdict: {rep['verdict']}"]
    for p in rep["plateaus"]:
        L.append(f"  plateau  {p['t0']:6.2f}–{p['t1']:6.2f}s  ({p['frames']} frames, same velocity ≈{p['speed']} px/frame) -> add ease / arc / anticipation")
    for h in rep["short_holds"]:
        L.append(f"  short hold at {h['t0']:6.2f}s  only {h['seconds']} s between two big moves -> hold ≥ 0.4 s so the pose reads")
    for h in rep["dead_holds"]:
        L.append(f"  frozen   at {h['t0']:6.2f}s  for {h['seconds']} s with zero change -> keep breath / a small settle alive")
    if rep.get("plot"):
        L.append(f"plot: {rep['plot']}")
    return "\n".join(L)
