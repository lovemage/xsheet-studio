# -*- coding: utf-8 -*-
"""Continuous motion from ONE picture: a grid of poses drawn in a single generation keeps the same face, clothes and line
in every drawing, which frame-by-frame prompting does not.

  pose_sheet   stick figures that tell the image AI the exact pose of every cell (reference picture 1; the character is 2)
  cut          the finished sheet (or a GIF / short clip) -> keyed, same scale, feet on one line -> cels + actions in project.json"""
import json, math, os, shutil, subprocess, sys, tempfile

import numpy as np
from PIL import Image, ImageDraw

from .live import cv2

GROUND = 0.945                                              # floor line, fraction of a cell
THIGH, SHIN, UPPER, FORE, TORSO, HEAD = 0.185, 0.18, 0.125, 0.12, 0.235, (0.068, 0.085)
NEAR, FAR, BODY, SKIN, BACK = (255, 170, 30), (105, 55, 30), (235, 60, 150), (222, 120, 70), (236, 236, 236)

# degrees, 0 = down, 90 = forward (right), 180 = up: near thigh, near shin, far thigh, far shin, near arm x2, far arm x2, lean, lift
_CYCLE = {
    "walk": [(28, 20, -22, -38, -28, -4, 28, 52), (18, 4, -18, -58, -20, 0, 20, 44), (2, -2, 10, -52, 0, 14, 0, 18), (-12, -16, 28, -4, 20, 42, -20, 0)],
    "run": [(46, 20, -30, -86, -56, 30, 48, 128), (24, -2, -6, -98, -34, 44, 26, 108), (-8, -34, 36, -56, 4, 80, -4, 74), (-28, -70, 60, 2, 38, 118, -44, 36)]}
_LEAN = {"walk": 0.012, "run": 0.06}
_KEYS = {                                                   # (phase, near thigh, shin, far thigh, shin, near arm, far arm, lean, lift)
    "idle": [(0, 4, 0, -5, -8, 8, 18, -6, 6, 0, 0), (.5, 5, -2, -6, -10, 11, 24, -9, 10, .004, 0), (1, 4, 0, -5, -8, 8, 18, -6, 6, 0, 0)],
    "wave": [(0, 4, 0, -5, -8, 108, 142, -6, 6, 0, 0), (.25, 4, 0, -5, -8, 110, 164, -6, 6, 0, 0), (.5, 4, 0, -5, -8, 112, 186, -6, 6, 0, 0), (.75, 4, 0, -5, -8, 110, 164, -6, 6, 0, 0), (1, 4, 0, -5, -8, 108, 142, -6, 6, 0, 0)],
    "jump": [(0, 62, -44, 54, -50, -45, -20, -38, -12, .05, 0), (.34, 6, -14, -14, -46, 130, 160, 110, 146, .02, .07), (.67, 48, -36, 26, -54, 110, 140, 88, 120, .02, .11), (1, 56, -40, 48, -46, 40, 70, 30, 58, .05, 0)]}
KNOWN = sorted([*_CYCLE, *_KEYS])


def parse_actions(items):
    out = []
    for s in items:
        n, _, k = s.partition(":")
        if not n or not k.isdigit() or int(k) < 1:
            sys.exit(f"--actions wants NAME:FRAMES, e.g. walk:8 (got '{s}')")
        out.append((n, int(k)))
    return out


def poses(name, n):
    if name in _CYCLE:
        half = _CYCLE[name]; full = half + [(p[2], p[3], p[0], p[1], p[6], p[7], p[4], p[5]) for p in half]
        ph = np.arange(9) / 8; tab = np.array(full + full[:1], float)
        return [tuple(np.interp(i / n, ph, tab[:, c]) for c in range(8)) + (_LEAN[name], 0.0) for i in range(n)]
    if name in _KEYS:
        tab = np.array(_KEYS[name], float); last = n if name in ("idle", "wave") else max(1, n - 1)      # cycles do not repeat pose 1
        return [tuple(np.interp(i / last, tab[:, 0], tab[:, c]) for c in range(1, 11)) for i in range(n)]
    sys.exit(f"no stick-figure poses for '{name}' (known: {', '.join(KNOWN)}); describe that action in words instead")


