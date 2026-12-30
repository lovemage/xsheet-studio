# -*- coding: utf-8 -*-
"""Animation-principle helpers — pure math, no pixels.  editor/js/motion.js is a port of the parts the editor
previews (ease, keys, path, exposure); keep the two in sync.

  ease(name, p)          slow-in / slow-out curves (`move`, `motion`, keyframes)
  path(from, to, p, ...) X/Y-separated path: x on its own ease, y on its own ease, plus a gravity arc
  keys(kf, t)            keyframe track [[t, value, ease?], ...] -> value at t (squash & stretch)
  squash_scale(sy)       -> (sx, sy) with the area kept: sx = 1 / sy
  exposure(A, lt, fps)   which drawing of an action is up (x-sheet timing: per-drawing exposures, own rate)
  Spring / spring_track  damped spring at a fixed 240 Hz sub-step (follow-through / overlapping action)
  impact_shake(k, t)     stepped, decaying, seeded camera shake for the impact frames only
  tremble(spec, t)       seeded 1 px strain tremor (the head is counter-shifted by the renderer)

Mixed frame rates: drawings change on the project's drawing clock (12 fps, "on twos"); everything here is
evaluated on the real clock, so smear, contact, shake and tremor land on every output frame (30 fps, "on ones").
See docs/animation-principles.md for why each one exists and the numbers to start from."""
import math

from .prng import mulberry32

C1 = 1.70158                     # standard "back" overshoot (~10 %)
C3 = C1 + 1
S1 = 1.3                         # soft back overshoot (~6 %): UI pop-ins, settling after a stop
S3 = S1 + 1


def _clamp01(p):
    return 0.0 if p < 0 else 1.0 if p > 1 else p


EASES = {
    "linear": lambda p: p,                                         # walk cycles (feet stay planted), jump X
    "in": lambda p: p ** 3,                                        # slow start, fast end (falling, leaving)
    "out": lambda p: 1 - (1 - p) ** 3,                             # fast start, slow end (arriving, settling)
    "inOut": lambda p: 4 * p ** 3 if p < 0.5 else 1 - (-2 * p + 2) ** 3 / 2,
    "inQuad": lambda p: p * p,                                     # gravity: falling
    "outQuad": lambda p: 1 - (1 - p) * (1 - p),                    # gravity: rising
    "inExpo": lambda p: 0.0 if p <= 0 else 2 ** (10 * p - 10),     # dash away / zip off screen
    "outExpo": lambda p: 1.0 if p >= 1 else 1 - 2 ** (-10 * p),    # dash in and brake hard
    "sine": lambda p: -(math.cos(math.pi * p) - 1) / 2,           # gentle in-out (camera, floating)
    "outBack": lambda p: 1 + C3 * (p - 1) ** 3 + C1 * (p - 1) ** 2,  # overshoot ~10 % then settle
    "outBackSoft": lambda p: 1 + S3 * (p - 1) ** 3 + S1 * (p - 1) ** 2,  # overshoot ~6 % (UI, stops)
    "inBack": lambda p: C3 * p ** 3 - C1 * p ** 2,                 # pull back first (anticipation built in)
    "outElastic": lambda p: 0.0 if p <= 0 else 1.0 if p >= 1 else
    2 ** (-10 * p) * math.sin((p * 10 - 0.75) * (2 * math.pi) / 3) + 1,
}
ALIASES = {"easeIn": "in", "easeOut": "out", "easeInOut": "inOut", "smooth": "inOut", "ease": "inOut",
           "in-out": "inOut", "inout": "inOut", "back": "outBack", "elastic": "outElastic", "spring": "outBackSoft",
           "easeInQuad": "inQuad", "easeOutQuad": "outQuad", "easeInExpo": "inExpo", "easeOutExpo": "outExpo",
           "easeOutBack": "outBack"}


def ease_name(name):
    if not name:
        return "linear"
    return name if name in EASES else ALIASES.get(name, name)


def known_ease(name):
    return ease_name(name) in EASES


def ease(name, p):
    """-> eased progress.  Unknown names fall back to linear (validate() warns about them)."""
    f = EASES.get(ease_name(name), EASES["linear"])
    return f(_clamp01(p))


