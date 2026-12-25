// Stage: draws one frame exactly like xsheet/render.py (at preview resolution), the 3D exploded view,
// selection overlays and direct manipulation (drag characters / props / occluder points).
import { S, emit, changed, pushUndo, snapshot, select, tr, dname } from "./state.js";
import { $, clamp, smooth, pyround, mulberry32, canvas, loadImage } from "./util.js";
import { sprite, scaled, url } from "./assets.js";
import * as T from "./timing.js";
import * as M from "./motion.js";

export let SC = 2 / 3, PW = 1280, PH = 720;
let W = 1920, H = 1080;
const view = $("#view"), VG = view.getContext("2d");
export const isVertical = () => S.aspect === "9:16";
const VPW = 540, VPH = 960;                  // vertical preview canvas
let COMP, BG = null, BG_KEY = null, HITS = [], CAM = { x0: 0, y0: 0, w: 1920, h: 1080 };

export function setupStage() {
  [W, H] = S.P.size; SC = Math.min(1, 1280 / W); PW = Math.round(W * SC); PH = Math.round(H * SC);
  view.width = isVertical() ? VPW : PW; view.height = isVertical() ? VPH : PH; VG.imageSmoothingQuality = "high";
  COMP = canvas(PW, PH, true); BG_KEY = null; NOISE = null; LT_KEY = ""; FLUT.clear(); OCC.clear();
  VL.info = null; VL.track = null; VL.trackSrc = null; VL.infoKey = null; vlogForget();
  buildRain(); resizeStage();
}

// ------------------------------------------------------------------ vlog mode: plate, server layers, track
/* The plate frames and the text / mask / shadow layers are rendered by the Python server (/api/plate-frame,
   /api/layer) so the preview is the export.  Characters are drawn here as usual and follow the camera track
   (T.trackMatrix).  "Exact preview" (S.exact) shows the whole Python frame instead. */
function vlogForget() { VL.posted = ""; VL.rev = ""; VL.gen++; VL.imgs.clear(); }   // project (re)loaded: layers may have changed on disk
const VL = { info: null, infoKey: null, track: null, trackSrc: null, imgs: new Map(), posted: "", rev: "", posting: false, gen: 0, at: {} };       // at: where the characters were in VL.rev
export const isVlog = () => T.isVlog(S.P);
function vlogSync() {                       // post unsaved edits so server layers match the editor
  if (VL.posting) return;
  const snap = JSON.stringify(S.P); if (snap === VL.posted) return;
  VL.posting = true; const gen = VL.gen, at = Object.fromEntries(Object.entries(S.P.characters).map(([k, C]) => [k, [C.x, C.y]]));
  fetch("/api/vlog/state", { method: "POST", body: snap }).then((r) => r.json()).then((j) => {
    if (gen !== VL.gen) { S.need = true; return; }        // reloaded meanwhile: send the new project
    VL.posted = snap;                                     // refused states are not sent again until something changes
    if (j.rev) { VL.rev = j.rev; VL.at = at; S.need = true; }
  }).catch(() => { if (gen === VL.gen) VL.posted = snap; else S.need = true; }).finally(() => {
    VL.posting = false; if (JSON.stringify(S.P) !== VL.posted) S.need = true;      // edited while the request was under way
  });
}
function plateInfo() {
  const key = JSON.stringify(S.P.background);
  if (VL.infoKey !== key) { VL.infoKey = key; VL.info = null; fetch("/api/plate-info").then((r) => r.json()).then((j) => { VL.info = j; S.need = true; }); }
  return VL.info && VL.info.fps ? VL.info : null;
}
export function plateIndex(t) {
  const I = plateInfo(); if (!I) return Math.round(t * 30);
  const bg = S.P.background, src = (bg.in || 0) + Math.max(0, t) * (bg.rate || 1);
  return clamp(Math.floor(src * I.fps + 1e-6), 0, I.n - 1);
}
function trackData() {
  const T0 = S.P.track; const src = T0 && T0.src;
  if (src !== VL.trackSrc) { VL.trackSrc = src; VL.track = null; if (src) fetch(url(src)).then((r) => r.json()).then((j) => { VL.track = j; S.need = true; }).catch(() => {}); }
  return VL.track;
}
function charTrack(C, t) {
  const b = C.track_bind; if (!b || !S.P.track) return null;
  const TR = trackData(); if (!TR) return null;
  return T.trackMatrix(S.P, TR, b, plateIndex(t), plateIndex(S.P.track.ref || 0));
}
/* server image cache: kept until replaced; the last good image is shown while the next one loads */
function serverImage(key, src, at) {
  let e = VL.imgs.get(key);
  if (!e) { e = { src: null, img: null, loading: null }; VL.imgs.set(key, e); }
  if (e.src !== src && e.loading !== src && e.failed !== src) {
    e.loading = src; const im = new Image();
    im.onload = () => { if (e.loading === src) { e.img = im; e.src = src; e.at = at; e.loading = null; e.failed = null; S.need = true; } };
    im.onerror = () => { if (e.loading === src) { e.loading = null; e.failed = src; } };
    im.src = src;
  }
  return e.img;
}
function plateFrame(t) {
  const I = plateInfo(); if (!I) return null;
  return serverImage("plate", `/api/plate-frame?i=${plateIndex(t)}&w=${PW}&k=${encodeURIComponent(VL.infoKey)}`);
}
function layerImage(key, t) {
  if (!VL.rev) return null;
  return serverImage("L:" + key, `/api/layer?key=${encodeURIComponent(key)}&t=${(Math.round(t * 30) / 30).toFixed(4)}&w=${PW}&rev=${VL.rev}`);
}
export function setExact(v) { S.exact = !!v; S.need = true; }
/* render.py skips the light pass for a plate project whose look changes nothing */
function neutralLook() {
  const L = S.P.look, one = (a) => a.every((v) => v === 1);
  return one(L.golden_gain) && one(L.dusk_gain) && !L.dapple_amount && !(L.lamps.length && L.lamp_max) && L.saturation === 1 && !L.haze && !L.vignette && !L.cctv;
}

