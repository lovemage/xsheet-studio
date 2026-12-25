// Right-hand panel: Scene / Inspector / Look / Camera / Assets tabs.
import { S, tr, changed, pushUndo, snapshot, select, emit, on, dname } from "./state.js";
import { $, el, clamp, rgbHex, hexRgb, slug, stem, deep, merge } from "./util.js";
import { sprite, spriteAsync, url, forget } from "./assets.js";
import { items, setExplode, stageSize, setExact } from "./stage.js";
import { charColor } from "./timeline.js";
import { forgetAudio, preload, audioMissing, loadAudioFor } from "./audio.js";
import * as T from "./timing.js";
import { EASES } from "./motion.js";

let TAB = "scene", SYNC = [];
const EASE_OPTS = () => Object.keys(EASES).map((k) => [k, {
  linear: tr("linear 等速（走路循環）", "linear (walk cycles)"), out: tr("out 快出慢停（滑進定位）", "out (arrive & settle)"),
  in: tr("in 慢起快走（離開）", "in (leave)"), inOut: tr("inOut 慢入慢出", "inOut (slow in & out)"),
  inExpo: tr("inExpo 蓄力後衝出", "inExpo (zip away)"), outExpo: tr("outExpo 衝進急煞", "outExpo (dash in, brake)"),
  outBack: tr("outBack 超出再回（約 10%）", "outBack (overshoot ~10%)"), outBackSoft: tr("outBackSoft 輕回彈（約 6%）", "outBackSoft (overshoot ~6%)"),
}[k] || k]);
const TABS = () => [["scene", tr("場景", "Scene")], ["inspect", tr("物件", "Inspector")], ["look", tr("光線", "Light")], ["camera", tr("鏡頭", "Camera")]];

export function showTab(id) { if (!["scene", "inspect", "look", "camera"].includes(id)) id = "scene"; TAB = id; buildPanel(); }
export function syncPanel() { for (const f of SYNC) f(); }
on("select", (sel) => { if (sel && ["char", "prop", "occ", "clip", "line", "cam"].includes(sel.type)) TAB = "inspect"; buildPanel(); });
on("selectionEdited", () => syncPanel());
on("changed", (o) => { if (o.structure) buildPanel(); else syncPanel(); });

// ------------------------------------------------------------------ controls (each keeps undo + live sync)
function edits(apply) { let before = null; return { input: (v) => { if (before == null) before = snapshot(); apply(v); changed({ live: true }); }, commit: () => { if (before != null && before !== snapshot()) pushUndo(before); before = null; } }; }
function slider(p, label, get, set, min, max, step, fmt) {
  const r = el("input", { type: "range", min, max, step }), v = el("span.val");
  const f = fmt || ((x) => (step < 1 ? (+x).toFixed(step < 0.01 ? 3 : 2) : Math.round(x)));
  const e = edits((x) => { set(x); v.textContent = f(x); });
  r.addEventListener("input", () => e.input(+r.value)); r.addEventListener("change", e.commit);
  const sync = () => { const x = get(); if (x == null) return; r.value = x; v.textContent = f(x); }; SYNC.push(sync); sync();
  p.append(el("div.row", {}, el("label", { text: label }), r, v)); return r;
}
function color(p, label, get, set) {
  const c = el("input", { type: "color" }), e = edits((h) => set(hexRgb(h)));
  c.addEventListener("input", () => e.input(c.value)); c.addEventListener("change", e.commit);
  const sync = () => (c.value = rgbHex(get())); SYNC.push(sync); sync();
  p.append(el("div.row", {}, el("label", { text: label }), c, el("span"))); return c;
}
function field(p, label, get, set, type = "text", attrs = {}) {
  const i = el("input", { type, ...attrs }); let before = null;
  i.addEventListener("focus", () => (before = snapshot()));
  i.addEventListener("input", () => { set(type === "number" ? (i.value === "" ? null : +i.value) : i.value); changed({ live: true }); });
  i.addEventListener("change", () => { if (before != null && before !== snapshot()) pushUndo(before); before = null; S.sheetDirty = true; S.need = true; });
  const sync = () => { if (document.activeElement !== i) { const v = get(); i.value = v == null ? "" : type === "number" ? +(+v).toFixed(4) : v; } }; SYNC.push(sync); sync();
  p.append(el("div.row", {}, el("label", { text: label }), i, el("span"))); return i;
}
function choose(p, label, options, get, set, structure) {
  const s = el("select", {}, options.map(([v, t]) => el("option", { value: v, text: t })));
  s.addEventListener("change", () => { pushUndo(); set(s.value); changed({ structure: !!structure }); });
  const sync = () => (s.value = get() ?? ""); SYNC.push(sync); sync();
  p.append(el("div.row", {}, el("label", { text: label }), s, el("span"))); return s;
}
function check(p, label, get, set, structure) {
  const c = el("input", { type: "checkbox" });
  c.addEventListener("change", () => { pushUndo(); set(c.checked); changed({ structure: !!structure }); });
  const sync = () => (c.checked = !!get()); SYNC.push(sync); sync();
  p.append(el("label.chkrow", {}, c, " " + label)); return c;
}
const note = (p, text) => p.append(el("div.note", { text }));
const btns = (p, ...b) => p.append(el("div.btns", {}, ...b));
const button = (text, onclick, cls = "") => el("button" + cls, { text, onclick });
function sec(p, title, closed) {
  const s = el("div.sec" + (closed ? ".closed" : "")), b = el("div.body");
  s.append(el("h3", { text: title, onclick: () => s.classList.toggle("closed") }), b); p.append(s); return b;
}
const sub = (p, text) => p.append(el("div.subh", { text }));

// ------------------------------------------------------------------ uploads
export async function upload(file, rel, overwrite = false) {
  let path = rel;
  for (let n = 1; n < 50; n++) {
    const r = await fetch(`/api/upload?path=${encodeURIComponent(path)}${overwrite ? "&overwrite=1" : ""}`, { method: "POST", body: file });
    const j = await r.json().catch(() => ({}));
    if (r.ok) { forget(path); forgetAudio(path); await refreshFiles(); return j.path; }
    if (r.status !== 409) throw new Error(j.error || r.status);
    path = rel.replace(/(\.[^.]+)$/, `_${n + 1}$1`);
  }
  throw new Error("name clash");
}
export async function refreshFiles() { S.files = await fetch("/api/files?dir=.").then((r) => r.json()).catch(() => []); }
const filesIn = (dir, exts = /\.(png|jpe?g|webp)$/i) => S.files.filter((f) => f.startsWith(dir) && exts.test(f));
function pickFiles(accept, multiple = true) {
  return new Promise((ok) => { const i = el("input", { type: "file", accept, multiple }); i.onchange = () => ok([...i.files]); i.click(); });
}

// ------------------------------------------------------------------ build
export function buildPanel() {
  const P = S.P, root = $("#panel"); if (!P) return;
  SYNC = []; const keep = root.scrollTop; root.innerHTML = "";
  const inner = el("div.panel-inner"); root.append(inner);
  inner.append(el("div.tabs", {}, TABS().map(([id, t]) => el("button" + (id === TAB ? ".on" : ""), { text: t, "data-testid": "tab-" + id, onclick: () => showTab(id) }))));
  const body = el("div.tabbody"); inner.append(body);
  ({ scene, inspect, look, camera: cameraTab }[TAB] || scene)(body, P);
  root.scrollTop = keep;
}

