// Entry: load the project, wire header / transport / keyboard, run the frame loop.
import { S, on, emit, tr, changed, pushUndo, undo, redo, select } from "./state.js";
import { $, clamp, el } from "./util.js";
import { spriteAsync, pending, forgetAll } from "./assets.js";
import { setupStage, renderStage, resizeStage, initPointer, setExplode, setExact } from "./stage.js";
import { drawSheet, initSheet, resizeSheet, setView } from "./timeline.js";
import { buildPanel, refreshFiles, syncPanel, loadVariants, showTab, applyVariantById } from "./panel.js";
import { startAudio, stopAudio, preload, audioMissing, loadAudioFor, setMasterVolume } from "./audio.js";
import { normalize } from "./timing.js";

let clock = null;

function applyLang() {
  document.documentElement.lang = S.lang === "en" ? "en" : "zh-Hant";
  document.querySelectorAll("[data-zh]").forEach((e) => { const v = S.lang === "en" ? e.dataset.en : e.dataset.zh; if (e.dataset.attr) e.setAttribute(e.dataset.attr, v); else e.textContent = v; });
  document.querySelectorAll("[data-title-zh]").forEach((e) => { e.title = S.lang === "en" ? e.dataset.titleEn : e.dataset.titleZh; });
  $("#btnLang").textContent = S.lang === "en" ? "中文" : "EN";
  if (!$("#helpBox").hidden) renderHelp();
}
function updateEmptyGuide() {
  const P = S.P, empty = P && !P.background && !Object.keys(P.characters || {}).length && !(P.props || []).length;
  $("#emptyGuide").hidden = !empty;
}
function renderHelp() {
  const rows = [
    ["Space", tr("播放 / 暫停", "Play / Pause")],
    ["M", tr("靜音 / 取消靜音", "Mute / Unmute")],
    ["Ctrl+B", tr("收合 / 展開右側面板", "Toggle right sidebar")],
    ["Ctrl+J", tr("收合 / 展開下方時間軸", "Toggle bottom timeline")],
    ["← / →", tr("上一格 / 下一格（12 fps）", "Prev / Next drawing frame")],
    ["Home", tr("跳回 00:00", "Jump to start")],
    ["I / O / L", tr("設定循環入點 / 出點 / 開關循環", "Set loop In / Out / Toggle loop")],
    ["Ctrl+S", tr("儲存 project.json（自動備份舊版）", "Save project.json (auto-backup)")],
    ["Ctrl+Z / Ctrl+Y", tr("復原 / 重做（最多 100 步）", "Undo / Redo (up to 100 steps)")],
    ["Delete / Backspace", tr("刪除選取的片段、台詞或鏡頭", "Delete selected clip, line, or camera move")],
    ["Shift + 拖曳", tr("時間表解除格點吸附（精細微調）", "Disable frame snapping while dragging")],
    ["滾輪 / Shift+滾輪", tr("時間表縮放 / 左右平移（或 Alt+拖曳）", "Zoom timeline / Pan (or Alt+drag)")],
    ["雙擊軌道", tr("角色軌加動作或表情；鏡頭軌加推鏡", "Character track: add action/face; Camera track: add move")],
    ["雙擊分隔線", tr("重設時間表高度", "Reset timeline height")],
    ["? / Esc", tr("開啟或關閉本說明 / 取消選取", "Toggle this help / Clear selection")],
  ];
  const hb = $("#helpBody"); hb.innerHTML = "";
  const grid = el("div.help-grid");
  for (const [k, d] of rows) grid.append(el("div", {}, el("kbd", { text: k })), el("div", { text: d }));
  hb.append(grid);
}
function toggleHelp(force) {
  const box = $("#helpBox");
  const show = force != null ? force : box.hidden;
  box.hidden = !show;
  if (show) renderHelp();
}