// ------------------------------------------------------------------ background + occluders
function background() {
  if (T.isVideoBg(S.P)) {                     // live-action plate: current frame from the server
    if (BG_KEY !== "__plate__") { BG_KEY = "__plate__"; BG = canvas(PW, PH); BG.ctx.fillStyle = "#282c34"; BG.ctx.fillRect(0, 0, PW, PH); OCC.clear(); }
    const im = plateFrame(S.t); if (im) BG.ctx.drawImage(im, 0, 0, PW, PH);
    OCC.clear();
    return BG;
  }
  const key = S.P.background || "";
  if (key !== BG_KEY) {
    BG_KEY = key; BG = canvas(PW, PH); BG.ctx.fillStyle = "#282c34"; BG.ctx.fillRect(0, 0, PW, PH); OCC.clear();
    if (key) loadImage(url(key)).then((im) => { if (BG_KEY === key) { BG.ctx.drawImage(im, 0, 0, PW, PH); OCC.clear(); S.need = true; } });
  }
  return BG;
}
const OCC = new Map();
function occluder(o) {
  const key = BG_KEY + JSON.stringify(o.poly);
  let c = OCC.get(o.id);
  if (!c || c.key !== key) {
    c = canvas(PW, PH); c.key = key; const g = c.ctx;
    g.beginPath(); o.poly.forEach(([x, y], i) => (i ? g.lineTo(x * SC, y * SC) : g.moveTo(x * SC, y * SC))); g.closePath();
    g.save(); g.clip(); g.drawImage(background(), 0, 0); g.restore(); OCC.set(o.id, c);
  }
  return c;
}

// ------------------------------------------------------------------ light pass
let NOISE, NW, NH, LT_KEY = "", DAP, LAMP, VIG;
function buildNoise() {
  const rnd = mulberry32(3), cw = (W >> 3) + 100, chh = (H >> 3) + 40, small = canvas(cw, chh), id = small.ctx.createImageData(cw, chh);
  for (let i = 0; i < cw * chh; i++) { const v = rnd() * 255; id.data[i * 4] = id.data[i * 4 + 1] = id.data[i * 4 + 2] = v; id.data[i * 4 + 3] = 255; }
  small.ctx.putImageData(id, 0, 0);
  const bl = canvas(cw, chh); bl.ctx.filter = "blur(2.2px)"; bl.ctx.drawImage(small, 0, 0);
  NW = Math.round(cw * 8 * SC); NH = Math.round(chh * 8 * SC);
  const big = canvas(NW, NH, true); big.ctx.drawImage(bl, 0, 0, NW, NH);
  const d = big.ctx.getImageData(0, 0, NW, NH).data; NOISE = new Float32Array(NW * NH);
  for (let i = 0; i < NW * NH; i++) NOISE[i] = d[i * 4] / 255;
  VIG = new Float32Array(PW * PH);
  for (let y = 0; y < PH; y++) for (let x = 0; x < PW; x++) {
    const dd = Math.hypot((x / SC - W / 2) / (W / 2), (y / SC - H / 2) / (H / 2)) / Math.SQRT2, v = clamp((dd - 0.3) / 0.7, 0, 1);
    VIG[y * PW + x] = v * v * (3 - 2 * v);
  }
}
function lightTextures() {
  const LG = S.P.look, key = JSON.stringify([LG.dapple_box, LG.lamps]);
  if (!NOISE) buildNoise();
  if (key === LT_KEY) return; LT_KEY = key;
  const m = canvas(PW, PH, true), [x0, y0, x1, y1] = LG.dapple_box;
  m.ctx.filter = `blur(${60 * SC}px)`; m.ctx.fillStyle = "#fff"; m.ctx.fillRect(x0 * SC, y0 * SC, (x1 - x0) * SC, (y1 - y0) * SC);
  const md = m.ctx.getImageData(0, 0, PW, PH).data; DAP = new Float32Array(PW * PH);
  for (let i = 0; i < PW * PH; i++) DAP[i] = md[i * 4 + 3] / 255;
  LAMP = new Float32Array(PW * PH);
  for (const [lx, ly, r, k] of LG.lamps) for (let y = 0; y < PH; y++) {
    const dy = ((y / SC - ly) / (r * 0.8)) ** 2; if (dy > 16) continue;
    for (let x = 0; x < PW; x++) { const e = ((x / SC - lx) / r) ** 2 + dy; if (e < 16) LAMP[y * PW + x] += k * Math.exp(-e); }
  }
}
function lightPass(id, t) {
  lightTextures();
  const LG = S.P.look, d = id.data, p = smooth(t / S.P.duration);
  const g = [0, 1, 2].map((i) => LG.golden_gain[i] * (1 - p) + LG.dusk_gain[i] * p);
  const ox = 160 + 28 * Math.sin(0.55 * t) + 6 * t, oy = 120 + 14 * Math.sin(0.41 * t + 1.1);
  const nx = Math.floor(Math.floor(ox) * SC), ny = Math.floor(Math.floor(oy) * SC);
  const dk = LG.dapple_amount * (1 - p) ** 1.3, sun = LG.sun_rgb.map((v) => v / 255);
  const flick = 1 + 0.035 * Math.sin(13.1 * t) * Math.sin(7.7 * t + 0.4);
  const la = (LG.lamp_min + (LG.lamp_max - LG.lamp_min) * p) * flick, lr = LG.lamp_rgb, useLamp = la > 0 && LG.lamps.length;
  const sat = LG.saturation, hz = LG.haze, hzc = LG.haze_rgb.map((v) => v * hz), vg = LG.vignette;
  const q = [0, 0, 0];
  for (let y = 0; y < PH; y++) {
    const no = (y + ny) * NW + nx, ro = y * PW;
    for (let x = 0; x < PW; x++) {
      const i = ro + x, o = i * 4;
      let dap = 0; if (dk > 0 && DAP[i] > 0.001) { const n = (NOISE[no + x] - 0.5) * 7; dap = DAP[i] * (n < 0 ? 0 : n > 1 ? 1 : n) * dk; }
      const lp = useLamp ? LAMP[i] * la : 0;
      for (let c = 0; c < 3; c++) { let a = d[o + c] * g[c]; if (dap) a = 255 - (255 - a) * (1 - dap * sun[c]); q[c] = a + lp * lr[c]; }
      if (sat !== 1) { const lum = 0.299 * q[0] + 0.587 * q[1] + 0.114 * q[2]; q[0] = lum + (q[0] - lum) * sat; q[1] = lum + (q[1] - lum) * sat; q[2] = lum + (q[2] - lum) * sat; }
      if (hz > 0) { q[0] = q[0] * (1 - hz) + hzc[0]; q[1] = q[1] * (1 - hz) + hzc[1]; q[2] = q[2] * (1 - hz) + hzc[2]; }
      if (vg > 0) { const m = 1 - vg * VIG[i]; q[0] *= m; q[1] *= m; q[2] *= m; }
      d[o] = q[0]; d[o + 1] = q[1]; d[o + 2] = q[2];
    }
  }
  return id;
}

