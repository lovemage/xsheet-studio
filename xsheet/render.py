# -*- coding: utf-8 -*-
"""Render a project to PNG frames + MP4.

    python -m xsheet render examples/milk-tea                 # native 30 fps (default)
    python -m xsheet render examples/milk-tea --fps 24
    python -m xsheet render examples/milk-tea --preview 3.5 20  # just these timestamps -> out/preview_*.png

Layers: background -> characters / props / occluders by z -> light pass (grade, dapple, lamps, haze,
vignette) -> rain -> camera crop -> subtitles.  editor/js/stage.js mirrors this file.

Vlog mode (v2): when a project uses a video plate, `track`, `masks`, `texts`, `relight`, a character `shadow` or
`track_bind`, frames are built by Renderer.layers(): plate -> every item on its own full-frame layer by z
(texts, plate masks, character shadow + character, props, occluders), camera-tracked and relit -> the same
post chain.  The same layer list drives the 3D exploded render (--explode) and alpha export (--alpha).
Projects without any of these fields render through the original path, pixel for pixel."""
import json, math, os, shutil, subprocess, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageChops

from . import project as prj, timing as T, motion as M
from . import plate as PL, track as TK, relight as RL, live as LV, host as HO
from .prng import mulberry32


# ------------------------------------------------------------------ sprites
def clean(im):
    """Kill the soft glow halo AI images often have: hard-ish alpha + 1 px erosion."""
    r, g, b, a = im.split()
    a = a.point(lambda v: 0 if v < 110 else 255 if v > 200 else int((v - 110) * 255 / 90))
    a = a.filter(ImageFilter.MinFilter(3))
    return Image.merge("RGBA", (r, g, b, a))


def tint(im, rgb, amt):
    if amt <= 0:
        return im
    base = im.convert("RGB")
    out = Image.blend(base, ImageChops.multiply(base, Image.new("RGB", im.size, tuple(rgb))), amt)
    out.putalpha(im.getchannel("A"))
    return out


def hue_shift_rgba(im, deg):
    """Rotate RGB hue by `deg` degrees while preserving alpha (Momotaro outfit/bottle color-shift trick)."""
    deg = float(deg) % 360.0
    if abs(deg) < 0.5:
        return im
    hsv = im.convert("RGB").convert("HSV")
    arr = np.array(hsv, dtype=np.uint8)
    arr[..., 0] = (arr[..., 0].astype(np.int32) + int(round(deg * 255.0 / 360.0))) % 256
    out = Image.fromarray(arr, "HSV").convert("RGB")
    out.putalpha(im.getchannel("A"))
    return out


def eval_hue(obj, t):
    """Evaluate static `hue_shift` or animated `hue_keyframes: [[t, deg], ...]`."""
    kfs = obj.get("hue_keyframes")
    if not kfs:
        return float(obj.get("hue_shift", 0.0))
    if t <= kfs[0][0]:
        return float(kfs[0][1])
    for i in range(len(kfs) - 1):
        t0, d0 = kfs[i]; t1, d1 = kfs[i + 1]
        if t0 <= t <= t1:
            p = (t - t0) / max(1e-6, t1 - t0)
            return float(d0 + (d1 - d0) * p)
    return float(kfs[-1][1])


def bbox_anchor(im):
    a = np.array(im.getchannel("A")) > 128
    ys, xs = np.nonzero(a)
    if not len(xs):
        return im.width / 2, im.height
    return (xs.min() + xs.max()) / 2, ys.max()


# ------------------------------------------------------------------ animation-principle image ops
def squash_im(im, anc, sy, keep_area=True, anchor="bottom"):
    """Squash / stretch a sprite around its feet (or centre).  -> (image, dx, dy) to add to the paste position
    so the anchor point stays where it was."""
    if abs(sy - 1.0) < 1e-3:
        return im, 0.0, 0.0
    sx, sy = M.squash_scale(sy, keep_area)
    w2, h2 = max(1, round(im.width * sx)), max(1, round(im.height * sy))
    out = im.resize((w2, h2), Image.LANCZOS)
    ax, ay = anc if anchor == "bottom" else (im.width / 2, im.height / 2)
    return out, ax - ax * w2 / im.width, ay - ay * h2 / im.height


def fade(im, a):
    out = im.copy()
    out.putalpha(im.getchannel("A").point(lambda v: int(v * a)))
    return out


def rotate_about(im, pivot, deg):
    """Rotate around a pivot (e.g. where a tail meets the body).  -> (image, pivot position inside it)."""
    px, py = pivot
    W2 = int(math.ceil(2 * max(px, im.width - px))) + 2
    H2 = int(math.ceil(2 * max(py, im.height - py))) + 2
    can = Image.new("RGBA", (W2, H2), (0, 0, 0, 0))
    can.paste(im, (round(W2 / 2 - px), round(H2 / 2 - py)))
    if abs(deg) >= 0.1:
        can = can.rotate(-deg, resample=Image.BICUBIC, expand=False)
    return can, (W2 / 2, H2 / 2)


def json_key(o):
    return json.dumps(o, sort_keys=True)


def active_smear(obj, t):
    for sm in obj.get("smear") or []:
        if sm.get("t0", 0) <= t < sm.get("t1", sm.get("t0", 0) + 0.05):
            return sm
    return None