def pose_sheet(out, actions, cols=4, cell=512):
    acts = parse_actions(actions); allp = [p for n, k in acts for p in poses(n, k)]; rows = math.ceil(len(allp) / cols); q = 2; C = cell * q
    im = Image.new("RGB", (cols * C, rows * C), BACK); d = ImageDraw.Draw(im)
    pt = lambda p, a, ln: (p[0] + ln * math.sin(math.radians(a)), p[1] + ln * math.cos(math.radians(a)))
    for i, (nt, ns, ft, fs, na, nf, fa, ff, lean, lift) in enumerate(allp):
        ox, oy = i % cols, i // cols; low = max(THIGH * math.cos(math.radians(a)) + SHIN * math.cos(math.radians(b)) for a, b in ((nt, ns), (ft, fs)))
        hip = (0.49 - lean, GROUND - 0.012 - low - lift); sh = (hip[0] + lean * 2, hip[1] - TORSO); hd = (sh[0] + 0.012 + lean * .4, sh[1] - HEAD[1] - 0.012)

        def bone(ps, col, w):
            ps = [((ox + x) * C, (oy + y) * C) for x, y in ps]; w *= C; d.line(ps, fill=col, width=round(w), joint="curve")
            for x, y in ps:
                d.ellipse((x - w / 2, y - w / 2, x + w / 2, y + w / 2), fill=col)

        def limb(p, a, b, l1, l2, col, foot=False):
            k = pt(p, a, l1); e = pt(k, b, l2); bone([p, k, e], col, 0.034)
            if foot:
                bone([e, pt(e, 90 + min(0, b) * 0.6, 0.05)], col, 0.028)
        limb(sh, fa, ff, UPPER, FORE, FAR); limb(hip, ft, fs, THIGH, SHIN, FAR, True); bone([sh, hip], BODY, 0.06)
        limb(hip, nt, ns, THIGH, SHIN, NEAR, True)
        x, y = (ox + hd[0]) * C, (oy + hd[1]) * C; d.ellipse((x - HEAD[0] * C, y - HEAD[1] * C, x + HEAD[0] * C, y + HEAD[1] * C), fill=SKIN)
        x += HEAD[0] * C * .6; r = .011 * C; d.ellipse((x - r, y - r, x + r, y + r), fill=(40, 30, 30))
        limb(sh, na, nf, UPPER, FORE, NEAR)
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True); im.resize((cols * cell, rows * cell), Image.LANCZOS).save(out)
    return out