// ------------------------------------------------------------------ rain
let DROPS = [], SPLASH = [];
function buildRain() {
  const r = mulberry32(21); DROPS = []; SPLASH = [];
  for (let i = 0; i < 900; i++) { const z = 0.35 + 0.65 * r(); DROPS.push([z, -300 + (W + 600) * r(), r(), (1500 + 900 * r()) * z, (28 + 50 * r()) * z, (0.18 + 0.4 * r()) * z, z < 0.75 ? 1 : 2]); }
  for (let i = 0; i < 120; i++) SPLASH.push([W * r(), H * 0.87 + H * 0.13 * r(), 0.35 + 0.5 * r(), r()]);
}
function drawRain(g, t) {
  const WX = S.P.weather; if (WX.rain <= 0 || S.hidden.rain) return;
  const wind = WX.rain_wind, sp = WX.rain_speed, rgb = WX.rain_rgb.join(","), paths = new Map();
  const nd = Math.round(WX.rain * DROPS.length);
  for (let i = 0; i < nd; i++) {
    const [, x0, ph, v, ln, al, wd] = DROPS[i], span = H + ln + 60;
    const y = (((ph * span + v * sp * t) % span) + span) % span - ln - 30, x = x0 + wind * y;
    const key = Math.round(al * 40) * 4 + wd; let P = paths.get(key); if (!P) paths.set(key, (P = new Path2D()));
    P.moveTo(x * SC, y * SC); P.lineTo((x + wind * ln) * SC, (y + ln) * SC);
  }
  g.save();
  for (const [key, P] of paths) { g.strokeStyle = `rgba(${rgb},${((key >> 2) / 40).toFixed(3)})`; g.lineWidth = (key & 3) * SC; g.stroke(P); }
  const ns = Math.round(WX.rain * SPLASH.length * WX.splash); g.lineWidth = 1;
  for (let i = 0; i < ns; i++) {
    const [sx, sy, per, ph] = SPLASH[i], c = (t / per + ph) % 1;
    if (c < 0.18) { const k = c / 0.18, rx = 4 + 10 * k;
      g.strokeStyle = `rgba(${rgb},${((1 - k) * 130 / 255).toFixed(3)})`; g.beginPath(); g.ellipse(sx * SC, sy * SC, rx * SC, rx * 0.35 * SC, 0, 0, 2 * Math.PI); g.stroke(); }
  }
  g.restore();
}