def gravity_arc(p):
    """0 at both ends, 1 at mid-time.  A parabola in *time*: rising slows down (outQuad), falling speeds up
    (inQuad), so the apex gets its hang time.  Never put the same ease on x and y of a jump."""
    p = _clamp01(p)
    return 4 * p * (1 - p)


def path(a, b, p, ease_all=None, ease_x=None, ease_y=None, arc=0.0):
    """X/Y-separated motion from a to b at linear progress p.  ease_x / ease_y override ease_all per axis;
    arc (px) lifts the path with gravity_arc(p).  With an arc and no ease_x, x stays linear (a jump keeps its
    horizontal speed; gravity only acts on y) — the same ease on both axes is what makes jumps look floaty."""
    if ease_x is None and arc:
        ease_x = "linear"
    ex = ease(ease_x if ease_x is not None else ease_all, p)
    ey = ease(ease_y if ease_y is not None else ease_all, p)
    return (a[0] + (b[0] - a[0]) * ex, a[1] + (b[1] - a[1]) * ey - float(arc or 0.0) * gravity_arc(p))


def keys(kf, t, default=1.0):
    """Keyframe track [[t, v], [t, v, "out"], ...] sorted by time.  The optional third item is the ease used to
    arrive at that key (default "inOut").  Held flat before the first and after the last key."""
    if not kf:
        return default
    if t <= kf[0][0]:
        return float(kf[0][1])
    for a, b in zip(kf, kf[1:]):
        if a[0] <= t < b[0]:
            p = (t - a[0]) / max(1e-6, b[0] - a[0])
            e = ease(b[2] if len(b) > 2 else "inOut", p)
            return float(a[1]) + (float(b[1]) - float(a[1])) * e
    return float(kf[-1][1])


def squash_scale(sy, keep_area=True):
    """Squash & stretch keeps the volume: a body pressed to 0.72 high gets 1/0.72 wide (sx * sy == 1)."""
    sy = max(0.2, float(sy))
    return (1.0 / sy if keep_area else 1.0), sy


# ------------------------------------------------------------------ x-sheet exposure (which drawing is up)
def exposure(A, lt, fps):
    """-> (index into A["frames"], tick).  lt = seconds since the clip started.
    A["rate"]   drawings per second for this action (default: the project's drawing fps, e.g. 12 = on twos;
                30 = on ones for smears, contacts and fast takes).
    A["timing"] exposures per drawing in ticks of that rate, like an x-sheet column: [3, 1, 1, 4] =
                anticipation held 3, two fast drawings, then a 4-tick hold.  Falls back to the uniform "hold"."""
    rate = float(A.get("rate") or fps)
    tick = int(lt * rate + 1e-6)
    n = len(A["frames"])
    tm = A.get("timing")
    if tm and len(tm) == n:
        total = sum(max(1, int(x)) for x in tm)
        k = tick % total if A.get("loop", True) else min(tick, total - 1)
        acc = 0
        for i, x in enumerate(tm):
            acc += max(1, int(x))
            if k < acc:
                return i, tick
        return n - 1, tick
    k = int(tick / max(1, A.get("hold", 1)) + 1e-6)
    return (k % n if A.get("loop", True) else min(k, n - 1)), k


