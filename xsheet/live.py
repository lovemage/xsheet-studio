"""Live motion for one flat drawing: smooth mouth / eye key-forms, a head that moves while it talks, hair on springs.

Idea borrowed from Keshin2D (rotejin, MIT): "don't swap the picture, change the shape".  We have no part rig — a
character is a set of full drawings (pose x closed / half / open / blink) — so everything is done by warping that
drawing:

  * mouth / eyes   the mouth openness and the eye closure are continuous values; mouth in-betweens are optical-flow
                   morphs between the drawn key states (closed -> half -> open), eyes close by an eyelid wiping
                   down over them, only where the open / closed drawings differ.  No more 1-frame pops.
  * head           a slow tilt + turn that grows while the character talks and kicks on speech accents, plus a
                   2 px head-only nod.  Only the head (and the hair hanging from it) moves; the body stays put.
  * hair           the hair (auto colour mask, or a PNG) follows the head at the roots, and two damped springs
                   (left / right, damping ~0.27: overshoots 1.5-2 times) swing the tips, later than the roots.

Character config (drawing px of the full-size cels; every key is optional):

    "live": {"enabled": true,
             "mouth": {"tau_open": 0.035, "tau_close": 0.055},
             "blink": {"close": 0.06, "open": 0.10},
             "head": {"pivot": [512, 285], "chin": 262, "neck": 55, "x0": 380, "x1": 645, "feather": 35,
                      "tilt_deg": 2.0, "turn_px": 3.0, "nod_px": 2.0, "period": 5.2, "talk_gain": 0.65,
                      "accent_deg": 1.1},
             "hair": {"mask": "auto" | "assets/…/hair.png", "rule": {"b_minus_r": 6, "min_luma": 110},
                      "root_y": 250, "tip_y": 840, "amp": 4.0, "freq": 1.25, "damping": 0.27, "lag": 0.16,
                      "follow_tip": 0.35, "wind_px": 1.5},
             "parts": [{"name": "ribbons", "box": [380, 130, 640, 280], "rgb": {"r": [140, 255], "g": [0, 110], "b": [0, 120]},
                        "follow": "head", "root_y": 150, "tip_y": 275, "amp": 3.0, "lag": 0.08},
                       {"name": "scarf", "box": [538, 320, 620, 690], "rgb": {...}, "follow": "body",
                        "root_y": 320, "tip_y": 690, "amp": 2.5, "lag": 0.2}]}

  * hair "auto"    the default colour rule (blue >= red + 6, bright) suits silver / cool-toned hair like Yukino's;
                   for black / brown hair, or clothes of the same colour, give "mask": "hair.png" (white = hair;
                   "hair_{pose}.png" for one mask per pose) or set "hair": null
  * padding        warp() works on the drawing with a transparent border (live.pad, 32 px) so a tilted head or a
                   hand at the very edge of the cel is never cut flat; the caller shifts the paste position back
  * parts          ribbons, a scarf end, tassels: pixels of a colour inside a box swing on the same left / right
                   springs as the hair (tips more than roots, rows delayed by lag); "follow": "head" also carries
                   them with the head (hair ornaments), "body" leaves the roots where they are (a scarf)
"""
import math
import os

import numpy as np
from PIL import Image

from . import timing as T

MOUTH_V = {"closed": 0.0, "half": 0.5, "open": 1.0}


class _LazyCV2:
    """OpenCV is only needed when a character uses "live" or "host": plain 2D projects (requirements.txt) never import it"""
    def __getattr__(self, k):
        try:
            import cv2 as _cv2
        except ImportError:
            raise ImportError("live motion and layered hosts need OpenCV: pip install -r requirements-vlog.txt") from None
        globals()["cv2"] = _cv2
        return getattr(_cv2, k)


cv2 = _LazyCV2()


def _ease(x):
    x = 0.0 if x < 0 else 1.0 if x > 1 else x
    return x * x * (3 - 2 * x)


def _merge(a, b):
    out = dict(a)
    for k, v in (b or {}).items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


