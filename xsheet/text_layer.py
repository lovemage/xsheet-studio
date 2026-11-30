# -*- coding: utf-8 -*-
"""Code-drawn text layers for vlog shots: titles that sit *inside* the picture.

    "texts": [{"id": "title", "text": "Garden Fair", "subtext": "CHIANG MAI 2026",
               "font": "C:/Windows/Fonts/NotoSerif-Italic.ttf", "size": 190, "color": [255, 255, 255, 240],
               "x": 180, "y": 300, "z": 20, "t_in": 0.2, "t_out": 5.8,
               "anim": {"in": "fade_slide_up", "out": "fade", "dur": 0.6},
               "track_bind": true,
               "reflection": {"water_y": 560, "alpha": 0.45, "amp": 8, "freq": 0.06, "speed": 3.2},
               "perspective": null}]

Fields
  text / subtext        main line / small spaced line (subtext_pos "above" | "below", subtext_size, subtext_spacing)
  font, size, weight    font file (project-relative or absolute; variable fonts take weight "Bold" etc.)
  color                 [r, g, b, a];  stroke: {width, color};  shadow: {dx, dy, blur, alpha}
  vertical              true = 直排 (one character per row) — 大樹舞台 style
  spacing               extra px between letters
  x, y                  top-left of the text block (ignored when `perspective` is set)
  anim.in               fade | fade_slide_up | typewriter | reveal (wipe left->right / top->bottom) | none
  anim.out              fade | none;  dur (s), dist (px for slide)
  reflection            mirrored copy under `water_y`, rippled by a horizontal sine (amp px, freq per px row,
                        speed per s), fading with depth (fade px, default 260)
  perspective           four screen points [TL, TR, BR, BL] the text block is warped onto (a homography,
                        cv2.getPerspectiveTransform + warpPerspective): lay a word flat on a road.
  grid                  {"alpha": 0.9, "rows": 6, "cols": 8} draws the yellow perspective grid (teaching shots)
  track_bind            follow the camera track (true / false / 0..1)
  ring                  3D text ribbon spinning round an object (回る文字):
                        {"cx": 960, "cy": 460, "rx": 240, "ry": 52, "speed_deg": 45, "hide_back": true,
                         "repeat": 1, "sep": "  ★  ", "persp": 0.18, "debug_show_back": false}
                        every letter sits on an ellipse (seen slightly from above); the front half (lower arc) is
                        drawn with perspective size + squash, the back half is hidden so the ribbon goes BEHIND
                        the object.  debug_show_back draws the back half faint and mirrored (teaching shots)."""
import math, os

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from . import motion as M

FONT_FALLBACK = [r"C:\Windows\Fonts\msjhbd.ttc", r"C:\Windows\Fonts\msjh.ttc", "/System/Library/Fonts/PingFang.ttc",
                 "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", "/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc"]


def load_font(project_dir, path, size, weight=None):
    cands = []
    if path:
        cands.append(path if os.path.isabs(path) else os.path.join(project_dir, path))
    cands += FONT_FALLBACK
    for p in cands:
        if p and os.path.exists(p):
            f = ImageFont.truetype(p, int(size))
            if weight:
                try:
                    f.set_variation_by_name(weight)
                except Exception:
                    try:
                        f.set_variation_by_name(weight.encode())
                    except Exception:
                        pass
            return f
    return ImageFont.load_default()


