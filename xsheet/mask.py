# -*- coding: utf-8 -*-
"""Masks cut out of the live-action plate, drawn back on top of things: the depth sandwich.

    "masks": [{"id": "skyline", "src": "assets/masks/shot02_skyline", "z": 35, "track_bind": false, "feather": 1.5},
              {"id": "fg_bank", "poly": [[0, 900], [700, 1080], [0, 1080]], "z": 70, "track_bind": true}]

A mask layer = the current plate frame, kept only where the mask is white.  At z 35 it hides text placed
at z 20 behind the trees / buildings; at z 70 it covers the character's feet with the real stone wall.

  src   a PNG (grey or alpha) drawn on the `track.ref` frame,  or a folder of per-frame PNGs named by plate
        frame index (00000.png ...) — what `xsheet mask --mode sky` writes; those already follow the camera
  poly  polygon(s) in project px (one list of points, or a list of them), drawn on the `track.ref` frame
  track_bind  still masks (src PNG / poly) follow the camera track when true
  feather     Gaussian blur of the mask edge in px;  grow: px to dilate (+) / erode (-) first
  invert      use the outside of the mask
  opacity     0..1 how strongly the cut-out covers what is behind it (0.5: text shows through the leaves)

Making masks (python -m xsheet mask <project> --mode ...):
  sky    every plate frame: everything that is NOT bright, low-saturation / blue sky -> per-frame folder.
         --region y0,y1 limits it to a band (e.g. only the skyline), --thresh tunes "how bright is sky".
  poly   rasterise a mask entry's `poly` to a PNG (to touch up by hand in any paint program)
  dark   every plate frame: dark silhouettes (audience heads, railings against a bright scene) inside --region
         y0,y1 -> per-frame folder; --thresh is the brightness below which a pixel counts as foreground.
         Only shapes that touch the bottom edge are kept (holes filled), so a dark speaker or truss behind the
         character is never pasted over him.
  rembg  every plate frame: AI cut-out of the foreground subject (optional dependency: rembg)
  magenta  keyed from image-AI paintings (the "magenta sky matte"): give one or more copies of plate frames in
         which an image model painted everything to REMOVE pure magenta #FF00FF (the sky; or everything except a
         foreground grill).  --src painted.png@SECONDS (repeat for several key frames).  Each painting is
         aligned to its plate frame (ECC), keyed (magenta -> 0, soft anti-aliased edge), and carried to every
         other frame by dense optical flow (DIS) from the nearest key frames — thin branches and tree tips
         survive where a brightness key cannot tell a white tree from a white sky."""
import os

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from .plate import Plate, bg_spec, need_cv2


def _polys(poly):
    if not poly:
        return []
    return [poly] if isinstance(poly[0][0], (int, float)) else poly


def raster_poly(poly, size):
    m = Image.new("L", tuple(size), 0); d = ImageDraw.Draw(m)
    for p in _polys(poly):
        d.polygon([tuple(q) for q in p], fill=255)
    return m


def _read_mask(path, size):
    im = Image.open(path)
    m = im.getchannel("A") if im.mode in ("RGBA", "LA") else im.convert("L")
    return m.resize(tuple(size), Image.LANCZOS) if m.size != tuple(size) else m


def finish(m, entry):
    g = int(entry.get("grow", 0))
    if g:
        m = m.filter(ImageFilter.MaxFilter(2 * g + 1) if g > 0 else ImageFilter.MinFilter(2 * -g + 1))
    fe = float(entry.get("feather", 0))
    if fe > 0:
        m = m.filter(ImageFilter.GaussianBlur(fe))
    if entry.get("invert"):
        m = m.point(lambda v: 255 - v)
    op = float(entry.get("opacity", 1.0))
    if op < 1.0:                       # partial occlusion: text behind leaves stays readable ("just behind", not gone)
        m = m.point(lambda v: int(v * op))
    return m


