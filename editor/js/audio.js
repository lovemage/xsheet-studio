// Preview audio with Web Audio: each voice line is scheduled at its own time (so dragging a line on the
// timesheet is heard immediately), plus drawing-tied sound effects (panned) and a rain bed.
import { S } from "./state.js";
import { url, sprite } from "./assets.js";
import * as T from "./timing.js";

let AC = null, MASTER = null;
const BUF = new Map();          // rel -> AudioBuffer | Promise | null
let live = [];
export const ctx = () => (AC ||= new AudioContext());
function master() {
  const ac = ctx();
  if (!MASTER) {
    MASTER = ac.createGain();
    MASTER.gain.value = S.muted ? 0 : S.volume;
    MASTER.connect(ac.destination);
  }
  return MASTER;
}
export function setMasterVolume(vol, muted) {
  if (!MASTER || !AC) return;
  const target = muted ? 0 : Math.max(0, Math.min(1, vol));
  MASTER.gain.setTargetAtTime(target, AC.currentTime, 0.015);
}

export function buffer(rel) {
  if (!rel) return null;
  const b = BUF.get(rel);
  if (b && !b.then) return b;
  if (b === undefined) BUF.set(rel, fetch(url(rel)).then((r) => r.arrayBuffer()).then((a) => ctx().decodeAudioData(a))
    .then((d) => { BUF.set(rel, d); S.sheetDirty = true; S.need = true; return d; }, () => BUF.set(rel, null)));
  return null;
}
export const bufferAsync = (rel) => { buffer(rel); const b = BUF.get(rel); return Promise.resolve(b); };
export function forgetAudio(rel) { BUF.delete(rel); }
/* every audio file a project needs (voice lines + sound effects) */
export function audioRels(P) {
  const out = P.dialogue.map((ln) => ln.audio).filter(Boolean);
  for (const C of Object.values(P.characters)) for (const A of Object.values(C.actions)) if (A.sfx && A.sfx.src) out.push(A.sfx.src);
  return [...new Set(out)];
}
export const audioMissing = (P) => audioRels(P).filter((r) => !buffer(r));
/* wait until all of them are decoded (missing files resolve to null instead of hanging) */
export const loadAudioFor = (P, onEach) => Promise.all(audioMissing(P).map((r) => bufferAsync(r).catch(() => null).finally(() => onEach && onEach())));
export function preload() {
  for (const ln of S.P.dialogue) buffer(ln.audio);
  for (const C of Object.values(S.P.characters)) for (const A of Object.values(C.actions)) if (A.sfx) buffer(A.sfx.src);
}

function charX(cid, t) {
  const C = S.P.characters[cid], st = T.charState(S.P, cid, t, T.drawClock(S.P, t));
  const sp = sprite(C.cels[T.baseCel(C)]); const w = sp && !sp.missing ? sp.w * C.scale : 0;
  return C.x + (st ? st.off[0] : 0) + w / 2;
}

/* start everything from playhead t0; returns a clock () => current time */
export function startAudio(t0, withVoice) {
  stopAudio();
  const ac = ctx(); ac.resume();
  const out = master();
  out.gain.setValueAtTime(S.muted ? 0 : S.volume, ac.currentTime);
  const now = ac.currentTime + 0.06, P = S.P;
  if (withVoice) {
    for (const ln of P.dialogue) {
      const b = buffer(ln.audio); if (!b || ln.t + b.duration <= t0) continue;
      const src = ac.createBufferSource(), g = ac.createGain(); src.buffer = b; g.gain.value = 10 ** ((ln.gain_db || 0) / 20);
      src.connect(g).connect(out); src.start(now + Math.max(0, ln.t - t0), Math.max(0, t0 - ln.t)); live.push(src);
    }
    const W = P.size[0];
    for (const [te, cid, rel, gdb, rate] of T.sfxEvents(P)) {
      if (te < t0 - 0.01 || te > P.duration) continue;
      const b = buffer(rel); if (!b) continue;
      const x = charX(cid, te); if (!(x > -150 && x < W + 150)) continue;
      const src = ac.createBufferSource(), g = ac.createGain(), pan = ac.createStereoPanner();
      src.buffer = b; src.playbackRate.value = rate; g.gain.value = 10 ** (gdb / 20); pan.pan.value = Math.max(-1, Math.min(1, x / W * 2 - 1));
      src.connect(g).connect(pan).connect(out); src.start(now + te - t0); live.push(src);
    }
    const WX = P.weather;
    if (WX.rain > 0) {
      const n = ac.sampleRate * 2, nb = ac.createBuffer(2, n, ac.sampleRate);
      for (let ch = 0; ch < 2; ch++) { const d = nb.getChannelData(ch); for (let i = 0; i < n; i++) d[i] = Math.random() * 2 - 1; }
      const src = ac.createBufferSource(), lp = ac.createBiquadFilter(), g = ac.createGain();
      src.buffer = nb; src.loop = true; lp.type = "lowpass"; lp.frequency.value = 2400;
      g.gain.value = 10 ** ((WX.rain_db + 8 * (WX.rain - 0.5)) / 20) * 0.5;
      src.connect(lp).connect(g).connect(out); src.start(now); live.push(src);
    }
  }
  return () => t0 + Math.max(0, ac.currentTime - now);
}
export function stopAudio() { for (const s of live) { try { s.stop(); } catch (e) {} } live = []; }

/* waveform of all voice lines placed on the timeline, for the timesheet */
let PK = { key: "", arr: null };
export function peaks(v0, d, n) {
  const P = S.P, ready = P.dialogue.filter((l) => buffer(l.audio)).length;
  const key = [v0.toFixed(3), d.toFixed(3), n, ready, P.dialogue.map((l) => l.audio + "@" + l.t).join()].join("|");
  if (PK.key === key) return PK.arr;
  const out = new Float32Array(n);
  for (const ln of P.dialogue) {
    const b = buffer(ln.audio); if (!b) continue;
    const a = b.getChannelData(0), sr = b.sampleRate;
    const i0 = Math.max(0, Math.floor((ln.t - v0) / d * n)), i1 = Math.min(n, Math.ceil((ln.t + b.duration - v0) / d * n));
    for (let i = i0; i < i1; i++) {
      const s0 = Math.max(0, Math.floor((v0 + d * i / n - ln.t) * sr)), s1 = Math.min(a.length, Math.floor((v0 + d * (i + 1) / n - ln.t) * sr));
      let m = 0; const stp = Math.max(1, (s1 - s0) >> 7); for (let j = s0; j < s1; j += stp) { const v = Math.abs(a[j]); if (v > m) m = v; }
      if (m > out[i]) out[i] = m;
    }
  }
  PK = { key, arr: out }; return out;
}