def _draw_run(text, font, color, spacing, vertical, stroke):
    """text -> tight RGBA image."""
    sw = int((stroke or {}).get("width", 0)); sc = tuple((stroke or {}).get("color", [0, 0, 0, 255]))
    probe = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
    if not text:
        return Image.new("RGBA", (1, 1), (0, 0, 0, 0))
    if vertical:
        boxes = [probe.textbbox((0, 0), ch, font=font, stroke_width=sw) for ch in text]
        step = max(b[3] - b[1] for b in boxes) + spacing + font.size * 0.12
        w = max(b[2] - b[0] for b in boxes); h = int(step * len(text) - spacing) + 4
        im = Image.new("RGBA", (int(w) + 8, h + 8), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
        for i, (ch, b) in enumerate(zip(text, boxes)):
            d.text((4 + (w - (b[2] - b[0])) / 2 - b[0], 4 + i * step - b[1]), ch, font=font, fill=tuple(color),
                   stroke_width=sw, stroke_fill=sc)
        return im
    if not spacing:
        b = probe.textbbox((0, 0), text, font=font, stroke_width=sw)
        im = Image.new("RGBA", (b[2] - b[0] + 8, b[3] - b[1] + 8), (0, 0, 0, 0))
        ImageDraw.Draw(im).text((4 - b[0], 4 - b[1]), text, font=font, fill=tuple(color), stroke_width=sw, stroke_fill=sc)
        return im
    adv = [font.getlength(ch) + spacing for ch in text]
    b = probe.textbbox((0, 0), text, font=font, stroke_width=sw)
    im = Image.new("RGBA", (int(sum(adv) - spacing + 8 + 2 * sw), b[3] - b[1] + 8), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    x = 4 + sw
    for ch, a in zip(text, adv):
        d.text((x, 4 - b[1]), ch, font=font, fill=tuple(color), stroke_width=sw, stroke_fill=sc); x += a
    return im


def with_shadow(im, sh):
    if not sh:
        return im
    dx, dy, bl, al = int(sh.get("dx", 0)), int(sh.get("dy", 4)), float(sh.get("blur", 6)), float(sh.get("alpha", 0.45))
    pad = int(bl * 3 + max(abs(dx), abs(dy)))
    out = Image.new("RGBA", (im.width + 2 * pad, im.height + 2 * pad), (0, 0, 0, 0))
    s = Image.new("RGBA", im.size, tuple(sh.get("color", [0, 0, 0])) + (0,))
    s.putalpha(im.getchannel("A").point(lambda v: int(v * al)))
    out.alpha_composite(s, (pad + dx, pad + dy)); out = out.filter(ImageFilter.GaussianBlur(bl)) if bl else out
    out.alpha_composite(im, (pad, pad))
    out.info["pad"] = pad
    return out


class TextLayer:
    def __init__(self, project_dir, entry, size):
        self.e, self.dir, self.size = entry, project_dir, tuple(size)
        self.cache = {}

    # -------------------------------------------------------------- the text block (no animation)
    def block(self, n_chars=None):
        e = self.e; key = ("block", n_chars)
        if key in self.cache:
            return self.cache[key]
        txt = e.get("text", "")
        if n_chars is not None:
            txt = txt[:n_chars]
        vertical = bool(e.get("vertical"))
        font = load_font(self.dir, e.get("font"), e.get("size", 120), e.get("weight"))
        main = _draw_run(txt, font, e.get("color", [255, 255, 255, 240]), e.get("spacing", 0), vertical, e.get("stroke"))
        sub = None
        if e.get("subtext"):
            sf = load_font(self.dir, e.get("subtext_font") or e.get("font"), e.get("subtext_size", max(18, int(e.get("size", 120) * 0.17))),
                           e.get("subtext_weight"))
            sub = _draw_run(e["subtext"], sf, e.get("subtext_color", e.get("color", [255, 255, 255, 240])),
                            e.get("subtext_spacing", int(e.get("size", 120) * 0.05)), False, e.get("stroke"))
        if sub is None:
            im = main; off = (0, 0)
        else:
            gap = int(e.get("subtext_gap", e.get("size", 120) * 0.08))
            W = max(main.width, sub.width); H = main.height + gap + sub.height
            im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            align = e.get("subtext_align", "center")
            sx = (W - sub.width) // 2 if align == "center" else 0
            mx = (W - main.width) // 2 if align == "center" else 0
            if e.get("subtext_pos", "above") == "above":
                im.alpha_composite(sub, (sx, 0)); im.alpha_composite(main, (mx, sub.height + gap)); off = (mx, sub.height + gap)
            else:
                im.alpha_composite(main, (mx, 0)); im.alpha_composite(sub, (sx, main.height + gap)); off = (mx, 0)
        im = with_shadow(im, e.get("shadow"))
        pad = im.info.get("pad", 0)
        self.cache[key] = (im, (off[0] + pad, off[1] + pad))
        return self.cache[key]

    # -------------------------------------------------------------- animation state at t
    def state(self, t):
        """-> None (not visible) or dict(alpha, dy, reveal 0..1, chars)"""
        e = self.e
        t_in = float(e.get("t_in", 0.0)); t_out = e.get("t_out")
        if t < t_in or (t_out is not None and t >= float(t_out)):
            return None
        A = e.get("anim") or {}
        dur = float(A.get("dur", 0.6)); kind = A.get("in", "fade")
        p = min(1.0, (t - t_in) / dur) if dur > 0 else 1.0
        st = {"alpha": 1.0, "dy": 0.0, "reveal": 1.0, "chars": None}
        if kind in ("fade", "fade_slide_up"):
            st["alpha"] = M.ease("out", p)
            if kind == "fade_slide_up":
                st["dy"] = (1 - M.ease("outExpo", p)) * float(A.get("dist", 40))
        elif kind == "typewriter":
            n = len(e.get("text", "")); cps = float(A.get("cps", max(1.0, n / max(dur, 1e-3))))
            st["chars"] = min(n, int((t - t_in) * cps) + 1)
        elif kind == "reveal":
            st["reveal"] = M.ease("inOut", p)
        if t_out is not None and A.get("out", "fade") == "fade":
            od = float(A.get("out_dur", dur * 0.8))
            q = (float(t_out) - t) / od if od > 0 else 1.0
            if q < 1.0:
                st["alpha"] *= M.ease("out", max(0.0, q))
        return st

    # -------------------------------------------------------------- full-frame layer
    def layer(self, t, grid=None):
        st = self.state(t)
        e = self.e
        g = grid if grid is not None else e.get("grid")
        W, H = self.size
        out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        if st is None and not (g and e.get("perspective")):
            return None
        if st is not None and e.get("ring"):
            return self.ring_layer(st, t, out)
        if st is not None:
            im, (ox, oy) = self.block(st["chars"])
            if st["reveal"] < 1.0:
                im = im.copy(); a = im.getchannel("A")
                if e.get("vertical"):
                    cut = int(im.height * st["reveal"]); a.paste(0, (0, cut, im.width, im.height))
                else:
                    cut = int(im.width * st["reveal"]); a.paste(0, (cut, 0, im.width, im.height))
                im.putalpha(a)
            if st["alpha"] < 0.999:
                im = im.copy(); im.putalpha(im.getchannel("A").point(lambda v: int(v * st["alpha"])))
            if e.get("perspective"):
                out = self.warp(im, e["perspective"], out)
            else:
                x = int(round(float(e.get("x", 0)) - ox)); y = int(round(float(e.get("y", 0)) - oy + st["dy"]))
                out.alpha_composite(im, (max(0, x), max(0, y)), (max(0, -x), max(0, -y)))
                if e.get("reflection"):
                    out = self.reflect(out, e["reflection"], t)
        if g and e.get("perspective"):
            self.draw_grid(out, e["perspective"], g if isinstance(g, dict) else {})
        return out

    def ring_layer(self, st, t, out):
        e = self.e; R = e["ring"]
        cx, cy, rx, ry = float(R.get("cx", 960)), float(R.get("cy", 540)), float(R.get("rx", 240)), float(R.get("ry", 50))
        seq = (e.get("text", "") + R.get("sep", "  ★  ")) * int(R.get("repeat", 1))
        if not seq:
            return out
        step = 360.0 / len(seq)
        th0 = float(R.get("phase_deg", 90)) + float(R.get("speed_deg", 45)) * (t - float(e.get("t_in", 0.0)))
        persp = float(R.get("persp", 0.18)); show_back = bool(R.get("debug_show_back")); hide = R.get("hide_back", True)
        size = float(e.get("size", 90))
        glyphs = []
        for i, ch in enumerate(seq):
            if ch == " ":
                continue
            th = math.radians(th0 - i * step)
            depth = math.sin(th)                       # +1 nearest the viewer (front, lower arc), -1 far side
            if depth < 0 and hide and not show_back:
                continue
            glyphs.append((depth, th, ch))
        glyphs.sort()                                  # far letters first
        for depth, th, ch in glyphs:
            k = 1.0 + persp * depth
            key = ("ring", ch, int(size * k))
            if key not in self.cache:
                f = load_font(self.dir, e.get("font"), max(6, int(size * k)), e.get("weight"))
                self.cache[key] = _draw_run(ch, f, e.get("color", [255, 255, 255, 240]), 0, False, e.get("stroke"))
            g = self.cache[key]
            squash = max(0.06, abs(depth))             # letters turn edge-on at the sides
            g = g.resize((max(1, int(g.width * squash)), g.height), Image.LANCZOS)
            a = st["alpha"]
            if depth < 0:                              # back side: mirrored, faint (only with debug_show_back)
                g = g.transpose(Image.FLIP_LEFT_RIGHT); a *= 0.35 if hide else 1.0
            elif hide:
                a *= min(1.0, depth / 0.12)            # soft hand-over at the silhouette edges
            slope = math.degrees(math.atan2(ry * math.cos(th), -rx * math.sin(th) or 1e-6))
            ang = -((slope + 90) % 180 - 90)
            g = g.rotate(ang, resample=Image.BICUBIC, expand=True)
            if a < 0.999:
                g = g.copy(); g.putalpha(g.getchannel("A").point(lambda v, a=a: int(v * a)))
            x = cx + rx * math.cos(th); y = cy + ry * math.sin(th)
            out.alpha_composite(g, (int(x - g.width / 2), int(y - g.height / 2)))
        sh = e.get("shadow")
        if sh:
            out = with_shadow(out, sh); pad = out.info["pad"]; out = out.crop((pad, pad, pad + self.size[0], pad + self.size[1]))
        return out

    def warp(self, im, quad, out):
        import cv2
        h, w = im.height, im.width
        src = np.float32([[0, 0], [w, 0], [w, h], [0, h]]); dst = np.float32(quad)
        Hm = cv2.getPerspectiveTransform(src, dst)
        # premultiplied warp so the edge stays clean
        a = np.asarray(im).astype(np.float32); a[..., :3] *= a[..., 3:4] / 255.0
        wpd = cv2.warpPerspective(a, Hm, out.size, flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        al = wpd[..., 3:4]; rgb = np.where(al > 0, wpd[..., :3] * 255.0 / np.maximum(al, 1e-3), 0)
        res = np.dstack([np.clip(rgb, 0, 255), np.clip(al, 0, 255)]).astype(np.uint8)
        lay = Image.fromarray(res, "RGBA"); out.alpha_composite(lay)
        return out

    def draw_grid(self, out, quad, g):
        import cv2
        rows, cols = int(g.get("rows", 6)), int(g.get("cols", 8)); al = int(255 * float(g.get("alpha", 0.9)))
        src = np.float32([[0, 0], [1, 0], [1, 1], [0, 1]]); Hm = cv2.getPerspectiveTransform(src, np.float32(quad))

        def P(u, v):
            q = Hm @ [u, v, 1]; return (q[0] / q[2], q[1] / q[2])
        d = ImageDraw.Draw(out); col = tuple(g.get("color", [255, 214, 0])) + (al,); wd = int(g.get("width", 3))
        ext = float(g.get("extend", 0.5))                    # grid runs past the text block
        for i in range(rows + 1):
            v = -ext + (1 + 2 * ext) * i / rows
            d.line([P(-ext, v), P(1 + ext, v)], fill=col, width=wd)
        for j in range(cols + 1):
            u = -ext + (1 + 2 * ext) * j / cols
            d.line([P(u, -ext), P(u, 1 + ext)], fill=col, width=wd)
        d.line([P(0, 0), P(1, 0), P(1, 1), P(0, 1), P(0, 0)], fill=(255, 120, 0, al), width=wd + 2)
        for c in quad:
            d.ellipse((c[0] - 9, c[1] - 9, c[0] + 9, c[1] + 9), fill=(255, 120, 0, al), outline=(0, 0, 0, al), width=2)

    def reflect(self, lay, R, t):
        """mirror everything above water_y below it, rippled and fading (the 'Autumn' shot of the reference)."""
        W, H = self.size
        wy = int(R.get("water_y", H * 0.55)); gap = int(R.get("gap", 6))
        arr = np.asarray(lay)
        top = arr[:wy]
        if not top[..., 3].any():
            return lay
        mir = top[::-1]                                     # row 0 = just above the water line
        n = min(len(mir), H - wy - gap)
        if n <= 0:
            return lay
        mir = mir[:n].copy()
        amp, freq, speed = float(R.get("amp", 8)), float(R.get("freq", 0.06)), float(R.get("speed", 3.2))
        yy = np.arange(n, dtype=np.float32)
        depth = np.clip(yy / 120.0, 0.25, 1.0)
        shifts = np.round(np.sin(yy * freq + t * speed) * amp * depth + np.sin(yy * freq * 2.7 - t * speed * 1.3) * amp * 0.3).astype(int)
        xx = np.arange(W)[None, :]
        src = np.clip(xx - shifts[:, None], 0, W - 1)
        mir = mir[np.arange(n)[:, None], src]
        # squash the reflection a little (water is seen at a grazing angle)
        sq = float(R.get("squash", 0.85))
        if sq != 1.0:
            mi = Image.fromarray(mir, "RGBA"); mi = mi.resize((W, max(1, int(n * sq))), Image.BILINEAR); mir = np.asarray(mi).copy(); n = mir.shape[0]
        fade = float(R.get("fade", 260)); al = float(R.get("alpha", 0.45))
        g = np.clip(1 - np.arange(n) / fade, 0, 1) * al
        mir[..., 3] = (mir[..., 3].astype(np.float32) * g[:, None]).astype(np.uint8)
        blur = float(R.get("blur", 1.2))
        ref = Image.fromarray(mir, "RGBA")
        if blur:
            ref = ref.filter(ImageFilter.GaussianBlur(blur))
        out = lay.copy(); out.alpha_composite(ref, (0, wy + gap))
        return out
