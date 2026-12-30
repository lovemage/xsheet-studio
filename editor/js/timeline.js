// Timesheet (X-sheet): ruler, voice waveform, dialogue lines, one track per character (clips + the drawing actually
// shown on each 12 fps frame), camera moves.  Drag to move, drag edges to trim, double-click a character
// track to add a clip, wheel to zoom, shift+wheel / bottom bar to pan.
import { S, tr, changed, pushUndo, snapshot, select, emit, dname } from "./state.js";
import { $, clamp, el } from "./util.js";
import * as T from "./timing.js";
import { peaks } from "./audio.js";

const ts = $("#ts"), G = ts.getContext("2d"), LABW = 92, BOT = 14;
const PAL = ["#5f8fd6", "#e08a3c", "#59c28a", "#c86bd6", "#d6c25f", "#5fc8d6", "#d65f7a", "#8a9bd6"];
let REG = [], MAP = null, SHEET = null;
export const charColor = (cid) => PAL[Object.keys(S.P.characters).indexOf(cid) % PAL.length];

const vd = () => clamp(S.vd ?? S.P.duration, 1, S.P.duration);
export function setView(v0, d) {
  const D = S.P.duration; S.vd = clamp(d, 1, D); S.v0 = clamp(v0, 0, D - S.vd); S.need = true;
  const z = D / S.vd; $("#zoomInfo").textContent = "×" + z.toFixed(1);
}
export function resizeSheet() { const dpr = devicePixelRatio || 1; ts.width = ts.clientWidth * dpr; ts.height = ts.clientHeight * dpr; S.need = true; }

/* which drawing each character shows on every 12 fps frame */
function sheetData() {
  const P = S.P, n = Math.ceil(P.duration * P.fps), rows = {};
  for (const cid of Object.keys(P.characters)) {
    const r = new Array(n);
    for (let k = 0; k < n; k++) { const st = T.charState(P, cid, k / P.fps, k / P.fps); r[k] = st ? (st.action ? "a:" + st.action + ":" + st.frame : "f:" + st.face + ":" + st.mouth) : ""; }
    rows[cid] = r;
  }
  return { n, rows };
}
const MOUTH = { closed: "#3a4152", half: "#6d93d0", open: "#a8cdff", blink: "#b48cff" };
function hashCol(s) { let h = 0; for (const c of s) h = (h * 31 + c.charCodeAt(0)) | 0; return `hsl(${((h % 360) + 360) % 360},45%,52%)`; }
function cellCol(v) {
  if (!v) return null; const [k, a, b] = v.split(":");
  if (k === "f") return a === "default" ? MOUTH[b] : b === "blink" ? MOUTH.blink : hashCol("face" + a);
  return hashCol(a);
}
function cellLabel(v) {
  const [k, a, b] = v.split(":");
  if (k === "f") return (a === "default" ? "" : a + " ") + ({ closed: tr("閉", "cl"), half: tr("半", "hf"), open: tr("開", "op"), blink: tr("眨", "bl") }[b] || b);
  return a + (+b + 1);
}

