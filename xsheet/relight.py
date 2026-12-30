# -*- coding: utf-8 -*-
"""Make a drawn character belong to a live-action plate: light, edges, grain and shadows.

    "relight": {"mode": "auto_plate", "strength": 0.42, "sample_box": [0, 0, 1920, 1080], "target": 0.46,
                "light_wrap": {"amount": 0.28, "radius": 5},
                "rim_light":  {"side": "left", "rgb": [255, 232, 190], "amount": 0.25, "width": 4},
                "dapple":     {"amount": 0.35, "shade": 0.12, "rgb": [255, 236, 200]},
                "grain_match": 0.015}

  auto_plate   every frame, the plate's mean colour in sample_box is measured; the character is multiplied
               towards that colour cast and exposure (strength 0 = untouched, 1 = fully matched).
               target = the plate brightness that leaves the character's exposure as drawn.
  light_wrap   the blurred bright parts of the plate bleed `radius` px into the character's edge (screen) —
               the VFX trick that removes the cut-out sticker edge, strongest against bright sky.
  rim_light    a thin warm edge on the side the sun comes from (side: left | right | top).
  dapple       moving tree-shade spots on the character (same noise as look.dapple): `shade` darkens it all
               a little, the spots add sunlight back.
  grain_match  a little per-frame noise on the character so it shares the plate's texture.

Shadows (per character):
    "shadow": {"enabled": true, "contact_alpha": 0.6, "cast_alpha": 0.35, "angle_deg": 35, "scale_y": 0.26,
               "blur": 10, "rgb": [20, 24, 34], "contact_width": 1.1, "contact_height": 0.09, "feet_y": null}
  The character's own silhouette is flattened onto the ground from the feet (scale_y), leaned by angle_deg
  (0 = shadow falls straight back into the picture, 90 = to the right, 180 = towards the camera), blurred and
  multiplied onto the plate; a dark soft ellipse under the soles is the contact shadow that 'plants' him."""
import math

import numpy as np
from PIL import Image, ImageFilter

try:
    import cv2
except ImportError:
    cv2 = None

RELIGHT_DEFAULT = {"mode": "off", "strength": 0.42, "sample_box": None, "target": 0.46,
                   "light_wrap": None, "rim_light": None, "dapple": None, "grain_match": 0.0}
SHADOW_DEFAULT = {"enabled": False, "contact_alpha": 0.6, "cast_alpha": 0.35, "angle_deg": 35, "scale_y": 0.26,
                  "blur": 10, "rgb": [20, 24, 34], "contact_width": 1.1, "contact_height": 0.09, "feet_y": None}


def spec(P):
    R = {**RELIGHT_DEFAULT, **(P.get("relight") or {})}
    return R


def active(R):
    return R.get("mode", "off") != "off" or any(R.get(k) for k in ("light_wrap", "rim_light", "dapple", "grain_match"))


def _blur(a, r):
    if r <= 0:
        return a
    if cv2 is not None:
        k = int(r * 3) * 2 + 1
        return cv2.GaussianBlur(a, (k, k), r)
    im = Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8))
    return np.asarray(im.filter(ImageFilter.GaussianBlur(r))).astype(np.float32) / 255.0


def bbox(alpha, pad, W, H):
    ys, xs = np.nonzero(alpha > 8)
    if not len(xs):
        return None
    return max(0, xs.min() - pad), max(0, ys.min() - pad), min(W, xs.max() + pad + 1), min(H, ys.max() + pad + 1)


