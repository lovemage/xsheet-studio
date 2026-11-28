// Port of xsheet/timing.py — what is on screen at time t.  Keep the two files in sync.
//   t  = real clock (camera, flag, light, `move` slides, breathing)
//   td = drawing clock floor(t*fps)/fps (which cel is shown: cels change on the 12 fps grid)
import { clamp, pyround, mulberry32 } from "./util.js";
import * as M from "./motion.js";

export const drawClock = (P, t) => Math.floor(t * P.fps + 1e-6) / P.fps;

export function mouth(P, cid, t) {
  for (const ln of P.dialogue) if (ln.char === cid && ln.t - 0.01 <= t && t <= ln.t + ln.dur + 0.15) {
    let m = "closed"; for (const [rt, mm] of ln.cues || []) if (ln.t + rt <= t + 1e-6) m = mm;
    return [m, true];
  }
  return ["closed", false];
}
export function faceKey(P, cid, t) {
  const [m, talking] = mouth(P, cid, t);
  if (!talking && P.blinks.some((b) => b.char === cid && b.t <= t && t < b.t + (b.frames || 2) / P.fps)) return "blink";
  return m;
}
export function activeClip(P, cid, td, kind) {
  let hit = null;
  for (const c of P.clips) if (c.char === cid && c[kind] !== undefined && c.t0 <= td && td < c.t1) hit = c;
  return hit;
}
export const actionFrame = (P, A, lt) => M.exposure(A, lt, P.fps)[0];
/* an action with its own `rate` runs on the real clock (can change drawings every output frame) */
export const actionTime = (clip, A, t, td) => (A.rate ? t : td) - clip.t0;
export function moveOffset(clip, t) {
  const mv = clip.move; if (!mv) return [0, 0];
  const p = clamp((t - clip.t0) / Math.max(1e-6, clip.t1 - clip.t0), 0, 1);
  return M.path(mv.from || [0, 0], mv.to || [0, 0], p, mv.ease, mv.ease_x, mv.ease_y, mv.arc || 0);
}
export const squash = (C, t) => M.keys(C.squash, t, 1);
export function charState(P, cid, t, td) {
  const C = P.characters[cid], show = C.show;
  if (show && (td < show[0] || (show[1] != null && td >= show[1]))) return null;
  const clip = activeClip(P, cid, td, "action");
  const A = clip && C.actions[clip.action];
  if (A && A.frames && A.frames.length) {
    const lt = actionTime(clip, A, t, td), k = actionFrame(P, A, lt);
    const off = moveOffset(clip, t);
    const bob = A.bob ? pyround(Math.abs(Math.sin(Math.PI * lt * P.fps / ((A.hold || 1) * 2))) * A.bob) : 0;
    return { cel: A.frames[k], align: A.align || "topleft", off, flip: !!(clip.flip ?? A.flip), bob,
             breath: A.breath !== false, action: clip.action, frame: k, clip, sy: squash(C, t) };
  }
  const faces = C.faces || {};
  if (!faces.default || !Object.keys(faces.default).length) return null;
  const fc = activeClip(P, cid, td, "face"), fs = (fc && faces[fc.face]) || faces.default, m = faceKey(P, cid, td);
  const cel = fs[m] || fs.closed || faces.default[m] || faces.default.closed;
  return { cel, align: "topleft", off: [0, 0], flip: false, bob: 0, breath: true, action: null, face: fc ? fc.face : "default", mouth: m, frame: 0, clip: fc, sy: squash(C, t) };
}
export function breath(C, t) {
  const b = C.breath; if (!b || !b.amp) return 0;
  return pyround(Math.sin(2 * Math.PI * t / (b.period || 3.6) + (b.phase || 0)) * b.amp);
}
export function baseCel(C) {
  const d = (C.faces || {}).default || {};
  return d.closed || Object.keys(C.cels)[0];
}
export function camera(P, t) {
  const [W, H] = P.size; let z = 1, cx = W / 2, cy = H / 2;
  for (const k of P.camera) if (k.t0 <= t) {
    const p = Math.min(1, (t - k.t0) / Math.max(1e-6, k.t1 - k.t0)), e = 1 - (1 - p) ** 3;
    z += (k.zoom - z) * e; cx += (k.cx - cx) * e; cy += (k.cy - cy) * e;
  }
  return [z, cx, cy];
}
export const subtitle = (P, t) => P.dialogue.find((ln) => ln.text && ln.t - 0.05 <= t && t <= ln.t + ln.dur + 0.25);