// ------------------------------------------------------------------ cloth flutter (prop.flutter)
const FLUT = new Map();
function flutter(pr, t) {
  const sp = sprite(pr.src); if (!sp || sp.missing) return null;
  const F = pr.flutter, key = [pr.src, pr.scale, pr.tint, S.P.light.rgb, S.P.light.amount, F.pole_x, F.cloth_right, F.cloth_top, F.cloth_bottom].join("|");
  let D = FLUT.get(pr.id);
  if (!D || D.key !== key) {
    const src0 = scaled(sp, pr.scale, S.P.light, pr.tint ?? 1, SC), fw = src0.width, fh = src0.height, k = pr.scale * SC;
    const src = src0.ctx.getImageData(0, 0, fw, fh).data, n = fw * fh, U = new Float32Array(n), V = new Float32Array(n), C = new Uint8Array(n);
    const pole = F.pole_x * k, cw = Math.max(1, F.cloth_right * k - pole);
    for (let y = 0; y < fh; y++) for (let x = 0; x < fw; x++) {
      const i = y * fw + x; U[i] = clamp((x - pole) / cw, 0, 1); V[i] = clamp((y - F.cloth_top * k) / ((F.cloth_bottom - F.cloth_top) * k), 0, 1);
      C[i] = x > pole + 3 * SC && y < F.cloth_bottom * k + 4 * SC ? 1 : 0;
    }
    const out = canvas(fw, fh, true);
    D = { key, fw, fh, src, U, V, C, out, id: out.ctx.createImageData(fw, fh) }; FLUT.set(pr.id, D);
  }
  const { fw, fh, src, U, V, C, id } = D, d = id.data, w = 2 * Math.PI, gust = (0.75 + 0.25 * Math.sin(w * 0.23 * t)) * (F.wind ?? 1);
  for (let y = 0; y < fh; y++) for (let x = 0; x < fw; x++) {
    const i = y * fw + x, o = i * 4;
    if (!C[i]) { d[o] = src[o]; d[o + 1] = src[o + 1]; d[o + 2] = src[o + 2]; d[o + 3] = src[o + 3]; continue; }
    const u = U[i], ph = w * 1.3 * t - u * 5 - V[i] * 2.2;
    const dx = gust * u ** 1.3 * (10 * Math.sin(ph) + 4) * SC, dy = gust * u ** 1.5 * 9 * Math.cos(ph * 0.9 + 0.6) * SC;
    const sx = clamp(x - dx, 0, fw - 1), sy = clamp(y - dy, 0, fh - 1), x0 = sx | 0, y0 = sy | 0, x1 = Math.min(x0 + 1, fw - 1), y1 = Math.min(y0 + 1, fh - 1);
    const ax = sx - x0, ay = sy - y0, a = (y0 * fw + x0) * 4, b = (y0 * fw + x1) * 4, c = (y1 * fw + x0) * 4, e = (y1 * fw + x1) * 4;
    const shade = 1 + gust * u ** 1.2 * 0.13 * Math.cos(ph);
    for (let kk = 0; kk < 4; kk++) {
      const v = src[a + kk] * (1 - ax) * (1 - ay) + src[b + kk] * ax * (1 - ay) + src[c + kk] * (1 - ax) * ay + src[e + kk] * ax * ay;
      d[o + kk] = kk < 3 ? v * shade : v;
    }
  }
  D.out.ctx.putImageData(id, 0, 0);
  return D.out;
}

