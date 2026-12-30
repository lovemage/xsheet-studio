# -*- coding: utf-8 -*-
"""python -m xsheet host-build <project> --char ID

Raw shots (one base picture and EDITS of it, see gen.py) -> layers.  Every layer is the difference of two shots:
base minus "no twintails" = the twintails, "no twintails" minus "no arms" = the arms, and so on.  What was hidden
behind a layer is already drawn in the next shot, so nothing is ever missing when a layer moves.

  1  key out the green backdrop (or use the picture's own alpha)
  2  register every shot on the picture it was edited from (image AIs drift by a pixel or two)
  3  cut the layers, write rig/*.png (edit them in any paint program) and rig/rig.json
  4  write preview cels, register the character in project.json, draw out/host_<id>.png to look at

The "rig" block of shots.json says which shots make which layer - see docs/host-mode.md."""
import json, math, os, shutil, time

import numpy as np
from PIL import Image, ImageDraw

from . import gen, host as HO, project as prj
from .live import cv2


def key(path, green_parts=False):
    """picture file -> straight RGBA float.  green_parts: the character wears green, so only pixels next to the pure
    backdrop colour are keyed (small gaps between hair and body may then keep a green rim)."""
    im = Image.open(path)
    if (im.mode in ("RGBA", "LA", "PA") or "transparency" in im.info) and np.asarray(im.convert("RGBA"))[..., 3].min() < 250:
        return np.asarray(im.convert("RGBA"), np.float32) / 255
    a = np.asarray(im.convert("RGB"), np.float32) / 255
    d = a[..., 1] - np.maximum(a[..., 0], a[..., 2])
    if (d > 0.5).mean() < 0.02:
        raise SystemExit(f"{path}: no transparent and no green backdrop found")
    zone = cv2.dilate((d > (0.6 if green_parts else 0.22)).astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))) > 0
    al = np.where(zone, 1 - np.clip((d - 0.05) / 0.35, 0, 1), 1.0)
    a = a.copy(); a[..., 1] = np.where(zone, np.minimum(a[..., 1], np.maximum(a[..., 0], a[..., 2])), a[..., 1])
    return np.dstack([a, al]).astype(np.float32)


def pre(a):
    return np.dstack([a[..., :3] * a[..., 3:4], a[..., 3]])


def straight(p):
    """premultiplied -> straight RGBA"""
    p = np.clip(p, 0, 1); al = p[..., 3:4]
    return np.dstack([np.where(al > 1e-3, p[..., :3] / np.maximum(al, 1e-3), 0), al]).clip(0, 1).astype(np.float32)


def gray(a):
    return (np.clip(a[..., :3].mean(2) * a[..., 3] + 0.5 * (1 - a[..., 3]), 0, 1) * 255).astype(np.uint8)


def register(a, ref):
    """fit a onto ref: shift / rotation / scale from points that did not change.  -> (picture, moved px, left-over px)"""
    A, B = gray(ref), gray(a)
    pts = cv2.goodFeaturesToTrack(A, 900, 0.01, 8)
    if pts is None:
        return a, 0.0, 99.0
    q, ok, _ = cv2.calcOpticalFlowPyrLK(A, B, pts, None, winSize=(25, 25), maxLevel=3); ok = ok.ravel() == 1
    p0, p1 = pts[ok].reshape(-1, 2), q[ok].reshape(-1, 2)
    M, inl = cv2.estimateAffinePartial2D(p0, p1, method=cv2.RANSAC, ransacReprojThreshold=1.2) if len(p0) >= 12 else (None, None)
    if M is None or inl.sum() < 12:
        return a, 0.0, 99.0
    inl = inl.ravel() == 1; fit = p0 @ M[:, :2].T + M[:, 2]
    moved = float(np.abs(fit - p0).max()); left = float(np.median(np.linalg.norm(fit[inl] - p1[inl], axis=1)))
    if moved < 0.15:
        return a, moved, left
    w = cv2.warpAffine(pre(a), M, (ref.shape[1], ref.shape[0]), flags=cv2.INTER_CUBIC | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    return straight(w), moved, left


def disc(r):
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * max(1, int(round(r))) + 1,) * 2)


def changed(a, b, thr):
    return np.abs(pre(a) - pre(b)).max(2) > thr


def solid(d, u, min_area, close=6, fill=True):
    """noise out, gaps closed, outlines filled (same-coloured cloth over cloth shows no difference inside)"""
    m = cv2.morphologyEx(d.astype(np.uint8), cv2.MORPH_OPEN, disc(0.8 * u))
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, disc(close * u))
    n, lab, st, _ = cv2.connectedComponentsWithStats(m); m = np.isin(lab, [i for i in range(1, n) if st[i][4] > min_area * u * u]).astype(np.uint8)
    if fill:
        cs, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE); f = np.zeros_like(m); cv2.drawContours(f, cs, -1, 1, -1); m = f
    return m


def box_mask(shape, box):
    m = np.ones(shape, bool)
    if box:
        m[:] = False; x0, y0, x1, y1 = [int(v) for v in box]; m[max(0, y0):y1, max(0, x0):x1] = True
    return m