class Relighter:
    def __init__(self, R, size, noise=None):
        self.R, self.W, self.H = R, size[0], size[1]
        self.noise = noise
        self._stats_key = None

    def gains(self, plate):
        """per-channel multiplier for the character from the plate's colour cast and exposure."""
        R = self.R
        if R.get("mode") != "auto_plate" or plate is None:
            return np.ones(3, np.float32)
        x0, y0, x1, y1 = R.get("sample_box") or [0, 0, self.W, self.H]
        s = plate[int(y0):int(y1):8, int(x0):int(x1):8].astype(np.float32) / 255.0
        m = s.reshape(-1, 3).mean(0)
        lum = float(m @ np.array([0.299, 0.587, 0.114], np.float32)) + 1e-4
        cast = m / lum                                       # colour of the light, ~[1,1,1] for neutral
        expo = float(np.clip((lum / float(R.get("target", 0.46))) ** 0.5, 0.72, 1.22))
        k = float(R.get("strength", 0.42))
        return (1 + (cast * expo - 1) * k).astype(np.float32)

    def apply(self, layer, plate, t, idx):
        """layer: full-frame RGBA PIL with only the character; plate: HxWx3 uint8 (or None)."""
        R = self.R
        arr = np.asarray(layer)
        bb = bbox(arr[..., 3], 24, self.W, self.H)
        if bb is None:
            return layer
        x0, y0, x1, y1 = bb
        c = arr[y0:y1, x0:x1].astype(np.float32) / 255.0
        rgb, a = c[..., :3], c[..., 3]
        rgb = rgb * self.gains(plate)[None, None, :]
        pc = plate[y0:y1, x0:x1].astype(np.float32) / 255.0 if plate is not None else None
        LW = R.get("light_wrap")
        if LW and pc is not None and LW.get("amount", 0) > 0:
            rad = float(LW.get("radius", 5))
            # bright plate light, blurred so it 'arrives' from just outside the silhouette
            outside = pc * (1 - a[..., None])
            wt = _blur(1 - a, rad * 1.6)
            bl = _blur(outside, rad * 1.6) / np.maximum(wt[..., None], 1e-3)
            lum = bl @ np.array([0.299, 0.587, 0.114], np.float32)
            bl = bl * np.clip((lum - 0.35) / 0.5, 0, 1)[..., None]
            edge = a * np.clip(1 - _blur(a, rad), 0, 1) * 2.2
            edge = np.clip(edge, 0, 1)[..., None] * float(LW["amount"])
            rgb = 1 - (1 - rgb) * (1 - bl * edge)
        RL = R.get("rim_light")
        if RL and RL.get("amount", 0) > 0:
            w = max(1, int(RL.get("width", 4))); side = RL.get("side", "left")
            sh = np.zeros_like(a)
            if side == "left":
                sh[:, w:] = a[:, :-w]
            elif side == "right":
                sh[:, :-w] = a[:, w:]
            else:
                sh[w:, :] = a[:-w, :]
            rim = np.clip(a - sh, 0, 1)
            rim = _blur(rim, max(0.6, w / 3)) * a
            col = np.array(RL.get("rgb", [255, 232, 190]), np.float32) / 255.0
            rgb = 1 - (1 - rgb) * (1 - rim[..., None] * col * float(RL["amount"]))
        D = R.get("dapple")
        if D and self.noise is not None and D.get("amount", 0) > 0:
            ox = 160 + 28 * math.sin(0.55 * t) + 6 * t; oy = 120 + 14 * math.sin(0.41 * t + 1.1)
            n = self.noise[int(oy) + y0:int(oy) + y1, int(ox) + x0:int(ox) + x1]
            if n.shape == a.shape:
                spots = np.clip((n - 0.50) * 7, 0, 1) * float(D["amount"])
                rgb = rgb * (1 - float(D.get("shade", 0.12)))
                sun = np.array(D.get("rgb", [255, 236, 200]), np.float32) / 255.0
                rgb = 1 - (1 - rgb) * (1 - spots[..., None] * sun)
        g = float(R.get("grain_match") or 0)
        if g > 0:
            rng = np.random.default_rng(1000 + int(idx))
            rgb = rgb + rng.standard_normal(a.shape, dtype=np.float32)[..., None] * g
        out = arr.copy()
        out[y0:y1, x0:x1, :3] = (np.clip(rgb, 0, 1) * 255 + 0.5).astype(np.uint8)
        return Image.fromarray(out, "RGBA")


# ------------------------------------------------------------------ shadows
def shadow_spec(C):
    return {**SHADOW_DEFAULT, **(C.get("shadow") or {})}