class MaskSource:
    """mask alpha for a plate frame index (cached; per-frame folders are read lazily)."""

    def __init__(self, project_dir, entry, size):
        self.e, self.size, self.dir = entry, tuple(size), project_dir
        self.static = None; self.folder = None; self.cache = {}
        src = entry.get("src")
        if src:
            p = os.path.join(project_dir, src)
            if os.path.isdir(p):
                self.folder = p
            elif os.path.exists(p):
                self.static = finish(_read_mask(p, size), entry)
        elif entry.get("poly"):
            self.static = finish(raster_poly(entry["poly"], size), entry)

    @property
    def per_frame(self):
        return self.folder is not None

    def alpha(self, idx):
        if self.static is not None:
            return self.static
        if self.folder is None:
            return None
        if idx not in self.cache:
            names = (f"{idx:05d}.png", f"{idx:04d}.png")
            p = next((os.path.join(self.folder, n) for n in names if os.path.exists(os.path.join(self.folder, n))), None)
            if p is None:                                   # shorter sequence: hold the last mask
                files = sorted(f for f in os.listdir(self.folder) if f.endswith(".png"))
                p = os.path.join(self.folder, files[min(idx, len(files) - 1)]) if files else None
            self.cache = {idx: finish(_read_mask(p, self.size), self.e) if p else None}
        return self.cache[idx]


# ------------------------------------------------------------------ making masks
def sky_mask(rgb, thresh=0.72, region=None, blue_bias=0.08, smooth=5):
    """255 where the pixel is NOT sky.  Sky = bright and (low saturation or bluish); then cleaned with
    morphology so leaves keep their holes but speckles go."""
    cv2 = need_cv2("mask --mode sky")
    a = rgb.astype(np.float32) / 255.0
    mx, mn = a.max(2), a.min(2)
    lum = 0.299 * a[..., 0] + 0.587 * a[..., 1] + 0.114 * a[..., 2]
    sat = (mx - mn) / (mx + 1e-6)
    blue = a[..., 2] - (a[..., 0] + a[..., 1]) / 2
    sky = (lum > thresh) & ((sat < 0.22) | (blue > blue_bias)) | ((blue > 0.12) & (lum > thresh - 0.15))
    m = (~sky).astype(np.uint8) * 255
    k = np.ones((3, 3), np.uint8)
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, k); m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, k)
    if smooth:
        m = cv2.medianBlur(m, smooth if smooth % 2 else smooth + 1)
    H = m.shape[0]
    if region:
        y0, y1 = int(region[0]), int(region[1])
        m[:max(0, y0)] = 0; m[min(H, y1):] = 255 if region_fill_below(region) else 0
    return m


def dark_mask(rgb, thresh=0.32, region=None, smooth=5, from_bottom=True, round_px=31):
    """255 where the pixel is dark (foreground silhouettes), limited to the y band in region; by default only
    shapes connected to the bottom edge of the frame are kept (from_bottom)."""
    cv2 = need_cv2("mask --mode dark")
    a = rgb.astype(np.float32) / 255.0
    lum = 0.299 * a[..., 0] + 0.587 * a[..., 1] + 0.114 * a[..., 2]
    m = (lum < thresh).astype(np.uint8) * 255
    k = np.ones((5, 5), np.uint8)
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, k); m = cv2.morphologyEx(m, cv2.MORPH_OPEN, k)
    if smooth:
        m = cv2.medianBlur(m, smooth if smooth % 2 else smooth + 1)
    if region:
        m[:max(0, int(region[0]))] = 0; m[min(m.shape[0], int(region[1])):] = 0
    if round_px:
        # keep blob-like shapes (heads) and drop thin ones (mic stands, truss bars)
        k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (int(round_px), int(round_px)))
        m = cv2.morphologyEx(m, cv2.MORPH_OPEN, k)
    if from_bottom:
        # foreground silhouettes (heads, railings) rise from the bottom edge: drop dark things floating higher up
        # (speakers, truss, shadows behind the character) and fill holes inside each kept silhouette
        n, lab, st, _ = cv2.connectedComponentsWithStats((m > 0).astype(np.uint8), 8)
        Hh = m.shape[0]; keep = np.zeros_like(m)
        for i in range(1, n):
            if st[i, cv2.CC_STAT_TOP] + st[i, cv2.CC_STAT_HEIGHT] >= Hh - 2 and st[i, cv2.CC_STAT_AREA] >= 400:
                keep[lab == i] = 255
        inv = cv2.bitwise_not(keep); ff = inv.copy(); fm = np.zeros((Hh + 2, m.shape[1] + 2), np.uint8)
        cv2.floodFill(ff, fm, (0, 0), 0)
        m = cv2.bitwise_or(keep, ff)
    return m


