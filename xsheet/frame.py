# -*- coding: utf-8 -*-
"""Host frame: the character presents from a round or square window over the footage — not standing in the
scene — and the gesturing hand may break out of the window.  Three separate layers:

    "frame": {"shape": "circle", "cx": 330, "cy": 640, "r": 270,              # or "rect": x, y, w, h, radius
              "fill": "glass", "tint": [255, 255, 255, 70], "blur": 18,       # backplate: blurred plate + tint (or an RGBA colour)
              "border": {"width": 8, "color": [255, 255, 255, 255]},
              "shadow": {"blur": 24, "alpha": 0.45, "dy": 10},
              "pop": [[600, 0, 1024, 760]],                                  # drawing px allowed outside (the free arm)
              "pop_floor": 40}                                                # px above the window bottom where popping stops

  backplate (z - 0.6): shadow + glass/colour fill inside the window
  character (z):       everything outside the window is cut, except its `pop` areas above the window's lower edge
  border (z + 0.05):   the ring / rounded rectangle, hidden under the parts of the character that popped out, so a
                       waving hand passes in front of the frame while the body stays inside."""
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

SS = 3                                                    # supersampling for smooth window edges


def window_mask(F, size, inset=0.0):
    W, H = size
    m = Image.new("L", (W * SS, H * SS), 0); d = ImageDraw.Draw(m)
    if F.get("shape", "circle") == "circle":
        cx, cy, r = float(F["cx"]), float(F["cy"]), float(F["r"]) - inset
        d.ellipse(((cx - r) * SS, (cy - r) * SS, (cx + r) * SS, (cy + r) * SS), fill=255)
    else:
        x, y, w, h = (float(F[k]) for k in ("x", "y", "w", "h"))
        rad = max(0.0, float(F.get("radius", 28)) - inset)
        d.rounded_rectangle(((x + inset) * SS, (y + inset) * SS, (x + w - inset) * SS, (y + h - inset) * SS), rad * SS, fill=255)
    return m.resize((W, H), Image.LANCZOS)


def bounds(F):
    if F.get("shape", "circle") == "circle":
        return float(F["cx"]) - float(F["r"]), float(F["cy"]) - float(F["r"]), float(F["cx"]) + float(F["r"]), float(F["cy"]) + float(F["r"])
    x, y, w, h = (float(F[k]) for k in ("x", "y", "w", "h"))
    return x, y, x + w, y + h


def backplate(F, size, plate_rgba):
    W, H = size
    inside = window_mask(F, size)
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    S = F.get("shadow") or {}
    if S.get("alpha", 0.45) > 0:
        sh = inside.filter(ImageFilter.GaussianBlur(float(S.get("blur", 24))))
        sh = sh.point(lambda v: int(v * float(S.get("alpha", 0.45))))
        dark = Image.new("RGBA", (W, H), (0, 0, 0, 0)); dark.putalpha(sh)
        lay.alpha_composite(dark, (int(S.get("dx", 0)), int(S.get("dy", 10))))
    fill = F.get("fill", "glass")
    if fill == "glass" and plate_rgba is not None:
        g = plate_rgba.convert("RGB").filter(ImageFilter.GaussianBlur(float(F.get("blur", 18)))).convert("RGBA")
        g.alpha_composite(Image.new("RGBA", (W, H), tuple(F.get("tint", [255, 255, 255, 70]))))
    else:
        g = Image.new("RGBA", (W, H), tuple(fill if isinstance(fill, (list, tuple)) else [236, 240, 246, 255]))
    g.putalpha(inside)
    lay.alpha_composite(g)
    return lay


def pop_from_reference(char_layer, ref_layer, grow=7, thresh=30):
    """the gesturing arm: pixels of the current drawing that differ from the reference pose (e.g. stand_closed),
    drawn at the same place.  Hair, sleeves and body that did not move are NOT allowed out of the window."""
    import cv2
    a = np.asarray(char_layer).astype(np.int16); b = np.asarray(ref_layer).astype(np.int16)
    diff = (np.abs(a - b).max(2) > thresh) & (a[..., 3] > 40)
    m = diff.astype(np.uint8) * 255
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(m, 8)
    keep = np.zeros_like(m)
    for i in range(1, n):
        if st[i, cv2.CC_STAT_AREA] >= 300:              # the arm, not anti-aliasing specks
            keep[lab == i] = 255
    keep = cv2.dilate(keep, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * grow + 1, 2 * grow + 1)))
    return keep.astype(np.float32) / 255.0


def clip_character(char_layer, F, C, size, pop_mask=None):
    """-> (clipped character layer, alpha of the parts outside the window)"""
    W, H = size
    inside = np.asarray(window_mask(F, size)).astype(np.float32) / 255.0
    keep = inside.copy()
    s = float(C.get("scale", 1.0)); x0c, y0c = float(C.get("x", 0)), float(C.get("y", 0))
    _, _, _, wb = bounds(F)
    floor = wb - float(F.get("pop_floor", 40))
    if pop_mask is not None:
        pm = pop_mask.copy(); pm[int(max(0, floor)):] = 0
        keep = np.maximum(keep, pm)
    for bx0, by0, bx1, by1 in ([] if pop_mask is not None else F.get("pop", [])):
        X0 = int(max(0, x0c + bx0 * s)); X1 = int(min(W, x0c + bx1 * s))
        Y0 = int(max(0, y0c + by0 * s)); Y1 = int(min(H, y0c + by1 * s, floor))
        if X1 > X0 and Y1 > Y0:
            keep[Y0:Y1, X0:X1] = 1.0
    a = np.asarray(char_layer).astype(np.float32)
    al = a[..., 3] / 255.0
    out_alpha = al * keep
    pop = np.clip(out_alpha * (1.0 - inside), 0, 1)
    a[..., 3] = out_alpha * 255.0
    return Image.fromarray(np.clip(a + 0.5, 0, 255).astype(np.uint8), "RGBA"), pop


def border(F, size, pop):
    B = F.get("border") or {"width": 8, "color": [255, 255, 255, 255]}
    w = float(B.get("width", 8))
    if w <= 0:
        return None
    outer = np.asarray(window_mask(F, size, -w / 2)).astype(np.float32) / 255.0
    inner = np.asarray(window_mask(F, size, w / 2)).astype(np.float32) / 255.0
    # the arm that popped out crosses the whole width of the border: grow it by ~1.5 border widths so the
    # border is hidden under the arm on both sides of the window edge (not only outside it)
    import cv2
    k = int(w * 1.5) * 2 + 1
    hide = cv2.dilate((pop > 0.05).astype(np.uint8) * 255, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    hide = cv2.GaussianBlur(hide.astype(np.float32), (0, 0), 1.2) / 255.0
    ring = np.clip(outer - inner, 0, 1) * (1.0 - np.clip(hide, 0, 1))
    col = B.get("color", [255, 255, 255, 255])
    arr = np.zeros((size[1], size[0], 4), np.float32); arr[..., :3] = col[:3]
    arr[..., 3] = ring * (col[3] if len(col) > 3 else 255)
    return Image.fromarray(arr.astype(np.uint8), "RGBA")