// ------------------------------------------------------------------ Scene
export async function loadVariants() { S.variantsDoc = await fetch("/api/variants").then((r) => r.json()).catch(() => ({ slots: [] })); }
const nm = (o) => (o && typeof o === "object" ? (S.lang === "en" ? o.en : o.zh) || o.zh || o.en : o);
/* load + clean every image of the new version BEFORE switching, so nothing pops in half-loaded */
async function applyVariant(slot, opt) {
  // an option can bring defaults for other slots (each script has its own weather, flag, looks…)
  const V = S.variantsDoc, steps = [[slot, opt]];
  for (const [ds, dop] of Object.entries(opt.defaults || {})) {
    const sl = V.slots.find((x) => x.id === ds), o = sl && sl.options.find((x) => x.id === dop);
    if (o && !o.missing) steps.push([sl, o]);
  }
  const next = JSON.parse(snapshot()); for (const [, o] of steps) merge(next, o.patch || {});
  const rels = [...Object.values(next.characters).flatMap((C) => Object.values(C.cels)), ...next.props.map((p) => p.src)];
  const todo = rels.filter((r) => !sprite(r)); let n = 0;
  if (todo.length) $("#status").textContent = tr(`載入模板圖片… 0/${todo.length}`, `Loading template images… 0/${todo.length}`);
  await Promise.all(todo.map((r) => spriteAsync(r).finally(() => ($("#status").textContent = tr(`載入模板圖片… ${++n}/${todo.length}`, `Loading template images… ${n}/${todo.length}`)))));
  const aud = audioMissing(next); let m = 0;          // the new script's voice lines, so playback can switch over seamlessly
  if (aud.length) await loadAudioFor(next, () => ($("#status").textContent = tr(`載入模板聲音… ${++m}/${aud.length}`, `Loading template audio… ${m}/${aud.length}`)));
  pushUndo(); for (const [sl, o] of steps) { merge(S.P, o.patch || {}); (S.P.variants ||= {})[sl.id] = o.id; }
  T.normalize(S.P); preload(); changed({ structure: true });
  $("#status").textContent = tr("已套用模板：", "Template applied: ") + nm(slot.name) + " → " + nm(opt.name) +
    (steps.length > 1 ? tr("（含預設：", " (with defaults: ") + steps.slice(1).map(([sl, o]) => nm(o.name)).join("、") + tr("）", ")") : "");
}
export async function applyVariantById(slotId, optId) {
  const V = S.variantsDoc;
  const slot = V && V.slots.find((x) => x.id === slotId);
  const opt = slot && slot.options.find((x) => x.id === optId);
  if (!slot || !opt || opt.missing > 0) return false;
  await applyVariant(slot, opt);
  return true;
}
function scene(b, P) {
  const V = S.variantsDoc;
  let s;
  if (V && V.slots.length) {
    s = sec(b, tr("模板（一鍵換版本，可以混搭）", "Templates (one-click versions, mix and match)"));
    for (const slot of V.slots) {
      s.append(el("div.subh", { text: nm(slot.name) }));
      const row = el("div.presets" + (slot.options.some((o) => (nm(o.name) || "").length > 6) ? ".wide" : "")); s.append(row);
      for (const o of slot.options) {
        const cur = (P.variants || {})[slot.id] === o.id;
        row.append(el("button" + (cur ? ".on" : ""), { text: nm(o.name), disabled: o.missing > 0, "data-testid": `variant-${slot.id}-${o.id}`,
          title: o.missing ? tr(`還缺 ${o.missing} 個檔案`, `${o.missing} files missing`) : [nm(o.name), nm(o.desc)].filter(Boolean).join(" — "), onclick: () => applyVariant(slot, o) }));
      }
    }
    note(s, tr("選劇本會一起帶入它的預設組合（天氣、旗子、造型、動物、背景…），之後每一項都還能自己換。模板只是把一組設定套進專案；按「儲存」才會寫進 project.json。", "A template just merges a set of values (images, names, light…) into the project; you can still fine-tune afterwards, and Save writes it to project.json."));
  }
  s = sec(b, tr("圖層（前 → 後）", "Layers (front → back)"));
  const ul = el("ul.layers"); s.append(ul);
  const code = [["subs", tr("字幕", "Subtitles")], ["light", tr("光線（程式）", "Light (code)")], ["rain", tr("天氣（雨）", "Weather (rain)")]];
  for (const [k, n] of code) ul.append(layerRow(k, n, tr("程式", "code")));
  const its = items().reverse();
  its.forEach((e, idx) => {
    const kind = { char: tr("角色", "character"), prop: tr("道具", "prop"), occ: tr("遮擋", "occluder"), text: tr("文字", "text"), mask: tr("實拍遮罩", "plate mask") }[e.kind];
    const li = layerRow(e.key, e.name, kind, () => { if (e.kind === "text" || e.kind === "mask") return;
      select(e.kind === "char" ? { type: "char", id: e.id } : e.kind === "prop" ? { type: "prop", id: e.id } : { type: "occ", id: e.id }); });
    const isSel = S.sel && ((S.sel.type === "char" && e.kind === "char" && S.sel.id === e.id) || (S.sel.type === "prop" && e.kind === "prop" && S.sel.id === e.id) || (S.sel.type === "occ" && e.kind === "occ" && S.sel.id === e.id));
    if (isSel) li.classList.add("sel");
    li.append(el("span.zb", {}, button("↑", (ev) => { ev.stopPropagation(); reorder(its, idx, -1); }), button("↓", (ev) => { ev.stopPropagation(); reorder(its, idx, 1); })));
    ul.append(li);
  });
  for (const [cid, C] of Object.entries(P.characters)) if (C.shadow && C.shadow.enabled)
    ul.append(layerRow("shadow:" + cid, tr("影子 · ", "Shadow · ") + dname(C), tr("程式", "code")));
  ul.append(layerRow("bg", T.isVideoBg(P) ? tr("實拍原片（影片）", "Live-action plate (video)") : tr("背景（美術）", "Background (art)"), T.isVideoBg(P) ? tr("影片", "video") : tr("靜態", "still")));
  slider(s, tr("分解檢視", "Explode"), () => S.explode, (x) => setExplode(x), 0, 1, 0.01);
  note(s, tr("0 是成片；往右拉展開成 3D 拆層，展開後拖曳畫面可旋轉。眼睛只影響預覽。", "0 is the final picture; drag right to fan the layers out in 3D (drag the stage to orbit). Eyes only affect the preview."));
  btns(s, button(tr("重設視角", "Reset view"), () => { S.orbit = { x: 0, y: 0 }; S.need = true; }));

  if (T.isVlog(P)) vlogSection(b, P);
  if (!T.isVideoBg(P)) {
    s = sec(b, tr("背景（進階）", "Background (advanced)"), true);
    const bgs = filesIn("assets/bg/");
    choose(s, tr("背景圖", "Image"), [["", tr("（無）", "(none)")], ...bgs.map((f) => [f, stem(f)])], () => P.background || "", (v) => (P.background = v || null));
  }

  s = sec(b, tr("遮擋（進階）", "Occluders (advanced)"), true);
  note(s, tr("例如櫃檯、桌子：選取後可在畫面上拖曳頂點。", "E.g. a counter or table. Select one to drag its points on the stage."));
  for (const o of P.occluders) s.append(el("div.item" + (S.sel && S.sel.type === "occ" && S.sel.id === o.id ? ".sel" : ""), { text: `▭ ${o.name || o.id}  z=${o.z}`, onclick: () => select({ type: "occ", id: o.id }) }));

  s = sec(b, tr("專案資訊（建議由 Agent 管理）", "Project (Agent-managed)"), true);
  field(s, tr("標題", "Title"), () => P.title, (v) => (P.title = v));
  field(s, tr("片長（秒）", "Length (s)"), () => P.duration, (v) => (P.duration = Math.max(1, v || 1)), "number", { step: 0.1, min: 1 });
  note(s, `${P.size[0]}×${P.size[1]} · ${P.fps} ${tr("張/秒作畫", "drawings/s")}`);
}
/* live-action (vlog) mode: plate, camera track, light matching, per-character binding */
function vlogSection(b, P) {
  const s = sec(b, tr("實拍模式（Vlog 虛實融合）", "Live-action mode (vlog)"));
  const bg = P.background;
  if (T.isVideoBg(P)) {
    note(s, `🎬 ${bg.src}  ·  in ${bg.in ?? 0}s  ·  ×${bg.rate ?? 1}`);
    slider(s, tr("實拍環境音 dB（≤ -60 靜音）", "Plate sound dB (≤ -60 mute)"), () => bg.audio_gain_db ?? -60, (v) => (bg.audio_gain_db = v <= -60 ? null : v), -60, 0, 1);
  }
  if (P.track) {
    check(s, tr("鏡頭追蹤（關掉 = 漂浮對照版）", "Camera track (off = floating comparison)"), () => P.track.enabled !== false, (v) => (P.track.enabled = v));
    slider(s, tr("追蹤強度", "Track strength"), () => P.track.strength ?? 1, (v) => (P.track.strength = v), 0, 1, 0.01);
  }
  btns(s, button(tr("計算鏡頭追蹤", "Run camera tracking"), async (ev) => {
    const bt = ev.target; bt.disabled = true; bt.textContent = tr("追蹤中…", "Tracking…");
    try {
      const j = await fetch("/api/track", { method: "POST" }).then((r) => r.json());
      if (j.ok) { const P2 = await fetch("/api/project").then((r) => r.json()); if (P2.track) S.P.track = { ...(S.P.track || {}), src: P2.track.src }; changed({ structure: true }); }
      bt.textContent = j.ok ? tr(`完成：${j.frames} 格，最少 ${j.min_inliers} 個特徵點`, `done: ${j.frames} frames, min ${j.min_inliers} points`) : (j.error || "error");
    } finally { bt.disabled = false; }
  }), button(S.exact ? tr("✔ 精確預覽（Python）", "✔ Exact preview (Python)") : tr("精確預覽（Python）", "Exact preview (Python)"), () => { setExact(!S.exact); buildPanel(); }));
  note(s, tr("文字、實拍遮罩、影子由 Python 即時算圖（和匯出一樣）；角色在這裡畫並跟著鏡頭追蹤走。精確預覽 = 整格改用 Python 合成（含環境光、Light Wrap、輪廓光）。",
    "Text, plate masks and shadows are rendered by Python (same as the export); characters are drawn here and follow the track. Exact preview = the whole frame from Python (incl. relight, light wrap, rim)."));
  P.relight ??= { mode: "off" };
  const R = P.relight;
  check(s, tr("自動環境光匹配", "Auto plate relight"), () => R.mode === "auto_plate", (v) => (R.mode = v ? "auto_plate" : "off"));
  slider(s, tr("環境光強度", "Relight strength"), () => R.strength ?? 0.42, (v) => (R.strength = v), 0, 1, 0.01);
  slider(s, tr("Light Wrap 邊緣滲光", "Light wrap"), () => (R.light_wrap || {}).amount ?? 0, (v) => (R.light_wrap = { radius: 5, ...(R.light_wrap || {}), amount: v }), 0, 1, 0.01);
  slider(s, tr("輪廓光", "Rim light"), () => (R.rim_light || {}).amount ?? 0, (v) => (R.rim_light = { side: "left", rgb: [255, 232, 190], width: 4, ...(R.rim_light || {}), amount: v }), 0, 1, 0.01);
  for (const [cid, C] of Object.entries(P.characters)) {
    s.append(el("div.subh", { text: dname(C) }));
    choose(s, tr("跟隨鏡頭", "Follow camera"), [["", tr("不跟隨", "no")], ["true", tr("鎖在世界上", "locked to the world")], ["shake", tr("只跟手持晃動", "handheld shake only")]],
      () => (C.track_bind === true ? "true" : C.track_bind || ""), (v) => (C.track_bind = v === "true" ? true : v || false));
    check(s, tr("腳底陰影＋地面投影", "Contact + cast shadow"), () => !!(C.shadow && C.shadow.enabled), (v) => (C.shadow = { contact_alpha: 0.6, cast_alpha: 0.35, angle_deg: 35, scale_y: 0.26, blur: 10, ...(C.shadow || {}), enabled: v }));
  }
}
function layerRow(key, name, kind, onclick) {
  const li = el("li", { onclick }), eye = el("span.eye", { text: "👁", title: tr("只影響預覽", "preview only"), onclick: (ev) => { ev.stopPropagation(); S.hidden[key] = !S.hidden[key]; li.classList.toggle("off", !!S.hidden[key]); S.need = true; } });
  if (S.hidden[key]) li.classList.add("off");
  li.append(eye, el("span.nm", { text: name }), el("span.kind", { text: kind })); return li;
}
function reorder(its, idx, dir) {   // its is front -> back
  const j = idx + dir; if (j < 0 || j >= its.length) return;
  pushUndo(); const arr = [...its]; [arr[idx], arr[j]] = [arr[j], arr[idx]];
  arr.reverse().forEach((e, k) => { const z = (k + 1) * 10;
    if (e.kind === "char") S.P.characters[e.id].z = z; else if (e.kind === "prop") S.P.props[e.i].z = z;
    else if (e.kind === "text") S.P.texts.find((o) => o.id === e.id).z = z; else if (e.kind === "mask") S.P.masks.find((o) => o.id === e.id).z = z;
    else S.P.occluders.find((o) => o.id === e.id).z = z; });
  changed({ structure: true });
}

