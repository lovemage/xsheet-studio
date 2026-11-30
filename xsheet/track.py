# -*- coding: utf-8 -*-
"""Camera tracking for live-action plates: measure the handheld move frame by frame so drawn things
(characters, their shadows, text, still masks) move with the real world instead of floating.

    python -m xsheet track <project> [--sigma 0.8] [--debug-video out/track_debug.mp4]

Method (per pair of neighbouring plate frames, on a 960 px wide grey copy):
  goodFeaturesToTrack -> calcOpticalFlowPyrLK (forward + backward check) -> estimateAffinePartial2D (RANSAC),
  i.e. a similarity transform (move, uniform scale, roll).  RANSAC drops walking people; areas that move by
  themselves can also be excluded with `track.exclude` polygons, or tracking limited to `track.include`
  polygons (screen px) — e.g. only the far shoreline when near trees slide by with parallax.
  track.model: "similarity" (default) | "no_roll" (move + zoom, for gimbal footage) | "translation".  The pair transforms are chained into one
  transform per frame (frame 0 -> frame k), lightly Gaussian-smoothed, and written as

    {"format": "xsheet-track/1", "plate": "...", "fps": 30, "size": [W, H], "frames": [[dx, dy, scale, rot_deg], ...]}

  where a point p of frame 0 lands at  scale * R(rot) * (p - c) + c + (dx, dy)  in frame k  (c = frame centre).

Project side:
    "track": {"src": "assets/tracks/shot02.track.json", "enabled": true, "strength": 1.0, "ref": 0.0}
`ref` (seconds) is the moment at which positions in project.json are authored (default 0).  Every object
with "track_bind": true follows the camera; a number (e.g. 0.6) follows partly — a cheap parallax for things
meant to be further away.  "enabled": false renders the untracked (floating) version for comparisons."""
import json, math, os

import numpy as np

from .plate import need_cv2, Plate, bg_spec

FORMAT = "xsheet-track/1"
WORK_W = 960


# ------------------------------------------------------------------ measuring
def _pair(cv2, g0, g1, mask, model="similarity"):
    p0 = cv2.goodFeaturesToTrack(g0, maxCorners=700, qualityLevel=0.008, minDistance=10, mask=mask, blockSize=7)
    if p0 is None or len(p0) < 8:
        return None, 0, None
    p1, st, _ = cv2.calcOpticalFlowPyrLK(g0, g1, p0, None, winSize=(21, 21), maxLevel=4)
    pb, stb, _ = cv2.calcOpticalFlowPyrLK(g1, g0, p1, None, winSize=(21, 21), maxLevel=4)
    fb = np.linalg.norm((p0 - pb).reshape(-1, 2), axis=1)
    ok = (st.ravel() == 1) & (stb.ravel() == 1) & (fb < 0.8)
    a, b = p0.reshape(-1, 2)[ok], p1.reshape(-1, 2)[ok]
    if len(a) < 8:
        return None, len(a), None
    M, inl = cv2.estimateAffinePartial2D(a, b, method=cv2.RANSAC, ransacReprojThreshold=1.2, maxIters=4000, confidence=0.995)
    pts = (a[inl.ravel() == 1], b[inl.ravel() == 1]) if inl is not None else None
    if M is not None and pts is not None and len(pts[0]) >= 4 and model != "similarity":
        ia, ib = pts
        s_ = math.hypot(M[0, 0], M[1, 0]) if model == "no_roll" else 1.0     # gimbal footage: no real roll
        t_ = np.median(ib - s_ * ia, axis=0)
        M = np.array([[s_, 0, t_[0]], [0, s_, t_[1]]], np.float64)
    return M, int(inl.sum()) if inl is not None else 0, pts


def _to3(M):
    return np.vstack([M, [0, 0, 1]])


def decompose(M, c):
    """2x3 similarity (full-res px) -> [dx, dy, scale, rot_deg] about centre c."""
    a, b = M[0, 0], M[1, 0]
    s = math.hypot(a, b); r = math.degrees(math.atan2(b, a))
    cx, cy = c
    mx = M[0, 0] * cx + M[0, 1] * cy + M[0, 2]; my = M[1, 0] * cx + M[1, 1] * cy + M[1, 2]
    return [mx - cx, my - cy, s, r]


def compose(dx, dy, s, rot_deg, c):
    """[dx, dy, scale, rot] about centre c -> 2x3 matrix."""
    r = math.radians(rot_deg); a, b = s * math.cos(r), s * math.sin(r)
    cx, cy = c
    return np.array([[a, -b, cx + dx - (a * cx - b * cy)], [b, a, cy + dy - (b * cx + a * cy)]], np.float64)


def gauss_smooth(v, sigma):
    if sigma <= 0 or len(v) < 3:
        return v
    r = int(math.ceil(sigma * 3)); k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2); k /= k.sum()
    pad = np.pad(v, (r, r), mode="edge")
    return np.convolve(pad, k, mode="valid")