export function drawSheet() {
  const P = S.P, dpr = devicePixelRatio || 1, w = ts.width, h = ts.height; if (!w || !P) return;
  if (S.sheetDirty || !SHEET) { SHEET = sheetData(); S.sheetDirty = false; }
  const D = vd(); if (S.v0 > P.duration - D) S.v0 = Math.max(0, P.duration - D);
  if (S.playing && (S.t < S.v0 || S.t > S.v0 + D * 0.95)) S.v0 = clamp(S.t - D * 0.1, 0, P.duration - D);
  const v0 = S.v0, g = G; g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, w, h); g.scale(dpr, dpr);
  const cw = w / dpr, ch = h / dpr, x0 = LABW, tw = cw - LABW - 8, X = (t) => x0 + (t - v0) / D * tw;
  const chars = Object.keys(P.characters);
  const base = [["ruler", 18], ["wave", 30], ["lines", 24], ...chars.map((c) => ["char:" + c, 34]), ["cam", 16]];
  const k = clamp((ch - BOT - 6 - base.length * 3) / base.reduce((a, r) => a + r[1], 0), 0.6, 3);
  const RY = {}; let y = 4;
  g.font = "12px 'Microsoft JhengHei UI', 'PingFang TC', sans-serif"; g.textBaseline = "middle";
  for (const [id, rh0] of base) {
    const rh = Math.round(rh0 * k); RY[id] = [y, rh];
    const label = id === "ruler" ? tr("時間", "Time") : id === "wave" ? tr("聲音", "Voice") : id === "lines" ? tr("台詞", "Lines") : id === "cam" ? tr("鏡頭", "Camera") : dname(P.characters[id.slice(5)]);
    g.fillStyle = id.startsWith("char:") ? charColor(id.slice(5)) : "#8b93a3";
    g.save(); g.beginPath(); g.rect(0, y, LABW - 6, rh); g.clip(); g.fillText(label, 10, y + rh / 2); g.restore();
    y += rh + 3;
  }
  REG = [];
  g.save(); g.beginPath(); g.rect(x0, 0, tw, ch - BOT); g.clip();
  const cell = tw / (D * P.fps);
  { const [ry, rh] = RY.ruler; g.strokeStyle = "#323844"; g.fillStyle = "#6b7383";
    const step = [0.5, 1, 2, 5, 10, 20].find((s) => tw / D * s > 46) || 20;
    if (cell > 5) for (let q = Math.floor(v0 * P.fps); q <= (v0 + D) * P.fps; q++) { const x = X(q / P.fps); g.beginPath(); g.moveTo(x, ry + rh * 0.72); g.lineTo(x, ry + rh); g.stroke(); }
    for (let s2 = Math.ceil(v0 / step) * step; s2 <= v0 + D + 1e-6; s2 += step) { const x = X(s2); g.beginPath(); g.moveTo(x, ry); g.lineTo(x, ry + rh); g.stroke(); g.fillText((step < 1 ? s2.toFixed(1) : s2) + "s", x + 3, ry + 6); }
    REG.push({ y0: ry, y1: ry + rh, kind: "ruler" }); }
  { const [ry, rh] = RY.wave; g.fillStyle = "#1a1d24"; g.fillRect(x0, ry, tw, rh);
    const pk = peaks(v0, D, Math.round(tw)); g.fillStyle = "#4f6f9f";
    for (let i = 0; i < pk.length; i++) { const v = Math.min(1, pk[i] * 1.6) * rh / 2; if (v > 0.2) g.fillRect(x0 + i, ry + rh / 2 - v, 1, v * 2); } }
  { const [ry, rh] = RY.lines;
    P.dialogue.forEach((ln, i) => {
      const a = X(ln.t), b = X(ln.t + ln.dur); if (b < x0 || a > x0 + tw) return;
      const sel = S.sel && S.sel.type === "line" && S.sel.i === i;
      g.fillStyle = charColor(ln.char); g.globalAlpha = 0.55; g.fillRect(a, ry, b - a, rh); g.globalAlpha = 1;
      if (sel) { g.strokeStyle = "#fff"; g.lineWidth = 2; g.strokeRect(a + 1, ry + 1, b - a - 2, rh - 2); }
      g.save(); g.beginPath(); g.rect(a, ry, b - a, rh); g.clip(); g.fillStyle = "#fff"; g.fillText(ln.text || ln.id, Math.max(a, x0) + 4, ry + rh / 2); g.restore();
      REG.push({ x0: a, x1: b, y0: ry, y1: ry + rh, kind: "line", i });
    }); }
  for (const cid of chars) {
    const [ry, rh] = RY["char:" + cid], top = Math.round(rh * 0.55);
    g.fillStyle = "#16181d"; g.fillRect(x0, ry, tw, rh);
    REG.push({ x0, x1: x0 + tw, y0: ry, y1: ry + rh, kind: "lane", cid });
    P.clips.forEach((c, i) => {
      if (c.char !== cid) return; const a = X(c.t0), b = X(c.t1); if (b < x0 || a > x0 + tw) return;
      const isFace = c.face !== undefined, sel = S.sel && S.sel.type === "clip" && S.sel.i === i;
      g.fillStyle = isFace ? "#3b3350" : "#2d3a4f"; g.fillRect(a, ry + 1, Math.max(2, b - a), top - 2);
      g.fillStyle = isFace ? "#b48cff" : charColor(cid); g.fillRect(a, ry + 1, 3, top - 2);
      g.strokeStyle = sel ? "#ffb26b" : "#4a5468"; g.lineWidth = sel ? 2 : 1; g.strokeRect(a + 0.5, ry + 1.5, Math.max(2, b - a) - 1, top - 3);
      g.save(); g.beginPath(); g.rect(a, ry, b - a, top); g.clip(); g.fillStyle = "#e6e8ee"; g.font = "11px 'Microsoft JhengHei UI', sans-serif";
      g.fillText((isFace ? "☺ " + c.face : c.gesture !== undefined ? "✋ " + c.gesture : "▶ " + c.action) + (c.move ? " ↔" : "") + (c.flip ? " ⇋" : ""), Math.max(a, x0) + 6, ry + top / 2); g.restore();
      REG.push({ x0: a, x1: b, y0: ry, y1: ry + top, kind: "clip", i });
    });
    const row = SHEET.rows[cid], k0v = Math.max(0, Math.floor(v0 * P.fps)), k1v = Math.min(SHEET.n, Math.ceil((v0 + D) * P.fps) + 1);
    let ka = k0v;
    for (let kk = k0v + 1; kk <= k1v; kk++) {
      if (kk < k1v && row[kk] === row[ka]) continue;
      const c = cellCol(row[ka]);
      if (c) { const xa = X(ka / P.fps), wd = (kk - ka) * cell;
        g.fillStyle = c; g.fillRect(xa, ry + top, Math.max(1, wd - (cell > 3 ? 1 : 0)), rh - top - 1);
        if (wd > 24 && rh - top > 10) { g.fillStyle = "#0b0d10"; g.font = "10px 'Microsoft JhengHei UI', sans-serif"; g.fillText(cellLabel(row[ka]), xa + 2, ry + top + (rh - top) / 2); }
        if (cell > 7) { g.fillStyle = "#0007"; for (let q = ka + 1; q < kk; q++) g.fillRect(X(q / P.fps), ry + top, 1, rh - top - 1); } }
      ka = kk;
    }
  }
  { const [ry, rh] = RY.cam;
    REG.push({ x0, x1: x0 + tw, y0: ry, y1: ry + rh, kind: "camLane" });
    P.camera.forEach((kc, i) => { const a = X(kc.t0), b = X(kc.t1), sel = S.sel && S.sel.type === "cam" && S.sel.i === i;
      g.fillStyle = sel ? "#9a86e0" : "#6c5aa8"; g.fillRect(a, ry + 2, Math.max(3, b - a), rh - 4);
      REG.push({ x0: a, x1: Math.max(a + 3, b), y0: ry, y1: ry + rh, kind: "cam", i }); }); }
  if (S.inT != null || S.outT != null) {
    const la = S.inT ?? 0, lb = S.outT ?? P.duration; g.fillStyle = "rgba(255,159,67,0.12)"; g.fillRect(X(la), 2, X(lb) - X(la), ch - BOT - 4);
    g.fillStyle = "#ff9f43"; g.fillRect(X(la), 2, 2, ch - BOT - 4); g.fillRect(X(lb) - 2, 2, 2, ch - BOT - 4);
  }
  const px = X(S.t); g.strokeStyle = "#ff4d4d"; g.lineWidth = 1.5; g.beginPath(); g.moveTo(px, 2); g.lineTo(px, ch - BOT); g.stroke();
  g.fillStyle = "#ff4d4d"; g.beginPath(); g.moveTo(px - 5, 2); g.lineTo(px + 5, 2); g.lineTo(px, 9); g.fill();
  g.restore();
  { const oy = ch - 10; g.fillStyle = "#22262e"; g.fillRect(x0, oy, tw, 6); g.fillStyle = "#4a5262"; g.fillRect(x0 + v0 / P.duration * tw, oy, Math.max(6, D / P.duration * tw), 6);
    g.fillStyle = "#ff4d4d"; g.fillRect(x0 + S.t / P.duration * tw - 1, oy - 1, 2, 8); }
  MAP = { x0, tw, v0, D, ch };
}