// ------------------------------------------------------------------ Inspector
function inspect(b, P) {
  const sel = S.sel;
  if (!sel) { note(b, tr("點畫面上的角色／道具，或時間表上的片段／台詞／鏡頭，就會在這裡顯示它的設定。", "Click a character or prop on the stage, or a clip / line / camera move on the timesheet, to edit it here.")); return; }
  if (sel.type === "char" && P.characters[sel.id]) return inspectChar(b, P, sel.id);
  if (sel.type === "prop") { const i = P.props.findIndex((p) => p.id === sel.id); if (i >= 0) return inspectProp(b, P, i); }
  if (sel.type === "occ") { const o = P.occluders.find((x) => x.id === sel.id); if (o) return inspectOcc(b, P, o); }
  if (sel.type === "clip" && P.clips[sel.i]) return inspectClip(b, P, sel.i);
  if (sel.type === "line" && P.dialogue[sel.i]) return inspectLine(b, P, sel.i);
  if (sel.type === "cam" && P.camera[sel.i]) return inspectCam(b, P, sel.i);
  note(b, tr("（選取的東西已不存在）", "(selection no longer exists)"));
}
function scaleAround(C, x) {
  const sp = sprite(C.cels[T.baseCel(C)]);
  if (sp && !sp.missing) { const fx = C.x + sp.ax * C.scale, fy = C.y + sp.ay * C.scale; C.x = Math.round(fx - sp.ax * x); C.y = Math.round(fy - sp.ay * x); }
  C.scale = x;
}
function inspectChar(b, P, cid) {
  const C = P.characters[cid], celNames = Object.keys(C.cels), opts = [["", "—"], ...celNames.map((n) => [n, n])];
  let s = sec(b, `${tr("角色", "Character")}：${dname(C)}`);
  s.firstChild && s.parentElement.querySelector("h3").style.setProperty("color", charColor(cid));
  slider(s, tr("大小", "Scale"), () => C.scale, (x) => scaleAround(C, x), 0.05, 2, 0.005);
  slider(s, "X", () => C.x, (x) => (C.x = x), -stageSize()[0], stageSize()[0] * 1.5, 1);
  slider(s, "Y", () => C.y, (x) => (C.y = x), -stageSize()[1], stageSize()[1] * 1.2, 1);
  slider(s, tr("前後 z", "Depth z"), () => C.z, (x) => (C.z = x), 0, 200, 1);
  note(s, tr("可直接拖曳畫面上的角色調整位置，或在下方時間表調整動作片段。", "Drag the character on stage to reposition, or adjust action clips on the timeline."));

  s = sec(b, tr("進階設定（建議由 Agent 調整）", "Advanced (Agent-managed)"), true);
  field(s, tr("名稱", "Name"), () => C.name, (v) => (C.name = v));
  field(s, tr("英文名稱", "English name"), () => C.name_en || "", (v) => (C.name_en = v || undefined));
  slider(s, tr("呼吸幅度", "Breath px"), () => C.breath.amp, (x) => (C.breath.amp = x), 0, 8, 1);
  slider(s, tr("呼吸週期", "Breath period"), () => C.breath.period, (x) => (C.breath.period = x), 1, 8, 0.1, (x) => (+x).toFixed(1) + "s");
  check(s, tr("下半身被裁切（站在櫃檯後）", "Crop below a line (stands behind something)"), () => C.clip_y != null, (v) => (C.clip_y = v ? Math.round(stageSize()[1] * 0.9) : null), true);
  if (C.clip_y != null) slider(s, tr("裁切線 Y", "Crop line Y"), () => C.clip_y, (x) => (C.clip_y = x), 0, stageSize()[1], 1);
  field(s, tr("出場（秒）", "Appears at (s)"), () => (C.show ? C.show[0] : null), (v) => (C.show = v == null ? null : [v, C.show ? C.show[1] : null]), "number", { step: 0.1 });
  color(s, tr("字幕顏色", "Subtitle colour"), () => C.sub_color, (v) => (C.sub_color = v));

  s = sec(b, tr("表情組（進階）", "Face sets (advanced)"), true);
  note(s, tr("default 是平常的臉：台詞會自動切換 閉/半開/全開，沒說話時眨眼。其他表情組可以在時間表上用「☺ 片段」切換。", "'default' is the normal face: lines switch closed / half / open automatically, blinks happen when silent. Other sets are switched in with ☺ clips on the timesheet."));
  for (const [fname, F] of Object.entries(C.faces)) {
    const box = el("div.card"); s.append(box);
    box.append(el("div.ch", {}, el("b", { text: "☺ " + fname }), fname !== "default" ? button("✕", () => { pushUndo(); delete C.faces[fname]; changed({ structure: true }); }, ".mini") : ""));
    for (const m of ["closed", "half", "open", "blink"]) choose(box, { closed: tr("閉嘴", "closed"), half: tr("半開", "half"), open: tr("全開", "open"), blink: tr("眨眼", "blink") }[m], opts, () => F[m] || "", (v) => { if (v) F[m] = v; else delete F[m]; });
  }
  btns(s, button(tr("＋ 表情組", "+ Face set"), () => { const n = prompt(tr("表情組名稱（例如 smile、angry）", "Face set name (e.g. smile, angry)"), Object.keys(C.faces).length ? "smile" : "default"); if (!n) return; pushUndo(); C.faces[slug(n) || n] = {}; changed({ structure: true }); }));

  s = sec(b, tr("動作（進階）", "Actions (advanced)"), true);
  note(s, tr("一個動作 = 依序播放的幾張圖。hold 2 = 每張停 2 格（一拍二）。在時間表上雙擊角色軌道就能放進片段。", "An action plays its frames in order. hold 2 = each drawing held for 2 frames (on twos). Double-click the character's track on the timesheet to place it."));
  for (const [an, A] of Object.entries(C.actions)) {
    const box = el("div.card"); s.append(box);
    box.append(el("div.ch", {}, el("b", { text: "▶ " + an }), button(tr("改名", "rename"), () => { const n = prompt(tr("新名稱", "New name"), an); if (!n || n === an || C.actions[n]) return; pushUndo(); C.actions[n] = A; delete C.actions[an]; P.clips.forEach((c) => { if (c.char === cid && c.action === an) c.action = n; }); changed({ structure: true }); }, ".mini"),
      button("✕", () => { if (!confirm(tr(`刪除動作「${an}」？使用它的片段也會刪掉。`, `Delete action "${an}" and its clips?`))) return; pushUndo(); delete C.actions[an]; P.clips = P.clips.filter((c) => !(c.char === cid && c.action === an)); changed({ structure: true }); }, ".mini")));
    const chips = el("div.chips"); box.append(chips);
    A.frames.forEach((f, k) => chips.append(el("span.chip", {}, el("img", { src: url(C.cels[f] || ""), title: f }), el("span", { text: f }),
      el("button.x", { text: "✕", onclick: () => { pushUndo(); A.frames.splice(k, 1); changed({ structure: true }); } }))));
    const add = el("select", {}, el("option", { value: "", text: tr("＋ 加一張…", "+ add frame…") }), celNames.map((n) => el("option", { value: n, text: n })));
    add.onchange = () => { if (!add.value) return; pushUndo(); A.frames.push(add.value); changed({ structure: true }); }; chips.append(add);
    slider(box, "hold", () => A.hold || 1, (x) => (A.hold = x), 1, 8, 1, (x) => x + tr(" 格", " fr"));
    check(box, tr("循環播放", "Loop"), () => A.loop !== false, (v) => (A.loop = v));
    choose(box, tr("對齊", "Align"), [["topleft", tr("同一張畫布（預設）", "same canvas (default)")], ["average", tr("腳底對齊（整組平均）", "feet, averaged")], ["each", tr("腳底對齊（逐張）", "feet, per drawing")]], () => A.align || "topleft", (v) => (A.align = v));
    check(box, tr("動作中呼吸", "Breathe during action"), () => A.breath !== false, (v) => (A.breath = v));
    check(box, tr("左右翻轉", "Mirror"), () => !!A.flip, (v) => (A.flip = v));
    slider(box, tr("走路上下彈", "Step bounce"), () => A.bob || 0, (x) => (A.bob = x), 0, 8, 1);
    const sfxFiles = filesIn("assets/sfx/", /\.(wav|mp3|ogg|m4a|flac)$/i);
    choose(box, tr("音效", "Sound"), [["", tr("（無）", "(none)")], ...sfxFiles.map((f) => [f, stem(f)])], () => (A.sfx ? A.sfx.src : ""), (v) => { if (!v) delete A.sfx; else A.sfx = { ...(A.sfx || { frames: [0], gain_db: -20 }), src: v }; }, true);
    if (A.sfx) {
      field(box, tr("在第幾張響", "On drawings"), () => (A.sfx.frames || [0]).join(","), (v) => (A.sfx.frames = v.split(/[ ,]+/).filter(Boolean).map(Number).filter((n) => !isNaN(n))));
      slider(box, tr("音量", "Gain"), () => A.sfx.gain_db ?? 0, (x) => (A.sfx.gain_db = x), -50, 6, 1, (x) => x + "dB");
      slider(box, tr("每幾圈響", "Every n loops"), () => A.sfx.every || 1, (x) => (A.sfx.every = x), 1, 8, 1);
    }
  }
  btns(s, button(tr("＋ 動作", "+ Action"), () => { const n = prompt(tr("動作名稱（例如 walk、wave）", "Action name (e.g. walk, wave)")); if (!n) return; pushUndo(); C.actions[slug(n) || n] = { frames: [], hold: 2, loop: true, align: "topleft" }; changed({ structure: true }); }));

  s = sec(b, `${tr("圖片（賽璐珞）", "Drawings (cels)")} · ${celNames.length}`, true);
  const grid = el("div.lib"); s.append(grid);
  for (const n of celNames) grid.append(el("img", { src: url(C.cels[n]), title: n }));
  btns(s, button(tr("＋ 加入圖片…", "+ Add images…"), async () => {
    const fs = await pickFiles("image/*"); if (!fs.length) return; pushUndo();
    for (const f of fs) { const rel = await upload(f, `assets/characters/${cid}/${f.name}`); C.cels[stem(rel)] = rel; }
    changed({ structure: true });
  }), button(tr("刪除角色", "Delete character"), () => {
    if (!confirm(tr(`刪除角色「${C.name}」和它的片段、台詞？（圖片檔不會刪）`, `Delete "${C.name}" with its clips and lines? (image files stay)`))) return;
    pushUndo(); delete P.characters[cid]; P.clips = P.clips.filter((c) => c.char !== cid); P.dialogue = P.dialogue.filter((l) => l.char !== cid); P.blinks = P.blinks.filter((x) => x.char !== cid);
    select(null); changed({ structure: true });
  }, ".danger"));
}
function inspectProp(b, P, i) {
  const pr = P.props[i], [W, H] = stageSize();
  const s = sec(b, `${tr("道具", "Prop")}：${dname(pr)}`);
  field(s, tr("名稱", "Name"), () => pr.name || pr.id, (v) => (pr.name = v));
  slider(s, tr("大小", "Scale"), () => pr.scale, (x) => { const sp = sprite(pr.src); if (sp && !sp.missing) { const cx = pr.x + sp.ax * pr.scale, cy = pr.y + sp.ay * pr.scale; pr.x = Math.round(cx - sp.ax * x); pr.y = Math.round(cy - sp.ay * x); } pr.scale = x; }, 0.02, 2, 0.005);
  slider(s, "X", () => pr.x, (x) => (pr.x = x), -W, W * 1.5, 1);
  slider(s, "Y", () => pr.y, (x) => (pr.y = x), -H, H * 1.2, 1);
  slider(s, tr("前後 z", "Depth z"), () => pr.z ?? 40, (x) => (pr.z = x), 0, 200, 1);
  slider(s, tr("受光", "Light tint"), () => pr.tint ?? 1, (x) => (pr.tint = x), 0, 1.5, 0.05);
  check(s, tr("左右翻轉", "Mirror"), () => pr.flip, (v) => (pr.flip = v));
  field(s, tr("出現（秒）", "From (s)"), () => pr.t_in ?? 0, (v) => (pr.t_in = v ?? 0), "number", { step: 0.1 });
  field(s, tr("消失（秒）", "Until (s)"), () => pr.t_out, (v) => (pr.t_out = v), "number", { step: 0.1 });
  check(s, tr("布料飄動（旗子）", "Cloth flutter (flag)"), () => !!pr.flutter, (v) => { const sp = sprite(pr.src); pr.flutter = v ? { pole_x: 0, cloth_right: sp ? sp.w : 500, cloth_top: 0, cloth_bottom: sp ? sp.h : 500, wind: 1 } : undefined; }, true);
  if (pr.flutter) {
    note(s, tr("數值是原圖像素：旗桿位置、布的右緣、上緣、下緣。", "Values are in source-image pixels: pole x, cloth right edge, top and bottom."));
    const sp = sprite(pr.src), mw = sp ? sp.w : 2000, mh = sp ? sp.h : 2000;
    slider(s, tr("風力", "Wind"), () => pr.flutter.wind ?? 1, (x) => (pr.flutter.wind = x), 0, 2.5, 0.05);
    slider(s, tr("旗桿 x", "Pole x"), () => pr.flutter.pole_x, (x) => (pr.flutter.pole_x = x), 0, mw, 1);
    slider(s, tr("布右緣", "Cloth right"), () => pr.flutter.cloth_right, (x) => (pr.flutter.cloth_right = x), 0, mw, 1);
    slider(s, tr("布上緣", "Cloth top"), () => pr.flutter.cloth_top, (x) => (pr.flutter.cloth_top = x), 0, mh, 1);
    slider(s, tr("布下緣", "Cloth bottom"), () => pr.flutter.cloth_bottom, (x) => (pr.flutter.cloth_bottom = x), 0, mh, 1);
  }
  btns(s, button(tr("刪除道具", "Delete prop"), () => { pushUndo(); P.props.splice(i, 1); select(null); changed({ structure: true }); }, ".danger"));
}
function inspectOcc(b, P, o) {
  const s = sec(b, `${tr("遮擋", "Occluder")}：${dname(o)}`);
  field(s, tr("名稱", "Name"), () => o.name || o.id, (v) => (o.name = v));
  slider(s, tr("前後 z", "Depth z"), () => o.z ?? 20, (x) => (o.z = x), 0, 200, 1);
  note(s, tr(`${o.poly.length} 個頂點：在畫面上拖橘色方塊調整。`, `${o.poly.length} points — drag the orange squares on the stage.`));
  btns(s, button(tr("＋ 頂點", "+ Point"), () => { pushUndo(); const a = o.poly[o.poly.length - 1], c = o.poly[0]; o.poly.push([Math.round((a[0] + c[0]) / 2), Math.round((a[1] + c[1]) / 2)]); changed({ structure: true }); }),
    button(tr("－ 頂點", "− Point"), () => { if (o.poly.length <= 3) return; pushUndo(); o.poly.pop(); changed({ structure: true }); }),
    button(tr("刪除", "Delete"), () => { pushUndo(); P.occluders = P.occluders.filter((x) => x !== o); select(null); changed({ structure: true }); }, ".danger"));
}
function inspectClip(b, P, i) {
  const c = P.clips[i], C = P.characters[c.char];
  const s = sec(b, `${tr("片段", "Clip")}：${C ? dname(C) : c.char}`);
  if (!C) { note(s, tr("找不到這個角色。", "This character does not exist.")); btns(s, button(tr("刪除片段", "Delete clip"), () => { pushUndo(); P.clips.splice(i, 1); select(null); changed({ structure: true }); }, ".danger")); return; }
  if (c.face !== undefined) choose(s, tr("表情組", "Face set"), Object.keys(C.faces).filter((k) => k !== "default").map((k) => [k, k]), () => c.face, (v) => (c.face = v));
  else if (c.gesture !== undefined) {
    choose(s, tr("手勢", "Gesture"), [...new Set([...Object.keys(C.cels).filter((k) => k.startsWith("gesture_")).map((k) => k.slice(8)), c.gesture])].map((k) => [k, k]), () => c.gesture, (v) => (c.gesture = v));
    choose(s, tr("過場", "Change"), [["", tr("（角色預設）", "(character default)")], ["smooth", tr("經過中間動作（解釋、溫和）", "smooth, through in-betweens")], ["snap", tr("俐落甩手（重點、笑點）", "snap (punch lines)")]], () => c.move_style || "", (v) => (c.move_style = v || undefined));
    note(s, tr("播放時顯示定格圖；暫停時由 Python 算出和匯出相同的分層主持人。", "Playback shows the still drawing; when paused, Python draws the layered host exactly like the export."));
  } else choose(s, tr("動作", "Action"), Object.keys(C.actions).map((k) => [k, k]), () => c.action, (v) => (c.action = v));
  field(s, tr("開始（秒）", "Start (s)"), () => c.t0, (v) => (c.t0 = clamp(v ?? 0, 0, c.t1 - 0.01)), "number", { step: 1 / P.fps });
  field(s, tr("結束（秒）", "End (s)"), () => c.t1, (v) => (c.t1 = clamp(v ?? 0, c.t0 + 0.01, P.duration)), "number", { step: 1 / P.fps });
  if (c.action !== undefined) {
    check(s, tr("左右翻轉", "Mirror"), () => c.flip, (v) => (c.flip = v));
    const A0 = C.actions[c.action] || {}, cyc = A0.loop !== false && (A0.frames || []).length > 1;
    check(s, tr("移動（從某處滑到定位）", "Move (slide into place)"), () => !!c.move, (v) => (c.move = v ? { from: [-400, 0], to: [0, 0], ...(cyc ? {} : { ease: "out" }) } : undefined), true);
    if (c.move) {
      note(s, tr("相對角色定位的位移：開始時在 from，結束時到 to。", "Offset from the character's position: at 'from' when the clip starts, at 'to' when it ends."));
      const [W, H] = stageSize();
      slider(s, "from X", () => c.move.from[0], (x) => (c.move.from[0] = x), -W * 1.5, W * 1.5, 1);
      slider(s, "from Y", () => c.move.from[1], (x) => (c.move.from[1] = x), -H, H, 1);
      slider(s, "to X", () => (c.move.to || [0, 0])[0], (x) => ((c.move.to ||= [0, 0])[0] = x), -W * 1.5, W * 1.5, 1);
      slider(s, "to Y", () => (c.move.to || [0, 0])[1], (x) => ((c.move.to ||= [0, 0])[1] = x), -H, H, 1);
      choose(s, tr("緩動（慢入慢出）", "Ease (slow in / out)"), EASE_OPTS(), () => c.move.ease || "linear", (v) => (c.move.ease = v === "linear" ? undefined : v));
      slider(s, tr("弧線高度（跳躍）", "Arc height (jump)"), () => c.move.arc || 0, (x) => (c.move.arc = x || undefined), 0, 600, 1, (x) => x + "px");
      note(s, tr("走路循環維持 linear（腳才不會滑）。跳躍：弧線 > 0，水平自動走等速、垂直走重力拋物線。其他位移都要有緩動。",
        "Keep walk cycles linear (no foot sliding). Jumps: arc > 0 — x stays even, y follows gravity. Everything else needs an ease."));
    }
  }
  btns(s, button(tr("刪除片段", "Delete clip"), () => { pushUndo(); P.clips.splice(i, 1); select(null); changed({ structure: true }); }, ".danger"));
}
function inspectLine(b, P, i) {
  const ln = P.dialogue[i], s = sec(b, `${tr("台詞", "Line")} ${ln.id}`);
  field(s, tr("字幕文字", "Text"), () => ln.text, (v) => (ln.text = v));
  choose(s, tr("角色", "Speaker"), Object.entries(P.characters).map(([k, C]) => [k, dname(C)]), () => ln.char, (v) => (ln.char = v));
  field(s, tr("開始（秒）", "Start (s)"), () => ln.t, (v) => (ln.t = Math.max(0, v ?? 0)), "number", { step: 0.01 });
  slider(s, tr("音量", "Gain"), () => ln.gain_db || 0, (x) => (ln.gain_db = x), -20, 12, 1, (x) => x + "dB");
  note(s, `${ln.audio || tr("（沒有聲音檔）", "(no audio)")} · ${ln.dur.toFixed(2)}s · ${(ln.cues || []).length} ${tr("個嘴型變化", "mouth changes")}`);
  btns(s, button(tr("重新分析嘴型", "Re-analyse mouth"), async () => { if (!ln.audio) return; const a = await analyze(ln.audio); pushUndo(); ln.dur = a.dur; ln.cues = a.cues; changed({ structure: true }); }),
    button(tr("刪除台詞", "Delete line"), () => { pushUndo(); P.dialogue.splice(i, 1); select(null); changed({ structure: true }); }, ".danger"));
}
function inspectCam(b, P, i) {
  const k = P.camera[i], [W, H] = stageSize(), s = sec(b, tr("鏡頭移動", "Camera move"));
  field(s, tr("開始（秒）", "Start (s)"), () => k.t0, (v) => (k.t0 = v ?? 0), "number", { step: 0.1 });
  field(s, tr("結束（秒）", "End (s)"), () => k.t1, (v) => (k.t1 = v ?? 0), "number", { step: 0.1 });
  slider(s, tr("放大", "Zoom"), () => k.zoom, (x) => (k.zoom = x), 1, 3, 0.01, (x) => "×" + (+x).toFixed(2));
  slider(s, tr("中心 X", "Centre X"), () => k.cx, (x) => (k.cx = x), 0, W, 1);
  slider(s, tr("中心 Y", "Centre Y"), () => k.cy, (x) => (k.cy = x), 0, H, 1);
  note(s, tr("每一段都從上一段的結果緩動過去；放大 1.00 = 拉回全景。", "Each move eases from the previous framing; zoom 1.00 pulls back to the full shot."));
  btns(s, button(tr("刪除", "Delete"), () => { pushUndo(); P.camera.splice(i, 1); select(null); changed({ structure: true }); }, ".danger"));
}
export async function analyze(rel) {
  const r = await fetch("/api/analyze?path=" + encodeURIComponent(rel), { method: "POST" }); if (!r.ok) throw new Error("analyze failed");
  return r.json();
}