def measure(plate_path, size, exclude=None, sigma=0.8, log=print, debug_video=None, include=None, model="similarity"):
    cv2 = need_cv2("xsheet track")
    W, H = size
    cap = cv2.VideoCapture(plate_path)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    k = WORK_W / W
    mask = None
    if include:                                  # only these screen areas give features (e.g. the far shore)
        mask = np.zeros((round(H * k), WORK_W), np.uint8)
        for poly in include:
            cv2.fillPoly(mask, [np.round(np.array(poly, np.float32) * k).astype(np.int32)], 255)
    if exclude:
        mask = np.full((round(H * k), WORK_W), 255, np.uint8) if mask is None else mask
        for poly in exclude:
            cv2.fillPoly(mask, [np.round(np.array(poly, np.float32) * k).astype(np.int32)], 0)
    cum = [np.eye(3)]; prev = None; stats = []; dbg_pts = [None]
    frames_rgb = [] if debug_video else None
    while True:
        ok, bgr = cap.read()
        if not ok:
            break
        if (bgr.shape[1], bgr.shape[0]) != (W, H):
            bgr = cv2.resize(bgr, (W, H), interpolation=cv2.INTER_AREA)
        if frames_rgb is not None:
            frames_rgb.append(bgr)
        g = cv2.cvtColor(cv2.resize(bgr, (WORK_W, round(H * k)), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
        if prev is not None:
            M, n_in, pts = _pair(cv2, prev, g, mask, model)
            if M is None:
                M = np.array([[1, 0, 0], [0, 1, 0]], np.float64); log(f"  frame {len(cum)}: lost track ({n_in} points), holding")
            S = np.diag([1 / k, 1 / k, 1]) @ _to3(M) @ np.diag([k, k, 1])      # back to full-res px
            cum.append(S @ cum[-1]); stats.append(n_in)
            dbg_pts.append(pts[1] / k if pts is not None else None)
        prev = g
    cap.release()
    c = (W / 2, H / 2)
    raw = np.array([decompose(C[:2], c) for C in cum])
    sm = np.stack([gauss_smooth(raw[:, j], sigma) for j in range(4)], 1)
    out = {"format": FORMAT, "fps": fps, "size": [W, H], "sigma": sigma, "model": model,
           "frames": [[round(float(v), 4) for v in row] for row in sm],
           "inliers": stats, "min_inliers": int(min(stats)) if stats else 0}
    if debug_video:
        write_debug(cv2, debug_video, frames_rgb, out, dbg_pts, fps)
    return out


def write_debug(cv2, path, frames, tr, pts, fps):
    """Tracking points (green) + a grid locked to frame 0 that should stay glued to the scene (yellow)."""
    W, H = tr["size"]; c = (W / 2, H / 2)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    vw = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), fps, (W, H))
    gx = np.linspace(W * 0.1, W * 0.9, 9); gy = np.linspace(H * 0.15, H * 0.85, 6)
    for i, bgr in enumerate(frames):
        im = bgr.copy(); M = compose(*tr["frames"][i], c)
        for x in gx:
            a = M @ [x, gy[0], 1]; b = M @ [x, gy[-1], 1]
            cv2.line(im, tuple(np.int32(a)), tuple(np.int32(b)), (0, 220, 255), 2, cv2.LINE_AA)
        for y in gy:
            a = M @ [gx[0], y, 1]; b = M @ [gx[-1], y, 1]
            cv2.line(im, tuple(np.int32(a)), tuple(np.int32(b)), (0, 220, 255), 2, cv2.LINE_AA)
        if pts[i] is not None:
            for p in pts[i][:400]:
                cv2.circle(im, (int(p[0]), int(p[1])), 3, (60, 255, 60), -1, cv2.LINE_AA)
        dx, dy, s, r = tr["frames"][i]
        cv2.putText(im, f"frame {i}  dx {dx:+.1f}  dy {dy:+.1f}  scale {s:.4f}  rot {r:+.2f}", (30, 50),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.1, (255, 255, 255), 3, cv2.LINE_AA)
        vw.write(im)
    vw.release()


def run(project_dir, sigma=0.8, debug_video=None, log=print):
    from . import project as prj
    P = prj.load(project_dir)
    spec = bg_spec(P)
    if not spec:
        raise SystemExit("track: background is not a video plate")
    T = P.get("track") or {}
    plate = os.path.join(project_dir, spec["src"])
    rel = T.get("src") or "assets/tracks/" + os.path.splitext(os.path.basename(spec["src"]))[0] + ".track.json"
    log(f"tracking {spec['src']} ...")
    tr = measure(plate, P["size"], T.get("exclude"), sigma, log,
                 os.path.join(project_dir, debug_video) if debug_video else None, T.get("include"), T.get("model", "similarity"))
    tr["plate"] = spec["src"]
    dst = os.path.join(project_dir, rel); os.makedirs(os.path.dirname(dst), exist_ok=True)
    with open(dst, "w", encoding="utf-8") as f:
        json.dump(tr, f, indent=0)
    if not P.get("track") or not P["track"].get("src"):
        P["track"] = {"enabled": True, "strength": 1.0, "ref": 0.0, **(P.get("track") or {}), "src": rel}
        prj.save(project_dir, P)
    fr = np.array(tr["frames"])
    log(f"{len(fr)} frames -> {rel}   (min inliers {tr['min_inliers']}; "
        f"dx {fr[:, 0].min():+.0f}..{fr[:, 0].max():+.0f}, dy {fr[:, 1].min():+.0f}..{fr[:, 1].max():+.0f}, "
        f"scale {fr[:, 2].min():.3f}..{fr[:, 2].max():.3f}, rot {fr[:, 3].min():+.2f}..{fr[:, 3].max():+.2f})")
    return tr