// ------------------------------------------------------------------ items
/* everything drawn between background and light pass, far -> near */
export function items() {
  const P = S.P, it = [];
  for (const [cid, C] of Object.entries(P.characters)) it.push({ z: C.z, kind: "char", id: cid, key: "char:" + cid, name: dname(C) });
  P.props.forEach((pr, i) => it.push({ z: pr.z ?? 40, kind: "prop", i, id: pr.id, key: "prop:" + pr.id, name: pr.name || pr.id }));
  for (const o of P.occluders) it.push({ z: o.z ?? 20, kind: "occ", id: o.id, key: "occ:" + o.id, name: dname(o) });
  for (const e of P.texts || []) if (e.visible !== false) it.push({ z: e.z ?? 20, kind: "text", id: e.id, key: "text:" + e.id, name: e.text || e.id });
  for (const m of P.masks || []) if (m.visible !== false) it.push({ z: m.z ?? 35, kind: "mask", id: m.id, key: "mask:" + m.id, name: m.name || m.id });
  return it.map((e, k) => ({ ...e, k })).sort((a, b) => a.z - b.z || a.k - b.k);
}
function blit(g, sp, s, x, y, flip, tintMul, cropH) {
  const cv = scaled(sp, s, S.P.light, tintMul, SC), w = cv.width, full = cv.height;
  const h = cropH == null ? full : clamp(Math.round(cropH * SC), 0, full); if (h <= 0) return;
  const X0 = Math.round(x * SC), Y0 = Math.round(y * SC);
  if (flip) { g.save(); g.translate(X0 + w, Y0); g.scale(-1, 1); g.drawImage(cv, 0, 0, w, h, 0, 0, w, h); g.restore(); }
  else g.drawImage(cv, 0, 0, w, h, X0, Y0, w, h);
}
function anchorOf(C, A, cel, s) {
  if (A === "average") {
    const act = C._avg; if (act) return act;
  }
  const sp = sprite(C.cels[cel]); return sp && !sp.missing ? [sp.ax * s, sp.ay * s] : [0, 0];
}
const LAST = new Map();    // cid -> last drawing that was ready (held if the next one is still loading)
function drawChar(g, cid, t, td, hits) {
  const C = S.P.characters[cid], st = T.charState(S.P, cid, t, td);
  const hosted = st && st.action == null && C.host && C.host.rig && C.host.enabled !== false;
  // layered host: the rig itself (Python) while paused, its still cels while playing
  const hostIm = hosted && !S.playing && VL.rev && !(C.frame && C.frame.enabled !== false)
    ? serverImage("host:" + cid, `/api/host?char=${encodeURIComponent(cid)}&t=${(Math.round(t * 60) / 60).toFixed(4)}&w=${PW}&rev=${VL.rev}`, VL.at[cid]) : null;
  const drawHost = () => {                              // while dragging: shift the last picture until the new one is there
    const at = VL.imgs.get("host:" + cid).at || [C.x, C.y];
    g.drawImage(hostIm, (C.x - at[0]) * SC, (C.y - at[1]) * SC, PW, PH);
  };
  if (!st) return;
  const bare = hosted && !C.cels[st.cel];                // layered host without preview cels: only the server's pictures
  if (!C.cels[st.cel] && !bare) return;
  let sp = bare ? { w: 0, h: 0, ax: 0, ay: 0 } : sprite(C.cels[st.cel]);
  if (bare) { /* nothing to wait for */ } else if (!sp || sp.missing) { sp = LAST.get(cid); if (!sp) return; S.need = true; } else LAST.set(cid, sp);
  const s = C.scale; let px, py;
  if (st.align === "average" || st.align === "each") {
    const b = sprite(C.cels[T.baseCel(C)]); if (!b || b.missing) return;
    let sax = sp.ax * s, say = sp.ay * s;
    if (st.align === "average") {
      const fr = C.actions[st.action].frames.map((f) => sprite(C.cels[f])).filter((x) => x && !x.missing);
      if (fr.length < C.actions[st.action].frames.length) S.need = true;
      const ys = fr.map((x) => x.ay * s).sort((a, b2) => a - b2), m = ys.length >> 1;
      sax = fr.reduce((a, x) => a + x.ax * s, 0) / fr.length; say = ys.length % 2 ? ys[m] : (ys[m - 1] + ys[m]) / 2;
    }
    px = pyround(C.x + b.ax * s + st.off[0] - sax); py = pyround(C.y + b.ay * s + st.off[1] - say);
  } else { px = pyround(C.x + st.off[0]); py = pyround(C.y + st.off[1]); }
  py += (st.breath ? T.breath(C, t) : 0) - st.bob + T.nod(S.P, cid, t);
  const cropH = C.clip_y != null ? C.clip_y - py : null;
  if (C.frame && C.frame.enabled !== false && VL.rev) {
    // presenter window: backplate, the clipped character (pop-out hand, 30 fps acting) and the border come from
    // the Python renderer so the preview matches the export exactly
    for (const k of ["frame:", "char:", "ring:"]) {
      if (S.hidden[k + cid] || (k === "char:" && S.hidden["char:" + cid])) continue;
      const im = layerImage(k + cid, t); if (im) g.drawImage(im, 0, 0, PW, PH);
    }
    if (!bare) hits.push({ kind: "char", id: cid, sp, x: px, y: py, s, flip: st.flip, maxY: C.clip_y ?? 1e9, base: [px, py] });
    return;
  }
  if (C.shadow && C.shadow.enabled && !S.hidden["shadow:" + cid]) {          // contact + cast shadow (server)
    const sh = layerImage("shadow:" + cid, t); if (sh) g.drawImage(sh, 0, 0, PW, PH);
  }
  const TM = charTrack(C, t);
  if (TM) { g.save(); g.transform(TM[0], TM[3], TM[1], TM[4], TM[2] * SC, TM[5] * SC); }
  if (!S.hidden["char:" + cid]) {
    const sy = st.sy ?? 1;
    if (hostIm) drawHost();
    else if (bare) { /* playing, or still loading */ }
    else if (Math.abs(sy - 1) >= 1e-3) {             // squash & stretch around the feet (sx = 1/sy), like render.py
      const [sx, sy2] = M.squashScale(sy, C.squash_area !== false), center = C.squash_anchor === "center";
      const ax = center ? sp.w * s / 2 : st.flip ? sp.w * s - sp.ax * s : sp.ax * s, ay = center ? sp.h * s / 2 : sp.ay * s;
      g.save(); g.translate((px + ax) * SC, (py + ay) * SC); g.scale(sx, sy2); g.translate(-(px + ax) * SC, -(py + ay) * SC);
      blit(g, sp, s, px, py, st.flip, 1, cropH); g.restore();
    } else blit(g, sp, s, px, py, st.flip, 1, cropH);
  }
  if (TM) g.restore();
  const hx = TM ? TM[0] * px + TM[1] * py + TM[2] : px, hy = TM ? TM[3] * px + TM[4] * py + TM[5] : py;
  if (!bare) hits.push({ kind: "char", id: cid, sp, x: hx, y: hy, s: TM ? s * Math.hypot(TM[0], TM[3]) : s, flip: st.flip, maxY: C.clip_y ?? 1e9, base: [px, py] });
}
function drawItem(g, e, t, td, hits) {
  const P = S.P;
  if (e.kind === "char") return drawChar(g, e.id, t, td, hits);
  if (e.kind === "text" || e.kind === "mask") {                               // rendered by the server
    if (!S.hidden[e.key]) { const im = layerImage(e.key, t); if (im) g.drawImage(im, 0, 0, PW, PH); }
    return;
  }
  if (e.kind === "occ") { const o = P.occluders.find((x) => x.id === e.id); if (o && !S.hidden[e.key]) g.drawImage(occluder(o), 0, 0); return; }
  const pr = P.props[e.i]; if (!(t >= (pr.t_in ?? 0) && t < (pr.t_out ?? 1e9))) return;
  const sp = sprite(pr.src); if (!sp || sp.missing) return;
  if (!S.hidden[e.key]) {
    if (pr.flutter) { const f = flutter(pr, t); if (f) { if (pr.flip) { g.save(); g.translate(Math.round(pr.x * SC) + f.width, 0); g.scale(-1, 1); g.drawImage(f, 0, Math.round(pr.y * SC)); g.restore(); } else g.drawImage(f, Math.round(pr.x * SC), Math.round(pr.y * SC)); } }
    else if (pr.follow) {                       // hung on a character: placed at its attach point (the spring swing is export-only)
      const F = pr.follow, C = P.characters[F.char], st = C && T.charState(P, F.char, t, td);
      if (st) {
        const s = pr.scale ?? 1, flip = st.flip !== !!pr.flip, b = sprite(C.cels[T.baseCel(C)]), bw = b && !b.missing ? b.w * C.scale : 0;
        const ax = C.x + st.off[0] + (st.flip ? bw - (F.dx || 0) : F.dx || 0), ay = C.y + st.off[1] + (st.breath ? T.breath(C, t) : 0) - st.bob + (F.dy || 0);
        const pv = F.pivot ? [F.pivot[0] * s, F.pivot[1] * s] : [sp.w * s / 2, sp.h * s / 2], pvx = flip ? sp.w * s - pv[0] : pv[0];
        blit(g, sp, s, pyround(ax - pvx), pyround(ay - pv[1]), flip, pr.tint ?? 1);
      }
    }
    else blit(g, sp, pr.scale, pyround(pr.x), pyround(pr.y), !!pr.flip, pr.tint ?? 1);
  }
  hits.push({ kind: "prop", i: e.i, id: pr.id, sp, x: pr.x, y: pr.y, s: pr.scale, flip: !!pr.flip, maxY: 1e9 });
}
function drawSubs(g, t, scale) {
  const P = S.P, ln = P.subtitles.show && !S.hidden.subs ? T.subtitle(P, t) : null; if (!ln) return;
  g.save(); g.scale(scale, scale);
  g.font = `bold ${P.subtitles.size}px "Microsoft JhengHei", "PingFang TC", "Noto Sans CJK TC", "Noto Sans TC", sans-serif`;
  const m = g.measureText(ln.text), tw = m.actualBoundingBoxLeft + m.actualBoundingBoxRight, th = m.actualBoundingBoxAscent + m.actualBoundingBoxDescent;
  const bx = (W - tw) / 2, by = H - P.subtitles.margin - th;
  g.fillStyle = "rgba(0,0,0,0.647)"; g.beginPath(); g.roundRect(bx - 34, by - 22, tw + 68, th + 48, 22); g.fill();
  const col = (P.characters[ln.char] || {}).sub_color || [255, 255, 255];
  g.fillStyle = `rgb(${col.join(",")})`; g.fillText(ln.text, bx + m.actualBoundingBoxLeft, by + m.actualBoundingBoxAscent);
  g.restore();
}

