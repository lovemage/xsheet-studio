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
  const blinkTalk = !!((P.characters[cid] || {}).blink_auto || {}).talking;
  if ((blinkTalk || !talking) && P.blinks.some((b) => b.char === cid && b.t <= t && t < b.t + (b.frames || 2) / P.fps)) return "blink";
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
  const hosted = !!(C.host && C.host.rig && C.host.enabled !== false);
  if (!faces.default || !Object.keys(faces.default).length)
    return hosted ? { cel: "", align: "topleft", off: [0, 0], flip: false, bob: 0, breath: true, action: null, face: "default", mouth: "closed", frame: 0, clip: null, sy: squash(C, t) } : null;
  const fc = activeClip(P, cid, td, "face"), fs = (fc && faces[faceCycle(C, fc.face, t)]) || faces.default;
  const m = faceKey(P, cid, (P.lipsync || {}).rate ? t : td);
  if (hosted && !fc) {                                // layered host: the still drawing of the gesture stands in for the rig
    const gc = activeClip(P, cid, td, "gesture");
    if (gc && C.cels["gesture_" + gc.gesture]) return { cel: "gesture_" + gc.gesture, align: "topleft", off: [0, 0], flip: false, bob: 0, breath: true, action: null, face: "default", mouth: m, frame: 0, clip: gc, sy: squash(C, t) };
  }
  const cel = fs[m] || fs.closed || faces.default[m] || faces.default.closed;
  return { cel, align: "topleft", off: [0, 0], flip: false, bob: 0, breath: true, action: null, face: fc ? fc.face : "default", mouth: m, frame: 0, clip: fc, sy: squash(C, t) };
}
/* speech-accent nod (timing.py nod_events / nod) */
const NODS = new Map();
export function nodEvents(P, cid) {
  const key = cid + "|" + P.dialogue.length + "|" + P.dialogue.map((l) => l.t).join(",");
  let ev = NODS.get(key);
  if (!ev) {
    const N = P.characters[cid].nod || {}, gap = N.min_gap ?? 0.9; ev = [];
    const react = N.react_to || [], dl = N.react_delay ?? 0.35;
    for (const ln of P.dialogue) {
      if (react.includes(ln.char)) { ev.push(ln.t + dl); if ((ln.dur || 0) > 2.2) ev.push(ln.t + ln.dur * 0.6); continue; }
      if (ln.char !== cid) continue;
      let last = -1e9;
      for (const [rt, m] of [[0, "start"], ...(ln.cues || [])]) if ((m === "start" || m === "open") && rt - last >= gap) { ev.push(ln.t + rt); last = rt; }
    }
    ev.sort((a, b) => a - b); if (NODS.size > 64) NODS.clear(); NODS.set(key, ev);
  }
  return ev;
}
export function nod(P, cid, t) {
  const N = P.characters[cid].nod; if (!N || !N.amp) return 0;
  const dur = N.dur ?? 0.36;
  for (const te of nodEvents(P, cid)) {
    if (te <= t && t < te + dur) { const p = (t - te) / dur; return pyround(N.amp * Math.sin(Math.PI * p) * (1 - 0.35 * p)); }
    if (te > t) break;
  }
  return 0;
}
/* face_cycle (timing.py): a face set that loops through drawings, each with its own mouths */
export function faceCycle(C, name, t) {
  const cy = (C.face_cycle || {})[name]; if (!cy || !cy.sets || !cy.sets.length) return name;
  const k = Math.floor(t * (cy.rate ?? 30) / Math.max(1, cy.hold ?? 4));
  return cy.sets[k % cy.sets.length];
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

export const isVideoBg = (P) => !!(P.background && typeof P.background === "object" && P.background.type === "video");
const PLATE_LOOK = { preset: "plate", golden_gain: [1, 1, 1], dusk_gain: [1, 1, 1] };

/* vlog mode: same test as render.is_vlog -> layers from the server, track on characters */
export function isVlog(P) {
  if (isVideoBg(P) || (P.masks || []).length || (P.texts || []).length || (P.track && P.track.src)) return true;
  const R = P.relight || {};
  if ((R.mode && R.mode !== "off") || R.light_wrap || R.rim_light || R.dapple || R.grain_match) return true;
  return Object.values(P.characters || {}).some((C) => (C.shadow && C.shadow.enabled) || C.track_bind)
    || (P.props || []).some((p) => p.track_bind) || (P.occluders || []).some((o) => o.track_bind);
}

/* camera track (port of xsheet/track.py Track.params / compose / decompose) */
export function trackCompose([dx, dy, s, rot], c) {
  const r = rot * Math.PI / 180, a = s * Math.cos(r), b = s * Math.sin(r), [cx, cy] = c;
  return [a, -b, cx + dx - (a * cx - b * cy), b, a, cy + dy - (b * cx + a * cy)];   // [m00 m01 m02 m10 m11 m12]
}
function mul(A, B) {   // 2x3 * 2x3 (affine)
  return [A[0] * B[0] + A[1] * B[3], A[0] * B[1] + A[1] * B[4], A[0] * B[2] + A[1] * B[5] + A[2],
          A[3] * B[0] + A[4] * B[3], A[3] * B[1] + A[4] * B[4], A[3] * B[2] + A[4] * B[5] + A[5]];
}
function inv(A) {
  const d = A[0] * A[4] - A[1] * A[3];
  return [A[4] / d, -A[1] / d, (A[1] * A[5] - A[4] * A[2]) / d, -A[3] / d, A[0] / d, (A[3] * A[2] - A[0] * A[5]) / d];
}
function decompose(M, [cx, cy]) {
  const s = Math.hypot(M[0], M[3]), r = Math.atan2(M[3], M[0]) * 180 / Math.PI;
  return [M[0] * cx + M[1] * cy + M[2] - cx, M[3] * cx + M[4] * cy + M[5] - cy, s, r];
}
function gaussSmooth(v, sigma) {
  if (sigma <= 0 || v.length < 3) return v.slice();
  const r = Math.ceil(sigma * 3), k = []; let sum = 0;
  for (let i = -r; i <= r; i++) { const w = Math.exp(-0.5 * (i / sigma) ** 2); k.push(w); sum += w; }
  return v.map((_, i) => { let a = 0; for (let j = -r; j <= r; j++) a += v[clamp(i + j, 0, v.length - 1)] * k[j + r]; return a / sum; });
}
/* -> 2x3 matrix [a b c d e f] (x' = a x + b y + c, y' = d x + e y + f) or null; idx = plate frame index */
export function trackMatrix(P, TR, bind, idx, refIdx) {
  const T = P.track; if (!TR || !T || T.enabled === false || !bind) return null;
  const n = TR.frames.length, c = [TR.size[0] / 2, TR.size[1] / 2], at = (i) => TR.frames[clamp(i, 0, n - 1)], st = T.strength ?? 1;
  let p;
  if (bind === "shake") {
    if (!TR._slow || TR._slowSig !== (T.shake_sigma ?? 0.12)) { TR._slowSig = T.shake_sigma ?? 0.12; const sig = (T.shake_sigma ?? TR.shake_sigma ?? 0.12) * TR.fps; const cols = [0, 1, 2, 3].map((j) => gaussSmooth(TR.frames.map((f) => f[j]), sig)); TR._slow = TR.frames.map((_, i) => cols.map((col) => col[i])); }
    p = decompose(mul(trackCompose(at(idx), c), inv(trackCompose(TR._slow[clamp(idx, 0, n - 1)], c))), c);
    p = [p[0] * st, p[1] * st, p[2] ** st, p[3] * st];
  } else {
    const k = st * (bind === true ? 1 : +bind);
    p = decompose(mul(trackCompose(at(idx), c), inv(trackCompose(at(refIdx), c))), c);
    p = [p[0] * k, p[1] * k, p[2] ** k, p[3] * k];
  }
  return trackCompose(p, c);
}

/* fill in defaults like xsheet/project.py normalize() */
export function normalize(P) {
  const LOOK = { preset: "dusk", golden_gain: [1.05, 1.0, 0.92], dusk_gain: [0.8, 0.82, 0.96], sun_rgb: [255, 196, 130], dapple_amount: 0,
    dapple_box: [0, 0, 960, 1080], lamp_rgb: [255, 190, 120], lamp_min: 0, lamp_max: 0, lamps: [], saturation: 1, haze: 0,
    haze_rgb: [175, 182, 195], vignette: 0 };
  P.fps ??= 12; P.size ??= [1920, 1080]; P.duration ??= 10; P.light ??= { rgb: [255, 255, 255], amount: 0 };
  const video = isVideoBg(P);
  if (video) { P.background.in ??= 0; P.background.rate ??= 1; P.background.audio_gain_db ??= null; }
  let look = P.look || {};
  const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
  if (video && (look.preset ?? "dusk") === "dusk" && same(look.golden_gain ?? LOOK.golden_gain, LOOK.golden_gain) && same(look.dusk_gain ?? LOOK.dusk_gain, LOOK.dusk_gain))
    look = { ...look, ...PLATE_LOOK };        // untouched default drift: keep the plate as shot (project.py)
  P.look = { ...LOOK, ...(video ? PLATE_LOOK : {}), ...look };
  P.weather = { rain: 0, rain_wind: 0.2, rain_speed: 1, splash: 0.6, rain_rgb: [210, 220, 235], rain_db: -30, ...(P.weather || {}) };
  P.subtitles = { show: true, size: 54, margin: 60, font: null, ...(P.subtitles || {}) };
  for (const k of ["props", "occluders", "clips", "dialogue", "blinks", "camera", "masks", "texts"]) P[k] ??= [];
  if (P.track) P.track = { enabled: true, strength: 1, ref: 0, ...P.track };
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
