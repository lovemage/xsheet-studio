# -*- coding: utf-8 -*-
"""Layered host: a presenter built from aligned layers (rig.json, made by `python -m xsheet host-build`).

  body      no arms, no hanging hair, bare forehead; eyes / mouth / whole-face drawings are patches on it
  hair      own layers on 240 Hz springs: "tail" bends about its tie, "bangs" sways more towards the tips
  arms      one layer per gesture.  A change of gesture is acted, never a cut:
              "snap"   the old arm whips out, the new one whips in and overshoots (0.36 s) - punch lines, counting
              "smooth" dip, then the drawn in-betweens ("via"), then a soft landing (0.46 s) - explaining
  head      tilts and nods on speech accents about the neck; hair and face go with it

Everything is a pure function of t, so any frame can be rendered on its own, in any order, at any fps.

project.json:
    "characters": {"mina": {"host": {"rig": "assets/characters/mina/rig/rig.json", "move": "smooth"}, "x", "y", "scale", ...}}
    "clips": [{"char": "mina", "gesture": "wave", "t0": .4, "t1": 2.2, "move_style": "snap"},   # gesture
              {"char": "mina", "face": "laugh", "t0": 1.0, "t1": 2.0}]                          # whole-face expression
Mouth and blinks come from dialogue cues and the blink list, like every other character."""
import json, math, os

import numpy as np
from PIL import Image

from . import live as LV, timing as T

cv2 = LV.cv2                                                  # imported on first use only
PAD = 64                                                     # free border around the drawing, px
DEFAULT = {"move": "smooth", "tilt_deg": 1.5, "nod_px": 5.0, "lean_deg": 0.5, "breath": 0.005, "period": 5.2, "talk_gain": 0.6,
           "accent_deg": 1.3, "arm_sway_deg": 0.7, "hair_gain": 1.0, "wind_deg": 0.7}
DUR = {"snap": 0.36, "smooth": 0.46}


def enabled(C):
    return bool((C.get("host") or {}).get("rig")) and C["host"].get("enabled", True) is not False


def inside(folder, rel):
    """path of rel, refused when it leaves folder (a project file must not make the server read other files)"""
    p = os.path.realpath(os.path.join(folder, rel)); root = os.path.realpath(folder)
    if os.path.normcase(p) != os.path.normcase(root) and not os.path.normcase(p).startswith(os.path.normcase(root).rstrip(os.sep) + os.sep):
        raise ValueError(f"path outside {os.path.basename(root)}: {rel}")
    return p


def back(u, s=1.7):
    """ease out with overshoot"""
    u = min(max(u, 0.0), 1.0) - 1
    return u * u * ((s + 1) * u + s) + 1


def over(dst, src, x, y, k=1.0):
    """premultiplied src over dst (in place) at x, y"""
    h, w = src.shape[:2]; H, W = dst.shape[:2]
    x0, y0, x1, y1 = max(x, 0), max(y, 0), min(x + w, W), min(y + h, H)
    if x1 <= x0 or y1 <= y0:
        return
    s = src[y0 - y:y1 - y, x0 - x:x1 - x] * k; d = dst[y0:y1, x0:x1]
    d *= 1 - s[..., 3:4]; d += s