// ------------------------------------------------------------------ frame
export function renderStage() {
  const P = S.P, t = S.t, td = T.drawClock(P, t), its = items(), hits = [];
  const vlog = isVlog(); if (vlog || Object.values(P.characters).some((C) => C.host && C.host.rig)) vlogSync();
  if (S.explode <= 0) {
    const g = COMP.ctx; g.clearRect(0, 0, PW, PH); g.drawImage(background(), 0, 0);
    for (const e of its) drawItem(g, e, t, td, hits);
    if (vlog && S.exact && VL.rev) {                                          // exact preview: the Python frame
      const fr = serverImage("frame", `/api/frame?t=${(Math.round(t * 30) / 30).toFixed(4)}&w=${PW}&rev=${VL.rev}`);
      if (fr) g.drawImage(fr, 0, 0, PW, PH);
    }
    if (!S.hidden.light && !(vlog && (S.exact || neutralLook()))) g.putImageData(lightPass(g.getImageData(0, 0, PW, PH), t), 0, 0);
    drawRain(g, t);
    if (isVertical()) {
      if (view.width !== VPW) { view.width = VPW; view.height = VPH; resizeStage(); }
      const [x0, y0, w, h] = T.vwindow(P, t, focus);
      CAM = { x0, y0, w, h };
      VG.clearRect(0, 0, VPW, VPH); VG.drawImage(COMP, x0 * SC, y0 * SC, w * SC, h * SC, 0, 0, VPW, VPH);
      drawSubsVertical(VG, t);
      drawOverlay(hits, VPW, VPH);
      HITS = hits; return;
    }
    if (view.width !== PW) { view.width = PW; view.height = PH; resizeStage(); }
    const [z, cx, cy] = T.camera(P, t), w = W / z, h = H / z, x0 = clamp(cx - w / 2, 0, W - w), y0 = clamp(cy - h / 2, 0, H - h);
    CAM = { x0, y0, w, h };
    VG.clearRect(0, 0, PW, PH); VG.drawImage(COMP, x0 * SC, y0 * SC, w * SC, h * SC, 0, 0, PW, PH);
    drawSubs(VG, t, SC * W / w * (w / W));
    drawOverlay(hits);
  } else renderExploded(its, t, td, hits);
  HITS = hits;
}