// ------------------------------------------------------------------ interaction
const tAt = (ev) => { const r = ts.getBoundingClientRect(); return clamp(MAP.v0 + (ev.clientX - r.left - MAP.x0) / MAP.tw * MAP.D, 0, S.P.duration); };
const snapT = (t, ev) => (ev.shiftKey ? Math.round(t * 1000) / 1000 : Math.round(t * S.P.fps) / S.P.fps);
function regionAt(ev) {
  const r = ts.getBoundingClientRect(), x = ev.clientX - r.left, y = ev.clientY - r.top;
  for (let i = REG.length - 1; i >= 0; i--) { const g = REG[i]; if (y >= g.y0 && y <= g.y1 && (g.x0 == null || (x >= g.x0 - 4 && x <= g.x1 + 4))) return { ...g, x, y }; }
  return { kind: "none", x, y };
}
let drag = null;
export function initSheet(seek) {
  ts.addEventListener("pointerdown", (ev) => {
    if (!MAP) return; ts.setPointerCapture(ev.pointerId);
    const r = ts.getBoundingClientRect(), y = ev.clientY - r.top, t = tAt(ev);
    if (y > MAP.ch - BOT) { drag = { pan: true }; setView((ev.clientX - r.left - MAP.x0) / MAP.tw * S.P.duration - MAP.D / 2, MAP.D); return; }
    if (ev.button === 1 || ev.altKey) { drag = { span: true, x: ev.clientX, v0: MAP.v0 }; return; }
    const g = regionAt(ev);
    if (g.kind === "clip") {
      const c = S.P.clips[g.i], edge = g.x < g.x0 + 6 ? "t0" : g.x > g.x1 - 6 ? "t1" : null;
      select({ type: "clip", i: g.i }); drag = { clip: c, edge, t, a: c.t0, b: c.t1, snap: snapshot() }; return;
    }
    if (g.kind === "line") { const ln = S.P.dialogue[g.i]; select({ type: "line", i: g.i }); drag = { line: ln, t, a: ln.t, snap: snapshot() }; return; }
    if (g.kind === "cam") { const kc = S.P.camera[g.i], edge = g.x < g.x0 + 6 ? "t0" : g.x > g.x1 - 6 ? "t1" : null; select({ type: "cam", i: g.i }); drag = { cam: kc, edge, t, a: kc.t0, b: kc.t1, snap: snapshot() }; return; }
    if (g.kind === "lane") select({ type: "char", id: g.cid });
    drag = { seek: true }; seek(snapT(t, ev));
  });
  ts.addEventListener("pointermove", (ev) => {
    if (!MAP) return; const r = ts.getBoundingClientRect(), t = tAt(ev);
    if (!drag) { const g = regionAt(ev); ts.style.cursor = (g.kind === "clip" || g.kind === "cam") && (g.x < g.x0 + 6 || g.x > g.x1 - 6) ? "ew-resize" : ["clip", "line", "cam"].includes(g.kind) ? "grab" : "col-resize"; tip(ev, t); return; }
    if (drag.pan) { setView((ev.clientX - r.left - MAP.x0) / MAP.tw * S.P.duration - MAP.D / 2, MAP.D); return; }
    if (drag.span) { setView(drag.v0 - (ev.clientX - drag.x) / MAP.tw * MAP.D, MAP.D); return; }
    if (drag.seek) { seek(snapT(t, ev)); return; }
    const dt = t - drag.t, D = S.P.duration, f = 1 / S.P.fps;
    if (drag.clip) {
      const c = drag.clip;
      if (drag.edge === "t0") c.t0 = clamp(snapT(drag.a + dt, ev), 0, c.t1 - f);
      else if (drag.edge === "t1") c.t1 = clamp(snapT(drag.b + dt, ev), c.t0 + f, D);
      else { const len = drag.b - drag.a, n0 = clamp(snapT(drag.a + dt, ev), 0, D - len); c.t0 = n0; c.t1 = n0 + len; }
      changed({ live: true });
    } else if (drag.line) { drag.line.t = Math.round(clamp(drag.a + dt, 0, D - 0.05) * 1000) / 1000; changed({ live: true }); }
    else if (drag.cam) {
      const kc = drag.cam;
      if (drag.edge === "t0") kc.t0 = clamp(snapT(drag.a + dt, ev), 0, kc.t1 - f);
      else if (drag.edge === "t1") kc.t1 = clamp(snapT(drag.b + dt, ev), kc.t0 + f, D);
      else { const len = drag.b - drag.a, n0 = clamp(snapT(drag.a + dt, ev), 0, D - len); kc.t0 = n0; kc.t1 = n0 + len; }
      changed({ live: true });
    }
  });
  ts.addEventListener("pointerup", () => { if (drag && drag.snap && drag.snap !== snapshot()) { pushUndo(drag.snap); emit("selectionEdited"); } drag = null; });
  ts.addEventListener("pointerleave", () => ($("#tip").hidden = true));
  ts.addEventListener("dblclick", (ev) => {
    const g = regionAt(ev);
    if (g.kind === "lane") addClipMenu(ev, g.cid, snapT(tAt(ev), ev));
    else if (g.kind === "camLane") {
      const t0 = snapT(tAt(ev), ev), t1 = Math.min(S.P.duration, +(t0 + 1.5).toFixed(2)), [W, H] = S.P.size;
      pushUndo(); const kc = { t0, t1, zoom: 1.15, cx: W / 2, cy: H / 2 };
      S.P.camera.push(kc); S.P.camera.sort((a, c) => a.t0 - c.t0);
      changed({ structure: true }); select({ type: "cam", i: S.P.camera.indexOf(kc) });
    }
  });
  ts.addEventListener("wheel", (ev) => {
    ev.preventDefault(); if (!MAP) return;
    if (ev.shiftKey || Math.abs(ev.deltaX) > Math.abs(ev.deltaY)) { setView(MAP.v0 + (ev.deltaX || ev.deltaY) / MAP.tw * MAP.D, MAP.D); return; }
    const tm = tAt(ev), nd = clamp(MAP.D * Math.exp(ev.deltaY * 0.0015), 1, S.P.duration); setView(tm - (tm - MAP.v0) * nd / MAP.D, nd);
  }, { passive: false });
}
function tip(ev, t) {
  const P = S.P, kq = Math.floor(t * P.fps), r = ts.getBoundingClientRect(), tp = $("#tip");
  if (!SHEET || kq >= SHEET.n) return;
  const rows = Object.entries(P.characters).map(([cid, C]) => { const v = SHEET.rows[cid][kq]; if (!v) return null; const st = T.charState(P, cid, kq / P.fps, kq / P.fps); return `${dname(C)}: ${st ? st.cel : ""}`; }).filter(Boolean);
  const ln = P.dialogue.find((l) => l.t <= t && t <= l.t + l.dur);
  tp.textContent = `${tr("第", "frame")} ${kq}${tr(" 格", "")}  (${t.toFixed(2)}s)\n${rows.join("\n")}${ln && ln.text ? "\n「" + ln.text + "」" : ""}`;
  tp.hidden = false; tp.style.left = Math.min(ev.clientX - r.left + 14, r.width - 240) + "px"; tp.style.top = "6px";
}