def feet(alpha, feet_y=None):
    """-> (x_left, x_right, y_soles) from the lowest 2.5 % of the silhouette."""
    ys, xs = np.nonzero(alpha > 128)
    if not len(ys):
        return None
    yb = int(feet_y) if feet_y is not None else int(ys.max())
    top = ys.min(); band = max(4, int((yb - top) * 0.025))
    sel = (ys >= yb - band) & (ys <= yb)
    if not sel.any():
        return None
    return float(xs[sel].min()), float(xs[sel].max()), float(yb)


def shadow_layer(char_layer, S, size):
    """-> L-mode PIL 'darkness' (0..255) to multiply under the character, or None."""
    W, H = size
    a = np.asarray(char_layer.getchannel("A"))
    ft = feet(a, S.get("feet_y"))
    if ft is None:
        return None
    xl, xr, yf = ft
    if yf >= H - 2 and S.get("feet_y") is None:           # feet cut by the frame bottom: no ground to cast on
        return None
    out = np.zeros((H, W), np.float32)
    if S.get("cast_alpha", 0) > 0:
        k = float(S.get("scale_y", 0.26)); ang = math.radians(float(S.get("angle_deg", 35)))
        sx, sy = math.sin(ang), math.cos(ang)
        Mx = np.array([[1, -k * sx, k * sx * yf], [0, k * sy, yf * (1 - k * sy)]], np.float32)
        src = (a > 100).astype(np.float32)
        src[int(yf) + 1:] = 0
        if cv2 is not None:
            cast = cv2.warpAffine(src, Mx, (W, H), flags=cv2.INTER_LINEAR)
        else:
            Mi = np.linalg.inv(np.vstack([Mx, [0, 0, 1]]))[:2]
            cast = np.asarray(Image.fromarray((src * 255).astype(np.uint8)).transform((W, H), Image.AFFINE, tuple(Mi.ravel()),
                              resample=Image.BILINEAR)).astype(np.float32) / 255.0
        # fade with distance from the feet (penumbra grows, shadow thins)
        yy = np.arange(H, dtype=np.float32)[:, None]
        dist = np.abs(yy - yf) / max(1.0, (yf - (np.nonzero(a > 128)[0].min())) * k)
        cast *= np.clip(1.0 - 0.55 * dist, 0.25, 1.0)
        cast = _blur(cast, float(S.get("blur", 10)))
        out = np.maximum(out, cast * float(S["cast_alpha"]))
    if S.get("contact_alpha", 0) > 0:
        cx = (xl + xr) / 2; rw = (xr - xl) / 2 * float(S.get("contact_width", 1.1)) + 6
        rh = max(4.0, rw * 2 * float(S.get("contact_height", 0.09)))
        y0, y1 = int(max(0, yf - rh * 3)), int(min(H, yf + rh * 3)); x0, x1 = int(max(0, cx - rw * 2)), int(min(W, cx + rw * 2))
        if y1 > y0 and x1 > x0:
            gy, gx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
            e = ((gx - cx) / rw) ** 2 + ((gy - yf) / rh) ** 2
            blob = np.clip(1 - e, 0, 1) ** 1.5
            blob = _blur(blob, max(2.0, rh * 0.6))
            sub = out[y0:y1, x0:x1]
            out[y0:y1, x0:x1] = 1 - (1 - sub) * (1 - blob * float(S["contact_alpha"]))
    return Image.fromarray((np.clip(out, 0, 1) * 255).astype(np.uint8), "L")


def multiply_shadow(frame, dark, rgb):
    """frame RGBA PIL, dark L 0..255 -> frame darkened towards rgb (multiply)."""
    f = np.asarray(frame).astype(np.float32)
    d = np.asarray(dark).astype(np.float32)[..., None] / 255.0
    col = np.array(rgb, np.float32)[None, None, :] / 255.0
    f[..., :3] = f[..., :3] * (1 - d * (1 - col))
    return Image.fromarray(np.clip(f + 0.5, 0, 255).astype(np.uint8), "RGBA")


def shadow_as_layer(dark, rgb):
    """for the exploded view / alpha export: shadow as a normal RGBA layer."""
    W, H = dark.size
    lay = Image.new("RGBA", (W, H), tuple(int(v) for v in rgb) + (0,)); lay.putalpha(dark)
    return lay