def magenta_key(rgb, lo=40, hi=110):
    """255 = keep (not magenta).  magenta-ness = min(R, B) - G, soft between lo..hi."""
    a = rgb.astype(np.float32)
    mag = np.minimum(a[..., 0], a[..., 2]) - a[..., 1]
    sky = np.clip((mag - lo) / float(hi - lo), 0, 1) * (np.minimum(a[..., 0], a[..., 2]) > 120)
    return ((1.0 - sky) * 255).astype(np.uint8)


def align_painting(cv2, painted, frame):
    """ECC (affine) of an AI painting onto its plate frame, using only the pixels it did not paint magenta."""
    keep = magenta_key(painted)
    g0 = cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY).astype(np.float32)
    g1 = cv2.cvtColor(painted, cv2.COLOR_RGB2GRAY).astype(np.float32)
    sc = 0.5
    s0, s1 = cv2.resize(g0, None, fx=sc, fy=sc), cv2.resize(g1, None, fx=sc, fy=sc)
    m = cv2.erode(cv2.resize(keep, None, fx=sc, fy=sc), np.ones((9, 9), np.uint8))
    warp = np.eye(2, 3, dtype=np.float32)
    try:
        _, warp = cv2.findTransformECC(s0, s1, warp, cv2.MOTION_AFFINE,
                                       (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 200, 1e-6), m, 5)
    except cv2.error:
        return painted
    warp[:, 2] /= sc
    H, W = frame.shape[:2]
    return cv2.warpAffine(painted, warp, (W, H), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
                          borderMode=cv2.BORDER_REPLICATE)