/* selection outline + occluder point handles, in view coordinates */
let OVW = 1280, OVH = 720;
const toView = (x, y) => [(x - CAM.x0) / CAM.w * OVW, (y - CAM.y0) / CAM.h * OVH];
/* the resting upper-body point the vertical camera keeps centred (same as Renderer.focus) */
function focus(cid) {
  const C = S.P.characters[cid], sp = sprite(C.cels[T.baseCel(C)]);
  if (!sp || sp.missing) return [C.x, H / 2];
  const [x0, y0, x1, y1] = sp.bbox;
  return [C.x + (x0 + x1) / 2 * C.scale, C.y + (y0 + (y1 - y0) * 0.42) * C.scale];
}
function drawSubsVertical(g, t) {
  const P = S.P, ln = P.subtitles.show && !S.hidden.subs ? T.subtitle(P, t) : null; if (!ln) return;
  const V = T.vertical(P), k = VPW / 1080, VW = 1080, VH = 1920, wrap = VW - 160;
  g.save(); g.scale(k, k);
  g.font = `bold ${V.sub_size}px "Microsoft JhengHei", "PingFang TC", "Noto Sans CJK TC", "Noto Sans TC", sans-serif`;
  const lines = []; let cur = "";
  for (const ch of ln.text) { if (cur && g.measureText(cur + ch).width > wrap) { lines.push(cur); cur = ch; } else cur += ch; }
  lines.push(cur);
  const ms = lines.map((l) => g.measureText(l)), lh = Math.max(...ms.map((m) => m.actualBoundingBoxAscent + m.actualBoundingBoxDescent));
  const gap = Math.floor(lh * 0.35), tot = lh * lines.length + gap * (lines.length - 1), tw = Math.max(...ms.map((m) => m.width));
  const top = Math.floor(VH * V.sub_y - tot / 2), bx = (VW - tw) / 2;
  g.fillStyle = "rgba(0,0,0,0.647)"; g.beginPath(); g.roundRect(bx - 34, top - 22, tw + 68, tot + 48, 22); g.fill();
  g.fillStyle = `rgb(${((P.characters[ln.char] || {}).sub_color || [255, 255, 255]).join(",")})`;
  lines.forEach((l, i) => g.fillText(l, (VW - ms[i].width) / 2, top + i * (lh + gap) + ms[i].actualBoundingBoxAscent));
  g.restore();
}
function drawOverlay(hits, ow = PW, oh = PH) {
  OVW = ow; OVH = oh;
  const sel = S.sel; if (!sel) return;
  VG.save(); VG.lineWidth = 1.5; VG.strokeStyle = "#ff9f43"; VG.setLineDash([6, 4]);
  if (sel.type === "char" || sel.type === "prop") {
    const h = hits.find((x) => (sel.type === "char" ? x.kind === "char" && x.id === sel.id : x.kind === "prop" && x.id === sel.id));
    if (h) { const [bx0, by0, bx1, by1] = h.sp.bbox, s = h.s;
      const l = h.flip ? h.x + (h.sp.w - bx1) * s : h.x + bx0 * s, r = h.flip ? h.x + (h.sp.w - bx0) * s : h.x + bx1 * s;
      const [a, b] = toView(l, h.y + by0 * s), [c, d] = toView(r, Math.min(h.y + by1 * s, h.maxY)); VG.strokeRect(a, b, c - a, d - b); }
  }
  if (sel.type === "occ") {
    const o = S.P.occluders.find((x) => x.id === sel.id);
    if (o) { VG.beginPath(); o.poly.forEach(([x, y], i) => { const [a, b] = toView(x, y); i ? VG.lineTo(a, b) : VG.moveTo(a, b); }); VG.closePath(); VG.stroke();
      VG.setLineDash([]); VG.fillStyle = "#ff9f43"; for (const [x, y] of o.poly) { const [a, b] = toView(x, y); VG.fillRect(a - 5, b - 5, 10, 10); } }
  }
  VG.restore();
}

// ------------------------------------------------------------------ exploded 3D view
let RIG = [];
function renderExploded(its, t, td, hits) {
  const vlog = isVlog(), planes = [{ key: "bg", name: T.isVideoBg(S.P) ? tr("① 實拍原片", "Live-action plate") : tr("背景", "Background") },
    ...its.map((e) => ({ key: e.key, name: e.kind === "text" ? tr("文字 ", "Text ") + e.name : e.kind === "mask" ? tr("實拍遮罩 ", "Plate mask ") + e.name : e.name, e })),
    { key: "rain", name: tr("天氣（雨）", "Weather (rain)") }, { key: "light", name: tr("光線（程式）", "Light (code)") }, { key: "subs", name: tr("字幕", "Subtitles") }];
  const rig = $("#rig");
  if (RIG.map((r) => r.key).join() !== planes.map((p) => p.key).join()) {
    rig.innerHTML = ""; RIG = planes.map((p) => {
      const elx = document.createElement("div"); elx.className = "layer"; const cv = canvas(PW, PH, true);
      const fr = document.createElement("div"); fr.className = "frame"; const lb = document.createElement("div"); lb.className = "lbl";
      elx.append(cv, fr, lb); rig.append(elx); return { key: p.key, el: elx, cv, lb, fr };
    });
  }
  const e = S.explode, n = planes.length, sw = $("#stage").clientWidth;
  rig.style.transform = `translateZ(${-sw * 0.55 * e}px) rotateX(${14 * e + S.orbit.x}deg) rotateY(${-32 * e + S.orbit.y}deg)`;
  planes.forEach((p, i) => {
    const r = RIG[i], g = r.cv.ctx; g.clearRect(0, 0, PW, PH);
    if (p.key === "bg") g.drawImage(background(), 0, 0);
    else if (p.key === "rain") drawRain(g, t);
    else if (p.key === "subs") drawSubs(g, t, SC);
    else if (p.key === "light") { if (!S.hidden.light) drawLightPlane(g, t); }
    else drawItem(g, p.e, t, td, hits);
    if (p.key !== "light" && p.key !== "subs" && p.key !== "rain" && !S.hidden.light && !(vlog && neutralLook())) g.putImageData(lightPass(g.getImageData(0, 0, PW, PH), t), 0, 0);
    r.el.style.transform = `translateZ(${(i - (n - 1) / 2) * e * sw * 0.1}px)`;
    r.el.style.display = S.hidden[p.key] ? "none" : "";
    r.lb.textContent = p.name; r.lb.style.opacity = clamp((e - 0.25) * 2, 0, 1); r.fr.style.opacity = clamp(e * 2, 0, 1);
  });
}
function drawLightPlane(g, t) {
  const ref = new ImageData(new Uint8ClampedArray(PW * PH * 4).fill(128), PW, PH);
  for (let i = 3; i < ref.data.length; i += 4) ref.data[i] = 255;
  lightPass(ref, t); const d = ref.data;
  for (let i = 0; i < PW * PH; i++) { const o = i * 4; d[o + 3] = Math.min(230, 40 + 4 * Math.max(Math.abs(d[o] - 128), Math.abs(d[o + 1] - 128), Math.abs(d[o + 2] - 128))); }
  g.putImageData(ref, 0, 0);
}
export function setExplode(v) {
  S.explode = v; $("#stage").classList.toggle("exploded", v > 0); $("#rig").style.display = v > 0 ? "" : "none"; S.need = true;
}