async function loadProject() {
  S.P = normalize(await fetch("/api/project").then((r) => r.json())); forgetAll();
  await refreshFiles(); await loadVariants();
  document.title = `${S.P.title} — xsheet-studio`; $("#ptitle").textContent = S.P.title;
  setupStage(); S.t = clamp(S.t, 0, S.P.duration);
  const rels = [...Object.values(S.P.characters).flatMap((C) => Object.values(C.cels)), ...S.P.props.map((p) => p.src)];
  let n = 0; status(tr("載入圖片…", "Loading images…"));
  await Promise.all(rels.map((r) => spriteAsync(r).finally(() => status(`${tr("載入圖片", "Loading images")} ${++n}/${rels.length}`))));
  preload();
  S.dirty = false; $("#dirty").hidden = true; S.v0 = 0; S.vd = null; setView(0, S.P.duration);
  buildPanel(); resizeSheet(); S.sheetDirty = true; S.need = true; updateEmptyGuide();
  window.__xsheet.ready = true;
  status(tr("就緒：拖曳角色／道具可移位；雙擊時間表的角色軌道可加入動作（按 ? 看快捷鍵）", "Ready — drag characters / props to move them; double-click a character track to add an action (press ? for shortcuts)"));
}
const status = (m) => ($("#status").textContent = m);

// ------------------------------------------------------------------ playback
const loopRange = () => [S.inT ?? 0, S.outT ?? S.P.duration];
let playToken = 0;
async function play() {
  if (S.playing) return;
  const [a, b] = loopRange();
  if (S.loop && (S.t < a || S.t >= b - 0.02)) S.t = a;
  if (S.t >= S.P.duration - 0.02) S.t = 0;
  S.playing = true; $("#btnPlay").textContent = "❚❚"; clock = null;
  const tok = ++playToken;
  if (!S.muted && audioMissing(S.P).length) {      // never start with silent lines
    status(tr("載入聲音中…", "Loading audio…"));
    await loadAudioFor(S.P);
    if (tok !== playToken || !S.playing) return;
    status(tr("聲音已載入", "Audio loaded"));
  }
  clock = startAudio(S.t, true);
}
function pause() { S.playing = false; playToken++; clock = null; $("#btnPlay").textContent = "▶"; stopAudio(); S.need = true; }
/* the scheduled audio belongs to the old version: restart it from the playhead after an edit */
function restartAudio() { if (!S.playing) return; const t = S.t; pause(); S.t = t; play(); }
export function seek(t) { const was = S.playing; if (was) pause(); S.t = clamp(t, 0, S.P.duration); S.need = true; if (was) play(); }
function loop() {
  if (S.playing && clock) {
    S.t = clock(); const [a, b] = loopRange();
    if (S.loop && S.t >= b) { pause(); S.t = a; play(); }
    else if (S.t >= S.P.duration) { S.t = S.P.duration; pause(); }
    S.need = true;
  }
  if (S.need && S.P) {
    S.need = false; renderStage(); drawSheet();
    const k = Math.floor(S.t * S.P.fps + 1e-6), m = Math.floor(S.t / 60);
    $("#tc").textContent = `${String(m).padStart(2, "0")}:${(S.t - m * 60).toFixed(2).padStart(5, "0")}  ${tr("第", "fr")} ${String(k).padStart(3, "0")}${tr(" 格", "")}`;
    if (pending()) S.need = true;
  }
  requestAnimationFrame(loop);
}

// ------------------------------------------------------------------ save / export
async function save() {
  const r = await fetch("/api/project", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(S.P) });
  const j = await r.json().catch(() => ({}));
  if (r.ok && j.ok) { S.dirty = false; $("#dirty").hidden = true; status(tr("已儲存 project.json（舊版備份在 out/backups/）", "Saved project.json (previous version in out/backups/)")); return true; }
  status(tr("儲存失敗：", "Save failed: ") + (j.error || r.status)); return false;
}
async function exportMp4() {
  if (S.dirty && !(await save())) return;
  const box = $("#exportBox"); box.hidden = false; $("#exMsg").textContent = ""; $("#exBar").style.width = "0";
  const r = await fetch("/api/render?fps=60" + (S.aspect === "9:16" ? "&vertical=1" : ""), { method: "POST" }), j = await r.json().catch(() => ({}));
  if (!r.ok && !(r.status === 409 && j.error === "busy")) { $("#exStage").textContent = tr("無法開始", "Could not start"); $("#exMsg").textContent = j.error || r.status; return; }
  const poll = async () => {
    const s2 = await fetch("/api/render").then((x) => x.json());
    const stage = { render: tr("渲染影格", "Rendering frames"), encode: tr("混音＋編碼 MP4", "Mixing + encoding MP4"), done: tr("完成", "Done"), failed: tr("失敗", "Failed") }[s2.stage] || s2.stage;
    $("#exStage").textContent = stage + (s2.total ? `  ${s2.frame}/${s2.total}` : "");
    $("#exBar").style.width = (s2.total ? (s2.frame / s2.total) * 100 : 3) + "%";
    if (s2.running) return setTimeout(poll, 1000);
    if (s2.error) { $("#exMsg").textContent = s2.error; return; }
    $("#exBar").style.width = "100%"; $("#exMsg").innerHTML = ""; $("#exMsg").append(tr("完成：", "Done: "), el("a", { href: "/p/" + s2.file, target: "_blank", text: s2.file }));
  };
  poll();
}