class Renderer:
    def __init__(self, project_dir, variants=None, P=None):
        self.dir = os.path.abspath(project_dir)
        self.P = P = prj.load(self.dir) if P is None else prj.normalize(json.loads(json.dumps(P)))
        if variants:
            prj.apply_variants(P, self.dir, variants)
        self.W, self.H = P["size"]; self.fps = P["fps"]
        self.out_fps = 30                  # output frame rate; render() sets it.  Shake/smear/tremor run on it.
        self.cache = {}
        self.fx = T.fx_events(P)
        self.alpha_out = False; self.grid = None
        self.plate = PL.open_plate(self.dir, P)
        self.vlog = is_vlog(P)
        self._bg(); self._light_tex(); self._rain_tex()
        if self.vlog:
            self._vlog_setup()
        fonts = [P["subtitles"].get("font"), r"C:\Windows\Fonts\msjhbd.ttc", r"C:\Windows\Fonts\msjh.ttc",
                 "/System/Library/Fonts/PingFang.ttc", "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
                 "/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc"]
        self.font = None
        for f in fonts:
            if f and os.path.exists(f if os.path.isabs(f) else os.path.join(self.dir, f)):
                self.font = ImageFont.truetype(f if os.path.isabs(f) else os.path.join(self.dir, f), P["subtitles"]["size"]); break
        if not self.font:
            self.font = ImageFont.load_default()

    def path(self, rel):
        return os.path.join(self.dir, rel)

    def sprite(self, rel, scale, tint_amt=1.0):
        key = (rel, scale, tint_amt)
        if key not in self.cache:
            im = clean(Image.open(self.path(rel)).convert("RGBA"))
            im = im.resize((max(1, round(im.width * scale)), max(1, round(im.height * scale))), Image.LANCZOS)
            L = self.P["light"]
            im = tint(im, L["rgb"], L["amount"] * tint_amt)
            self.cache[key] = (im, bbox_anchor(im))
        return self.cache[key]

    def live(self, cid):
        """the Live engine of a character with "live" set (xsheet/live.py), or None"""
        C = self.P["characters"][cid]
        if not LV.enabled(C):
            return None
        key = ("live", cid)
        if key not in self.cache:
            self.cache[key] = LV.Live(self, cid)
        return self.cache[key]

    def host(self, cid):
        """the layered host of a character with "host": {"rig": ...} (xsheet/host.py), or None"""
        if not HO.enabled(self.P["characters"][cid]):
            return None
        key = ("host", cid)
        if key not in self.cache:
            self.cache[key] = HO.Host(self, cid)
        return self.cache[key]

    def host_sprite(self, cid, t, rest=False):
        """-> (tinted picture of the host at t, how far up-left of x / y it is pasted)"""
        im, pad = self.host(cid).frame(t, rest)
        L = self.P["light"]
        return tint(im, L["rgb"], L["amount"]), pad

    def cel(self, cid, name):
        C = self.P["characters"][cid]
        return self.sprite(C["cels"][name], C["scale"])

    def action_anchor(self, cid, action):
        key = ("anchor", cid, action)
        if key not in self.cache:
            A = self.P["characters"][cid]["actions"][action]
            anc = [self.cel(cid, f)[1] for f in A["frames"]]
            ys = sorted(a[1] for a in anc)
            self.cache[key] = (float(np.mean([a[0] for a in anc])), float(np.median(ys)))
        return self.cache[key]

    # -------------------------------------------------------------- background & occluders
    def _bg(self):
        W, H = self.W, self.H
        bg = self.P.get("background")
        if self.plate is not None:                    # video plate: frame 0 stands in for still-image users
            self.bg = self.plate.frame(0).convert("RGBA")
        else:
            bg = bg if isinstance(bg, str) else None
            self.bg = (Image.open(self.path(bg)).convert("RGBA").resize((W, H), Image.LANCZOS) if bg and os.path.exists(self.path(bg))
                       else Image.new("RGBA", (W, H), (40, 44, 52, 255)))
        self.occ = {}
        for o in self.P["occluders"]:
            m = Image.new("L", (W, H), 0)
            ImageDraw.Draw(m).polygon([tuple(p) for p in o["poly"]], fill=255)
            lay = Image.new("RGBA", (W, H), (0, 0, 0, 0)); lay.paste(self.bg, (0, 0), m)
            self.occ[o["id"]] = lay

    # -------------------------------------------------------------- light pass textures
    def _light_tex(self):
        W, H, LG = self.W, self.H, self.P["look"]
        rng = np.random.default_rng(3)
        n = Image.fromarray((rng.random((H // 8 + 40, W // 8 + 100)) * 255).astype(np.uint8))
        n = n.filter(ImageFilter.GaussianBlur(2.2)).resize(((W // 8 + 100) * 8, (H // 8 + 40) * 8), Image.BICUBIC)
        self.noise = np.asarray(n).astype(np.float32) / 255.0
        m = np.zeros((H, W), np.float32); x0, y0, x1, y1 = LG["dapple_box"]; m[y0:y1, x0:x1] = 1
        self.dap = np.asarray(Image.fromarray((m * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(60))) / 255.0
        YY, XX = np.mgrid[0:H, 0:W].astype(np.float32)
        self.lamp = np.zeros((H, W), np.float32)
        for (lx, ly, r, k) in LG["lamps"]:
            self.lamp += k * np.exp(-(((XX - lx) / r) ** 2 + ((YY - ly) / (r * 0.8)) ** 2))
        d = np.sqrt(((XX - W / 2) / (W / 2)) ** 2 + ((YY - H / 2) / (H / 2)) ** 2) / math.sqrt(2)
        v = np.clip((d - 0.3) / 0.7, 0, 1); self.vig = v * v * (3 - 2 * v)

    def light_pass(self, img, t):
        LG, W, H = self.P["look"], self.W, self.H
        a = np.asarray(img.convert("RGB")).astype(np.float32) / 255.0
        p = T.smooth(t / self.P["duration"])
        a = a * (np.array(LG["golden_gain"]) * (1 - p) + np.array(LG["dusk_gain"]) * p)
        if LG["dapple_amount"] > 0:
            ox = 160 + 28 * math.sin(0.55 * t) + 6 * t; oy = 120 + 14 * math.sin(0.41 * t + 1.1)
            n = self.noise[int(oy):int(oy) + H, int(ox):int(ox) + W]
            dap = np.clip((n - 0.50) * 7, 0, 1) * self.dap * LG["dapple_amount"] * (1 - p) ** 1.3
            a = 1 - (1 - a) * (1 - dap[..., None] * np.array(LG["sun_rgb"]) / 255.0)
        flick = 1 + 0.035 * math.sin(13.1 * t) * math.sin(7.7 * t + 0.4)
        la = (LG["lamp_min"] + (LG["lamp_max"] - LG["lamp_min"]) * p) * flick
        if la > 0 and LG["lamps"]:
            a = a + self.lamp[..., None] * la * np.array(LG["lamp_rgb"]) / 255.0
        if LG["saturation"] != 1.0:
            lum = (a @ np.array([0.299, 0.587, 0.114], np.float32))[..., None]
            a = lum + (a - lum) * LG["saturation"]
        if LG["haze"] > 0:
            a = a * (1 - LG["haze"]) + np.array(LG["haze_rgb"]) / 255.0 * LG["haze"]
        if LG["vignette"] > 0:
            a = a * (1 - LG["vignette"] * self.vig)[..., None]
        if LG.get("cctv"):
            c = LG["cctv"]; amt = float(c.get("amount", 0.85))
            lum = (a @ np.array([0.299, 0.587, 0.114], np.float32))[..., None]
            tint_rgb = np.array(c.get("tint_rgb", [130, 240, 175]), np.float32) / 255.0
            mono = lum * tint_rgb
            a = a * (1 - amt) + mono * amt
            scan = float(c.get("scanline_alpha", 0.22))
            if scan > 0:
                lines = np.ones((H, 1, 1), np.float32)
                lines[::3, 0, 0] = 1.0 - scan
                a = a * lines
            gr = float(c.get("grain", 0.04))
            if gr > 0:
                rng = np.random.default_rng(int(t * 30) + 17)
                a = a + (rng.random((H, W, 1), dtype=np.float32) - 0.5) * gr
        return Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8), "RGB").convert("RGBA")

    def water_ripple_bg(self, t):
        """Momotaro water-surface code ripple: horizontal sine displacement on [y_from..y_to]."""
        wr = self.P["look"].get("water_ripple")
        if not wr:
            return self.bg.copy()
        W, H = self.W, self.H
        y0 = max(0, int(wr.get("y_from", H * 0.55)))
        y1 = min(H, int(wr.get("y_to", H)))
        if y1 <= y0:
            return self.bg.copy()
        amp = float(wr.get("amp", 6.0))
        freq = float(wr.get("freq", 0.06))
        speed = float(wr.get("speed", 3.2))
        arr = np.array(self.bg)
        band = arr[y0:y1]
        bh = y1 - y0
        yy = np.arange(bh, dtype=np.float32)
        depth = np.clip(yy / max(1.0, bh), 0.15, 1.0)
        shifts = np.round(np.sin(yy * freq + t * speed) * amp * depth).astype(int)
        xx = np.arange(W, dtype=int)[None, :]
        src_x = np.clip(xx - shifts[:, None], 0, W - 1)
        arr[y0:y1] = band[np.arange(bh)[:, None], src_x]
        return Image.fromarray(arr, "RGBA")

    def speedlines_layer(self, t):
        """Momotaro/anime action speedlines overlay (diagonal or radial)."""
        sls = (self.P.get("effects") or {}).get("speedlines") or []
        active = [s for s in sls if s.get("t0", 0) <= t < s.get("t1", 0)]
        if not active:
            return None
        W, H = self.W, self.H
        lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(lay)
        for s in active:
            col = tuple(s.get("color", [255, 255, 255]))
            al = int(255 * float(s.get("alpha", 0.65)))
            dens = int(s.get("density", 48))
            ang = math.radians(float(s.get("angle", -25)))
            r = mulberry32(int(t * 24) * 31 + 7)
            dx, dy = math.cos(ang) * W * 1.4, math.sin(ang) * W * 1.4
            for _ in range(dens):
                sx = (r() - 0.2) * W * 1.4
                sy = (r() - 0.2) * H * 1.4
                wd = 2 + int(r() * 5)
                d.line([(sx - dx * 0.5, sy - dy * 0.5), (sx + dx * 0.5, sy + dy * 0.5)], fill=col + (al,), width=wd)
        return lay

    def prop_pose(self, pr, t):
        """-> (x, y, scale, rot) of a prop at t from its `motion` (eased, on an arc, bobbing, spinning)."""
        sc = float(pr.get("scale", 1.0))
        mot = pr.get("motion") or {}
        px, py = float(pr.get("x", 0)), float(pr.get("y", 0))
        rot = float(pr.get("rot", 0.0))
        if mot:
            t0 = float(mot.get("t0", pr.get("t_in", 0)))
            t1 = float(mot.get("t1", pr.get("t_out") or self.P["duration"]))
            lp = T.clamp((t - t0) / max(1e-6, t1 - t0), 0.0, 1.0)
            p = M.ease(mot.get("ease"), lp)
            ox, oy = M.path((0, 0), (float(mot.get("dx", 0.0)), float(mot.get("dy", 0.0))), lp, mot.get("ease"),
                            mot.get("ease_x"), mot.get("ease_y"), mot.get("arc_y", 0.0))
            px += ox; py += oy
            if mot.get("bob_amp"):
                py += math.sin(2 * math.pi * t / float(mot.get("bob_period", 2.2)) + float(mot.get("bob_phase", 0))) * float(mot["bob_amp"])
            if mot.get("scale_to") is not None:
                sc = sc + (float(mot["scale_to"]) - sc) * p
            if mot.get("rot_speed"):
                rot += float(mot["rot_speed"]) * (t - t0)
        return px, py, sc, rot

    def draw_prop(self, f, pr, t):
        """Draw static, fluttering, sprite-cycling (`frames`), hue-shifted, code-animated (`motion`), squashed
        (`squash`), smeared (`smear`) or character-attached spring (`follow`) prop."""
        if not (pr.get("t_in", 0) <= t < (pr.get("t_out") if pr.get("t_out") is not None else 1e9)):
            return
        frames = pr.get("frames")
        if frames:
            fps_p = float(pr.get("fps", self.P["fps"]))
            idx = int(max(0.0, t - pr.get("t_in", 0)) * fps_p) % len(frames)
            src = frames[idx]
        else:
            src = pr.get("src")
        if not src or not os.path.exists(self.path(src)):
            return
        if pr.get("follow"):
            return self.draw_follow(f, pr, src, t)
        px, py, sc, rot = self.prop_pose(pr, t)
        im = self.flutter(pr, t) if pr.get("flutter") else self.sprite(src, sc, pr.get("tint", 1.0))[0]
        hue = eval_hue(pr, t)
        if abs(hue) >= 0.5:
            im = hue_shift_rgba(im, hue)
        if pr.get("flip"):
            im = im.transpose(Image.FLIP_LEFT_RIGHT)
        if pr.get("squash"):
            im, sdx, sdy = squash_im(im, bbox_anchor(im), M.keys(pr["squash"], t, 1.0),
                                     pr.get("squash_area", True), pr.get("squash_anchor", "bottom"))
            px += sdx; py += sdy
        if abs(rot) >= 0.2:
            im = im.rotate(-rot, resample=Image.BICUBIC, expand=True)
        sm = active_smear(pr, t)
        if sm:
            qx, qy, _, _ = self.prop_pose(pr, t - 1 / self.out_fps)
            return self.draw_smear(f, im, px, py, sm, ((px - qx) * 1.5, (py - qy) * 1.5))
        self.paste(f, im, round(px), round(py))

    # -------------------------------------------------------------- 2D ink-line effects (effects.fx / action fx)
    FX_LIFE = {"puff": 0.4, "shock": 0.17, "sweat": 0.45, "impact": 0.22}
    INK = (34, 28, 26, 255)

    def fx_layer(self, t):
        """Code-drawn comic effects in the series' ink style (thick dark outline, flat fill), fired at a moment:
          puff    dust puffs pushed out both ways along the ground (take-off, landing, skid)  side: both|left|right
          shock   radial shock lines around a head (surprise, the 'take')                     lines: 8
          sweat   drops thrown off on an arc (strain, getting caught)                         drops: 2, dir: 1|-1
          impact  expanding ring + one frame of local white flash (heavy hits only)
        Position: x, y — or char + dx, dy (from the character's top-left, taken at the moment it fires)."""
        live = [(i, e) for i, e in enumerate(self.fx)
                if e.get("t", 0) <= t < e.get("t", 0) + float(e.get("life", self.FX_LIFE.get(e.get("type"), 0.3)))]
        if not live:
            return None
        lay = Image.new("RGBA", (self.W, self.H), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
        for i, e in live:
            if e.get("char"):
                q = self.char_point(e["char"], e["t"], (e.get("dx", 0), e.get("dy", 0)))
                if not q:
                    continue
                x, y = q[0], q[1]
            else:
                x, y = float(e.get("x", self.W / 2)), float(e.get("y", self.H / 2))
            life = float(e.get("life", self.FX_LIFE.get(e.get("type"), 0.3)))
            p = (t - e["t"]) / life; s = float(e.get("scale", 1.0)); r = mulberry32(i * 7919 + 13)
            getattr(self, "fx_" + e.get("type", "puff"), self.fx_puff)(d, x, y, p, s, e, r, t - e["t"])
        return lay

    def fx_puff(self, d, x, y, p, s, e, r, dt):
        side = e.get("side", "both"); dirs = {"both": (-1, 1), "left": (-1,), "right": (1,)}.get(side, (-1, 1))
        ease = 1 - (1 - p) ** 2; al = int(255 * (1 - p) ** 1.5)
        for sg in dirs:
            for k in range(3):
                jit = r()
                cx = x + sg * (18 + (40 + 30 * k) * ease) * s
                cy = y - (6 + 14 * k * ease + 6 * jit) * s
                rad = (9 + 8 * k + 12 * ease) * s * (1 - 0.35 * p)
                d.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), fill=(244, 236, 220, al),
                          outline=self.INK[:3] + (al,), width=max(2, round(3 * s)))

    def fx_shock(self, d, x, y, p, s, e, r, dt):
        n = int(e.get("lines", 8)); grow = 1 + 0.35 * min(1.0, p * 2)
        for k in range(n):
            a = 2 * math.pi * (k + 0.5 * r()) / n
            r0, r1 = 70 * s * grow, (105 + 20 * r()) * s * grow
            d.line((x + math.cos(a) * r0, y + math.sin(a) * r0, x + math.cos(a) * r1, y + math.sin(a) * r1),
                   fill=self.INK, width=max(3, round(6 * s)))

    def fx_sweat(self, d, x, y, p, s, e, r, dt):
        sg = float(e.get("dir", 1))
        for k in range(int(e.get("drops", 2))):
            vx = sg * (160 + 120 * r()) * s; vy = -(260 + 120 * r()) * s; g = 1400 * s
            tt = max(0.0, dt - 0.04 * k)
            cx, cy = x + vx * tt + sg * 14 * k * s, y + vy * tt + 0.5 * g * tt * tt
            rad = 11 * s; al = int(255 * (1 - p))
            d.polygon([(cx, cy - rad * 2.1), (cx - rad, cy), (cx + rad, cy)], fill=(160, 210, 255, al))
            d.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), fill=(160, 210, 255, al), outline=self.INK[:3] + (al,), width=max(2, round(3 * s)))
            d.line((cx, cy - rad * 2.1, cx - rad, cy - 2), fill=self.INK[:3] + (al,), width=max(2, round(3 * s)))
            d.line((cx, cy - rad * 2.1, cx + rad, cy - 2), fill=self.INK[:3] + (al,), width=max(2, round(3 * s)))

    def fx_impact(self, d, x, y, p, s, e, r, dt):
        if dt < 1.0 / self.out_fps:                      # one output frame of local flash
            rf = 85 * s; d.ellipse((x - rf, y - rf, x + rf, y + rf), fill=(255, 255, 255, 215))
        rad = (24 + 110 * (1 - (1 - p) ** 2)) * s; w = max(2, round(12 * s * (1 - p)))
        d.ellipse((x - rad, y - rad, x + rad, y + rad), outline=self.INK[:3] + (int(255 * (1 - p)),), width=w)

    # -------------------------------------------------------------- smear (fastest 1–2 frames only)
    def draw_smear(self, f, im, px, py, sm, vel):
        """Ghost copies trail behind the motion and the drawing stretches along it, leading edge kept.
        sm: {t0, t1, dx, dy, ghosts: 3, stretch: 0.6, alpha: 0.5}; dx/dy = direction and length of the motion
        (omitted -> measured from the movement itself)."""
        dx = float(sm["dx"]) if sm.get("dx") is not None else vel[0]
        dy = float(sm["dy"]) if sm.get("dy") is not None else vel[1]
        if math.hypot(dx, dy) < 1:
            return self.paste(f, im, round(px), round(py))
        g = int(sm.get("ghosts", 3)); al = float(sm.get("alpha", 0.5)); st = float(sm.get("stretch", 0.6))
        for k in range(g, 0, -1):
            self.paste(f, fade(im, al * (1 - k / (g + 1))), round(px - dx * k / g), round(py - dy * k / g))
        if abs(dx) >= abs(dy):
            s = 1 + st * min(1.0, abs(dx) / max(1, im.width))
            w2 = max(1, round(im.width * s)); im2 = im.resize((w2, im.height), Image.LANCZOS)
            x2 = px - (w2 - im.width) if dx > 0 else px
            self.paste(f, im2, round(x2), round(py))
        else:
            s = 1 + st * min(1.0, abs(dy) / max(1, im.height))
            h2 = max(1, round(im.height * s)); im2 = im.resize((im.width, h2), Image.LANCZOS)
            y2 = py - (h2 - im.height) if dy > 0 else py
            self.paste(f, im2, round(px), round(y2))

    # -------------------------------------------------------------- follow-through (prop.follow)
    def char_point(self, cid, t, rel):
        """Screen point of `rel` (px from the character's top-left, base drawing) at t, following the character's
        move / breath / bob / mirror / squash.  -> (x, y, flip) or None when the character is not drawn."""
        P = self.P; C = P["characters"].get(cid)
        if not C:
            return None
        s = T.char_state(P, cid, t, T.draw_clock(P, t))
        if not s:
            return None
        base = T.base_cel(C)
        bim, (bax, bay) = self.cel(cid, base) if base and os.path.exists(self.path(C["cels"][base])) else (None, (0, 0))
        bw = bim.width if bim else 0
        rx, ry = float(rel[0]), float(rel[1])
        if s["flip"]:
            rx = bw - rx
        sx, sy = M.squash_scale(s.get("sy", 1.0))
        rx = bax + (rx - bax) * sx; ry = bay + (ry - bay) * sy
        x = C["x"] + s["off"][0] + rx
        y = C["y"] + s["off"][1] + (T.breath(C, t) if s["breath"] else 0) - s["bob"] + ry
        return x, y, s["flip"]

    def follow_track(self, pr):
        key = ("follow", pr.get("id"), json_key(pr["follow"]))
        if key not in self.cache:
            F = pr["follow"]; rate = M.SPRING_RATE; last = [None]

            def target(tt):
                q = self.char_point(F["char"], tt, (F.get("dx", 0), F.get("dy", 0)))
                if q:
                    last[0] = q[:2]
                return last[0] or (0.0, 0.0)
            tr = M.spring_track(target, self.P["duration"], F.get("freq", 3.0), F.get("damping", 0.2), rate)
            if F.get("hysteresis"):                    # pixel-art: no flicker from sub-pixel wobble
                hx = M.hysteresis([a for a, _ in tr], F["hysteresis"]); hy = M.hysteresis([b for _, b in tr], F["hysteresis"])
                tr = list(zip(hx, hy))
            self.cache[key] = (rate, tr)
        return self.cache[key]

    def draw_follow(self, f, pr, src, t):
        """A prop hung on a character (hair, tail, strap, leaf, scarf) that lags behind and swings 2–3 times
        before it settles.  follow: {char, dx, dy, pivot: [x, y] source px, freq: 3, damping: 0.2,
        swing: deg per px of sideways lag, swing_y: deg per px of vertical lag, max_deg: 35, lag: 0..1}"""
        F = pr["follow"]
        q = self.char_point(F["char"], t, (F.get("dx", 0), F.get("dy", 0)))
        if not q:
            return
        x, y, flip = q
        rate, tr = self.follow_track(pr)
        lx, ly = tr[min(len(tr) - 1, max(0, int(round(t * rate))))]
        sgn = -1 if flip else 1
        ang = float(F.get("swing", 0.6)) * lx + float(F.get("swing_y", 0.0)) * ly * sgn
        mx = float(F.get("max_deg", 35)); ang = max(-mx, min(mx, ang)) + float(pr.get("rot", 0.0)) * sgn
        sc = float(pr.get("scale", 1.0))
        im = self.sprite(src, sc, pr.get("tint", 1.0))[0]
        hue = eval_hue(pr, t)
        if abs(hue) >= 0.5:
            im = hue_shift_rgba(im, hue)
        piv = F.get("pivot")
        pvx, pvy = (piv[0] * sc, piv[1] * sc) if piv else (im.width / 2, im.height / 2)
        if flip != bool(pr.get("flip")):
            im = im.transpose(Image.FLIP_LEFT_RIGHT); pvx = im.width - pvx
        im, (cx, cy) = rotate_about(im, (pvx, pvy), ang)
        lag = float(F.get("lag", 0.0))
        self.paste(f, im, round(x + lx * lag - cx), round(y + ly * lag - cy))

    # -------------------------------------------------------------- rain
    def _rain_tex(self):
        W, H = self.W, self.H
        r = mulberry32(21); self.drops = []
        for _ in range(900):
            z = 0.35 + 0.65 * r()
            self.drops.append((z, -300 + (W + 600) * r(), r(), (1500 + 900 * r()) * z, (28 + 50 * r()) * z,
                               (0.18 + 0.4 * r()) * z, 1 if z < 0.75 else 2))
        self.splash = [(W * r(), H * 0.87 + H * 0.13 * r(), 0.35 + 0.5 * r(), r()) for _ in range(120)]

    def rain_layer(self, t):
        WX, W, H = self.P["weather"], self.W, self.H
        if WX["rain"] <= 0:
            return None
        lay = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
        wind, sp, rgb = WX["rain_wind"], WX["rain_speed"], tuple(WX["rain_rgb"])
        for z, x0, ph, v, ln, al, wd in self.drops[:round(WX["rain"] * len(self.drops))]:
            span = H + ln + 60
            y = (ph * span + v * sp * t) % span - ln - 30; x = x0 + wind * y
            d.line([(x, y), (x + wind * ln, y + ln)], fill=rgb + (int(al * 255),), width=wd)
        for sx, sy, per, ph in self.splash[:round(WX["rain"] * len(self.splash) * WX["splash"])]:
            c = (t / per + ph) % 1
            if c < 0.18:
                k = c / 0.18; rx = 4 + 10 * k; ry = rx * 0.35
                d.ellipse((sx - rx, sy - ry, sx + rx, sy + ry), outline=rgb + (int((1 - k) * 130),), width=1)
        return lay

    # -------------------------------------------------------------- flag / cloth flutter (prop.flutter)
    def flutter(self, pr, t):
        key = ("flutter", pr["id"])
        if key not in self.cache:
            im, _ = self.sprite(pr["src"], pr["scale"], pr.get("tint", 1.0))
            F = pr["flutter"]; s = pr["scale"]
            A = np.asarray(im).astype(np.float32); fh, fw = A.shape[:2]
            YY, XX = np.mgrid[0:fh, 0:fw].astype(np.float32)
            pole = F["pole_x"] * s; cw = max(1.0, F["cloth_right"] * s - pole)
            u = np.clip((XX - pole) / cw, 0, 1)
            v = np.clip((YY - F["cloth_top"] * s) / ((F["cloth_bottom"] - F["cloth_top"]) * s), 0, 1)
            cl = ((XX > pole + 3) & (YY < F["cloth_bottom"] * s + 4)).astype(np.float32)
            self.cache[key] = (A, XX, YY, u, v, cl)
        A, XX, YY, u, v, cl = self.cache[key]; fh, fw = A.shape[:2]
        w = 2 * math.pi
        ph = w * (1.3 * t) - u * 5.0 - v * 2.2
        gust = (0.75 + 0.25 * math.sin(w * 0.23 * t)) * pr["flutter"].get("wind", 1.0)
        dx = cl * gust * (u ** 1.3) * (10 * np.sin(ph) + 4)
        dy = cl * gust * (u ** 1.5) * 9 * np.cos(ph * 0.9 + 0.6)
        sx = np.clip(XX - dx, 0, fw - 1); sy = np.clip(YY - dy, 0, fh - 1)
        x0 = np.floor(sx).astype(int); y0 = np.floor(sy).astype(int)
        x1 = np.minimum(x0 + 1, fw - 1); y1 = np.minimum(y0 + 1, fh - 1)
        ax = (sx - x0)[..., None]; ay = (sy - y0)[..., None]
        out = (A[y0, x0] * (1 - ax) * (1 - ay) + A[y0, x1] * ax * (1 - ay) + A[y1, x0] * (1 - ax) * ay + A[y1, x1] * ax * ay)
        shade = 1 + cl * gust * (u ** 1.2) * 0.13 * np.cos(ph)
        out[..., :3] = np.clip(out[..., :3] * shade[..., None], 0, 255)
        return Image.fromarray(out.astype(np.uint8), "RGBA")

    # -------------------------------------------------------------- one frame
    @staticmethod
    def paste(f, im, x, y):
        W, H = f.size
        if x >= W or y >= H or x + im.width <= 0 or y + im.height <= 0:
            return
        f.alpha_composite(im, (max(x, 0), max(y, 0)), (max(0, -x), max(0, -y)))

    def draw_char(self, f, cid, t, td, cel_override=None):
        C = self.P["characters"][cid]
        s = T.char_state(self.P, cid, t, td)
        if s and cel_override and cel_override in C["cels"]:
            s = {**s, "cel": cel_override}
        if s and s.get("action") is None and self.host(cid):  # layered host: breath, nod, face and arms are its own
            return self.draw_host(f, cid, t, s, rest=bool(cel_override))
        if not s or s["cel"] not in C["cels"] or not os.path.exists(self.path(C["cels"][s["cel"]])):
            return
        im, (sax, say) = self.cel(cid, s["cel"])
        lv = self.live(cid) if s.get("action") is None and not s["flip"] else None
        if lv and not cel_override:                   # live: morphed mouth / eyes on the closed drawing of this pose
            fim = lv.face(lv.face_set(t, td), t)
            if fim is not None and fim.size == im.size:
                im = fim
        if s["align"] in ("average", "each"):
            bim, (bax, bay) = self.cel(cid, T.base_cel(C))
            if s["align"] == "average":
                sax, say = self.action_anchor(cid, s["action"])
            px = round(C["x"] + bax + s["off"][0] - sax); py = round(C["y"] + bay + s["off"][1] - say)
        else:
            px = round(C["x"] + s["off"][0]); py = round(C["y"] + s["off"][1])
        py += (T.breath(C, t) if s["breath"] else 0) - s["bob"] + (0 if lv else T.nod(self.P, cid, t))   # live: the nod is head-only
        if s["flip"]:
            im = im.transpose(Image.FLIP_LEFT_RIGHT)
        hue = eval_hue(C, t)
        if abs(hue) >= 0.5:
            im = hue_shift_rgba(im, hue)
        sy = s.get("sy", 1.0)
        if abs(sy - 1.0) >= 1e-3:                      # squash & stretch around the feet
            anc = bbox_anchor(im) if s["flip"] else self.cel(cid, s["cel"])[1]
            im, sdx, sdy = squash_im(im, anc, sy, C.get("squash_area", True), C.get("squash_anchor", "bottom"))
            px = round(px + sdx); py = round(py + sdy)
        if C.get("idle"):
            xf = int((C["idle"] or {}).get("xfade", 2))
            pf = T.prev_face(self.P, cid, t, xf, self.out_fps) if xf else None
            if pf and not s["flip"]:                      # 2-frame dissolve from the previous pose: no teleporting arm
                pname, pa = pf
                fsets = C.get("faces") or {}
                prev_cel = (fsets.get(pname) or {}).get(s.get("mouth") or "closed") or (fsets.get(pname) or {}).get("closed")
                if prev_cel and prev_cel in C["cels"] and pa > 0:
                    old, _ = self.cel(cid, prev_cel)
                    lay = im.copy(); lay.alpha_composite(fade(old, pa)); im = lay
        if lv:                                         # live: head moves while talking, hair on springs
            im, lpad = lv.warp(im, s["cel"], t)        # padded so a tilted head / edge hand is never cut
            px -= lpad; py -= lpad
        if C.get("idle"):
            ip = T.idle_pose(self.P, cid, t)
            if ip:
                im, px, py = self.idle_im(im, px, py, C, ip)
        if C.get("clip_y") is not None:
            im = im.crop((0, 0, im.width, max(1, min(im.height, C["clip_y"] - py))))
        sm = active_smear(C, t)
        if sm:
            tp = t - 1 / self.out_fps
            a = T.char_state(self.P, cid, tp, T.draw_clock(self.P, tp))
            vel = ((s["off"][0] - a["off"][0]) * 1.5, (s["off"][1] - a["off"][1]) * 1.5) if a else (0.0, 0.0)
            return self.draw_smear(f, im, px, py, sm, vel)
        tr = next((x for x in C.get("tremble") or [] if x.get("t0", 0) <= t < x.get("t1", 0)), None)
        if tr:
            return self.draw_tremble(f, im, px, py, tr, t)
        self.paste(f, im, px, py)

    def draw_host(self, f, cid, t, s, rest=False):
        C = self.P["characters"][cid]
        im, pad = self.host_sprite(cid, t, rest)
        px, py = round(C["x"] - pad), round(C["y"] - pad)
        hue = eval_hue(C, t)
        if abs(hue) >= 0.5:
            im = hue_shift_rgba(im, hue)
        if abs(s.get("sy", 1.0) - 1.0) >= 1e-3:
            im, dx, dy = squash_im(im, bbox_anchor(im), s["sy"], C.get("squash_area", True), C.get("squash_anchor", "bottom"))
            px = round(px + dx); py = round(py + dy)
        if C.get("clip_y") is not None:
            im = im.crop((0, 0, im.width, max(1, min(im.height, C["clip_y"] - py))))
        self.paste(f, im, px, py)

    def idle_im(self, im, px, py, C, ip):
        """rotate / stretch the drawing about its waist pivot (idle.pivot_y in drawing px), shift by dx"""
        deg, dx, sy = ip
        s = float(C.get("scale", 1.0))
        pvx = bbox_anchor(im)[0]; pvy = float((C.get("idle") or {}).get("pivot_y", im.height / s * 0.55)) * s
        if abs(sy - 1.0) > 1e-4:
            h2 = max(1, round(im.height * sy)); im = im.resize((im.width, h2), Image.BICUBIC)
            py += round(pvy * (1 - sy)); pvy *= sy
        if abs(deg) > 0.02:
            can, (cx, cy) = rotate_about(im, (pvx, pvy), deg)
            return can, round(px + pvx - cx + dx), round(py + pvy - cy)
        return im, round(px + dx), py

    def draw_tremble(self, f, im, px, py, tr, t):
        """Strain tremor: the body jitters 1–2 px on every output frame while everything above head_y (fraction
        of the drawing's height, default 0.38) is counter-shifted back, so the head stays locked."""
        dx, dy = M.tremble(tr, t, self.out_fps)
        if not dx and not dy:
            return self.paste(f, im, px, py)
        hy = max(1, min(im.height - 1, round(im.height * float(tr.get("head_y", 0.38)))))
        if tr.get("head_lock", True):
            self.paste(f, im.crop((0, hy, im.width, im.height)), px + dx, py + hy + dy)
            self.paste(f, im.crop((0, 0, im.width, hy)), px, py)
        else:
            self.paste(f, im, px + dx, py + dy)

    def items(self):
        P = self.P
        it = [(C["z"], "char", cid) for cid, C in P["characters"].items() if not C.get("hidden")]
        it += [(pr.get("z", 40), "prop", i) for i, pr in enumerate(P["props"]) if not pr.get("hidden")]
        it += [(o.get("z", 20), "occ", o["id"]) for o in P["occluders"] if not o.get("hidden")]
        return sorted(it, key=lambda e: e[0])

    def focus(self, cid):
        """resting point to keep centred in the vertical frame: the figure's upper body"""
        C = self.P["characters"][cid]; base = T.base_cel(C)
        if not base or not os.path.exists(self.path(C["cels"][base])):
            if self.host(cid):                               # layered host without preview cels: its neck
                p = self.host(cid).rig.J["pivots"]["neck"]; s = float(C.get("scale", 1.0))
                return C["x"] + p[0] * s, C["y"] + p[1] * s
            return C["x"], self.H / 2
        im, _ = self.cel(cid, base)
        a = np.asarray(im.getchannel("A")) > 128; ys, xs = np.nonzero(a)
        if not len(xs):
            return C["x"] + im.width / 2, C["y"] + im.height / 2
        return C["x"] + (xs.min() + xs.max()) / 2, C["y"] + ys.min() + (ys.max() - ys.min()) * 0.42

    def subtitle_box(self, f, ln, W, H, y_center=None, size=None, wrap=None):
        font = self.font
        if size and getattr(self.font, "path", None):
            font = ImageFont.truetype(self.font.path, size)
        d = ImageDraw.Draw(f, "RGBA")
        text = ln["text"]; lines = [text]
        if wrap:                                     # break long lines for the narrow vertical frame
            lines, cur = [], ""
            for ch in text:
                if cur and d.textbbox((0, 0), cur + ch, font=font)[2] > wrap:
                    lines.append(cur); cur = ch
                else:
                    cur += ch
            lines.append(cur)
        boxes = [d.textbbox((0, 0), l, font=font) for l in lines]
        lh = max(b[3] - b[1] for b in boxes); gap = int(lh * 0.35); tot = lh * len(lines) + gap * (len(lines) - 1)
        text2 = ln.get("text2") or ""
        font2 = None
        if text2 and getattr(self.font, "path", None):
            sz2 = int((size or self.P["subtitles"]["size"]) * 0.66) if size else self.P["subtitles"].get("size2", 36)
            font2 = ImageFont.truetype(self.font.path, sz2)
        b2 = d.textbbox((0, 0), text2, font=font2) if (text2 and font2) else None
        h2 = (b2[3] - b2[1] + 10) if b2 else 0
        tw = max(max(b[2] - b[0] for b in boxes), (b2[2] - b2[0]) if b2 else 0)
        tot_all = tot + h2
        top = (H - self.P["subtitles"]["margin"] - tot_all) if y_center is None else int(y_center - tot_all / 2)
        cxs = self.P["subtitles"].get("cx") if y_center is None else None    # e.g. clear of a presenter window
        cxs = float(cxs) if cxs is not None else W / 2
        bx = cxs - tw / 2
        d.rounded_rectangle((bx - 34, top - 22, bx + tw + 34, top + tot_all + 26), 22, fill=(0, 0, 0, 165))
        col = tuple(self.P["characters"].get(ln["char"], {}).get("sub_color", [255, 255, 255]))
        for i, (l, b) in enumerate(zip(lines, boxes)):
            d.text((cxs - (b[2] - b[0]) / 2 - b[0], top + i * (lh + gap) - b[1]), l, font=font, fill=col)
        if b2:
            d.text((cxs - (b2[2] - b2[0]) / 2 - b2[0], top + tot + 10 - b2[1]), text2, font=font2, fill=(235, 238, 245))

    def frame(self, t, vertical=False):
        if self.vlog or self.alpha_out:
            return self._post(self.composite(self.layers(t)), t, vertical)
        P = self.P
        td = T.draw_clock(P, t)
        f = self.water_ripple_bg(t)
        for _, kind, ref in self.items():
            if kind == "char":
                self.draw_char(f, ref, t, td)
            elif kind == "occ":
                f.alpha_composite(self.occ[ref])
            else:
                self.draw_prop(f, P["props"][ref], t)
        return self._post(f, t, vertical)

    def _post(self, f, t, vertical=False):
        """light pass -> speedlines -> rain -> ink fx -> camera (shake / zoom / 9:16 window) -> subtitles"""
        P, W, H = self.P, self.W, self.H
        keep_alpha = self.alpha_out
        if keep_alpha:
            al = f.getchannel("A")
        if not (self.vlog and self.look_neutral):
            f = self.light_pass(f, t)
            if keep_alpha:
                f.putalpha(al)
        sl = self.speedlines_layer(t)
        if sl:
            f.alpha_composite(sl)
        rl = self.rain_layer(t)
        if rl:
            f.alpha_composite(rl)
        fl = self.fx_layer(t)
        if fl:
            f.alpha_composite(fl)
        out_mode = "RGBA" if keep_alpha else "RGB"
        # Camera shake on the impact frames only (motion.impact_shake: one offset per output frame, decaying)
        shx = shy = 0.0
        for k in P["camera"]:
            dx, dy = M.impact_shake(k, t, self.out_fps)
            shx += dx; shy += dy
        if vertical:                                 # 9:16: the window follows whoever is speaking
            x0, y0, w, h = T.vwindow(P, t, self.focus)
            x0 = T.clamp(x0 + shx, 0, W - w); y0 = T.clamp(y0 + shy, 0, H - h)
            VW, VH = 1080, 1920
            f = f.resize((VW, VH), Image.LANCZOS, box=(x0, y0, x0 + w, y0 + h))
            ln = T.subtitle(P, t) if P["subtitles"]["show"] else None
            if ln:
                V = T.vertical(P)
                self.subtitle_box(f, ln, VW, VH, y_center=VH * V["sub_y"], size=V["sub_size"], wrap=VW - 160)
            return f.convert(out_mode)
        z, cx, cy = T.camera(P, t)
        if z != 1.0 or abs(shx) > 0.1 or abs(shy) > 0.1:
            z_eff = max(z, 1.04 if (abs(shx) > 0.1 or abs(shy) > 0.1) else 1.0)
            w, h = W / z_eff, H / z_eff
            x0 = min(max(cx + shx - w / 2, 0), W - w); y0 = min(max(cy + shy - h / 2, 0), H - h)
            f = f.resize((W, H), Image.LANCZOS, box=(x0, y0, x0 + w, y0 + h))
        ln = T.subtitle(P, t) if P["subtitles"]["show"] else None
        if ln:
            self.subtitle_box(f, ln, W, H)
        return f.convert(out_mode)

    # -------------------------------------------------------------- vlog mode (v2): layered frame
    look_neutral = False

    def _vlog_setup(self):
        from .mask import MaskSource
        from .text_layer import TextLayer
        P = self.P
        self.track = TK.Track.load(self.dir, P, self.plate)
        self.masks = {m["id"]: MaskSource(self.dir, m, (self.W, self.H)) for m in P.get("masks", [])}
        self.texts = {e["id"]: TextLayer(self.dir, e, (self.W, self.H)) for e in P.get("texts", [])}
        self.rl = RL.spec(P)
        self.relighter = RL.Relighter(self.rl, (self.W, self.H), self.noise) if RL.active(self.rl) else None
        LG = P["look"]
        self.look_neutral = (list(LG["golden_gain"]) == [1, 1, 1] and list(LG["dusk_gain"]) == [1, 1, 1]
                             and not LG["dapple_amount"] and not (LG["lamps"] and LG["lamp_max"])
                             and LG["saturation"] == 1.0 and not LG["haze"] and not LG["vignette"] and not LG.get("cctv"))

    def plate_index(self, t):
        return self.plate.index(t) if self.plate is not None else int(round(t * self.out_fps))

    def track_m(self, obj, t):
        b = TK.bind_of(obj)
        if not b or getattr(self, "track", None) is None:
            return None
        return self.track.matrix(t, b)

    def base_layer(self, t):
        if self.alpha_out:
            return Image.new("RGBA", (self.W, self.H), (0, 0, 0, 0))
        if self.plate is not None:
            return self.plate.frame(t).convert("RGBA")
        return self.drift_bg(self.water_ripple_bg(t), t)

    def drift_bg(self, bg, t):
        """"bg_drift": {"amp": [7, 3], "period": [6.7, 4.9], "zoom": 1.03} — a still background moves like a
        handheld camera (smooth sum of sines); characters stay where they are."""
        D = self.P.get("bg_drift")
        if not D:
            return bg
        W, H = self.W, self.H
        z = float(D.get("zoom", 1.03)); ax, ay = D.get("amp", [7, 3]); px, py = D.get("period", [6.7, 4.9])
        dx = ax * (0.7 * math.sin(2 * math.pi * t / px) + 0.3 * math.sin(2 * math.pi * t / (px * 0.43) + 1.3))
        dy = ay * (0.7 * math.sin(2 * math.pi * t / py + 0.6) + 0.3 * math.sin(2 * math.pi * t / (py * 0.51) + 2.1))
        w, h = W / z, H / z
        x0 = (W - w) / 2 + dx; y0 = (H - h) / 2 + dy
        if D.get("src_hi") and getattr(self, "bg_hi", None) is None and os.path.exists(self.path(D["src_hi"])):
            self.bg_hi = Image.open(self.path(D["src_hi"])).convert("RGB")      # sample the original: no softening
        src = getattr(self, "bg_hi", None) or bg
        k = src.width / W
        return src.resize((W, H), Image.BICUBIC, box=(x0 * k, y0 * k, (x0 + w) * k, (y0 + h) * k)).convert("RGBA")

    def vitems(self):
        """(kind, ref) for everything drawn over the plate, sorted far -> near by z (ties keep list order)."""
        P = self.P; it = []
        it += [(C["z"], "char", cid) for cid, C in P["characters"].items() if not C.get("hidden")]
        it += [(pr.get("z", 40), "prop", i) for i, pr in enumerate(P["props"]) if not pr.get("hidden")]
        it += [(o.get("z", 20), "occ", o["id"]) for o in P["occluders"] if not o.get("hidden")]
        it += [(e.get("z", 20), "text", e["id"]) for e in P.get("texts", []) if e.get("visible", True) and not e.get("hidden")]
        it += [(m.get("z", 35), "mask", m["id"]) for m in P.get("masks", []) if m.get("visible", True) and not m.get("hidden")]
        order = sorted(range(len(it)), key=lambda k: (it[k][0], k))
        return [it[k] for k in order]

    LABELS = {"base": "實拍原片 Plate", "text": "文字 Text", "mask": "實拍遮罩 Mask", "char": "角色 Character",
              "shadow": "影子 Shadow", "prop": "道具 Prop", "occ": "遮擋 Occluder"}

    def layers(self, t):
        """-> [dict(key, kind, label, z, img = full-frame RGBA, mode 'normal' | 'multiply' (+ dark, rgb))]"""
        P = self.P; td = T.draw_clock(P, t); W, H = self.W, self.H
        idx = self.plate_index(t)
        base = self.base_layer(t)
        plate_rgb = self.plate.array(idx) if self.plate is not None else             (np.asarray(self.bg.convert("RGB")) if getattr(self, "bg", None) is not None else None)   # still bg relights too
        out = [{"key": "bg", "kind": "base", "label": P.get("background_label") or self.LABELS["base"], "z": -1e9,
                "img": base, "mode": "normal"}]
        cut_src = self.plate.frame(t).convert("RGBA") if self.plate is not None else self.bg
        for z, kind, ref in self.vitems():
            if kind == "char":
                C = P["characters"][ref]
                lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                self.draw_char(lay, ref, t, td)
                m = self.track_m(C, t)
                if m is not None:
                    lay = TK.warp_layer(lay, m)
                S = RL.shadow_spec(C)
                if S.get("enabled"):
                    dark = RL.shadow_layer(lay, S, (W, H))
                    if dark is not None:
                        out.append({"key": "shadow:" + ref, "kind": "shadow", "z": z - 0.5,
                                    "label": f"{self.LABELS['shadow']} · {C.get('name', ref)}",
                                    "img": RL.shadow_as_layer(dark, S["rgb"]), "dark": dark, "rgb": S["rgb"], "mode": "multiply"})
                if getattr(self, "relighter", None) is not None and C.get("relight", True):
                    lay = self.relighter.apply(lay, plate_rgb, t, idx)
                Fr = C.get("frame")
                ring = None
                ref_id = ref
                if Fr and Fr.get("enabled", True):          # presenter window: backplate / clipped character / border
                    from . import frame as FR
                    out.append({"key": "frame:" + ref, "kind": "frame", "z": z - 0.6, "mode": "normal",
                                "img": FR.backplate(Fr, (W, H), cut_src if not self.alpha_out else None),
                                "label": f"外框 Frame · {C.get('name', ref)}"})
                    pm = None
                    if Fr.get("pop_ref"):                    # only what the gesture changed may leave the window
                        ref_img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                        self.draw_char(ref_img, ref_id, t, td, cel_override=Fr["pop_ref"])
                        if m is not None:
                            ref_img = TK.warp_layer(ref_img, m)
                        pm = FR.pop_from_reference(lay, ref_img)
                    lay, pop = FR.clip_character(lay, Fr, C, (W, H), pop_mask=pm)
                    ring = FR.border(Fr, (W, H), pop)
                out.append({"key": "char:" + ref, "kind": "char", "z": z, "img": lay, "mode": "normal",
                            "label": C.get("label") or f"{self.LABELS['char']} · {C.get('name', ref)}"})
                if ring is not None:
                    out.append({"key": "ring:" + ref, "kind": "frame", "z": z + 0.05, "img": ring, "mode": "normal",
                                "label": f"框線 Border · {C.get('name', ref)}"})
            elif kind == "text":
                e = next(x for x in P["texts"] if x["id"] == ref)
                lay = self.texts[ref].layer(t, self.grid)
                if lay is None:
                    continue
                m = self.track_m(e, t)
                if m is not None:
                    lay = TK.warp_layer(lay, m)
                out.append({"key": "text:" + ref, "kind": "text", "z": z, "img": lay, "mode": "normal",
                            "label": e.get("label") or f"{self.LABELS['text']} · {e.get('text', ref)}"})
            elif kind == "mask":
                e = next(x for x in P["masks"] if x["id"] == ref)
                ms = self.masks[ref]
                al = ms.alpha(idx)
                if al is None:
                    continue
                if not ms.per_frame:
                    m = self.track_m(e, t)
                    if m is not None:
                        al = TK.warp_layer(al, m)
                lay = Image.new("RGBA", (W, H), (0, 0, 0, 0)); lay.paste(cut_src, (0, 0), al)
                out.append({"key": "mask:" + ref, "kind": "mask", "z": z, "img": lay, "mode": "normal",
                            "label": e.get("label") or f"{self.LABELS['mask']} · {e.get('name', ref)}"})
            elif kind == "occ":
                o = next(x for x in P["occluders"] if x["id"] == ref)
                mk = Image.new("L", (W, H), 0); ImageDraw.Draw(mk).polygon([tuple(q) for q in o["poly"]], fill=255)
                m = self.track_m(o, t)
                if m is not None:
                    mk = TK.warp_layer(mk, m)
                lay = Image.new("RGBA", (W, H), (0, 0, 0, 0)); lay.paste(cut_src, (0, 0), mk)
                out.append({"key": "occ:" + ref, "kind": "occ", "z": z, "img": lay, "mode": "normal",
                            "label": o.get("label") or f"{self.LABELS['occ']} · {o.get('name', ref)}"})
            else:
                pr = P["props"][ref]
                lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                self.draw_prop(lay, pr, t)
                m = self.track_m(pr, t)
                if m is not None:
                    lay = TK.warp_layer(lay, m)
                out.append({"key": "prop:" + str(pr.get("id", ref)), "kind": "prop", "z": z, "img": lay, "mode": "normal",
                            "label": pr.get("label") or f"{self.LABELS['prop']} · {pr.get('name', pr.get('id'))}"})
        return out

    def composite(self, layers, hidden=()):
        f = None
        for L in layers:
            skip = L["key"] in hidden or L["kind"] in hidden
            if f is None:
                f = Image.new("RGBA", (self.W, self.H), (0, 0, 0, 0 if self.alpha_out else 255)) if skip else L["img"].copy()
                continue
            if skip:
                continue
            if L["mode"] == "multiply" and not self.alpha_out:
                f = RL.multiply_shadow(f, L["dark"], L["rgb"])
            else:
                f.alpha_composite(L["img"])
        return f

    # -------------------------------------------------------------- 3D exploded view (python, for video)
    def explode_frame(self, t, e, orbit=(0.0, 0.0), labels=True, hidden=()):
        """Every layer on its own plane, spread in depth and seen from the side (like the editor's 分解して見る).
        e: 0 = the normal frame, 1 = fully apart.  orbit: extra (pitch, yaw) degrees."""
        if e <= 1e-4:
            return self.frame(t)
        import cv2
        W, H = self.W, self.H
        Ls = [L for L in self.layers(t) if L["key"] not in hidden and L["kind"] not in hidden]
        merged = []                                   # a presenter window = one plane (backplate + host + border)
        for L in Ls:
            owner = L["key"].split(":", 1)[-1]
            if merged and merged[-1].get("_owner") == owner and L["kind"] in ("char", "frame") and merged[-1]["kind"] in ("frame", "char"):
                img = merged[-1]["img"].copy(); img.alpha_composite(L["img"])
                merged[-1] = {**merged[-1], "img": img, "label": L["label"] if L["kind"] == "char" else merged[-1]["label"]}
                continue
            merged.append({**L, "_owner": owner} if L["kind"] in ("frame", "char") else L)
        Ls = merged
        light = not (self.vlog and self.look_neutral)
        n = len(Ls); f = 1.7 * W
        yaw = math.radians(-32 * e + orbit[1]); pitch = math.radians(14 * e + orbit[0])
        dist = f * (1 + 0.8 * e); gap = 0.22 * W * e
        cy_, sy_ = math.cos(yaw), math.sin(yaw); cp, sp = math.cos(pitch), math.sin(pitch)

        def proj(x, y, z):
            X, Y, Z = x - W / 2, y - H / 2, z
            X, Z = X * cy_ + Z * sy_, -X * sy_ + Z * cy_
            Y, Z = Y * cp - Z * sp, Y * sp + Z * cp
            Z = Z + dist
            return (W / 2 + X * f / Z, H / 2 + Y * f / Z), Z
        cv = np.zeros((H, W, 3), np.float32); cv[:] = np.array([17, 18, 22], np.float32) / 255
        ink = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(ink)
        try:
            lf = ImageFont.truetype(r"C:\Windows\Fonts\msjhbd.ttc", 30)
        except Exception:
            lf = self.font
        planes = []
        for i, L in enumerate(Ls):
            z = ((n - 1) / 2 - i) * gap                      # first layer (plate) furthest away
            pts = [proj(x, y, z)[0] for x, y in ((0, 0), (W, 0), (W, H), (0, H))]
            planes.append((proj(W / 2, H / 2, z)[1], L, pts))
        for depth, L, pts in sorted(planes, key=lambda q: -q[0]):
            im = L["img"]
            if L["kind"] == "base" and light:
                im = self.light_pass(im, t)
            a = np.asarray(im).astype(np.float32) / 255.0
            Hm = cv2.getPerspectiveTransform(np.float32([[0, 0], [W, 0], [W, H], [0, H]]), np.float32(pts))
            pm = a.copy(); pm[..., :3] *= pm[..., 3:4]
            wpd = cv2.warpPerspective(pm, Hm, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
            glass = cv2.warpPerspective(np.ones((H, W), np.float32), Hm, (W, H), flags=cv2.INTER_LINEAR) * 0.07 * min(1.0, e * 2)
            cv = cv * (1 - glass[..., None]) + np.array([0.75, 0.8, 0.95], np.float32) * glass[..., None]
            cv = cv * (1 - wpd[..., 3:4]) + wpd[..., :3]
            fa = int(200 * min(1.0, e * 2))
            d.line([tuple(p) for p in pts] + [tuple(pts[0])], fill=(255, 200, 80, fa), width=2)
            if labels and e > 0.25:
                la = int(255 * min(1.0, (e - 0.25) * 2))
                tx, ty = pts[0][0] + 10, pts[0][1] - 46
                b = d.textbbox((tx, ty), L["label"], font=lf)
                d.rounded_rectangle((b[0] - 10, b[1] - 6, b[2] + 10, b[3] + 6), 8, fill=(255, 190, 40, la))
                d.text((tx, ty), L["label"], font=lf, fill=(20, 20, 20, la))
        out = Image.fromarray((np.clip(cv, 0, 1) * 255).astype(np.uint8), "RGB").convert("RGBA")
        out.alpha_composite(ink)
        return out.convert("RGB")


def is_vlog(P):
    """True when the project uses any v2 (live-action) feature -> layered render path."""
    if PL.bg_spec(P) or P.get("masks") or P.get("texts") or (P.get("track") or {}).get("src"):
        return True
    if RL.active(RL.spec(P)):
        return True
    for C in P.get("characters", {}).values():
        if (C.get("shadow") or {}).get("enabled") or C.get("track_bind") or (C.get("frame") or {}).get("enabled", False) or                 (C.get("frame") and "enabled" not in C["frame"]):
            return True
    return any(pr.get("track_bind") for pr in P.get("props", [])) or any(o.get("track_bind") for o in P.get("occluders", []))


def keyframed(spec, t):
    """'0.6' or '0:0,1:1,4:1,5:0' (time:value pairs) -> value at t, smoothstep between keys."""
    ks = [tuple(float(v) for v in k.split(":")) for k in str(spec).split(",")]
    if len(ks[0]) == 1:
        return ks[0][0]
    if t <= ks[0][0]:
        return ks[0][1]
    for (t0, v0), (t1, v1) in zip(ks, ks[1:]):
        if t0 <= t <= t1:
            return v0 + (v1 - v0) * T.smooth((t - t0) / max(1e-6, t1 - t0))
    return ks[-1][1]


def render(project_dir, fps=30, preview=None, out_name=None, progress=print, variants=None, vertical=False,
           explode=None, orbit=None, alpha=False, grid=False, hide=None, t0=None, t1=None, subs=True):
    """explode: '0.8' or keyframes '0:0,1:1,4:1,5:0' (3D layer breakdown);  alpha: transparent background,
    ProRes 4444 .mov (overlay the character on any footage);  grid: draw text perspective grids;
    hide: layer keys / kinds left out (e.g. ['mask', 'shadow']) for before/after comparisons;
    t0 / t1: render only part of the timeline."""
    R = Renderer(project_dir, variants)
    R.out_fps = fps
    R.alpha_out = bool(alpha)
    if not subs:
        R.P["subtitles"]["show"] = False
    if grid:
        R.grid = {"alpha": 0.9}
    hide = tuple(hide or ())
    out = os.path.join(R.dir, "out"); os.makedirs(out, exist_ok=True)
    orb = tuple(float(v) for v in orbit.split(",")) if isinstance(orbit, str) else (orbit or (0.0, 0.0))

    def one(t):
        if explode is not None:
            return R.explode_frame(t, keyframed(explode, t), orb, hidden=hide)
        if hide and (R.vlog or R.alpha_out):
            return R._post(R.composite(R.layers(t), hidden=hide), t, vertical)
        return R.frame(t, vertical)
    if preview:
        paths = []
        for t in preview:
            tag9 = "_9x16" if vertical else ""
            tagx = "_explode" if explode is not None else ""
            p = os.path.join(out, f"preview_{t:06.2f}{tag9}{tagx}.png"); one(t).save(p); paths.append(p)
        return paths
    v9 = "_9x16" if vertical else ""
    # own frame folder per output: renders of the same project (normal / --grid / --hide / variants) never share it
    stem = os.path.splitext(out_name)[0] if out_name else ""
    tagf = "".join(f"_{v}" for v in (variants or {}).values()) + ("_explode" if explode is not None else "") +         "".join(f"_no-{h.replace(':', '-')}" for h in (hide or ())) + ("_alpha" if alpha else "") + ("_grid" if grid else "") + ("" if subs else "_nosub")
    fr = os.path.join(out, f"frames_{fps}fps{v9}" + (f"_{stem}" if stem else tagf))
    shutil.rmtree(fr, ignore_errors=True); os.makedirs(fr)
    ta = float(t0 or 0.0); tb = float(t1 if t1 is not None else R.P["duration"])
    n = int(math.ceil((tb - ta) * fps - 1e-6))
    for i in range(n):
        one(ta + i / fps).save(os.path.join(fr, f"{i:05d}.png"), compress_level=1)
        if i % 30 == 0:
            progress(f"frame {i}/{n}")
    progress(f"frame {n}/{n}")
    if R.plate is not None:
        R.plate.close()
    cut = ["-ss", f"{ta}", "-t", f"{tb - ta}"] if (ta > 0 or tb < R.P["duration"]) else []
    from .audio import mix
    wav = mix(R.dir, P=R.P)
    tag = "".join(f"_{v}" for v in (variants or {}).values())
    tag += "_explode" if explode is not None else ""
    tag += "".join(f"_no-{h.replace(':', '-')}" for h in hide)
    if alpha:
        mov = os.path.join(out, (out_name or f"{os.path.basename(R.dir)}{tag}_{fps}fps{v9}_alpha").rsplit(".", 1)[0] + ".mov")
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-framerate", str(fps), "-i", os.path.join(fr, "%05d.png"),
                        *cut, "-i", wav, "-c:v", "prores_ks", "-profile:v", "4444",
                        "-pix_fmt", "yuva444p10le", "-c:a", "pcm_s16le", "-shortest", mov], check=True)
        progress(mov)
        return mov
    mp4 = os.path.join(out, out_name or f"{os.path.basename(R.dir)}{tag}_{fps}fps{v9}.mp4")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-framerate", str(fps), "-i", os.path.join(fr, "%05d.png"),
                    *cut, "-i", wav, "-c:v", "libx264", "-preset", "slow", "-crf", "14", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", mp4], check=True)
    progress(mp4)
    return mp4
