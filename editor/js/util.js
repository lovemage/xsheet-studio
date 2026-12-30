// Small helpers shared by every module.
export const $ = (q, root = document) => root.querySelector(q);
export const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
export const smooth = (p) => { p = clamp(p, 0, 1); return p * p * (3 - 2 * p); };
/* Python's round(): halves go to the even neighbour — keeps positions identical to the renderer */
export const pyround = (v) => { const f = Math.floor(v), d = v - f; return d > 0.5 ? f + 1 : d < 0.5 ? f : (f % 2 === 0 ? f : f + 1); };
export const pad = (n, w = 2) => String(n).padStart(w, "0");

/* same PRNG as xsheet/prng.py */
export function mulberry32(seed) {
  let s = seed >>> 0;
  return () => { s = (s + 0x6D2B79F5) >>> 0; let t = s; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
}

export function canvas(w, h, read) {
  const c = document.createElement("canvas"); c.width = Math.max(1, w); c.height = Math.max(1, h);
  c.ctx = c.getContext("2d", read ? { willReadFrequently: true } : undefined);
  c.ctx.imageSmoothingQuality = "high";
  return c;
}
export function loadImage(url) {
  return new Promise((ok, bad) => { const im = new Image(); im.onload = () => ok(im); im.onerror = () => bad(new Error("image: " + url)); im.src = url; });
}
/* el("div.cls#id", {attrs / on*: handlers}, ...children) */
export function el(spec, attrs = {}, ...kids) {
  const m = spec.match(/^([a-z0-9]+)?((?:[.#][\w-]+)*)$/i), e = document.createElement(m[1] || "div");
  (m[2].match(/[.#][\w-]+/g) || []).forEach((p) => (p[0] === "." ? e.classList.add(p.slice(1)) : (e.id = p.slice(1))));
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k === "text") e.textContent = v;
    else if (k === "html") e.innerHTML = v;
    else if (k === "style" && typeof v === "object") Object.assign(e.style, v);
    else if (k in e && typeof v !== "string") e[k] = v;
    else e.setAttribute(k, v === true ? "" : v);
  }
  for (const k of kids.flat()) if (k != null && k !== false) e.append(k.nodeType ? k : document.createTextNode(k));
  return e;
}
export const rgbHex = (a) => "#" + a.map((x) => clamp(Math.round(x), 0, 255).toString(16).padStart(2, "0")).join("");
export const hexRgb = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
export const slug = (s) => (s || "").toLowerCase().normalize("NFKD").replace(/[^\w]+/g, "_").replace(/^_+|_+$/g, "");
export const stem = (path) => path.split("/").pop().replace(/\.[^.]+$/, "");
export const deep = (o) => JSON.parse(JSON.stringify(o));

/* same as xsheet/project.py merge(): objects merge, lists of {id} objects are patched by id, the rest replaced */
export function merge(dst, patch) {
  for (const [k, v] of Object.entries(patch)) {
    const cur = dst[k];
    if (v && typeof v === "object" && !Array.isArray(v) && Array.isArray(cur) && cur.every((e) => e && typeof e === "object" && "id" in e)) {
      for (const [eid, sub] of Object.entries(v)) for (const e of cur) if (e.id === eid) merge(e, sub);
    } else if (v && typeof v === "object" && !Array.isArray(v) && cur && typeof cur === "object" && !Array.isArray(cur)) merge(cur, v);
    else dst[k] = JSON.parse(JSON.stringify(v));
  }
  return dst;
}