// ------------------------------------------------------------------ wiring
function setIn() { S.inT = Math.min(S.t, (S.outT ?? S.P.duration) - 0.1); S.loop = $("#chkLoop").checked = true; loopLabel(); S.need = true; }
function setOut() { S.outT = Math.max(S.t, (S.inT ?? 0) + 0.1); S.loop = $("#chkLoop").checked = true; loopLabel(); S.need = true; }
function loopLabel() { const [a, b] = loopRange(); $("#loopInfo").textContent = S.inT != null || S.outT != null ? `${a.toFixed(2)}–${b.toFixed(2)}s` : tr("整片", "whole"); }

function syncVolUI() {
  const pct = Math.round(S.volume * 100);
  $("#volSlider").value = pct;
  $("#volVal").textContent = S.muted ? "0%" : pct + "%";
  $("#btnVol").textContent = S.muted || pct === 0 ? "🔇" : pct < 50 ? "🔉" : "🔊";
  setMasterVolume(S.volume, S.muted);
}

function wire() {
  $("#btnPlay").onclick = () => (S.playing ? pause() : play());
  $("#btnPrev").onclick = () => seek((Math.round(S.t * S.P.fps) - 1) / S.P.fps);
  $("#btnNext").onclick = () => seek((Math.round(S.t * S.P.fps) + 1) / S.P.fps);
  $("#btnVol").onclick = () => {
    S.muted = !S.muted;
    if (!S.muted && S.volume === 0) S.volume = 0.8;
    localStorage.setItem("xsheet.muted", S.muted ? "1" : "0");
    localStorage.setItem("xsheet.volume", String(S.volume));
    syncVolUI();
  };
  $("#volSlider").oninput = () => {
    S.volume = +$("#volSlider").value / 100;
    S.muted = S.volume === 0;
    localStorage.setItem("xsheet.volume", String(S.volume));
    localStorage.setItem("xsheet.muted", S.muted ? "1" : "0");
    syncVolUI();
  };
  syncVolUI();
  $("#chkLoop").onchange = () => { S.loop = $("#chkLoop").checked; };
  $("#btnIn").onclick = setIn; $("#btnOut").onclick = setOut;
  $("#btnClrLoop").onclick = () => { S.inT = S.outT = null; loopLabel(); S.need = true; };
  $("#btnUndo").onclick = () => { if (!undo()) status(tr("沒有可以復原的步驟", "Nothing to undo")); };
  $("#btnRedo").onclick = () => redo();
  $("#btnSave").onclick = save;
  $("#btnExport").onclick = exportMp4;
  $("#btnHelp").onclick = () => toggleHelp();
  $("#btnQuickHelp").onclick = () => toggleHelp(true);
  $("#helpClose").onclick = () => toggleHelp(false);
  $("#helpBox").onclick = (ev) => { if (ev.target === $("#helpBox")) toggleHelp(false); };
  $("#btnQuickReload").onclick = () => $("#btnReload").click();
  $("#aspect").value = S.aspect;
  $("#aspect").onchange = () => { S.aspect = $("#aspect").value; localStorage.setItem("xsheet.aspect", S.aspect); resizeStage(); S.need = true; buildPanel(); };
  $("#exClose").onclick = () => ($("#exportBox").hidden = true);
  $("#btnReload").onclick = async () => { if (S.dirty && !confirm(tr("有還沒儲存的修改，確定丟掉？", "Discard unsaved changes?"))) return; pause(); await loadProject(); };
  $("#btnLang").onclick = () => { S.lang = S.lang === "en" ? "zh" : "en"; localStorage.setItem("xsheet.lang", S.lang); applyLang(); buildPanel(); loopLabel(); setView(S.v0, S.vd ?? S.P.duration); S.need = true; };
  $("#zoomIn").onclick = () => { const D = S.vd ?? S.P.duration, nd = D / 1.6; setView(S.t - (S.t - S.v0) * nd / D, nd); };
  $("#zoomOut").onclick = () => { const D = S.vd ?? S.P.duration, nd = D * 1.6; setView(S.t - (S.t - S.v0) * nd / D, nd); };
  $("#zoomFit").onclick = () => setView(0, S.P.duration);
  document.addEventListener("click", (ev) => { const b = ev.target.closest("button"); if (b) b.blur(); });
  addEventListener("keydown", (ev) => {
    const tag = ev.target.tagName, typing = (tag === "INPUT" && !["range", "checkbox", "color"].includes(ev.target.type)) || tag === "TEXTAREA" || tag === "SELECT";
    if (typing) return;
    const k = ev.key.toLowerCase(), mod = ev.ctrlKey || ev.metaKey;
    if (mod && k === "z") { ev.preventDefault(); ev.shiftKey ? redo() : undo(); }
    else if (mod && k === "y") { ev.preventDefault(); redo(); }
    else if (mod && k === "s") { ev.preventDefault(); save(); }
    else if (mod && k === "b") { ev.preventDefault(); $("#btnTogglePanel").click(); }
    else if (mod && k === "j") { ev.preventDefault(); $("#btnToggleSheet").click(); }
    else if (k === " ") { ev.preventDefault(); S.playing ? pause() : play(); }
    else if (k === "m") { ev.preventDefault(); $("#btnVol").click(); }
    else if (ev.key === "ArrowLeft" && ev.target.type !== "range") { ev.preventDefault(); $("#btnPrev").click(); }
    else if (ev.key === "ArrowRight" && ev.target.type !== "range") { ev.preventDefault(); $("#btnNext").click(); }
    else if (ev.key === "Home") seek(0);
    else if (k === "i") setIn(); else if (k === "o") setOut();
    else if (k === "l") { $("#chkLoop").click(); }
    else if ((ev.key === "Delete" || ev.key === "Backspace") && S.sel) {
      const s = S.sel, P = S.P; const list = { clip: P.clips, line: P.dialogue, cam: P.camera }[s.type];
      if (list && list[s.i]) { ev.preventDefault(); pushUndo(); list.splice(s.i, 1); select(null); changed({ structure: true }); }
    } else if (ev.key === "?") { ev.preventDefault(); toggleHelp(); }
    else if (ev.key === "Escape") { if (!$("#helpBox").hidden) toggleHelp(false); else select(null); }
  });
  addEventListener("beforeunload", (ev) => { if (S.dirty) { ev.preventDefault(); ev.returnValue = ""; } });
  addEventListener("resize", () => { resizeStage(); resizeSheet(); });
  // splitter between stage and timesheet (+ collapsible)
  const sp = $("#splitter"); let dy = null;
  let sheetH = +localStorage.getItem("xsheet.sheetH") || 240;
  let sheetCollapsed = localStorage.getItem("xsheet.sheetCollapsed") === "1";
  const applySheet = (h, collapsed = false) => {
    sheetCollapsed = collapsed;
    if (!collapsed) { sheetH = clamp(h, 120, innerHeight * 0.75); localStorage.setItem("xsheet.sheetH", sheetH); }
    localStorage.setItem("xsheet.sheetCollapsed", collapsed ? "1" : "0");
    document.body.classList.toggle("sheet-collapsed", collapsed);
    document.body.style.gridTemplateRows = collapsed ? "46px 1fr 0px 0px" : `46px 1fr 6px ${sheetH}px`;
    $("#btnToggleSheet").classList.toggle("on", !collapsed);
    resizeStage(); resizeSheet();
  };
  applySheet(sheetH, sheetCollapsed);
  $("#btnToggleSheet").onclick = () => applySheet(sheetH, !sheetCollapsed);
  sp.addEventListener("pointerdown", (ev) => { dy = ev.clientY + $("#sheet").clientHeight; sp.setPointerCapture(ev.pointerId); sp.classList.add("on"); });
  sp.addEventListener("pointermove", (ev) => { if (dy != null) { const h = dy - ev.clientY; if (h < 70) applySheet(sheetH, true); else applySheet(h, false); } });
  sp.addEventListener("pointerup", () => { dy = null; sp.classList.remove("on"); });
  sp.addEventListener("dblclick", () => applySheet(240, false));

  // VS Code-style resizable & collapsible right sidebar (inner content stays fixed width, never reflows)
  const vsp = $("#vSplitter"), mainEl = $("#main"); let dx = null;
  let panelW = +localStorage.getItem("xsheet.panelW") || 360;
  let panelCollapsed = localStorage.getItem("xsheet.panelCollapsed") === "1";
  const applyPanel = (w, collapsed = false) => {
    panelCollapsed = collapsed;
    if (!collapsed) { panelW = clamp(w, 120, Math.max(360, innerWidth * 0.6)); localStorage.setItem("xsheet.panelW", panelW); }
    localStorage.setItem("xsheet.panelCollapsed", collapsed ? "1" : "0");
    mainEl.classList.toggle("panel-collapsed", collapsed);
    if (!collapsed) mainEl.style.gridTemplateColumns = `1fr 6px ${panelW}px`;
    $("#btnTogglePanel").classList.toggle("on", !collapsed);
    resizeStage(); resizeSheet();
  };
  applyPanel(panelW, panelCollapsed);
  $("#btnTogglePanel").onclick = () => applyPanel(panelW, !panelCollapsed);
  vsp.addEventListener("pointerdown", (ev) => { dx = ev.clientX + $("#panel").clientWidth; vsp.setPointerCapture(ev.pointerId); vsp.classList.add("on"); });
  vsp.addEventListener("pointermove", (ev) => { if (dx != null) { const w = dx - ev.clientX; if (w < 90) applyPanel(panelW, true); else applyPanel(w, false); } });
  vsp.addEventListener("pointerup", () => { dx = null; vsp.classList.remove("on"); });
  vsp.addEventListener("dblclick", () => applyPanel(360, false));
  on("changed", (o) => { $("#dirty").hidden = false; $("#ptitle").textContent = S.P.title; updateEmptyGuide(); if (o.structure || o.audio) restartAudio(); });
  on("selectionEdited", restartAudio);          // a line / clip was dragged on the timesheet
  on("dropAsset", async ({ rel, x, y }) => {
    const sp2 = await spriteAsync(rel); if (!sp2 || sp2.missing) return;
    const scale = +Math.min(1, (S.P.size[1] * 0.3) / sp2.h).toFixed(3), id = "prop" + (S.P.props.length + 1) + "_" + Date.now().toString(36).slice(-3);
    pushUndo(); S.P.props.push({ id, name: rel.split("/").pop().replace(/\.[^.]+$/, ""), src: rel, x: Math.round(x - sp2.ax * scale), y: Math.round(y - sp2.ay * scale), scale, z: 45, t_in: 0 });
    changed({ structure: true }); select({ type: "prop", id });
  });
}