class Rig:
    """rig.json + its pictures; render(state) -> premultiplied float RGBA, PAD px larger than the drawing on every side"""

    def __init__(self, path):
        self.dir = os.path.dirname(os.path.realpath(path))
        with open(path, encoding="utf-8") as f:
            self.J = J = {"hair": [], "eyes": {}, "mouths": {}, "faces": {}, **json.load(f)}
        for L in J["hair"]:
            if L["kind"] == "tail":
                L.setdefault("pivot", [L["x"] + L["w"] / 2, L["y"]]); L["reach"] = max(1.0, float(L.get("reach") or L["h"]))
        self.W, self.H = J["size"]; self.piv = {k: np.array(v, np.float32) + PAD for k, v in J["pivots"].items()}
        self._pics = {}; self._faces = {}
        yy = np.arange(self.H + 2 * PAD, dtype=np.float32) - PAD
        chin, neck = J["chin"], J["neck"]
        w = 1 - np.clip((yy - chin) / max(1.0, neck - chin), 0, 1); self.w_head = (w * w * (3 - 2 * w))   # per row: 1 at the head, 0 below the neck

    def pic(self, L):
        """(premultiplied float RGBA, x, y) of a layer entry"""
        if L["src"] not in self._pics:
            a = np.asarray(Image.open(inside(self.dir, L["src"])).convert("RGBA"), np.float32) / 255
            a = a.copy(); a[..., :3] *= a[..., 3:4]; self._pics[L["src"]] = a
        return self._pics[L["src"]], L["x"] + PAD, L["y"] + PAD

    # ---------------------------------------------------------- fields: offset added to the sampling position
    @staticmethod
    def rot(X, Y, p, ang, w=1.0):
        c, s = math.cos(ang), math.sin(ang); px, py = X - p[0], Y - p[1]
        return w * (c * px + s * py - px), w * (-s * px + c * py - py)

    def warp(self, dst, L, field, grow=0):
        """draw layer L through field(X, Y) -> (ox, oy); grow = how far its pixels may travel (never past the canvas)"""
        a, x, y = self.pic(L); h, w = a.shape[:2]; grow = int(math.ceil(grow))
        x0, y0, x1, y1 = max(0, x - grow), max(0, y - grow), min(self.W + 2 * PAD, x + w + grow), min(self.H + 2 * PAD, y + h + grow)
        X, Y = np.meshgrid(np.arange(x0, x1, dtype=np.float32), np.arange(y0, y1, dtype=np.float32))
        ox, oy = field(X, Y)
        out = cv2.remap(a, (X + ox - x).astype(np.float32), (Y + oy - y).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        if dst is None:
            return out, x0, y0
        over(dst, out, x0, y0)

    def face(self, eyes, mouth, face, fk):
        """body with the face patches on it (cached: a talking host only has a few dozen combinations)"""
        fk = round(fk * 4) / 4; key = (eyes, mouth, face, fk)
        if key not in self._faces:
            J = self.J; out = np.zeros((self.H + 2 * PAD, self.W + 2 * PAD, 4), np.float32); over(out, *self.pic(J["body"]))
            F = J["faces"].get(face)
            if F and fk > 0:
                a, x, y = self.pic(F)
                if F.get("talk") and mouth and J.get("mouth_box"):                 # the speaking mouth replaces the drawn one
                    x0, y0, x1, y1 = [int(v) + PAD for v in J["mouth_box"]]; a = a.copy()
                    a[max(0, y0 - y):max(0, y1 - y), max(0, x0 - x):max(0, x1 - x)] = 0
                over(out, a, x, y, fk)
            if (not F or fk < 0.5) and eyes in J["eyes"]:
                over(out, *self.pic(J["eyes"][eyes]))
            if (not F or fk < 0.5 or F.get("talk")) and mouth in J["mouths"]:
                over(out, *self.pic(J["mouths"][mouth]))
            if len(self._faces) > 80:
                self._faces.clear()
            self._faces[key] = out
        return self._faces[key]

    # ---------------------------------------------------------- arms
    def moving(self, S):
        """which arm a change of gesture moves: "L", "R" (image side) or "B"; the other one keeps hanging"""
        sides = {self.J["arms"][n].get("side", "L") for n in S["arms"] if n != "rest"}
        return sides.pop() if sides in ({"L"}, {"R"}) else "B"

    def arm(self, name, act, swing, S):
        """one gesture drawing, premultiplied: act = raise angle (+ = up and outwards), swing = extra bend of the hand"""
        G = self.J["arms"][name]; mid = self.piv["neck"][0]; sway = S["arm_sway"]
        side = self.moving(S); centre = G.get("side") == "C"

        def field(X, Y):
            left = np.clip((mid + 20 - X) / 40, 0, 1)
            if centre:                                       # crossed / clasped arms: no rotation, they rise into place
                return np.zeros_like(X), np.zeros_like(X) - act * 160
            al = sway + (act if side != "R" else 0)
            ar = sway * 0.7 + (act if side != "L" else 0)
            ox, oy = self.rot(X, Y, self.piv["shoulder_l"], al, left)
            a, b = self.rot(X, Y, self.piv["shoulder_r"], -ar, 1 - left); ox = ox + a; oy = oy + b
            wr = G.get("wrist")
            if wr:
                hand = (G.get("wag") or {}); ang = swing + math.radians(hand.get("deg", 0)) * S["wag"]
                hx, hy = G["hand"][0] - wr[0], G["hand"][1] - wr[1]; ln = math.hypot(hx, hy) or 1.0
                pr = ((X - PAD - wr[0]) * hx + (Y - PAD - wr[1]) * hy) / (ln * ln)          # 0 at the wrist, 1 at the hand's middle
                d = np.hypot(X - PAD - G["hand"][0], Y - PAD - G["hand"][1])
                w = np.clip(pr + 0.1, 0, 1) ** 0.8 * np.clip((2.4 * ln - d) / (0.6 * ln), 0, 1)
                a, b = self.rot(X, Y, (wr[0] + PAD, wr[1] + PAD), ang, w); ox = ox + a; oy = oy + b
            return ox, oy
        reach = max(math.hypot(cx - p[0], cy - p[1]) for p in (self.piv["shoulder_l"], self.piv["shoulder_r"])
                    for cx in (G["x"] + PAD, G["x"] + G["w"] + PAD) for cy in (G["y"] + PAD, G["y"] + G["h"] + PAD))
        return self.warp(None, G, field, 60 + (160 if centre else reach) * abs(act))

    def arm_at(self, seq, style, k):
        """-> (drawing, raise angle, hand bend) at progress k of the change seq[0] -> seq[1]"""
        a, b = seq; A = self.J["arms"]
        if a == b or k >= 1:
            return b, 0.0, 0.0
        up = -1 if b == "rest" else 1
        if style == "snap":
            if k < 0.3:
                return a, up * 0.42 * (k / 0.3) ** 2, 0.0
            return b, up * -0.42 * (1 - back((k - 0.3) / 0.7, 2.2)), 0.0
        fa, fb = A[a].get("via", []), A[b].get("via", [])
        via = list(fb) if a == "rest" else list(fa)[::-1] if b == "rest" else list(fb)[-1:] if fa == fb else list(fa)[-1:] + list(fb)[-1:]
        n = len(via); t0 = 0.30; t1 = t0 + 0.13 * n
        if k < t0:                                           # anticipation dip, then take-off
            u = k / t0
            return a, up * (-0.07 * math.sin(min(u / 0.55, 1) * math.pi) + 0.26 * max(0, (u - 0.45) / 0.55) ** 2), 0.0
        if n and k < t1:                                     # carried through the drawn in-betweens, the hand trails
            u = (k - t0) / (t1 - t0) * n; i = min(int(u), n - 1)
            return via[i], up * (u - i - 0.5) * 0.24, up * -0.25
        u = (k - t1) / (1 - t1)
        return b, up * -0.28 * (1 - back(u, 2.4)), up * -0.35 * (1 - back(max(0, u - 0.1) / 0.9, 3.0))

    def draw_arms(self, dst, S):
        k = S["arms_k"]; name, act, bend = self.arm_at(S["arms"], S["style"], k)
        if k >= 1 or k < (0.0 if S["style"] == "snap" else 0.22) or k > 0.8:
            a, x, y = self.arm(name, act, bend, S)
            return over(dst, a, x, y)
        acc = np.zeros_like(dst); n = 0                                     # motion blur: average inside the frame's shutter, same drawing only
        for f in np.linspace(0, 0.5, 6):
            nm, a2, b2 = self.arm_at(S["arms"], S["style"], max(0.0, k - S["dk"] * f))
            if nm == name:
                a, x, y = self.arm(nm, a2, b2, S); acc[y:y + a.shape[0], x:x + a.shape[1]] += a; n += 1
        over(dst, acc / n, 0, 0)

    # ---------------------------------------------------------- the whole figure
    def render(self, S):
        J = self.J; ang, nod = S["head"], S["nod"]; neck = self.piv["neck"]
        wh = self.w_head[:, None]

        def head(X, Y, w=1.0):
            ox, oy = self.rot(X, Y, neck, ang, w)
            return ox, oy - nod * w
        H2, W2 = self.H + 2 * PAD, self.W + 2 * PAD
        out = np.zeros((H2, W2, 4), np.float32)

        def tail(L):
            p = np.array(L["pivot"], np.float32) + PAD; reach = float(L["reach"]); a1, a2 = S["hair"][L["id"]]

            def field(X, Y):
                r = np.clip(np.hypot(X - p[0], Y - p[1]) / reach, 0, 1) * (Y > p[1] - 0.12 * reach)
                a, b = self.rot(X, Y, p, a1, r ** 1.1); c, d = self.rot(X, Y, p, a2, r ** 3); hx, hy = head(X, Y)
                c0, s0 = math.cos(ang), math.sin(ang)          # hanging hair is carried by the tie, it does not rotate with the head
                q = p - neck; carry = (float(c0 * q[0] - s0 * q[1] - q[0]), float(s0 * q[0] + c0 * q[1] - q[1]) + nod)
                f = np.clip(r * 2.5, 0, 1)
                return a + c + hx * (1 - f) - carry[0] * f, b + d + hy * (1 - f) - carry[1] * f
            self.warp(out, L, field, 30 + reach * (abs(a1) + abs(a2)))
        for L in J["hair"]:
            if L["kind"] == "tail" and L.get("order") == "back":
                tail(L)
        body = self.face(S["eyes"], S["mouth"], S["face"], S["face_k"])
        if abs(ang) > 1e-5 or abs(nod) > 1e-3:
            X, Y = np.meshgrid(np.arange(W2, dtype=np.float32), np.arange(H2, dtype=np.float32)); ox, oy = head(X, Y, wh)
            body = cv2.remap(body, (X + ox).astype(np.float32), (Y + oy).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        over(out, body, 0, 0)
        for L in J["hair"]:
            if L["kind"] == "bangs":
                y0, y1 = L["y"] + PAD, L["y"] + PAD + L["h"]; g = S["hair"][L["id"]][0] * 60

                def field(X, Y):
                    hx, hy = head(X, Y); w = np.clip((Y - y0) / (y1 - y0), 0, 1) ** 1.6
                    return hx - w * (g + 0.9 * np.sin(S["t"] * 2.3 + X * 0.022)), hy       # neighbouring strands out of phase
                self.warp(out, L, field, 20 + abs(g) + abs(ang) * abs(neck[1] - y0) + abs(nod))
        on_top = J["arms"][S["arms"][1]].get("over_hair")
        if not on_top:
            self.draw_arms(out, S)
        for L in J["hair"]:
            if L["kind"] == "tail" and L.get("order") != "back":
                tail(L)
        if on_top:
            self.draw_arms(out, S)
        sq, lean = S["breath"], S["lean"]
        if abs(sq - 1) > 1e-5 or abs(lean) > 1e-5:           # breathing + weight shift about the hips
            c = self.piv["hips"]; M = cv2.getRotationMatrix2D((float(c[0]), float(c[1])), -math.degrees(lean), 1.0)
            M = M @ np.array([[1, 0, 0], [0, sq, c[1] * (1 - sq)], [0, 0, 1]])
            out = cv2.warpAffine(out, M, (W2, H2), flags=cv2.INTER_LINEAR, borderValue=0)
        return out


def neutral(rig, **kw):
    """a still state: for contact sheets, preview cels and tests"""
    return {"t": 0.0, "arms": ("rest", "rest"), "arms_k": 1.0, "style": "smooth", "dk": 0.04, "arm_sway": 0.0, "wag": 0.0, "head": 0.0, "nod": 0.0,
            "lean": 0.0, "breath": 1.0, "eyes": "open", "mouth": None, "face": None, "face_k": 1.0,
            "hair": {L["id"]: (0.0, 0.0) for L in rig.J["hair"]}, **kw}


def to_image(a):
    al = a[..., 3:4]; rgb = np.where(al > 1e-3, a[..., :3] / np.maximum(al, 1e-3), 0)
    return Image.fromarray((np.clip(np.concatenate([rgb, al], 2), 0, 1) * 255 + 0.5).astype(np.uint8), "RGBA")


class Host:
    """turns the project's timeline into rig states"""

    def __init__(self, R, cid):
        self.R, self.cid, self.C = R, cid, R.P["characters"][cid]
        self.cfg = {**DEFAULT, **self.C["host"]}
        self.rig = Rig(inside(R.path("."), self.cfg["rig"])); self._sp = None
        self.beats = self._beats()

    def _beats(self):
        """[(time, from, to, style)]: every change of gesture, back to "rest" where no clip plays.  Gestures with (almost)
        no gap go straight from one to the next, and a change never starts before the one before it has landed."""
        P = self.R.P; cl = [c for c in P["clips"] if c.get("char") == self.cid and c.get("gesture") in self.rig.J["arms"]]
        edges = sorted({c["t0"] for c in cl} | {c["t1"] for c in cl}); segs = []
        for te in edges:
            hit = None
            for c in cl:
                if c["t0"] <= te < c["t1"]:
                    hit = c
            g = hit["gesture"] if hit else "rest"
            style = (hit or {}).get("move_style") or self.cfg["move"]
            if segs and segs[-1][1] == g:
                continue
            segs.append((te, g, style))
        segs = [s for i, s in enumerate(segs) if not (s[1] == "rest" and i + 1 < len(segs) and segs[i + 1][0] - s[0] < DUR["smooth"])]
        out = []; cur = "rest"; free = -1e9
        for i, (te, g, style) in enumerate(segs):
            if not out and te <= 0:                           # already in the pose when the scene opens
                cur = g; out.append((te, g, g, style)); continue
            t0 = max(te, free)
            if g == cur or (i + 1 < len(segs) and t0 >= segs[i + 1][0]):
                continue
            out.append((t0, cur, g, style)); cur = g; free = t0 + DUR.get(style, DUR["smooth"])
        return out

    def beat(self, t):
        hit = None
        for b in self.beats:
            if b[0] <= t:
                hit = b
        return hit

    def head(self, t):
        """-> (tilt rad, nod px)"""
        c = self.cfg; P = self.R.P; talk = LV.talk_env(P, self.cid, t); g = 1 - c["talk_gain"] * (1 - talk); w = 2 * math.pi * t / c["period"]
        deg = c["tilt_deg"] * g * (0.62 * math.sin(w + 0.4) + 0.38 * math.sin(w * 1.74 + 1.3)); nod = 0.0
        for i, te in enumerate(T.nod_events(P, self.cid)):
            u = t - te
            if u < 0:
                break
            if u < 0.7:
                deg += c["accent_deg"] * (1 if i % 2 == 0 else -1) * math.sin(math.pi * u / 0.7) * math.exp(-2.2 * u) * 1.6
                nod += c["nod_px"] * math.sin(math.pi * u / 0.32) if u < 0.32 else 0.0
        for te, a, b, style in self.beats:                    # the head leads a new gesture by 3 frames and settles after it
            u = t - te + 0.1
            if a != b and 0 < u < 0.8:
                deg += (1.5 if style == "snap" else 0.9) * (1 if b != "rest" else -0.6) * math.sin(math.pi * u / 0.8) * math.exp(-1.5 * u)
        return math.radians(deg), nod

    def springs(self):
        """hair angles over the whole project, simulated once at 240 Hz"""
        if self._sp is None:
            dt = 1 / 240; n = int((float(self.R.P["duration"]) + 1) / dt) + 2; ts = np.arange(n) * dt; neck = self.rig.piv["neck"]; self._sp = {}
            ang = np.interp(ts, ts[::4], [self.head(x)[0] for x in ts[::4]])
            kick = np.zeros(n)
            for te, a, b, style in self.beats:
                if a != b:
                    i = int(max(0, te) / dt); m = min(n - i, 24)
                    kick[i:i + m] += 1.6 if style == "snap" else 0.8
            for j, L in enumerate(self.rig.J["hair"]):
                p = np.array(L.get("pivot") or [neck[0] - PAD, L["y"]], np.float32) + PAD; reach = float(L.get("reach") or 300.0)
                u = -ang * (p[1] - neck[1]) / reach * 2.2 * self.cfg["hair_gain"]   # how far the tie travels, as an angle of the strand
                wind = math.radians(self.cfg["wind_deg"]) * (0.6 * np.sin(2 * math.pi * ts / 3.3 + j * 1.9) + 0.4 * np.sin(2 * math.pi * ts / 1.9 + j * 3.2))
                res = []
                for f, z in ((float(L.get("freq", 1.5)) * (1 + 0.07 * (j % 2)), 0.16), (float(L.get("freq", 1.5)) * 0.78, 0.13)):
                    om = 2 * math.pi * f; x = float(u[0] + wind[0]); v = 0.0; xs = np.zeros(n)
                    for i in range(n):
                        v += (om * om * (u[i] + wind[i] - x) - 2 * z * om * v + kick[i] * (1 if j % 2 == 0 else -1) * self.cfg["hair_gain"]) * dt
                        x += v * dt; xs[i] = x
                    res.append(np.clip(xs - u, -0.32, 0.32))
                self._sp[L["id"]] = (res[0], res[1] * 0.6)
        return self._sp

    def mouth(self, t):
        """drawn mouth for the continuous openness; every few openings use "o" / "e" so talking does not look mechanical"""
        J = self.rig.J["mouths"]; P = self.R.P; v = LV.mouth_open(P, self.cid, t, 0.03, 0.045)
        if v < 0.12:
            return None
        n = 0
        for ln in P["dialogue"]:
            if ln.get("char") == self.cid and ln["t"] <= t:
                n = int(ln["t"] * 7) + sum(1 for rt, m in ln.get("cues", []) if m != "closed" and ln["t"] + rt <= t)
        want = "s" if v < 0.36 else ("e" if n % 4 == 1 else "mid") if v < 0.74 else ("o" if n % 4 == 3 else "wide")
        for k in (want, "mid", "wide", "s", *J):
            if k in J:
                return k
        return None

    def state(self, t):
        c = self.cfg; P = self.R.P; b = self.beat(t); ang, nod = self.head(t)
        fc = T.active_clip(P, self.cid, t, "face"); lid = LV.eye_close(P, self.cid, t); sp = self.springs(); i = min(max(0, int(t * 240)), len(next(iter(sp.values()))[0]) - 1) if sp else 0
        S = neutral(self.rig, t=t, head=ang, nod=nod, lean=math.radians(c["lean_deg"]) * math.sin(2 * math.pi * t / (c["period"] * 1.3)),
                    breath=1 + c["breath"] * math.sin(2 * math.pi * t / 3.6), arm_sway=math.radians(c["arm_sway_deg"]) * math.sin(2 * math.pi * t / 3.6 - 0.7),
                    eyes="closed" if lid > 0.7 else "half" if lid > 0.2 else "open", mouth=self.mouth(t),
                    hair={k: (float(v[0][i]), float(v[1][i])) for k, v in sp.items()})
        if b:
            d = DUR.get(b[3], DUR["smooth"]); k = 1.0 if b[1] == b[2] else min(1.0, (t - b[0]) / d)
            S.update(arms=(b[1], b[2]), arms_k=k, style=b[3], dk=1 / self.R.out_fps / d)
            w = self.rig.J["arms"][b[2]].get("wag")
            if w:                                            # a waving hand starts after the arm has landed
                u = t - b[0] - d * 0.8
                S["wag"] = math.sin(2 * math.pi * w.get("hz", 2.0) * u) * min(1.0, u / 0.25) if u > 0 else 0.0
        if fc and fc["face"] in self.rig.J["faces"]:
            S.update(face=fc["face"], face_k=min(1.0, (t - fc["t0"]) / 0.07 + 0.25))
        return S

    def frame(self, t, rest=False):
        """-> (PIL RGBA at the character's scale, how many px to paste it up-left of x / y)"""
        S = self.state(t)
        if rest:
            S.update(arms=("rest", "rest"), arms_k=1.0)
        a = self.rig.render(S); s = float(self.C.get("scale", 1.0))
        if abs(s - 1) > 1e-3:
            a = cv2.resize(a, (max(1, round(a.shape[1] * s)), max(1, round(a.shape[0] * s))), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)
        return to_image(np.clip(a, 0, 1)), PAD * s