# ------------------------------------------------------------------ using a track while rendering
class Track:
    def __init__(self, data, spec, plate=None):
        self.d = data; self.frames = np.array(data["frames"], np.float64)
        self.c = (data["size"][0] / 2, data["size"][1] / 2)
        self.enabled = bool(spec.get("enabled", True))
        self.strength = float(spec.get("strength", 1.0))
        self.ref_t = float(spec.get("ref", 0.0))
        self.shake_sigma = float(spec.get("shake_sigma", data.get("shake_sigma", 0.12)))   # s: what counts as "shake"
        self.plate = plate

    @classmethod
    def load(cls, project_dir, P, plate):
        spec = P.get("track") or {}
        if not spec.get("src"):
            return None
        p = os.path.join(project_dir, spec["src"])
        if not os.path.exists(p):
            return None
        with open(p, encoding="utf-8") as f:
            return cls(json.load(f), spec, plate)

    def _idx(self, t):
        i = self.plate.index(t) if self.plate is not None else int(round(t * self.d["fps"]))
        return max(0, min(len(self.frames) - 1, i))

    def smooth_frames(self):
        """the slow camera move (pan / tilt / push) with the handheld shake taken out (Gaussian, shake_sigma s)."""
        if getattr(self, "_slow", None) is None:
            sig = float(self.shake_sigma) * self.d["fps"]
            self._slow = np.stack([gauss_smooth(self.frames[:, j], sig) for j in range(4)], 1)
        return self._slow

    def params(self, t, bind=1.0):
        """[dx, dy, scale, rot] taking authored positions (at `ref`) to time t, scaled by strength * bind.
        bind "shake": only the handheld jitter (frame move minus the move smoothed over track.shake_sigma s,
        default 0.12) — for a character that
        walks with the camera through a long pan instead of staying glued to one spot of the world."""
        if not self.enabled or not bind:
            return [0.0, 0.0, 1.0, 0.0]
        if bind == "shake":
            i = self._idx(t)
            Mt = _to3(compose(*self.frames[i], self.c)); Ms = _to3(compose(*self.smooth_frames()[i], self.c))
            dx, dy, s, r = decompose((Mt @ np.linalg.inv(Ms))[:2], self.c)
            k = self.strength
            return [dx * k, dy * k, s ** k, r * k]
        k = self.strength * (1.0 if bind is True else float(bind))
        Mt = _to3(compose(*self.frames[self._idx(t)], self.c))
        Mr = _to3(compose(*self.frames[self._idx(self.ref_t)], self.c))
        dx, dy, s, r = decompose((Mt @ np.linalg.inv(Mr))[:2], self.c)
        return [dx * k, dy * k, s ** k, r * k]

    def matrix(self, t, bind=1.0):
        return compose(*self.params(t, bind), self.c)


def bind_of(obj):
    """track_bind: true / false / number (partial follow) / "shake" (jitter only) -> factor or "shake"."""
    b = obj.get("track_bind", False)
    if b == "shake":
        return "shake"
    if b is True:
        return 1.0
    if not b:
        return 0.0
    return float(b)


def warp_layer(im, M):
    """Apply a 2x3 forward matrix (layer px -> screen px) to an RGBA / L PIL image of the frame size."""
    from PIL import Image
    if abs(M[0, 0] - 1) < 1e-6 and abs(M[1, 0]) < 1e-6 and abs(M[0, 2] - round(M[0, 2])) < 1e-6 \
            and abs(M[1, 2] - round(M[1, 2])) < 1e-6:
        dx, dy = int(round(M[0, 2])), int(round(M[1, 2]))
        if dx == 0 and dy == 0:
            return im
        out = Image.new(im.mode, im.size, 0); out.paste(im, (dx, dy)); return out
    try:
        import cv2
        a = np.asarray(im)
        w = cv2.warpAffine(a, M, im.size, flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        return Image.fromarray(w, im.mode)
    except ImportError:
        Mi = np.linalg.inv(_to3(M))[:2]
        return im.transform(im.size, Image.AFFINE, tuple(Mi.ravel()), resample=Image.BILINEAR)


def apply_point(M, x, y):
    return M[0, 0] * x + M[0, 1] * y + M[0, 2], M[1, 0] * x + M[1, 1] * y + M[1, 2]