def flow_carry(cv2, dis, g_dst, g_key, mask_key):
    """mask drawn on the key frame -> the same mask on frame dst (dense optical flow dst -> key)."""
    flow = dis.calc(g_dst, g_key, None)
    H, W = g_dst.shape
    gx, gy = np.meshgrid(np.arange(W, dtype=np.float32), np.arange(H, dtype=np.float32))
    return cv2.remap(mask_key, gx + flow[..., 0], gy + flow[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def magenta_masks(plate, keys, log=print):
    """keys: [(painting path, seconds)] -> generator of (index, uint8 mask) for every plate frame"""
    cv2 = need_cv2("mask --mode magenta")
    W, H = plate.size
    K = []
    for path, sec in keys:
        idx = plate.index(sec)
        fr = plate.array(idx)
        pa = np.asarray(Image.open(path).convert("RGB").resize((W, H), Image.LANCZOS))
        pa = align_painting(cv2, pa, fr)
        m = magenta_key(pa)
        m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        K.append((idx, cv2.cvtColor(fr, cv2.COLOR_RGB2GRAY), m.astype(np.float32)))
        log(f"  key frame {idx} ({sec}s): kept {(m > 127).mean() * 100:.1f}%")
    K.sort(key=lambda k: k[0])
    dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    for i in range(plate.n):
        g = cv2.cvtColor(plate.array(i), cv2.COLOR_RGB2GRAY)
        before = [k for k in K if k[0] <= i]; after = [k for k in K if k[0] >= i]
        a = before[-1] if before else after[0]; b = after[0] if after else before[-1]
        ma = a[2] if a[0] == i else flow_carry(cv2, dis, g, a[1], a[2])
        if b[0] == a[0]:
            m = ma
        else:
            mb = b[2] if b[0] == i else flow_carry(cv2, dis, g, b[1], b[2])
            w = (i - a[0]) / float(b[0] - a[0])
            m = ma * (1 - w) + mb * w
        yield i, np.clip(m, 0, 255)


def region_fill_below(region):
    return len(region) > 2 and bool(region[2])


def make(project_dir, mode, mask_id=None, out=None, thresh=0.72, region=None, log=print, every=1, temporal=0, src=None):
    from . import project as prj
    P = prj.load(project_dir)
    W, H = P["size"]
    spec = bg_spec(P)
    if mode == "poly":
        M = next((m for m in P.get("masks", []) if m.get("id") == mask_id), None)
        if not M or not M.get("poly"):
            raise SystemExit(f"mask '{mask_id}' with a poly not found")
        rel = out or f"assets/masks/{mask_id}.png"
        dst = os.path.join(project_dir, rel); os.makedirs(os.path.dirname(dst), exist_ok=True)
        raster_poly(M["poly"], (W, H)).save(dst); log(dst)
        return rel
    if not spec:
        raise SystemExit("mask: background is not a video plate")
    plate = Plate(os.path.join(project_dir, spec["src"]), (W, H))
    name = mask_id or {"sky": "skyline", "dark": "foreground", "magenta": "skyline"}.get(mode, "subject")
    rel = out or f"assets/masks/{name}"
    dst = os.path.join(project_dir, rel); os.makedirs(dst, exist_ok=True)
    if mode == "magenta":
        if not src:
            raise SystemExit("mask --mode magenta needs --src painted.png[@seconds] (repeatable)")
        keys = []
        for s_ in src:
            path, _, sec = s_.partition("@")
            path = path if os.path.isabs(path) else os.path.join(project_dir, path)
            keys.append((path, float(sec) if sec else float((P.get("track") or {}).get("ref", 0.0))))
        for i, m in magenta_masks(plate, keys, log):
            Image.fromarray(m.astype(np.uint8), "L").save(os.path.join(dst, f"{i:05d}.png"))
            if i % 30 == 0:
                log(f"  mask frame {i}/{plate.n}")
        plate.close()
        entries = P.setdefault("masks", [])
        if not any(m.get("id") == name for m in entries):
            entries.append({"id": name, "name": name, "src": rel, "z": 35, "track_bind": False, "feather": 1.0, "visible": True})
            prj.save(project_dir, P)
        log(f"{plate.n} masks -> {rel}")
        return rel
    seg = None
    if mode == "rembg":
        try:
            from rembg import remove, new_session
        except ImportError:
            raise SystemExit("mask --mode rembg needs:  pip install rembg  (see requirements-vlog.txt)")
        seg = new_session("u2net")
    hist = []
    for i in range(plate.n):
        rgb = plate.array(i)
        if mode == "sky":
            m = sky_mask(rgb, thresh, region).astype(np.float32)
        elif mode == "dark":
            m = dark_mask(rgb, thresh, region).astype(np.float32)
        elif mode == "rembg":
            m = np.asarray(remove(Image.fromarray(rgb), session=seg, only_mask=True)).astype(np.float32)
        else:
            raise SystemExit(f"unknown mask mode {mode}")
        hist.append(m); hist = hist[-(2 * temporal + 1):]
        if temporal and mode == "sky":                     # damp per-frame flicker of thin branches
            m = np.mean(hist, 0)
        Image.fromarray(np.clip(m, 0, 255).astype(np.uint8), "L").save(os.path.join(dst, f"{i:05d}.png"))
        if i % 30 == 0:
            log(f"  mask frame {i}/{plate.n}")
    plate.close()
    entries = P.setdefault("masks", [])
    if not any(m.get("id") == name for m in entries):
        entries.append({"id": name, "name": name, "src": rel, "z": 35 if mode == "sky" else 70,
                        "track_bind": False, "feather": 1.0, "visible": True})
        prj.save(project_dir, P)
    log(f"{plate.n} masks -> {rel}")
    return rel