// ------------------------------------------------------------------ Look
export const PRESETS = {
  sunny: { name: () => tr("☀ 晴天", "☀ Sunny"), look: { golden_gain: [1.06, 1.05, 1.02], dusk_gain: [1.03, 1.02, 1.0], sun_rgb: [255, 246, 215], dapple_amount: 0.55, lamp_min: 0, lamp_max: 0.03, lamp_rgb: [255, 200, 140], saturation: 1.08, haze: 0, vignette: 0 }, light: { rgb: [255, 246, 232], amount: 0.12 }, weather: { rain: 0 } },
  dusk: { name: () => tr("🌇 傍晚", "🌇 Dusk"), look: { golden_gain: [1.05, 1.0, 0.92], dusk_gain: [0.8, 0.82, 0.96], sun_rgb: [255, 196, 130], dapple_amount: 0.42, lamp_min: 0.04, lamp_max: 0.26, lamp_rgb: [255, 190, 120], saturation: 1, haze: 0, vignette: 0 }, light: { rgb: [255, 214, 178], amount: 0.3 }, weather: { rain: 0 } },
  rainy: { name: () => tr("🌧 雨天", "🌧 Rain"), look: { golden_gain: [0.8, 0.84, 0.92], dusk_gain: [0.72, 0.76, 0.86], sun_rgb: [220, 225, 235], dapple_amount: 0, lamp_min: 0.16, lamp_max: 0.26, lamp_rgb: [255, 200, 140], saturation: 0.72, haze: 0.16, haze_rgb: [165, 175, 190], vignette: 0.22 }, light: { rgb: [200, 212, 232], amount: 0.3 }, weather: { rain: 0.65, rain_wind: 0.2, rain_speed: 1, splash: 0.6, rain_rgb: [205, 215, 232], rain_db: -30 } },
  night: { name: () => tr("🌙 晚上", "🌙 Night"), look: { golden_gain: [0.46, 0.5, 0.7], dusk_gain: [0.42, 0.46, 0.66], sun_rgb: [180, 190, 230], dapple_amount: 0, lamp_min: 0.5, lamp_max: 0.58, lamp_rgb: [255, 185, 110], saturation: 0.88, haze: 0, vignette: 0.4 }, light: { rgb: [150, 165, 215], amount: 0.45 }, weather: { rain: 0 } },
  rainy_night: { name: () => tr("⛈ 雨夜", "⛈ Rainy night"), look: { golden_gain: [0.45, 0.5, 0.7], dusk_gain: [0.4, 0.45, 0.66], sun_rgb: [180, 190, 230], dapple_amount: 0, lamp_min: 0.55, lamp_max: 0.6, lamp_rgb: [255, 185, 110], saturation: 0.8, haze: 0.1, haze_rgb: [60, 70, 95], vignette: 0.4 }, light: { rgb: [150, 165, 215], amount: 0.45 }, weather: { rain: 0.8, rain_wind: 0.25, rain_speed: 1, splash: 0.7, rain_rgb: [150, 165, 200], rain_db: -28 } },
};
function look(b, P) {
  const LG = P.look, WX = P.weather;
  let s = sec(b, tr("天氣與時段", "Weather & time of day"));
  const pr = el("div.presets"); s.append(pr);
  for (const [k, p] of Object.entries(PRESETS)) pr.append(el("button" + (LG.preset === k ? ".on" : ""), { text: p.name(), "data-testid": "preset-" + k, onclick: () => {
    pushUndo(); Object.assign(P.look, deep(p.look), { preset: k }); Object.assign(P.light, deep(p.light)); Object.assign(P.weather, deep(p.weather)); changed({ structure: true }); } }));
  note(s, tr("一鍵套用整組數值，下面每一項都還能再微調；匯出時雨聲也會一起做進去。", "One click sets a whole group of values; every value below can still be tuned. Rain sound is included in the export."));
  s = sec(b, tr("環境光（角色受光）", "Ambient light on characters"));
  color(s, tr("受光色", "Colour"), () => P.light.rgb, (v) => (P.light.rgb = v));
  slider(s, tr("強度", "Amount"), () => P.light.amount, (x) => (P.light.amount = x), 0, 0.8, 0.01);
  note(s, tr("所有角色和道具都乘上這個顏色，讓人物和背景是同一個光，不像剪貼上去。", "Every character and prop is multiplied by this colour so they sit in the same light as the background."));

  s = sec(b, tr("進階光影與雨勢（建議由 Agent 調整）", "Advanced grading & rain (Agent-managed)"), true);
  sub(s, tr("時間變化（開場 → 結尾）", "Over time (start → end)"));
  gain(s, tr("開場", "Start"), "golden_gain"); gain(s, tr("結尾", "End"), "dusk_gain");
  slider(s, tr("飽和度", "Saturation"), () => LG.saturation, (x) => (LG.saturation = x), 0, 1.6, 0.01);
  slider(s, tr("暗角", "Vignette"), () => LG.vignette, (x) => (LG.vignette = x), 0, 0.8, 0.01);
  slider(s, tr("霧氣", "Haze"), () => LG.haze, (x) => (LG.haze = x), 0, 0.6, 0.01);
  color(s, tr("霧氣色", "Haze colour"), () => LG.haze_rgb, (v) => (LG.haze_rgb = v));
  sub(s, tr("雨", "Rain"));
  slider(s, tr("雨量", "Amount"), () => WX.rain, (x) => (WX.rain = x), 0, 1, 0.01);
  slider(s, tr("風（斜度）", "Wind (slant)"), () => WX.rain_wind, (x) => (WX.rain_wind = x), -0.7, 0.7, 0.01);
  slider(s, tr("雨速", "Speed"), () => WX.rain_speed, (x) => (WX.rain_speed = x), 0.4, 2, 0.05, (x) => "×" + (+x).toFixed(2));
  slider(s, tr("地面水花", "Splashes"), () => WX.splash, (x) => (WX.splash = x), 0, 1, 0.01);
  color(s, tr("雨絲色", "Rain colour"), () => WX.rain_rgb, (v) => (WX.rain_rgb = v));
  slider(s, tr("雨聲音量", "Rain volume"), () => WX.rain_db, (x) => (WX.rain_db = x), -50, -14, 1, (x) => x + "dB");

  s = sec(b, tr("陽光與燈光（進階）", "Sunlight & lamps (advanced)"), true);
  slider(s, tr("葉影光斑", "Leaf dapple"), () => LG.dapple_amount, (x) => (LG.dapple_amount = x), 0, 1, 0.01);
  color(s, tr("光斑色", "Dapple colour"), () => LG.sun_rgb, (v) => (LG.sun_rgb = v));
  const [W, H] = stageSize();
  ["x0", "y0", "x1", "y1"].forEach((k, i) => slider(s, tr("光斑範圍 ", "Dapple area ") + k, () => LG.dapple_box[i], (x) => (LG.dapple_box[i] = x), 0, i % 2 ? H : W, 1));
  slider(s, tr("燈光（開場）", "Lamps (start)"), () => LG.lamp_min, (x) => (LG.lamp_min = x), 0, 0.8, 0.01);
  slider(s, tr("燈光（結尾）", "Lamps (end)"), () => LG.lamp_max, (x) => (LG.lamp_max = x), 0, 0.8, 0.01);
  color(s, tr("燈光色", "Lamp colour"), () => LG.lamp_rgb, (v) => (LG.lamp_rgb = v));
  LG.lamps.forEach((lp, i) => {
    const box = el("div.card"); s.append(box);
    box.append(el("div.ch", {}, el("b", { text: `💡 ${i + 1}` }), button("✕", () => { pushUndo(); LG.lamps.splice(i, 1); changed({ structure: true }); }, ".mini")));
    slider(box, "X", () => lp[0], (x) => (lp[0] = x), 0, W, 1); slider(box, "Y", () => lp[1], (x) => (lp[1] = x), 0, H, 1);
    slider(box, tr("範圍", "Radius"), () => lp[2], (x) => (lp[2] = x), 20, 900, 1); slider(box, tr("強度", "Strength"), () => lp[3], (x) => (lp[3] = x), 0, 2, 0.05);
  });
  btns(s, button(tr("＋ 燈", "+ Lamp"), () => { pushUndo(); LG.lamps.push([Math.round(W / 2), Math.round(H / 4), 160, 1]); if (!LG.lamp_max) LG.lamp_max = 0.3; changed({ structure: true }); }));
}
function gain(p, label, key) {
  const LG = S.P.look, mean = (g) => (g[0] + g[1] + g[2]) / 3;
  slider(p, label + tr("亮度", " brightness"), () => +mean(LG[key]).toFixed(3), (bv) => { const g = LG[key], m = mean(g) || 1; LG[key] = g.map((v) => +(v * bv / m).toFixed(4)); }, 0.15, 1.4, 0.01);
  color(p, label + tr("色調", " tone"), () => { const g = LG[key], mx = Math.max(...g) || 1; return g.map((v) => v / mx * 255); },
    (rgb) => { const cc = rgb.map((v) => v / 255), bv = mean(LG[key]), m = mean(cc) || 1; LG[key] = cc.map((v) => +(v * bv / m).toFixed(4)); });
}