/* sound effects tied to drawings: action.sfx = {src, frames, every, gain_db, jitter_db, pitch} */
export function sfxEvents(P) {
  const r = mulberry32(99), out = [];
  for (const c of P.clips) {
    if (c.action === undefined) continue;
    const C = P.characters[c.char], A = C && C.actions[c.action];
    if (!A || !A.sfx || !A.frames || !A.frames.length) continue;
    const Sx = A.sfx, every = Math.max(1, Sx.every || 1);
    for (const [dt, idx, cyc] of M.drawingStarts(A, P.fps, c.t1 - c.t0)) {
      if ((Sx.frames || [0]).includes(idx) && cyc % every === 0) {
        const jit = (Sx.jitter_db || 0) * (r() - 1), rate = 1 + (Sx.pitch || 0) * (r() * 2 - 1);
        out.push([c.t0 + dt, c.char, Sx.src, (Sx.gain_db || 0) + jit, rate]);
      }
    }
  }
  return out.sort((a, b) => a[0] - b[0]);
}

/* fill in defaults like xsheet/project.py normalize() */
export function normalize(P) {
  const LOOK = { preset: "dusk", golden_gain: [1.05, 1.0, 0.92], dusk_gain: [0.8, 0.82, 0.96], sun_rgb: [255, 196, 130], dapple_amount: 0,
    dapple_box: [0, 0, 960, 1080], lamp_rgb: [255, 190, 120], lamp_min: 0, lamp_max: 0, lamps: [], saturation: 1, haze: 0,
    haze_rgb: [175, 182, 195], vignette: 0 };
  P.fps ??= 12; P.size ??= [1920, 1080]; P.duration ??= 10; P.light ??= { rgb: [255, 255, 255], amount: 0 };
  P.look = { ...LOOK, ...(P.look || {}) };
  P.weather = { rain: 0, rain_wind: 0.2, rain_speed: 1, splash: 0.6, rain_rgb: [210, 220, 235], rain_db: -30, ...(P.weather || {}) };
  P.subtitles = { show: true, size: 54, margin: 60, font: null, ...(P.subtitles || {}) };
  for (const k of ["props", "occluders", "clips", "dialogue", "blinks", "camera"]) P[k] ??= [];
  P.characters ??= {};
  for (const [cid, C] of Object.entries(P.characters)) {
    C.name ??= cid; C.x ??= 0; C.y ??= 0; C.scale ??= 1; C.z ??= 50; C.cels ??= {}; C.faces ??= {}; C.actions ??= {};
    C.breath ??= { period: 3.6, amp: 2, phase: 0 }; C.sub_color ??= [255, 255, 255];
  }
  /* a line can carry several recordings ("takes"); the speaker's character.take picks one */
  for (const ln of P.dialogue) { const tk = ln.takes && ln.takes[(P.characters[ln.char] || {}).take || "a"]; if (tk) Object.assign(ln, tk); }
  return P;
}

/* vertical 9:16: the window follows whoever is speaking (port of xsheet/timing.py vcam / vwindow) */
export const VERTICAL_DEFAULT = { zoom: 1.0, ease: 0.35, lead: 0.15, react: true, offset_x: 0, sub_y: 0.74, sub_size: 64 };
export const vertical = (P) => ({ ...VERTICAL_DEFAULT, ...(P.vertical || {}) });
export function vfocusEvents(P) {
  const V = vertical(P), ev = P.dialogue.filter((ln) => P.characters[ln.char]).map((ln) => [ln.t - V.lead, ln.char]);
  if (V.react) for (const c of P.clips) if (c.face !== undefined && P.characters[c.char]) ev.push([c.t0 - 0.05, c.char]);
  return ev.sort((a, b) => a[0] - b[0]);
}
export function vcam(P, t, focus) {
  const [W, H] = P.size, V = vertical(P), z = V.zoom * camera(P, t)[0], ev = vfocusEvents(P);
  if (!ev.length) return [W / 2, H / 2, z];
  let k = -1; ev.forEach(([te], i) => { if (te <= t) k = i; });
  let x, y;
  if (k < 0) [x, y] = focus(ev[0][1]);
  else {
    const [cx, cy] = focus(ev[k][1]), [px, py] = k > 0 ? focus(ev[k - 1][1]) : [cx, cy];
    const p = Math.min(1, Math.max(0, (t - ev[k][0]) / Math.max(1e-6, V.ease))), e = p * p * (3 - 2 * p);
    x = px + (cx - px) * e; y = py + (cy - py) * e;
  }
  return [x + V.offset_x, y, z];
}
export function vwindow(P, t, focus) {
  const [W, H] = P.size, [cx, cy, z] = vcam(P, t, focus), h = H / Math.max(1, z), w = h * 9 / 16;
  return [Math.min(Math.max(cx - w / 2, 0), W - w), Math.min(Math.max(cy - h / 2, 0), H - h), w, h];
}