def build(project, char):
    root = os.path.abspath(project); folder = os.path.join(root, "assets", "characters", char); S, shots = gen.load_shots(folder)
    R = S.get("rig") or {}
    if not R:
        raise SystemExit('shots.json has no "rig" block - see docs/host-mode.md')
    A, notes = {}, []

    def shot(n):
        if n not in A:
            if n not in shots:
                raise SystemExit(f"the rig block names a shot that is not in shots.json: '{n}'")
            p = gen.find(folder, n)
            if not p:
                raise SystemExit(f"shot '{n}' is not drawn yet: python -m xsheet gen {project} --char {char} --only {n}")
            a = key(p, bool(R.get("green_parts"))); ref = next((r for r in shots[n].get("ref", []) if r in shots), None)
            if ref:
                b = shot(ref)
                if a.shape != b.shape:
                    a = straight(cv2.resize(pre(a), (b.shape[1], b.shape[0]), interpolation=cv2.INTER_AREA))
                a, moved, left = register(a, b); flag = "  <- CHECK: does not line up, draw it again (--redo)" if left > 0.8 or moved > 12 else ""
                notes.append((n, bool(flag))); print(f"  {n:16s} on {ref:10s} moved {moved:5.2f} px, left {left:4.2f} px{flag}")
            A[n] = a
        return A[n]
    base = shot("base"); H, W = base.shape[:2]; u = H / 1152; thr = float(R.get("threshold", 0.11))
    out = os.path.join(folder, "rig"); final, out = out, out + ".tmp"       # swapped in at the end: a failed build keeps the old rig
    shutil.rmtree(out, ignore_errors=True); os.makedirs(out)

    def save(name, a, alpha):
        """cropped straight-alpha PNG -> its rig.json entry"""
        al = np.clip(alpha, 0, 1); ys, xs = np.nonzero(al > 0.004)
        if not len(xs):
            raise SystemExit(f"layer '{name}' is empty: the two shots do not differ there")
        x0, y0, x1, y1 = max(0, xs.min() - 2), max(0, ys.min() - 2), min(W, xs.max() + 3), min(H, ys.max() + 3)
        im = np.dstack([a[..., :3], al])[y0:y1, x0:x1]
        Image.fromarray((np.clip(im, 0, 1) * 255 + 0.5).astype(np.uint8), "RGBA").save(os.path.join(out, name + ".png"), optimize=True)
        return {"src": name + ".png", "x": int(x0), "y": int(y0), "w": int(x1 - x0), "h": int(y1 - y0)}
    soft = lambda m, r=0.8: cv2.GaussianBlur(m.astype(np.float32), (0, 0), r * u)

    J = {"format": "xsheet-host/1", "size": [W, H], "pivots": R["pivots"], "chin": R["chin"], "neck": R["neck"], "hair": [], "arms": {}, "eyes": {}, "mouths": {}, "faces": {}}
    # hair, then the resting arms: what each peel step took away
    gone = np.zeros((H, W), np.uint8); bangs = np.zeros((H, W), np.float32)
    for L in R.get("hair", []):
        a, b = shot(L["with"]), shot(L["without"])
        m = solid(changed(a, b, thr) & box_mask((H, W), L.get("box")), u, 250, L.get("close", 6)); al = soft(cv2.dilate(m, disc(1))) * a[..., 3]
        J["hair"].append({**{k: v for k, v in L.items() if k not in ("with", "without", "box", "close")}, **save("hair_" + L["id"], a, al)})
        gone |= m
        if L["kind"] == "bangs":
            bangs = np.maximum(bangs, al)
    G = R["arms"]; gest = G.get("gestures") or {}; bare = shot(G["without"])
    for name, g in {"rest": {"shot": G["with"], "side": "B"}, **gest}.items():
        a = shot(g.get("shot", name)); d = changed(a, bare, thr) & box_mask((H, W), g.get("box"))
        m = solid(d, u, 700, 7); al = soft(cv2.dilate(m, disc(1))) * a[..., 3]
        J["arms"][name] = {**{k: v for k, v in g.items() if k not in ("shot", "box")}, **save("arm_" + name, a, al)}
        if name == "rest":
            gone |= m
    # body: the base itself, the fully peeled plate only where layers were lifted off
    plate = shot(R["plate"]); k = soft(cv2.dilate(gone, disc(4 * u)), 1.2)[..., None]; body = pre(base) * (1 - k) + pre(plate) * k
    al = body[..., 3:4]; body = np.where(al > 1e-3, body[..., :3] / np.maximum(al, 1e-3), 0)
    J["body"] = save("body", body, al[..., 0])
    # face patches
    if any(R.get(k) for k in ("eyes", "mouths", "faces")) and not R.get("face_box"):
        raise SystemExit('eyes / mouths / faces need "face_box" in the rig block')
    face = R.get("face_box") or [0, 0, W, H]; bx = lambda n: box_mask((H, W), n)

    def patch(name, n, box, grow):
        a = shot(n); m = solid(changed(a, base, thr) & bx(box), u, 12, 4); m = soft(cv2.dilate(m, disc(grow * u)), 1.4) * bx(face)
        return save(name, a, m * (1 - bangs) * a[..., 3])
    ex, mx = R.get("eyes_box") or face, R.get("mouth_box") or face; J["mouth_box"] = [int(v) for v in mx]
    for k_, n in R.get("eyes", {}).items():
        J["eyes"][k_] = patch("eyes_" + k_, n, ex, 3)
    for k_, n in R.get("mouths", {}).items():
        J["mouths"][k_] = patch("mouth_" + k_, n, mx, 3)
    for k_, f in R.get("faces", {}).items():
        J["faces"][k_] = {**{q: v for q, v in f.items() if q != "shot"}, **patch("face_" + k_, f["shot"], face, 4)}
    with open(os.path.join(out, "rig.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(J, f, ensure_ascii=False, indent=1)
    if os.path.isdir(final):                                 # layers may have been retouched by hand: never delete them
        bk = os.path.join(root, "out", "backups", f"rig_{char}_{time.strftime('%Y%m%d_%H%M%S')}"); n = 1
        while os.path.exists(bk + (f"_{n}" if n > 1 else "")):
            n += 1
        bk += f"_{n}" if n > 1 else ""; os.makedirs(os.path.dirname(bk), exist_ok=True); shutil.move(final, bk); print("old layers kept in " + bk)
    os.replace(out, final); out = final

    # preview cels for the editor + the character entry
    rig = HO.Rig(os.path.join(out, "rig.json")); cels = os.path.join(folder, "cels"); os.makedirs(cels, exist_ok=True)
    P = HO.PAD; pic = lambda **s: HO.to_image(rig.render(HO.neutral(rig, **s))).crop((P, P, P + W, P + H)); pics = {}
    some = next(iter(J["mouths"]), None); half, wide = (next((m for m in o if m in J["mouths"]), some) for o in (("mid", "s"), ("wide", "mid")))
    pics.update(stand_closed=pic(), stand_half=pic(mouth=half), stand_open=pic(mouth=wide), stand_blink=pic(eyes="closed"))
    for f in J["faces"]:
        pics[f + "_closed"] = pic(face=f)
    for g in gest:
        if not gest[g].get("tween"):
            pics["gesture_" + g] = pic(arms=(g, g))
    for n, im in pics.items():
        im.quantize(256, method=Image.Quantize.FASTOCTREE).save(os.path.join(cels, n + ".png"), optimize=True)
    rel = f"assets/characters/{char}"
    if os.path.exists(os.path.join(root, "project.json")):
        with open(os.path.join(root, "project.json"), encoding="utf-8") as f:
            Pj = json.load(f)
        C = Pj.setdefault("characters", {}).setdefault(char, {"name": char, "x": 0, "y": 0, "scale": 1.0, "z": 50, "breath": {"amp": 0}, "blink_auto": {"talking": True}, "nod": {"amp": 0, "min_gap": 0.9}})
        for k in ("host", "cels", "faces"):
            if not isinstance(C.get(k), dict):
                C[k] = {}
        C["host"]["rig"] = f"{rel}/rig/rig.json"; F = C["faces"]
        gone_ = [n for n, f in C["cels"].items() if n not in pics and f == f"{rel}/cels/{n}.png"]     # gestures / faces an earlier build made
        for n in gone_:
            del C["cels"][n]
        for n in [n for n, f in F.items() if f and all(v in gone_ for v in f.values())]:
            del F[n]
        C["cels"].update({n: f"{rel}/cels/{n}.png" for n in pics})
        F["default"] = {m: "stand_" + m for m in ("closed", "half", "open", "blink")}
        for f in J["faces"]:
            F[f] = {"closed": f + "_closed"}
        prj.save(root, Pj)
    # contact sheet
    items = list(pics.items()) + [("mouth " + m, pic(mouth=m).crop([int(v) for v in face])) for m in J["mouths"]] + [("via " + g, pic(arms=(g, g))) for g in gest if gest[g].get("tween")]
    cw, ch, n = 300, 400, 6; sheet = Image.new("RGB", (cw * n, (ch + 26) * math.ceil(len(items) / n)), (214, 219, 226)); d = ImageDraw.Draw(sheet)
    for i, (nm, im) in enumerate(items):
        im = im.copy(); im.thumbnail((cw, ch), Image.LANCZOS); x, y = i % n * cw, i // n * (ch + 26); sheet.paste(im, (x + (cw - im.width) // 2, y + 26), im); d.text((x + 8, y + 7), nm, fill=(30, 34, 44))
    os.makedirs(os.path.join(root, "out"), exist_ok=True); dst = os.path.join(root, "out", f"host_{char}.png"); sheet.save(dst)
    print(f"{len(J['arms'])} arm layers, {len(J['faces'])} expressions, {len(J['mouths'])} mouths, {len(J['hair'])} hair layers -> {out}\nlook at {dst}")
    return {"rig": J, "sheet": dst, "check": [n for n, bad in notes if bad]}