// ------------------------------------------------------------------ size + pointer
export function resizeStage() {
  const wrap = $("#stageWrap"), aw = wrap.clientWidth - 24, ah = wrap.clientHeight - 24, ar = isVertical() ? 9 / 16 : W / H;
  let w = aw, h = w / ar; if (h > ah) { h = ah; w = h * ar; }
  const stg = $("#stage"); stg.style.width = w + "px"; stg.style.height = h + "px"; S.need = true;
}
export function toFull(ev) {
  const r = view.getBoundingClientRect();
  return [CAM.x0 + (ev.clientX - r.left) / r.width * CAM.w, CAM.y0 + (ev.clientY - r.top) / r.height * CAM.h];
}
function hitTest(fx, fy) {
  for (let i = HITS.length - 1; i >= 0; i--) {
    const h = HITS[i], sp = h.sp; if (fy > h.maxY) continue;
    let lx = (fx - h.x) / h.s; const ly = (fy - h.y) / h.s; if (h.flip) lx = sp.w - 1 - lx;
    if (lx < 0 || ly < 0 || lx >= sp.w || ly >= sp.h) continue;
    const q = sp.q, gx = lx >> 2, gy = ly >> 2;
    if (sp.a4[gy * q + gx] || sp.a4[gy * q + gx + 1] || sp.a4[(gy + 1) * q + gx]) return h;
  }
  return null;
}
function occHandle(fx, fy) {
  if (!S.sel || S.sel.type !== "occ") return null;
  const o = S.P.occluders.find((x) => x.id === S.sel.id); if (!o) return null;
  const tol = 9 * CAM.w / $("#view").getBoundingClientRect().width;
  const i = o.poly.findIndex(([x, y]) => Math.abs(x - fx) < tol && Math.abs(y - fy) < tol);
  return i >= 0 ? { o, i } : null;
}
let drag = null;
export function initPointer() {
  const stg = $("#stage");
  stg.addEventListener("pointerdown", (ev) => {
    if (S.explode > 0) { drag = { orbit: true, x: ev.clientX, y: ev.clientY, o: { ...S.orbit } }; stg.setPointerCapture(ev.pointerId); return; }
    const [fx, fy] = toFull(ev), oh = occHandle(fx, fy);
    if (oh) { drag = { occ: oh, snap: snapshot(), fx, fy, p0: [...oh.o.poly[oh.i]] }; stg.setPointerCapture(ev.pointerId); return; }
    const h = hitTest(fx, fy);
    if (!h) { select(null); return; }
    const obj = h.kind === "char" ? S.P.characters[h.id] : S.P.props[h.i];
    select(h.kind === "char" ? { type: "char", id: h.id } : { type: "prop", id: h.id });
    drag = { obj, fx, fy, x0: obj.x, y0: obj.y, snap: snapshot() }; stg.setPointerCapture(ev.pointerId); view.classList.add("dragging");
  });
  stg.addEventListener("pointermove", (ev) => {
    if (!drag) { if (S.explode <= 0) { const [fx, fy] = toFull(ev); view.style.cursor = occHandle(fx, fy) ? "move" : hitTest(fx, fy) ? "grab" : "default"; } return; }
    if (drag.orbit) { S.orbit.y = drag.o.y + (ev.clientX - drag.x) * 0.25; S.orbit.x = clamp(drag.o.x - (ev.clientY - drag.y) * 0.2, -60, 60); S.need = true; return; }
    const [fx, fy] = toFull(ev);
    if (drag.occ) { drag.occ.o.poly[drag.occ.i] = [Math.round(drag.p0[0] + fx - drag.fx), Math.round(drag.p0[1] + fy - drag.fy)]; changed({ live: true }); return; }
    drag.obj.x = Math.round(drag.x0 + fx - drag.fx); drag.obj.y = Math.round(drag.y0 + fy - drag.fy); changed({ live: true });
  });
  stg.addEventListener("pointerup", () => { if (drag && drag.snap && drag.snap !== snapshot()) pushUndo(drag.snap); drag = null; view.classList.remove("dragging"); });
  stg.addEventListener("dragover", (ev) => { if (ev.dataTransfer.types.includes("text/x-asset")) { ev.preventDefault(); stg.classList.add("dropping"); } });
  stg.addEventListener("dragleave", () => stg.classList.remove("dropping"));
  stg.addEventListener("drop", (ev) => {
    ev.preventDefault(); stg.classList.remove("dropping");
    const rel = ev.dataTransfer.getData("text/x-asset"); if (!rel) return;
    const [fx, fy] = S.explode > 0 ? [W / 2, H * 0.8] : toFull(ev); emit("dropAsset", { rel, x: fx, y: fy });
  });
}
export const stageSize = () => [W, H];

/* read-only hooks for automated tests / screen recording: where things are on the stage */
window.__xsheet = Object.assign(window.__xsheet || {}, {
  stageCam: () => ({ ...CAM }),
  stageHits: () => HITS.map((h) => ({ kind: h.kind, id: h.id, x: h.x, y: h.y, w: h.sp.w * h.s, h: h.sp.h * h.s, bbox: h.sp.bbox.map((v) => v * h.s) })),
  viewRect: () => view.getBoundingClientRect().toJSON(),
});