// ------------------------------------------------------------------ Camera & subtitles
function cameraTab(b, P) {
  const [W, H] = stageSize();
  let s = sec(b, tr("鏡頭（推拉）", "Camera (push / pull)"));
  P.camera.forEach((k, i) => s.append(el("div.item" + (S.sel && S.sel.type === "cam" && S.sel.i === i ? ".sel" : ""), { text: `🎥 ${k.t0.toFixed(1)}–${k.t1.toFixed(1)}s  ×${k.zoom.toFixed(2)}`, onclick: () => select({ type: "cam", i }) })));
  btns(s, button(tr("＋ 在播放頭加一段推鏡", "+ Camera move at playhead"), () => { pushUndo(); P.camera.push({ t0: +S.t.toFixed(2), t1: +Math.min(P.duration, S.t + 1.5).toFixed(2), zoom: 1.15, cx: W / 2, cy: H / 2 }); P.camera.sort((a, c) => a.t0 - c.t0); changed({ structure: true }); }));
  s = sec(b, tr("直式 9:16（鏡頭自動跟著說話的人）", "Vertical 9:16 (camera follows the speaker)"));
  const VV = () => (P.vertical ||= {}), Vd = T.VERTICAL_DEFAULT;
  note(s, tr("在右上角把畫面切到「9:16 直式」就能預覽；匯出時也會用這個比例。", "Switch the top-right selector to 9:16 to preview; Export uses the same framing."));
  slider(s, tr("放大", "Zoom"), () => VV().zoom ?? Vd.zoom, (x) => (VV().zoom = x), 1, 2.5, 0.01, (x) => "×" + (+x).toFixed(2));
  slider(s, tr("切換速度", "Pan time"), () => VV().ease ?? Vd.ease, (x) => (VV().ease = x), 0, 1.5, 0.05, (x) => (+x).toFixed(2) + "s");
  slider(s, tr("提早切換", "Cut early by"), () => VV().lead ?? Vd.lead, (x) => (VV().lead = x), 0, 1, 0.05, (x) => (+x).toFixed(2) + "s");
  slider(s, tr("水平偏移", "Offset X"), () => VV().offset_x ?? Vd.offset_x, (x) => (VV().offset_x = x), -400, 400, 1);
  check(s, tr("表情反應時切到該角色（例如三條線）", "Cut to reactions (face clips)"), () => VV().react ?? Vd.react, (v) => (VV().react = v));
  slider(s, tr("字幕高度", "Subtitle height"), () => VV().sub_y ?? Vd.sub_y, (x) => (VV().sub_y = x), 0.3, 0.95, 0.01, (x) => Math.round(x * 100) + "%");
  slider(s, tr("字幕字級", "Subtitle size"), () => VV().sub_size ?? Vd.sub_size, (x) => (VV().sub_size = x), 30, 110, 1);
  s = sec(b, tr("字幕", "Subtitles"));
  check(s, tr("顯示字幕（也會燒進成片）", "Show (burned into the export)"), () => P.subtitles.show, (v) => (P.subtitles.show = v));
  slider(s, tr("字級", "Size"), () => P.subtitles.size, (x) => (P.subtitles.size = x), 20, 120, 1);
  slider(s, tr("離底部", "Bottom margin"), () => P.subtitles.margin, (x) => (P.subtitles.margin = x), 0, 400, 1);
  for (const [cid, C] of Object.entries(P.characters)) color(s, dname(C), () => C.sub_color, (v) => (C.sub_color = v));
}