/* popup listing the character's actions and face sets */
export function addClipMenu(ev, cid, t) {
  document.querySelectorAll(".menu").forEach((m) => m.remove());
  t = clamp(t, 0, Math.max(0, S.P.duration - 1 / S.P.fps));
  const C = S.P.characters[cid], f = 1 / S.P.fps, close = () => m.remove();
  const add = (clip) => { pushUndo(); S.P.clips.push(clip); changed({ structure: true }); select({ type: "clip", i: S.P.clips.length - 1 }); close(); };
  const items = [
    ...Object.entries(C.actions).map(([a, A]) => el("button", { text: "▶ " + a, onclick: () => {
      const len = Math.max((A.frames || []).length * (A.hold || 1) * f, 1); add({ char: cid, action: a, t0: t, t1: Math.min(S.P.duration, t + len) }); } })),
    ...Object.keys(C.faces).filter((k) => k !== "default").map((fc) => el("button", { text: "☺ " + fc, onclick: () => add({ char: cid, face: fc, t0: t, t1: Math.min(S.P.duration, t + 2) }) })),
    ...(C.host && C.host.rig && C.host.enabled !== false ? Object.keys(C.cels).filter((k) => k.startsWith("gesture_")).map((k) => k.slice(8)) : []).map((g) => el("button", { text: "✋ " + g, onclick: () => add({ char: cid, gesture: g, t0: t, t1: Math.min(S.P.duration, t + 2) }) })),
  ];
  const m = el("div.menu", {}, el("div.mh", { text: `${dname(C)} @ ${t.toFixed(2)}s` }),
    items.length ? items : el("div.note", { text: tr("這個角色還沒有動作或表情組，先在右邊「物件」分頁加。", "No actions or face sets yet — add them in the Inspector tab.") }));
  m.style.left = ev.clientX + "px"; m.style.top = Math.max(10, ev.clientY - 40 - items.length * 30) + "px";
  document.body.append(m);
  setTimeout(() => document.addEventListener("pointerdown", function h(e2) { if (!m.contains(e2.target)) { close(); document.removeEventListener("pointerdown", h); } }), 0);
}

/* read-only hooks for automated tests / screen recording: clip & line positions on the timesheet */
window.__xsheet = Object.assign(window.__xsheet || {}, {
  sheetRegions: () => REG.map((r) => ({ ...r })),
  sheetMap: () => ({ ...MAP }),
  sheetRect: () => ts.getBoundingClientRect().toJSON(),
});