DEFAULT = {
    "enabled": True,
    "mouth": {"tau_open": 0.035, "tau_close": 0.055},
    "blink": {"close": 0.06, "open": 0.10},
    "head": {"pivot": None, "chin": None, "neck": 55, "x0": None, "x1": None, "feather": 35,
             "tilt_deg": 2.0, "turn_px": 3.0, "nod_px": 2.0, "period": 5.2, "talk_gain": 0.65, "accent_deg": 1.1},
    "hair": None,
}
HAIR_DEFAULT = {"mask": "auto", "rule": {"b_minus_r": 6, "min_luma": 110}, "root_y": None, "tip_y": None, "amp": 4.0,
                "freq": 1.25, "damping": 0.27, "lag": 0.16, "follow_tip": 0.35, "wind_px": 1.5, "min_area": 4000}


PART_DEFAULT = {"name": "part", "box": None, "rgb": {"r": [140, 255], "g": [0, 110], "b": [0, 120]}, "mask": None,
                "follow": "head", "root_y": None, "tip_y": None, "amp": 3.0, "lag": 0.1, "spring": "auto", "min_area": 150}


def enabled(C):
    L = C.get("live")
    return bool(L) and L.get("enabled", True) is not False


# ------------------------------------------------------------------ continuous mouth / eyes / talk (pure functions of t)
def mouth_open(P, cid, t, tau_open=0.035, tau_close=0.055):
    """0..1 mouth openness: the lip-sync cues (closed / half / open) followed with a short exponential lag"""
    line = None
    for ln in P["dialogue"]:
        if ln.get("char") == cid and ln["t"] - 0.01 <= t and (line is None or ln["t"] >= line["t"]):
            line = ln
    if line is None or t > line["t"] + line.get("dur", 0) + 0.6:
        return 0.0
    ev = [(line["t"] + rt, MOUTH_V.get(m, 0.0)) for rt, m in line.get("cues", [])]
    ev.append((line["t"] + line.get("dur", 0) + 0.15, 0.0))
    ev.sort()
    o, tp, v = 0.0, line["t"], 0.0
    for te, ve in ev:
        if te > t:
            break
        tau = tau_open if v > o else tau_close
        o = v + (o - v) * math.exp(-max(0.0, te - tp) / tau)
        tp, v = te, ve
    tau = tau_open if v > o else tau_close
    return v + (o - v) * math.exp(-max(0.0, t - tp) / tau)


def eye_close(P, cid, t, close=0.06, opn=0.10):
    """0..1 eye closure from the blink list: close fast, hold, open a little slower"""
    C = P["characters"][cid]
    m, talking = T.mouth(P, cid, t)
    if talking and not (C.get("blink_auto") or {}).get("talking"):
        return 0.0
    best = 0.0
    for b in P.get("blinks", []):
        if b.get("char") != cid:
            continue
        u = t - b["t"]
        hold = max(0.02, b.get("frames", 2) / P["fps"] - close)
        if u < 0 or u > close + hold + opn:
            continue
        if u < close:
            c = _ease(u / close)
        elif u < close + hold:
            c = 1.0
        else:
            c = 1.0 - _ease((u - close - hold) / opn)
        best = max(best, c)
    return best


def talk_env(P, cid, t, tau=0.35):
    """0..1 'is talking' envelope (smooth): rises over ~tau after a line starts, falls after it ends"""
    e = 0.0
    for ln in P["dialogue"]:
        if ln.get("char") != cid:
            continue
        a, b = ln["t"], ln["t"] + ln.get("dur", 0)
        if t < a:
            continue
        on = 1 - math.exp(-(min(t, b) - a) / tau)
        e = max(e, on if t <= b else on * math.exp(-(t - b) / tau))
    return e


