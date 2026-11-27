// Editor state + a tiny event bus + undo.  S.P is the project (project.json) being edited.
export const S = {
  P: null,              // project
  t: 0,                 // playhead (s)
  playing: false,
  explode: 0, orbit: { x: 0, y: 0 },
  hidden: {},           // preview-only layer visibility, key "char:id" / "prop:i" / "occ:id" / "light" / "rain" / "subs"
  sel: null,            // {type: "char"|"prop"|"occ"|"clip"|"line"|"cam", id|i}
  dirty: false, need: true, sheetDirty: true,
  files: [],            // media files in the project
  lang: localStorage.getItem("xsheet.lang") || (navigator.language.startsWith("zh") ? "zh" : "en"),
  inT: null, outT: null, loop: false,
  v0: 0, vd: null,      // timesheet view window
  aspect: localStorage.getItem("xsheet.aspect") || "16:9",   // preview + export framing
  volume: localStorage.getItem("xsheet.volume") != null ? +localStorage.getItem("xsheet.volume") : 1.0,
  muted: localStorage.getItem("xsheet.muted") === "1",
};
const bus = new EventTarget();
export const on = (name, fn) => bus.addEventListener(name, (e) => fn(e.detail));
export const emit = (name, detail) => bus.dispatchEvent(new CustomEvent(name, { detail }));

/* zh / en inline: tr("儲存", "Save") */
export const tr = (zh, en) => (S.lang === "en" ? en : zh);

const UNDO = [], REDO = [];
export const snapshot = () => JSON.stringify(S.P);
export function pushUndo(snap) { UNDO.push(snap ?? snapshot()); if (UNDO.length > 100) UNDO.shift(); REDO.length = 0; }
export function undo() { const s = UNDO.pop(); if (!s) return false; REDO.push(snapshot()); S.P = JSON.parse(s); changed({ structure: true }); return true; }
export function redo() { const s = REDO.pop(); if (!s) return false; UNDO.push(snapshot()); S.P = JSON.parse(s); changed({ structure: true }); return true; }

/* call after any edit of S.P.  structure:true = lists changed (panel / timeline rebuild) */
export function changed(opts = {}) {
  S.dirty = true; S.need = true; S.sheetDirty = true;
  emit("changed", opts);
}
export function select(sel) { S.sel = sel; S.need = true; emit("select", sel); }
export const DUR = () => S.P.duration;
export const FPS = () => S.P.fps;

/* characters / props may carry an English display name (name_en) for the English UI */
export const dname = (o) => (o ? (S.lang === "en" && o.name_en) || o.name || o.id : "");