applyLang(); wire(); initPointer(); initSheet(seek); setExplode(0);

/* programmatic API for AI Agents, Playwright scripts, and automated testing */
window.__xsheet = Object.assign(window.__xsheet || {}, {
  ready: false,
  getState: () => ({ ready: !!window.__xsheet.ready, t: S.t, playing: S.playing, dirty: S.dirty, aspect: S.aspect, explode: S.explode, exact: !!S.exact, lang: S.lang, sel: S.sel, duration: S.P ? S.P.duration : 0 }),
  getProject: () => (S.P ? JSON.parse(JSON.stringify(S.P)) : null),
  setProject: (next) => { pushUndo(); S.P = normalize(JSON.parse(JSON.stringify(next))); changed({ structure: true }); return true; },
  seek, play, pause, select, showTab, setExplode, setExact,
  setHidden: (key, v = true) => { S.hidden[key] = !!v; S.need = true; buildPanel(); return true; },
  setAspect: (a) => { if (a !== "16:9" && a !== "9:16") return false; S.aspect = a; $("#aspect").value = a; localStorage.setItem("xsheet.aspect", a); resizeStage(); S.need = true; buildPanel(); return true; },
  applyVariant: applyVariantById,
  save,
  reload: () => { pause(); return loadProject(); },
  validate: () => fetch("/api/validate").then((r) => r.json()),
});

loadProject().then(() => requestAnimationFrame(loop)).catch((e) => { console.error(e); status(tr("載入失敗：", "Load failed: ") + e.message); });