// ------------------------------------------------------------------ Assets: import characters / props / lines
function assets(b, P) {
  let s = sec(b, tr("新增角色", "New character"));
  note(s, tr("一次選好這個角色的所有圖（同一張畫布大小、透明背景）。依檔名自動分組：", "Pick all images of one character at once (same canvas size, transparent background). Grouped by file name:"));
  s.append(el("pre.hint", { text: "stand_closed / stand_half / stand_open / stand_blink  → ☺ default\nsmile_closed, smile_open …                       → ☺ smile\nwalk_01 … walk_08                                → ▶ walk\nwave_a, wave_b                                   → ▶ wave" }));
  const nm = el("input", { type: "text", placeholder: tr("角色名稱，例如 小明", "Name, e.g. Mina") }); s.append(el("div.row", {}, el("label", { text: tr("名稱", "Name") }), nm, el("span")));
  const drop = el("div.drop", { text: tr("把圖片拖到這裡，或點一下選檔", "Drop images here, or click to choose"), "data-testid": "drop-char" }); s.append(drop);
  const dropIdle = drop.textContent;
  const go = async (files) => {
    files = files.filter((f) => /image\//.test(f.type));
    if (!files.length) { $("#status").textContent = tr("請選擇圖片檔（PNG / JPG / WEBP）", "Please select image files (PNG / JPG / WEBP)"); return; }
    drop.textContent = tr("上傳中…", "Uploading…");
    try {
      await importCharacter(nm.value.trim() || stem(files[0].name).split(/[_-]/)[0], files);
      $("#status").textContent = tr("已匯入角色並依檔名自動分組", "Character imported and grouped by filename");
    } catch (e) {
      $("#status").textContent = tr("匯入失敗：", "Import failed: ") + (e.message || e);
    } finally {
      drop.textContent = dropIdle;
    }
  };
  drop.onclick = async () => go(await pickFiles("image/*"));
  drop.ondragover = (e) => { e.preventDefault(); drop.classList.add("on"); }; drop.ondragleave = () => drop.classList.remove("on");
  drop.ondrop = (e) => { e.preventDefault(); drop.classList.remove("on"); go([...e.dataTransfer.files]); };

  s = sec(b, tr("台詞（聲音是時間的基準）", "Dialogue (voice drives the timing)"));
  note(s, tr("上傳一句的聲音檔（自己錄或任何 TTS），會自動算出嘴型，放在播放頭的位置；之後可在時間表上拖動。", "Upload one line's audio (your recording or any TTS). Mouth shapes are computed automatically; it lands at the playhead and can be dragged on the timesheet."));
  const who = el("select", {}, Object.entries(P.characters).map(([k, C]) => el("option", { value: k, text: dname(C) })));
  const txt = el("input", { type: "text", placeholder: tr("字幕文字", "Subtitle text") });
  s.append(el("div.row", {}, el("label", { text: tr("角色", "Speaker") }), who, el("span")), el("div.row", {}, el("label", { text: tr("文字", "Text") }), txt, el("span")));
  const leadIn = el("input", { type: "number", value: "1.0", step: "0.1", min: "0" });
  const gapIn = el("input", { type: "number", value: "0.35", step: "0.05", min: "0" });
  s.append(el("div.inline-pair", {}, tr("開場空(秒)", "Lead(s)"), leadIn, tr("句間空(秒)", "Gap(s)"), gapIn));
  btns(s, button(tr("選聲音檔並加入…", "Choose audio and add…"), async () => {
    if (!who.value) { $("#status").textContent = tr("請先新增角色再加台詞", "Add a character first"); return; }
    const [f] = await pickFiles("audio/*", false); if (!f) return;
    try {
      $("#status").textContent = tr("上傳並分析嘴型中…", "Uploading and analysing lip-sync…");
      const id = String(P.dialogue.length + 1).padStart(2, "0"), rel = await upload(f, `audio/lines/${id}_${who.value}${f.name.slice(f.name.lastIndexOf("."))}`);
      const a = await analyze(rel); pushUndo();
      P.dialogue.push({ id, char: who.value, text: txt.value, audio: rel, t: +S.t.toFixed(3), dur: a.dur, cues: a.cues });
      P.dialogue.sort((x, y) => x.t - y.t); if (S.t + a.dur > P.duration) P.duration = +(S.t + a.dur + 1).toFixed(2);
      txt.value = ""; changed({ structure: true }); emit("audioChanged");
      $("#status").textContent = tr("已加入台詞並完成對嘴分析", "Line added with automatic lip-sync");
    } catch (e) {
      $("#status").textContent = tr("加入台詞失敗：", "Failed to add line: ") + (e.message || e);
    }
  }), button(tr("依序排好台詞", "Lay lines out in order"), () => {
    const lead = Math.max(0, +leadIn.value || 0), gap = Math.max(0, +gapIn.value || 0);
    pushUndo(); let t = lead;
    for (const ln of [...P.dialogue].sort((x, y) => x.t - y.t)) { ln.t = +t.toFixed(3); t += ln.dur + gap; }
    P.duration = +(Math.max(1, t - gap + 1.5)).toFixed(2); changed({ structure: true });
    $("#status").textContent = tr(`已依序排好台詞（開場 ${lead}s、間隔 ${gap}s）`, `Lines laid out (lead ${lead}s, gap ${gap}s)`);
  }), button(tr("重新產生眨眼", "Regenerate blinks"), async () => {
    try {
      const r = await fetch("/api/blinks", { method: "POST", body: JSON.stringify(P) });
      if (!r.ok) throw new Error(r.status);
      pushUndo(); P.blinks = await r.json(); changed({ structure: true });
      $("#status").textContent = tr("已重新產生眨眼軌", "Blink track regenerated");
    } catch (e) {
      $("#status").textContent = tr("產生眨眼失敗：", "Failed to regenerate blinks: ") + (e.message || e);
    }
  }));

  s = sec(b, tr("道具素材庫", "Prop library"));
  note(s, tr("拖進畫面或點一下加入。道具是不對嘴的靜態圖層；要讓它動，就把它當成角色並建立動作。", "Drag onto the stage or click to add. Props are still layers; for something that animates, import it as a character with actions."));
  const lib = el("div.lib"); s.append(lib);
  for (const f of filesIn("assets/")) {
    if (f.startsWith("assets/bg/")) continue;
    lib.append(el("img", { src: url(f), title: f, draggable: true, ondragstart: (e) => e.dataTransfer.setData("text/x-asset", f), onclick: () => emit("dropAsset", { rel: f, x: stageSize()[0] / 2, y: stageSize()[1] * 0.75 }) }));
  }
  btns(s, button(tr("上傳道具圖…", "Upload prop images…"), async () => { for (const f of await pickFiles("image/*")) await upload(f, "assets/props/" + f.name); buildPanel(); }),
    button(tr("上傳音效…", "Upload sound effects…"), async () => { for (const f of await pickFiles("audio/*")) await upload(f, "assets/sfx/" + f.name); buildPanel(); }));
}

/* name-based auto grouping of a character's images into face sets and actions */
export function detect(names) {
  const faces = {}, groups = {};
  for (const n of names) {
    const m = n.match(/^(.*?)[_-]?(closed|half|open|blink)$/i);
    if (m) { (faces[(m[1] || "default").toLowerCase()] ||= {})[m[2].toLowerCase()] = n; continue; }
    const g = n.match(/^(.+?)[_-](\d+|[a-z])$/i) || n.match(/^(.+?)(\d+)$/);
    (groups[g ? g[1] : n] ||= []).push(n);
  }
  const fk = Object.keys(faces), main = fk.includes("default") ? "default" : fk.includes("stand") ? "stand" : fk.sort((a, b) => Object.keys(faces[b]).length - Object.keys(faces[a]).length)[0];
  const out = {};
  for (const k of Object.keys(faces)) out[k === main ? "default" : k] = faces[k];
  const actions = {};
  for (const [k, fr] of Object.entries(groups)) {
    fr.sort((a, b) => a.localeCompare(b, undefined, { numeric: true }));
    actions[k] = fr.length > 1 ? { frames: fr, hold: 2, loop: true, align: "topleft" } : { frames: fr, hold: 3, loop: false, align: "topleft" };
  }
  return { faces: out, actions };
}
async function importCharacter(name, files) {
  const P = S.P; let id = slug(name) || "char"; for (let n = 2; P.characters[id]; n++) id = (slug(name) || "char") + n;
  const cels = {};
  for (const f of files) { const rel = await upload(f, `assets/characters/${id}/${f.name}`); cels[stem(rel)] = rel; }
  const { faces, actions } = detect(Object.keys(cels));
  const [W, H] = stageSize(), base = (faces.default && faces.default.closed) || Object.keys(cels)[0], sp = await spriteAsync(cels[base]);
  const fh = sp && !sp.missing ? sp.bbox[3] - sp.bbox[1] : 0, scale = fh ? +Math.min(1, (H * 0.6) / fh).toFixed(3) : 0.5;
  const x = sp ? Math.round(W / 2 - (sp.ax * scale)) : W / 3, y = sp ? Math.round(H * 0.95 - sp.ay * scale) : 0;
  const z = Math.max(50, ...Object.values(P.characters).map((c) => c.z + 10));
  pushUndo();
  P.characters[id] = { name, x, y, scale, z, cels, faces, actions, breath: { period: 3.6, amp: 2, phase: Math.random() * 6 }, sub_color: [255, 255, 255] };
  if (faces.default && faces.default.blink) {
    const r = await fetch("/api/blinks", { method: "POST", body: JSON.stringify(P) }); P.blinks = await r.json();
  }
  changed({ structure: true }); select({ type: "char", id });
}
