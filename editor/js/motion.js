// Port of the preview-relevant parts of xsheet/motion.py (ease, path, keys, squash, exposure, drawing starts).
// Keep the two files in sync.  Springs, shake, tremor, smear and ink effects are export-only (render --preview).
const C1 = 1.70158, C3 = C1 + 1, S1 = 1.3, S3 = S1 + 1;
const c01 = (p) => (p < 0 ? 0 : p > 1 ? 1 : p);

export const EASES = {
  linear: (p) => p,
  in: (p) => p ** 3,
  out: (p) => 1 - (1 - p) ** 3,
  inOut: (p) => (p < 0.5 ? 4 * p ** 3 : 1 - (-2 * p + 2) ** 3 / 2),
  inQuad: (p) => p * p,
  outQuad: (p) => 1 - (1 - p) * (1 - p),
  inExpo: (p) => (p <= 0 ? 0 : 2 ** (10 * p - 10)),
  outExpo: (p) => (p >= 1 ? 1 : 1 - 2 ** (-10 * p)),
  sine: (p) => -(Math.cos(Math.PI * p) - 1) / 2,
  outBack: (p) => 1 + C3 * (p - 1) ** 3 + C1 * (p - 1) ** 2,
  outBackSoft: (p) => 1 + S3 * (p - 1) ** 3 + S1 * (p - 1) ** 2,
  inBack: (p) => C3 * p ** 3 - C1 * p ** 2,
  outElastic: (p) => (p <= 0 ? 0 : p >= 1 ? 1 : 2 ** (-10 * p) * Math.sin((p * 10 - 0.75) * (2 * Math.PI) / 3) + 1),
};
const ALIASES = { easeIn: "in", easeOut: "out", easeInOut: "inOut", smooth: "inOut", ease: "inOut", "in-out": "inOut", inout: "inOut",
  back: "outBack", elastic: "outElastic", spring: "outBackSoft", easeInQuad: "inQuad", easeOutQuad: "outQuad",
  easeInExpo: "inExpo", easeOutExpo: "outExpo", easeOutBack: "outBack" };

export const easeName = (n) => (!n ? "linear" : EASES[n] ? n : ALIASES[n] || n);
export const ease = (n, p) => (EASES[easeName(n)] || EASES.linear)(c01(p));
export const gravityArc = (p) => { p = c01(p); return 4 * p * (1 - p); };

/* X/Y-separated path: x and y each on their own ease, plus a gravity arc (rise slows, fall speeds up) */
export function path(a, b, p, easeAll, easeX, easeY, arc) {
  if (easeX == null && arc) easeX = "linear";          // a jump keeps its horizontal speed; gravity acts on y
  const ex = ease(easeX ?? easeAll, p), ey = ease(easeY ?? easeAll, p);
  return [a[0] + (b[0] - a[0]) * ex, a[1] + (b[1] - a[1]) * ey - (+arc || 0) * gravityArc(p)];
}

export function keys(kf, t, def = 1) {
  if (!kf || !kf.length) return def;
  if (t <= kf[0][0]) return +kf[0][1];
  for (let i = 0; i < kf.length - 1; i++) {
    const a = kf[i], b = kf[i + 1];
    if (a[0] <= t && t < b[0]) return +a[1] + (+b[1] - +a[1]) * ease(b[2] || "inOut", (t - a[0]) / Math.max(1e-6, b[0] - a[0]));
  }
  return +kf[kf.length - 1][1];
}

export const squashScale = (sy, keepArea = true) => { sy = Math.max(0.2, +sy); return [keepArea ? 1 / sy : 1, sy]; };

/* which drawing of an action is up: own `rate`, per-drawing `timing` exposures, else uniform `hold` */
export function exposure(A, lt, fps) {
  const rate = +(A.rate || fps), tick = Math.floor(lt * rate + 1e-6), n = A.frames.length, tm = A.timing;
  if (tm && tm.length === n) {
    const ex = tm.map((x) => Math.max(1, x | 0)), total = ex.reduce((a, b) => a + b, 0);
    const k = A.loop === false ? Math.min(tick, total - 1) : ((tick % total) + total) % total;
    let acc = 0; for (let i = 0; i < n; i++) { acc += ex[i]; if (k < acc) return [i, tick]; }
    return [n - 1, tick];
  }
  const k = Math.floor(tick / Math.max(1, A.hold || 1) + 1e-6);
  return [A.loop === false ? Math.min(k, n - 1) : ((k % n) + n) % n, k];
}

export function drawingStarts(A, fps, length) {
  const n = A.frames.length, rate = +(A.rate || fps), tm = A.timing;
  const ex = tm && tm.length === n ? tm.map((x) => Math.max(1, x | 0)) : Array(n).fill(Math.max(1, A.hold || 1));
  const out = [];
  for (let j = 0, tick = 0; ; j++) {
    const tj = tick / rate;
    if (tj >= length - 1e-6 || (A.loop === false && j >= n)) break;
    out.push([tj, j % n, Math.floor(j / n)]); tick += ex[j % n];
  }
  return out;
}