def drawing_starts(A, fps, length):
    """Every time a drawing of action A comes up during a clip of `length` seconds.
    -> [(seconds from clip start, drawing index, cycle number)] — used for sfx and fx tied to drawings."""
    n = len(A["frames"]); rate = float(A.get("rate") or fps)
    tm = A.get("timing")
    ex = [max(1, int(x)) for x in tm] if tm and len(tm) == n else [max(1, int(A.get("hold", 1)))] * n
    out, j, tick = [], 0, 0
    while True:
        tj = tick / rate
        if tj >= length - 1e-6 or (not A.get("loop", True) and j >= n):
            break
        out.append((tj, j % n, j // n))
        tick += ex[j % n]; j += 1
    return out


# ------------------------------------------------------------------ follow-through: damped spring
SPRING_RATE = 240          # fixed sub-step: 8 steps per 30 fps frame, 10 per 24 fps frame — same result at any fps


class Spring:
    """A point mass pulled toward a moving target.  freq = natural frequency (Hz), damping = damping ratio
    (0.2 -> two or three visible swings before it settles)."""

    def __init__(self, freq=3.0, damping=0.2, rate=SPRING_RATE):
        self.w = 2 * math.pi * float(freq); self.z = float(damping); self.dt = 1.0 / rate
        # stiff or heavily damped springs get extra inner steps so the integration never blows up
        self.sub = max(1, math.ceil(max(self.w, 2 * self.z * self.w) * self.dt / 0.25))
        self.x = self.y = self.vx = self.vy = None

    def step(self, tx, ty):
        if self.x is None:
            self.x, self.y, self.vx, self.vy = tx, ty, 0.0, 0.0
        w, z, h = self.w, self.z, self.dt / self.sub
        for _ in range(self.sub):
            ax = -w * w * (self.x - tx) - 2 * z * w * self.vx
            ay = -w * w * (self.y - ty) - 2 * z * w * self.vy
            self.vx += ax * h; self.vy += ay * h         # semi-implicit Euler
            self.x += self.vx * h; self.y += self.vy * h
        return self.x - tx, self.y - ty                  # lag behind the target


def spring_track(target, duration, freq=3.0, damping=0.2, rate=SPRING_RATE):
    """target(t) -> (x, y).  -> list of (lag_x, lag_y) sampled at `rate` Hz from t = 0 to duration.
    Precomputed once from t = 0, so seeking to any frame gives the same pose (seek-safe)."""
    s = Spring(freq, damping, rate); out = []
    n = int(math.ceil(duration * rate)) + 2
    for i in range(n):
        out.append(s.step(*target(i / rate)))
    return out


def hysteresis(values, threshold=0.75):
    """Round a sub-pixel wobble to whole pixels without flicker: only re-round once it moved > threshold px
    (pixel-art / low-res sprites).  values: list of floats -> list of ints."""
    out, cur = [], None
    for v in values:
        if cur is None or abs(v - cur) > threshold:
            cur = round(v)
        out.append(cur)
    return out


# ------------------------------------------------------------------ camera shake on the impact frames only
SHAKE_DUR = 0.15           # seconds (~4–5 frames at 30 fps); longer than ~0.25 s reads as wobble, not impact


def impact_shake(k, t, fps=30):
    """-> (dx, dy) for camera key k at time t.  k: {t0, shake: amplitude px, shake_dur, shake_style, seed}.
    style "impact" (default): a new offset every output frame, seeded random direction, exponential decay,
    whole pixels.  style "smooth": the older continuous sine wobble with linear decay."""
    amp = float(k.get("shake", 0.0))
    dur = float(k.get("shake_dur", SHAKE_DUR))
    t0 = float(k.get("t0", 0.0))
    if amp <= 0 or not (t0 - 1e-6 <= t < t0 + dur):
        return 0.0, 0.0
    dt = max(0.0, t - t0)
    if k.get("shake_style", "impact") == "smooth":
        dec = 1.0 - dt / dur
        return amp * dec * math.sin(95 * dt), amp * dec * math.cos(110 * dt)
    n = int(dt * fps + 1e-6)
    r = mulberry32(int(k.get("seed", round(t0 * 1000))) * 7 + n * 131 + 1)
    ang = r() * 2 * math.pi
    dec = math.exp(-3.0 * (n / fps) / dur)              # ~5 % left at the end
    return float(round(amp * dec * math.cos(ang))), float(round(amp * dec * math.sin(ang)))


# ------------------------------------------------------------------ strain tremor (weight, effort)
def tremble(spec, t, fps=30):
    """-> (dx, dy) whole-pixel body jitter for an active tremble span, else (0, 0).
    spec: {t0, t1, amp: 1 (px), seed}.  A new offset every output frame; the renderer shifts only the body
    and keeps the head still (head_y), which reads as 'straining with everything, eyes locked on the goal'."""
    if not (spec.get("t0", 0) <= t < spec.get("t1", 0)):
        return 0, 0
    n = int(t * fps + 1e-6)
    r = mulberry32(int(spec.get("seed", 5)) * 977 + n)
    a = float(spec.get("amp", 1.0))
    return int(round((r() * 2 - 1) * a)), int(round((r() * 2 - 1) * a * float(spec.get("amp_y", 0.3))))