# ------------------------------------------------------------------ the per-character engine
class Live:
    def __init__(self, R, cid):
        self.R, self.cid = R, cid
        self.C = R.P["characters"][cid]
        self.L = _merge(DEFAULT, self.C.get("live") or {})
        if isinstance(self.L.get("hair"), dict):                     # "hair": {} = the automatic colour rule
            self.L["hair"] = _merge(HAIR_DEFAULT, self.L["hair"])
        self.L["parts"] = [_merge(PART_DEFAULT, q) for q in (self.L.get("parts") or [])]
        self.s = float(self.C.get("scale", 1.0))
        self.cache = {}
        self._spring = None

    # ---------------------------------------------------------- geometry (drawing px -> scaled px)
    def geo(self, im_full_h=None):
        """head pivot / chin / x-range in drawing px, guessed from the eye + mouth boxes when not given"""
        if "geo" in self.cache:
            return self.cache["geo"]
        H = self.L["head"]
        boxes = self.face_boxes(self.default_set(), scaled=False)
        mb, eb = boxes.get("mouth"), boxes.get("eyes")
        cx = ((mb[0] + mb[2]) / 2) if mb else ((eb[0] + eb[2]) / 2 if eb else 512)
        eye_y = ((eb[1] + eb[3]) / 2) if eb else 200
        mouth_y = ((mb[1] + mb[3]) / 2) if mb else eye_y + 45
        face_h = max(30.0, (mouth_y - eye_y) * 3.2)                # eyes -> mouth is ~1/3 of the head height
        chin = H.get("chin") or mouth_y + (mouth_y - eye_y) * 0.55
        pivot = H.get("pivot") or [cx, chin + (mouth_y - eye_y) * 0.6]
        x0 = H.get("x0") or cx - face_h * 0.62
        x1 = H.get("x1") or cx + face_h * 0.62
        g = {"pivot": (float(pivot[0]), float(pivot[1])), "chin": float(chin), "x0": float(x0), "x1": float(x1),
             "neck": float(H.get("neck", 55)), "feather": float(H.get("feather", 35))}
        self.cache["geo"] = g
        return g

    def default_set(self):
        return (self.C.get("faces") or {}).get("default") or {}

    def face_set(self, t, td):
        P = self.R.P; faces = self.C.get("faces") or {}
        fc = T.active_clip(P, self.cid, td, "face")
        name = T.face_cycle(self.C, fc["face"], t) if fc else None
        return faces.get(name) or faces.get("default") or {}

    def full(self, cel):
        key = ("full", cel)
        if key not in self.cache:
            self.cache[key] = np.asarray(Image.open(self.R.path(self.C["cels"][cel])).convert("RGBA"))
        return self.cache[key]

    def face_boxes(self, fs, scaled=True):
        """{'mouth': box, 'eyes': box} where the closed drawing differs from open / half and from blink"""
        key = ("boxes", tuple(sorted(fs.items())), scaled)
        if key in self.cache:
            return self.cache[key]
        out = {}
        base = fs.get("closed")
        if base and base in self.C["cels"]:
            A = self.full(base).astype(np.int16)
            for name, others in (("mouth", ("half", "open")), ("eyes", ("blink",))):
                m = None
                for o in others:
                    c = fs.get(o)
                    if not c or c == base or c not in self.C["cels"]:
                        continue
                    B = self.full(c).astype(np.int16)
                    if B.shape != A.shape:
                        continue
                    d = (np.abs(A - B)[..., :3].max(2) > 40) & ((A[..., 3] > 0) | (B[..., 3] > 0))
                    d = cv2.morphologyEx(d.astype(np.uint8), cv2.MORPH_OPEN, np.ones((2, 2), np.uint8)) > 0
                    m = d if m is None else (m | d)
                if m is not None and m.any():
                    ys, xs = np.nonzero(m)
                    pad = 10
                    b = [xs.min() - pad, ys.min() - pad, xs.max() + pad + 1, ys.max() + pad + 1]
                    if scaled:
                        b = [math.floor(b[0] * self.s), math.floor(b[1] * self.s), math.ceil(b[2] * self.s), math.ceil(b[3] * self.s)]
                    out[name] = b
        self.cache[key] = out
        return out

    # ---------------------------------------------------------- key-form morph
    def _flow(self, ca, cb, box):
        key = ("flow", ca, cb, tuple(box))
        if key not in self.cache:
            A = self.R.cel(self.cid, ca)[0]; B = self.R.cel(self.cid, cb)[0]
            a = np.asarray(A.crop(box)).astype(np.float32); b = np.asarray(B.crop(box)).astype(np.float32)

            def gray(x):
                al = x[..., 3:4] / 255.0
                return np.clip((x[..., :3] * al + 128 * (1 - al)).mean(2), 0, 255).astype(np.uint8)
            ga, gb = gray(a), gray(b)
            if min(ga.shape) < 16:                                  # a tiny far-away character: plain blend
                fab = np.zeros(ga.shape + (2,), np.float32); fba = fab
            else:
                dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_ULTRAFAST)
                dis.setFinestScale(0)
                fab = dis.calc(ga, gb, None); fba = dis.calc(gb, ga, None)
            self.cache[key] = (a, b, fab, fba)
        return self.cache[key]

    def morph(self, ca, cb, alpha, box):
        """the picture alpha of the way from drawing ca to drawing cb, inside box (scaled px) -> RGBA float array"""
        a, b, fab, fba = self._flow(ca, cb, box)
        if alpha <= 0.02:
            return a
        if alpha >= 0.98:
            return b
        h, w = a.shape[:2]
        gx, gy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
        wa = cv2.remap(a, gx - alpha * fab[..., 0], gy - alpha * fab[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        wb = cv2.remap(b, gx - (1 - alpha) * fba[..., 0], gy - (1 - alpha) * fba[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        # the shape moves with alpha, but the colours come (mostly) from one drawing: no see-through double mouths
        beta = _ease((alpha - 0.44) / 0.12)
        return wa * (1 - beta) + wb * beta

    def eye_parts(self, base, blink, box):
        """each eye inside box: (x0, y0, x1, y1, mask) where the open and the closed drawings differ.  Only those
        pixels move, so what is the same in both drawings (glasses frames, brows, hair) stays perfectly still."""
        key = ("eyeparts", base, blink, tuple(box))
        if key not in self.cache:
            A = np.asarray(self.R.cel(self.cid, base)[0].crop(box)).astype(np.int16)
            B = np.asarray(self.R.cel(self.cid, blink)[0].crop(box)).astype(np.int16)
            d = (np.abs(A - B)[..., :3].max(2) > 30).astype(np.uint8)
            d = cv2.dilate(d, np.ones((3, 3), np.uint8))
            nl, lab, st, _ = cv2.connectedComponentsWithStats(d, 8)
            # group every piece into the left / right eye (a lash line can split into several pieces)
            mid = d.shape[1] / 2.0; groups = {0: [], 1: []}
            for k in range(1, nl):
                if st[k, cv2.CC_STAT_AREA] < 4:
                    continue
                groups[0 if st[k, 0] + st[k, 2] / 2.0 < mid else 1].append(k)
            parts = []
            for ks in groups.values():
                if not ks:
                    continue
                x0 = min(st[k, 0] for k in ks); y0 = min(st[k, 1] for k in ks)
                x1 = max(st[k, 0] + st[k, 2] for k in ks); y1 = max(st[k, 1] + st[k, 3] for k in ks)
                m = np.isin(lab[y0:y1, x0:x1], ks)
                # lines that are black in BOTH drawings (a glasses frame, even if redrawn 1-2 px off) never move
                la = A[y0:y1, x0:x1, :3].mean(2) < 50; lb = B[y0:y1, x0:x1, :3].mean(2) < 50
                k5 = np.ones((5, 5), np.uint8)
                static = (la & (cv2.dilate(lb.astype(np.uint8), k5) > 0)) | (lb & (cv2.dilate(la.astype(np.uint8), k5) > 0))
                static = cv2.dilate(static.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
                parts.append((int(x0), int(y0), int(x1), int(y1), (m & ~static).astype(np.float32)))
            self.cache[key] = parts
        return self.cache[key]

    def lid(self, cur, blink, c, box):
        """eyes closing by closure c: an eyelid wipes down over each eye — above the lid the closed drawing, below it
        the open eye, a dark lid line at the edge — then the closed drawing itself from c >= 0.7.  Only the pixels
        where the open and closed drawings differ are touched (glasses frames stay put); nothing is squashed, so a
        closed drawing redrawn a few px off never tears."""
        B = np.asarray(self.R.cel(self.cid, blink)[0].crop(box)).astype(np.float32)
        if c >= 0.7:
            return B
        out = cur.copy()
        f = _ease(c / 0.7)
        for (x0, y0, x1, y1, m) in self.eye_parts(self.face_set_base, blink, box):
            rows = np.nonzero(m.any(1))[0]
            if len(rows) < 2:
                continue
            top, bot = rows[0], rows[-1]
            lidy = top + f * (bot - top) * 0.55          # the lid stops half way: then the closed drawing
            yy = np.arange(y1 - y0, dtype=np.float32)[:, None]
            above = np.clip(lidy - yy + 0.5, 0, 1) * m                  # covered by the lid
            line = np.clip(1.6 - np.abs(yy - lidy) / max(1.0, 1.2 * self.s * 2), 0, 1) * m * (0.25 + 0.6 * f)
            reg = out[y0:y1, x0:x1]
            reg = B[y0:y1, x0:x1] * above[..., None] + reg * (1 - above[..., None])
            ink = np.array([38, 28, 30, 255], np.float32)
            reg = ink * line[..., None] + reg * (1 - line[..., None])
            out[y0:y1, x0:x1] = reg
        return out

    def face(self, fs, t):
        """the closed drawing of this pose with a morphed mouth (openness) and morphed eyes (closure) -> PIL RGBA"""
        P = self.R.P
        base = fs.get("closed")
        if not base or base not in self.C["cels"]:
            return None
        self.face_set_base = base
        Mo = self.L["mouth"]; Bl = self.L["blink"]
        o = round(mouth_open(P, self.cid, t, Mo["tau_open"], Mo["tau_close"]) * 12) / 12
        c = round(eye_close(P, self.cid, t, Bl["close"], Bl["open"]) * 10) / 10
        key = ("face", base, o, c)
        if key in self.cache:
            return self.cache[key]
        im = self.R.cel(self.cid, base)[0]
        boxes = self.face_boxes(fs)
        arr = None
        if o > 0.02 and "mouth" in boxes:
            half, opn = fs.get("half"), fs.get("open")
            if half and opn and half in self.C["cels"] and opn in self.C["cels"]:
                pa, pb, al = (base, half, o / 0.5) if o <= 0.5 else (half, opn, (o - 0.5) / 0.5)
            elif opn and opn in self.C["cels"]:
                pa, pb, al = base, opn, o
            else:
                pa = None
            if pa:
                arr = np.asarray(im).astype(np.float32).copy()
                bx = boxes["mouth"]
                arr[bx[1]:bx[3], bx[0]:bx[2]] = self.morph(pa, pb, al, bx)
        if c > 0.02 and "eyes" in boxes and fs.get("blink") in self.C["cels"]:
            arr = np.asarray(im).astype(np.float32).copy() if arr is None else arr
            bx = boxes["eyes"]
            arr[bx[1]:bx[3], bx[0]:bx[2]] = self.lid(arr[bx[1]:bx[3], bx[0]:bx[2]], fs["blink"], c, bx)
        out = im if arr is None else Image.fromarray(np.clip(arr + 0.5, 0, 255).astype(np.uint8), "RGBA")
        if len(self.cache) > 600:
            for k in [k for k in self.cache if k[0] == "face"][:200]:
                self.cache.pop(k, None)
        self.cache[key] = out
        return out

    # ---------------------------------------------------------- head + springs
    def head(self, t):
        """-> (tilt deg, dx px, dy px) in drawing px; grows while talking, kicks on speech accents"""
        P = self.R.P; H = self.L["head"]
        per = float(H["period"]); talk = talk_env(P, self.cid, t)
        g = (1 - float(H["talk_gain"])) + float(H["talk_gain"]) * talk
        w = 2 * math.pi * t / per
        deg = float(H["tilt_deg"]) * g * (0.62 * math.sin(w + 0.4) + 0.38 * math.sin(w * 1.74 + 1.3))
        dx = float(H["turn_px"]) * g * math.sin(w * 0.77 + 2.1)
        dy = 0.0
        acc = float(H["accent_deg"]); nod = float(H["nod_px"])
        if acc or nod:
            for k, te in enumerate(T.nod_events(P, self.cid)):
                u = t - te
                if u < 0:
                    break
                if u < 0.7:
                    env = math.sin(math.pi * min(1.0, u / 0.7)) * math.exp(-2.2 * u)
                    deg += acc * (1 if k % 2 == 0 else -1) * env * 1.6
                    dy += nod * math.sin(math.pi * min(1.0, u / 0.32)) if u < 0.32 else 0.0
        return deg, dx, dy

    def root_motion(self, t):
        g = self.geo(); deg, dx, dy = self.head(t)
        Hh = self.L["hair"]
        ry = float(Hh.get("root_y") or g["chin"]) if Hh else g["chin"]
        return dx + math.radians(deg) * (g["pivot"][1] - ry)

    def springs(self):
        """left / right hair springs simulated once over the whole project (deterministic, any t)"""
        if self._spring is not None:
            return self._spring
        Hh = self.L["hair"] or HAIR_DEFAULT; P = self.R.P
        dt = 1 / 240.0; n = int((float(P.get("duration", 10)) + 1.0) / dt) + 2
        ts = np.arange(n) * dt
        u = np.array([self.root_motion(x) for x in ts[::4]], np.float64)
        u = np.interp(ts, ts[::4], u)
        out = []
        for side, fmul, ph in ((0, 0.94, 0.0), (1, 1.07, 1.9)):
            om = 2 * math.pi * float(Hh["freq"]) * fmul; z = float(Hh["damping"])
            wind = float(Hh["wind_px"]) * (np.sin(2 * math.pi * ts / 3.3 + ph) * 0.6 + np.sin(2 * math.pi * ts / 1.9 + ph * 1.7) * 0.4)
            x = np.zeros(n); v = 0.0; xc = float(u[0] + wind[0])     # start at rest: no jolt on frame 1
            for i in range(n):
                a = om * om * (u[i] + wind[i] - xc) - 2 * z * om * v
                v += a * dt; xc += v * dt; x[i] = xc
            out.append(x - u)
        self._spring = (dt, out[0], out[1])
        return self._spring

    def sway(self, t, side, lag):
        dt, l, r = self.springs(); arr = l if side == 0 else r
        i = (t - lag) / dt
        if i <= 0:
            return 0.0
        i0 = int(i); f = i - i0
        if i0 + 1 >= len(arr):
            return float(arr[-1])
        return float(arr[i0] * (1 - f) + arr[i0 + 1] * f)

    def hair_mask(self, cel, im):
        """0..1 float mask (scaled px) of the hair of this drawing"""
        key = ("hair", cel)
        if key in self.cache:
            return self.cache[key]
        Hh = self.L["hair"]
        if Hh["mask"] and Hh["mask"] != "auto":
            # one PNG, or one per pose: "assets/characters/yukino/hair_{pose}.png" ({cel} = the whole cel name)
            rel = Hh["mask"].format(cel=cel, pose=cel.rsplit("_", 1)[0])
            if not os.path.exists(self.R.path(rel)):
                m = np.zeros((im.height, im.width), bool)
            else:
                m = np.asarray(Image.open(self.R.path(rel)).convert("L").resize(im.size, Image.BILINEAR)) > 127
        else:
            a = np.asarray(im).astype(np.int16)
            r, g, b, al = a[..., 0], a[..., 1], a[..., 2], a[..., 3]
            rule = Hh["rule"]
            m = ((b - r) >= int(rule.get("b_minus_r", 6))) & (al > 128) & ((r + g + b) / 3 > float(rule.get("min_luma", 110)))
        m = cv2.morphologyEx(m.astype(np.uint8), cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
        m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
        nl, lab, st, _ = cv2.connectedComponentsWithStats(m, 8)
        keep = np.zeros_like(m)
        for k in range(1, nl):
            if st[k, cv2.CC_STAT_AREA] >= float(Hh["min_area"]) * self.s * self.s:
                keep[lab == k] = 1
        out = cv2.GaussianBlur(keep.astype(np.float32), (0, 0), max(1.0, 3 * self.s))
        self.cache[key] = out
        return out

    def part_mask(self, k, cel, im):
        """0..1 float mask (scaled px) of swinging part k in this drawing: its colour inside its box (or a PNG)"""
        key = ("part", k, cel)
        if key in self.cache:
            return self.cache[key]
        q = self.L["parts"][k]; s = self.s
        if q.get("mask"):
            m = np.asarray(Image.open(self.R.path(q["mask"])).convert("L").resize(im.size, Image.BILINEAR)) > 127
        else:
            a = np.asarray(im).astype(np.int16)
            rr, gg, bb = q["rgb"]["r"], q["rgb"]["g"], q["rgb"]["b"]
            m = ((a[..., 0] >= rr[0]) & (a[..., 0] <= rr[1]) & (a[..., 1] >= gg[0]) & (a[..., 1] <= gg[1]) &
                 (a[..., 2] >= bb[0]) & (a[..., 2] <= bb[1]) & (a[..., 3] > 128))
            if q.get("box"):
                bx = q["box"]; inside = np.zeros_like(m)
                inside[max(0, int(bx[1] * s)):int(bx[3] * s), max(0, int(bx[0] * s)):int(bx[2] * s)] = True
                m &= inside
        m = cv2.morphologyEx(m.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
        nl, lab, st, _ = cv2.connectedComponentsWithStats(m, 8)
        keep = np.zeros_like(m)
        for j in range(1, nl):
            if st[j, cv2.CC_STAT_AREA] >= float(q["min_area"]) * s * s:
                keep[lab == j] = 1
        keep = cv2.dilate(keep, np.ones((3, 3), np.uint8))                   # take the dark outline with it
        out = cv2.GaussianBlur(keep.astype(np.float32), (0, 0), max(0.8, 2 * s))
        self.cache[key] = out
        return out

    def _grid(self, w, h, pad):
        """per-size static arrays: pixel grid, drawing-px coordinates, head weight, hair row factors"""
        key = ("grid", w, h, pad)
        if key in self.cache:
            return self.cache[key]
        g = self.geo(); s = self.s
        W2, H2 = w + 2 * pad, h + 2 * pad
        gx, gy = np.meshgrid(np.arange(W2, dtype=np.float32), np.arange(H2, dtype=np.float32))
        X, Y = (gx - pad) / s, (gy - pad) / s                        # drawing px
        fy = 1 - np.clip((Y - g["chin"]) / max(1.0, g["neck"]), 0, 1); fy = fy * fy * (3 - 2 * fy)
        fe = g["feather"]
        fx = np.clip(np.minimum(X - (g["x0"] - fe), (g["x1"] + fe) - X) / max(1.0, fe), 0, 1); fx = fx * fx * (3 - 2 * fx)
        G = {"gx": gx, "gy": gy, "X": X, "Y": Y, "wh": fy * fx, "rows": (np.arange(H2, dtype=np.float32) - pad) / s}
        Hh = self.L["hair"]
        if Hh:
            root = float(Hh.get("root_y") or g["chin"]); tip = float(Hh.get("tip_y") or (root + 600))
            sy = np.clip((Y - root) / max(1.0, tip - root), 0, 1)
            G["hair_follow"] = 1 - (1 - float(Hh["follow_tip"])) * sy
            G["hair_pow"] = np.power(sy, 1.3)
            G["hair_side"] = np.clip((X - g["pivot"][0]) / 40.0 + 0.5, 0, 1)   # 0 left of the face centre, 1 right
            G["hair_srow"] = np.clip((G["rows"] - root) / max(1.0, tip - root), 0, 1)
        self.cache[key] = G
        return G

    def _row_sway(self, t, side, lag, srow, H2):
        sv = np.array([self.sway(t, side, lag * v) for v in srow[::3]], np.float32)
        return np.interp(np.arange(H2), np.arange(0, H2, 3)[:len(sv)], sv).astype(np.float32)

    def warp(self, im, cel, t):
        """move the head (and the hair / parts hanging from it) of a scaled drawing.
        -> (PIL RGBA padded by pad px on every side, pad): paste it pad px up-left of the drawing's place"""
        g = self.geo(); s = self.s
        deg, dx, dy = self.head(t)
        Hh = self.L["hair"]
        sw = (0.0, 0.0)
        if Hh or self.L["parts"]:
            sw = (self.sway(t, 0, 0.0), self.sway(t, 1, 0.0))
        if abs(deg) < 0.01 and abs(dx) < 0.05 and abs(dy) < 0.05 and abs(sw[0]) < 0.05 and abs(sw[1]) < 0.05:
            return im, 0
        pad = int(self.L.get("pad", 32))
        w, h = im.size
        G = self._grid(w, h, pad); X, Y = G["X"], G["Y"]; H2 = h + 2 * pad
        px, py = g["pivot"]
        th = math.radians(deg); c, sn = math.cos(th), math.sin(th)
        # rigid head motion of every point (drawing px): rotate about the neck pivot + shift
        rx = c * (X - px) - sn * (Y - py) + px - X + dx
        ry = sn * (X - px) + c * (Y - py) + py - Y + dy
        DX = G["wh"] * rx; DY = G["wh"] * ry
        if Hh:
            H = np.pad(self.hair_mask(cel, im), pad)
            lag = float(Hh["lag"]); amp = float(Hh["amp"])
            swl = self._row_sway(t, 0, lag, G["hair_srow"], H2); swr = self._row_sway(t, 1, lag, G["hair_srow"], H2)
            side = G["hair_side"]
            swing = (swl[:, None] * (1 - side) + swr[:, None] * side) * amp * G["hair_pow"]
            hx = G["hair_follow"] * rx + swing
            hy = G["hair_follow"] * ry
            DX = H * hx + (1 - H) * DX
            DY = H * hy + (1 - H) * DY
        for k, q in enumerate(self.L["parts"]):
            Mp = self.part_mask(k, cel, im)
            if not Mp.any():
                continue
            Mp = np.pad(Mp, pad)
            bx = q.get("box") or [0, 0, w / s, h / s]
            root = float(q["root_y"] if q["root_y"] is not None else bx[1])
            tip = float(q["tip_y"] if q["tip_y"] is not None else bx[3])
            sp = q["spring"]
            if sp == "auto":
                sp = "left" if (bx[0] + bx[2]) / 2 < px else "right"
            srow = np.clip((G["rows"] - root) / max(1.0, tip - root), 0, 1)
            sv = self._row_sway(t, 0 if sp == "left" else 1, float(q["lag"]), srow, H2)
            swing = (sv * float(q["amp"]) * np.power(srow, 1.2))[:, None]
            if q["follow"] == "head":
                qx, qy = rx + swing, ry
            else:
                qx, qy = swing + 0 * rx, 0 * ry
            DX = Mp * qx + (1 - Mp) * DX
            DY = Mp * qy + (1 - Mp) * DY
        mx = (G["gx"] - DX * s).astype(np.float32); my = (G["gy"] - DY * s).astype(np.float32)
        a = np.zeros((H2, w + 2 * pad, 4), np.float32); a[pad:pad + h, pad:pad + w] = np.asarray(im)
        pm = a.copy(); pm[..., :3] *= a[..., 3:4] / 255.0            # premultiplied: no dark fringes
        o = cv2.remap(pm, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        al = o[..., 3:4]
        o[..., :3] = np.where(al > 0.5, o[..., :3] * 255.0 / np.maximum(al, 1e-3), 0)
        return Image.fromarray(np.clip(o + 0.5, 0, 255).astype(np.uint8), "RGBA"), pad