# ------------------------------------------------------------------ finished sheet -> cels
def read_cells(src, grid, n):
    """-> list of straight RGBA float pictures, one per cell.  A figure that pokes over its cell border stays whole."""
    from .host_build import key
    if os.path.splitext(src)[1].lower() in (".gif", ".mp4", ".mov", ".webm"):
        with tempfile.TemporaryDirectory() as tmp:
            r = subprocess.run(["ffmpeg", "-v", "error", "-i", src, "-vsync", "0", "-pix_fmt", "rgba", os.path.join(tmp, "%05d.png")], capture_output=True, text=True)
            fr = sorted(os.listdir(tmp))
            if not fr:
                sys.exit(f"cannot read {src}: {r.stderr[:300]}")
            if len(fr) < n:
                sys.exit(f"{src} has {len(fr)} frames, --actions asks for {n}")
            print(f"{len(fr)} frames, taking {n} evenly"); return [key(os.path.join(tmp, fr[int(i * len(fr) / n)])) for i in range(n)]
    try:
        cols, rows = (int(v) for v in grid.lower().split("x"))
    except ValueError:
        sys.exit(f"--grid wants COLSxROWS, e.g. 4x4 (got '{grid}')")
    if cols < 1 or rows < 1:
        sys.exit(f"--grid wants COLSxROWS, e.g. 4x4 (got '{grid}')")
    if n > cols * rows:
        sys.exit(f"--actions asks for {n} frames, a {grid} sheet has {cols * rows}")
    a = key(src); H, W = a.shape[:2]; cw, ch = W / cols, H / rows
    cnt, lab, st, cen = cv2.connectedComponentsWithStats((a[..., 3] > 0.35).astype(np.uint8), connectivity=8)
    own = np.full(cnt, -1)
    for i in range(1, cnt):
        if st[i][4] >= 0.00012 * cw * ch:
            own[i] = min(rows - 1, int(cen[i][1] / ch)) * cols + min(cols - 1, int(cen[i][0] / cw))
    who = own[lab]; out = []; pad = int(0.35 * max(cw, ch)); b = np.pad(a, ((pad, pad), (pad, pad), (0, 0)))
    for i in range(n):
        near = cv2.dilate((who == i).astype(np.uint8), np.ones((3, 3), np.uint8)); m = np.pad(near, pad)
        x0, y0 = int(i % cols * cw), int(i // cols * ch); w2, h2 = int(cw) + 2 * pad, int(ch) + 2 * pad
        c = b[y0:y0 + h2, x0:x0 + w2].copy(); c[..., 3] *= m[y0:y0 + h2, x0:x0 + w2]; out.append(c)
    return out


def cut(project, char, src, grid, actions, height=900, hold=1, once=(), air=()):
    from . import project as prj
    acts = parse_actions(actions); names = [n for n, _ in acts]
    for n in [*once, *air]:
        if n not in names:
            sys.exit(f"'{n}' is not in --actions")
    cells = read_cells(src, grid, sum(k for _, k in acts)); info = []
    for i, c in enumerate(cells):
        ys, xs = np.nonzero(c[..., 3] > 0.5)
        if len(xs) < 200:
            sys.exit(f"cell {i + 1} is empty")
        top, bot = ys.min(), ys.max(); up = ys <= top + 0.45 * (bot - top)
        info.append((top, bot, float(np.median(xs[up])), xs.min(), xs.max()))         # x anchor = head and chest, not the swinging legs
    hs = np.array([b - t for t, b, *_ in info], float); s = height / np.median(hs[:acts[0][1]]); rel = f"assets/characters/{char}/motion"
    root = os.path.abspath(project); dst = os.path.join(root, rel); os.makedirs(dst, exist_ok=True)
    place = []; i = 0
    for n, k in acts:                                         # floor: the lowest foot; actions in the air: the floor of their first drawing
        for j in range(k):
            place.append(info[i][1] if n in air else info[i + j][1])
        i += k
    left = max(x - a[3] for a, x in ((a, a[2]) for a in info)); right = max(a[4] - a[2] for a in info); hi = max(f - a[0] for a, f in zip(info, place)); lo = max(a[1] - f for a, f in zip(info, place))
    W, H = int(math.ceil(2 * max(left, right) * s)) + 24, int(math.ceil((hi + lo) * s)) + 24; fx, fy = W / 2, H - 12 - lo * s
    cels, acts_out, frames, i = {}, {}, [], 0
    for n, k in acts:
        fr = []
        for j in range(k):
            c = cells[i]; p = np.dstack([c[..., :3] * c[..., 3:4], c[..., 3]])
            if s < 1:                                         # shrinking: blur first, warpAffine alone would alias
                p = cv2.GaussianBlur(p, (0, 0), 0.45 / s)
            M = np.array([[s, 0, fx - info[i][2] * s], [0, s, fy - place[i] * s]], np.float32)
            o = np.clip(cv2.warpAffine(p, M, (W, H), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT, borderValue=0), 0, 1); al = o[..., 3:4]
            im = Image.fromarray((np.dstack([np.where(al > 1e-3, o[..., :3] / np.maximum(al, 1e-3), 0).clip(0, 1), al]) * 255 + .5).astype(np.uint8), "RGBA")
            nm = f"{n}_{j + 1:02d}"; im.save(os.path.join(dst, nm + ".png"), optimize=True); cels[nm] = f"{rel}/{nm}.png"; fr.append(nm); frames.append(im); i += 1
        acts_out[n] = {"frames": fr, "hold": hold, "loop": n not in once, "align": "topleft", "breath": False}
    # checks a person would do on the light table
    warn = []; i = 0
    for n, k in acts:
        h = hs[i:i + k]
        if n not in air and n != "wave" and h.max() / h.min() > 1.12:
            warn.append(f"{n}: figure height changes {h.max() / h.min() - 1:.0%} between drawings")
        for j in range(k - (n in once)):
            a, b = np.asarray(frames[i + j]).astype(int), np.asarray(frames[i + (j + 1) % k]).astype(int)
            if k > 1 and np.abs(a - b).max(2).__gt__(40).mean() < 0.004:
                warn.append(f"{n}: drawings {j + 1} and {(j + 1) % k + 1} are almost the same")
        i += k
    pj = os.path.join(root, "project.json")
    if os.path.exists(pj):
        with open(pj, encoding="utf-8") as f:
            P = json.load(f)
        C = P.setdefault("characters", {}).setdefault(char, {"name": char, "x": 0, "y": 0, "scale": 1.0, "z": 50})
        C.setdefault("cels", {}).update(cels); C.setdefault("actions", {})
        for n, a in acts_out.items():
            C["actions"][n] = {**C["actions"].get(n, {}), **a}
        prj.save(root, P)
    os.makedirs(os.path.join(root, "out"), exist_ok=True); g = os.path.join(root, "out", f"motion_{char}.gif"); th = 360 / H; gs = []
    for im in frames:
        im = im.resize((round(W * th), 360), Image.LANCZOS); bg = Image.new("RGB", im.size, (214, 219, 226)); bg.paste(im, (0, 0), im); gs.append(bg)
    gs[0].save(g, save_all=True, append_images=gs[1:], duration=round(1000 * hold / 12), loop=0)
    print(f"{len(frames)} cels {W}x{H} -> {dst}\nactions: {', '.join(f'{n} ({k})' for n, k in acts)}\nlook at {g}")
    for w in warn:
        print("WARN: " + w)
    return {"cels": cels, "actions": acts_out, "warnings": warn, "preview": g}
