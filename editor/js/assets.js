// Image cels: load once, clean the halo like the renderer, cache tinted + pre-scaled copies.
import { canvas, loadImage } from "./util.js";

const SPR = new Map();        // rel path -> sprite | Promise
export const url = (rel) => "/p/" + rel.split("/").map(encodeURIComponent).join("/");

/* clean(): alpha 110..200 ramp + 3x3 min filter, same as xsheet/render.py */
function cleanSprite(im) {
  const w = im.naturalWidth, h = im.naturalHeight, c = canvas(w, h, true);
  c.ctx.drawImage(im, 0, 0);
  const id = c.ctx.getImageData(0, 0, w, h), d = id.data, n = w * h, a = new Uint8Array(n), b = new Uint8Array(n);
  for (let i = 0; i < n; i++) { const v = d[i * 4 + 3]; a[i] = v < 110 ? 0 : v > 200 ? 255 : ((v - 110) * 255 / 90) | 0; }
  for (let y = 0; y < h; y++) { const o = y * w;
    for (let x = 0; x < w; x++) { let m = a[o + x]; if (x > 0 && a[o + x - 1] < m) m = a[o + x - 1]; if (x < w - 1 && a[o + x + 1] < m) m = a[o + x + 1]; b[o + x] = m; } }
  let x0 = w, x1 = -1, y0 = h, y1 = -1; const q = Math.ceil(w / 4), a4 = new Uint8Array(q * Math.ceil(h / 4) + q);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    const i = y * w + x; let m = b[i]; if (y > 0 && b[i - w] < m) m = b[i - w]; if (y < h - 1 && b[i + w] < m) m = b[i + w];
    d[i * 4 + 3] = m;
    if (m > 128) { if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y; if (!(x & 3) && !(y & 3)) a4[(y >> 2) * q + (x >> 2)] = 1; }
  }
  c.ctx.putImageData(id, 0, 0);
  if (x1 < 0) { x0 = 0; x1 = w; y0 = 0; y1 = h; }
  return { cv: c, w, h, ax: (x0 + x1) / 2, ay: y1, bbox: [x0, y0, x1, y1], a4, q, tint: null, sc: null };
}
export function sprite(rel) {
  if (!rel) return null;
  const s = SPR.get(rel);
  if (s && !s.then) return s;
  if (!s) SPR.set(rel, loadImage(url(rel)).then(cleanSprite).then((sp) => (SPR.set(rel, sp), sp), (e) => (SPR.set(rel, { missing: true }), console.warn(e))));
  return null;              // not ready yet
}
export const spriteAsync = (rel) => { sprite(rel); const s = SPR.get(rel); return s && s.then ? s : Promise.resolve(s); };
export const pending = () => [...SPR.values()].filter((s) => s && s.then).length;
export function forget(rel) { SPR.delete(rel); }
export function forgetAll() { SPR.clear(); }

/* base * (1 - amt + amt * rgb/255), alpha kept — then scaled to preview size */
export function scaled(sp, s, light, tintMul, SC) {
  const amt = (light.amount || 0) * (tintMul ?? 1), dw = Math.max(1, Math.round(sp.w * s * SC)), dh = Math.max(1, Math.round(sp.h * s * SC));
  const key = light.rgb.join(",") + "|" + amt + "|" + dw + "x" + dh;
  if (sp.sc && sp.sc.key === key) return sp.sc.cv;
  let src = sp.cv;
  if (amt > 0) {
    const tk = light.rgb.join(",") + "|" + amt;
    if (!sp.tint || sp.tint.key !== tk) {
      const c = canvas(sp.w, sp.h), g = c.ctx; g.drawImage(sp.cv, 0, 0);
      g.globalCompositeOperation = "multiply"; g.fillStyle = `rgb(${light.rgb.map((v) => 255 * (1 - amt + amt * v / 255)).join(",")})`;
      g.fillRect(0, 0, sp.w, sp.h); g.globalCompositeOperation = "destination-in"; g.drawImage(sp.cv, 0, 0);
      sp.tint = { key: tk, cv: c };
    }
    src = sp.tint.cv;
  }
  const c = canvas(dw, dh, true); c.ctx.drawImage(src, 0, 0, dw, dh);
  sp.sc = { key, cv: c };
  return c;
}
