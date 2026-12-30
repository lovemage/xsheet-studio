# -*- coding: utf-8 -*-
"""Live-action plate: a video used as the background (vlog mode).

    "background": {"type": "video", "src": "assets/plates/shot02.mp4", "in": 0.5, "rate": 1.0, "audio_gain_db": -16}

Plate(...).frame(t) -> PIL RGB at the project size.  Frame choice is pure arithmetic on t (source time =
in + t * rate, frame = floor(source time * source fps)), and frames are always decoded from a keyframe-free
sequential read, so the same t gives the same pixels on every run (`xsheet audit` hashes frames twice).

OpenCV (requirements-vlog.txt) is used when installed; otherwise every frame is pulled with ffmpeg (slower,
same pixels up to the decoder)."""
import collections, os, subprocess

import numpy as np
from PIL import Image

try:
    import cv2
except ImportError:          # vlog extras not installed: ffmpeg fallback
    cv2 = None


def need_cv2(what):
    if cv2 is None:
        raise SystemExit(f"{what} needs OpenCV:  pip install -r requirements-vlog.txt")
    return cv2


def is_video_bg(bg):
    return isinstance(bg, dict) and bg.get("type") == "video"


def bg_spec(P):
    """Normalized background object, or None for a still / empty background."""
    bg = P.get("background")
    if not is_video_bg(bg):
        return None
    return {"in": 0.0, "rate": 1.0, "audio_gain_db": None, **bg}


def probe(path):
    """-> (fps, frame count, width, height)"""
    if cv2 is not None:
        cap = cv2.VideoCapture(path)
        if cap.isOpened():
            fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
            n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            cap.release()
            return fps, n, w, h
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                        "stream=r_frame_rate,nb_read_packets,width,height", "-of", "csv=p=0", path],
                       capture_output=True, text=True, check=True).stdout.strip().split(",")
    w, h, fr, n = int(r[0]), int(r[1]), r[2], int(r[3])
    a, b = fr.split("/")
    return float(a) / float(b), n, w, h


class Plate:
    def __init__(self, path, size, t_in=0.0, rate=1.0, cache=36):
        if not os.path.exists(path):
            raise FileNotFoundError(path)
        self.path, self.size = path, tuple(size)
        self.t_in, self.rate = float(t_in), float(rate)
        self.fps, self.n, self.sw, self.sh = probe(path)
        self.cache = collections.OrderedDict(); self.cache_max = cache
        self.cap = None; self.pos = 0

    # -------------------------------------------------------------- time -> frame index
    def index(self, t):
        src = self.t_in + max(0.0, t) * self.rate
        return int(min(self.n - 1, max(0, np.floor(src * self.fps + 1e-6))))

    # -------------------------------------------------------------- decode
    def _read_cv2(self, idx):
        if self.cap is None or idx < self.pos or idx > self.pos + 120:
            if self.cap is not None:
                self.cap.release()
            self.cap = cv2.VideoCapture(self.path); self.pos = 0      # always walk from frame 0: no seek drift
        while self.pos < idx:
            self.cap.grab(); self.pos += 1
        ok, bgr = self.cap.read()
        self.pos += 1
        if not ok:
            raise RuntimeError(f"cannot decode frame {idx} of {self.path}")
        return bgr[..., ::-1]

    def _read_ffmpeg(self, idx):
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", self.path, "-vf", f"select=eq(n\\,{idx})", "-vsync", "0",
                              "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                             capture_output=True, check=True).stdout
        return np.frombuffer(raw, np.uint8).reshape(self.sh, self.sw, 3)

    def array(self, idx):
        """RGB uint8 array of source frame idx at the project size."""
        if idx in self.cache:
            self.cache.move_to_end(idx)
            return self.cache[idx]
        rgb = self._read_cv2(idx) if cv2 is not None else self._read_ffmpeg(idx)
        if (rgb.shape[1], rgb.shape[0]) != self.size:
            rgb = np.asarray(Image.fromarray(np.ascontiguousarray(rgb)).resize(self.size, Image.LANCZOS))
        rgb = np.ascontiguousarray(rgb)
        self.cache[idx] = rgb
        if len(self.cache) > self.cache_max:
            self.cache.popitem(last=False)
        return rgb

    def frame(self, t):
        return Image.fromarray(self.array(self.index(t)), "RGB")

    def close(self):
        if self.cap is not None:
            self.cap.release(); self.cap = None


def open_plate(project_dir, P):
    spec = bg_spec(P)
    if not spec:
        return None
    return Plate(os.path.join(project_dir, spec["src"]), P["size"], spec["in"], spec["rate"])
