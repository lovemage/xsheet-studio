// Entry: load the project, wire header / transport / keyboard, run the frame loop.
import { S, on, emit, tr, changed, pushUndo, undo, redo, select } from "./state.js";
import { $, clamp, el } from "./util.js";
import { spriteAsync, pending } from "./assets.js";
import { setupStage, renderStage, resizeStage, initPointer, setExplode } from "./stage.js";
import { drawSheet, initSheet, resizeSheet, setView } from "./timeline.js";
import { buildPanel, refreshFiles, syncPanel, loadVariants } from "./panel.js";
import { startAudio, stopAudio, preload, audioMissing, loadAudioFor } from "./audio.js";
import { normalize } from "./timing.js";

let clock = null;

function applyLang() {
  document.documentElement.lang = S.lang === "en" ? "en" : "zh-Hant";
  document.querySelectorAll("[data-zh]").forEach((e) => { const v = S.lang === "en" ? e.dataset.en : e.dataset.zh; if (e.dataset.attr) e.setAttribute(e.dataset.attr, v); else e.textContent = v; });
  $("#btnLang").textContent = S.lang === "en" ? "中文" : "EN";
}

async function loadProject() {
  S.P = normalize(await fetch("/api/project").then((r) => r.json()));
  await refreshFiles(); await loadVariants();
  document.title = `${S.P.title} — xsheet-studio`; $("#ptitle").textContent = S.P.title;
  setupStage();
  const rels = [...Object.values(S.P.characters).flatMap((C) => Object.values(C.cels)), ...S.P.props.map((p) => p.src)];
  let n = 0; status(tr("載入圖片…", "Loading images…"));
  await Promise.all(rels.map((r) => spriteAsync(r).finally(() => status(`${tr("載入圖片", "Loading images")} ${++n}/${rels.length}`))));
  preload();
  S.dirty = false; $("#dirty").hidden = true; S.v0 = 0; S.vd = null; setView(0, S.P.duration);
  buildPanel(); resizeSheet(); S.sheetDirty = true; S.need = true;
  status(tr("就緒：拖曳角色／道具可移位；雙擊時間表的角色軌道可加入動作", "Ready — drag characters / props to move them; double-click a character track to add an action"));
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
  if ($("#chkVoice").checked && audioMissing(S.P).length) {      // never start with silent lines
    status(tr("載入聲音中…", "Loading audio…"));
    await loadAudioFor(S.P);
    if (tok !== playToken || !S.playing) return;
    status(tr("聲音已載入", "Audio loaded"));
  }
  clock = startAudio(S.t, $("#chkVoice").checked);
}
function pause() { S.playing = false; playToken++; clock = null; $("#btnPlay").textContent = "▶"; stopAudio(); }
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
  const r = await fetch("/api/render?fps=" + $("#exportFps").value + (S.aspect === "9:16" ? "&vertical=1" : ""), { method: "POST" }), j = await r.json().catch(() => ({}));
  if (!r.ok) { $("#exStage").textContent = tr("無法開始", "Could not start"); $("#exMsg").textContent = j.error || r.status; return; }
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

function wire() {
  $("#btnPlay").onclick = () => (S.playing ? pause() : play());
  $("#btnPrev").onclick = () => seek((Math.round(S.t * S.P.fps) - 1) / S.P.fps);
  $("#btnNext").onclick = () => seek((Math.round(S.t * S.P.fps) + 1) / S.P.fps);
  $("#chkVoice").onchange = () => { if (S.playing) { pause(); play(); } };
  $("#chkLoop").onchange = () => { S.loop = $("#chkLoop").checked; };
  $("#btnIn").onclick = setIn; $("#btnOut").onclick = setOut;
  $("#btnClrLoop").onclick = () => { S.inT = S.outT = null; loopLabel(); S.need = true; };
  $("#btnUndo").onclick = () => { if (!undo()) status(tr("沒有可以復原的步驟", "Nothing to undo")); };
  $("#btnRedo").onclick = () => redo();
  $("#btnSave").onclick = save;
  $("#btnExport").onclick = exportMp4;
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
    else if (k === " ") { ev.preventDefault(); S.playing ? pause() : play(); }
    else if (ev.key === "ArrowLeft" && ev.target.type !== "range") { ev.preventDefault(); $("#btnPrev").click(); }
    else if (ev.key === "ArrowRight" && ev.target.type !== "range") { ev.preventDefault(); $("#btnNext").click(); }
    else if (ev.key === "Home") seek(0);
    else if (k === "i") setIn(); else if (k === "o") setOut();
    else if (k === "l") { $("#chkLoop").click(); }
    else if ((ev.key === "Delete" || ev.key === "Backspace") && S.sel) {
      const s = S.sel, P = S.P; const list = { clip: P.clips, line: P.dialogue, cam: P.camera }[s.type];
      if (list && list[s.i]) { ev.preventDefault(); pushUndo(); list.splice(s.i, 1); select(null); changed({ structure: true }); }
    } else if (ev.key === "Escape") select(null);
  });
  addEventListener("beforeunload", (ev) => { if (S.dirty) { ev.preventDefault(); ev.returnValue = ""; } });
  addEventListener("resize", () => { resizeStage(); resizeSheet(); });
  // splitter between stage and timesheet
  const sp = $("#splitter"); let dy = null;
  const apply = (h) => { h = clamp(h, 120, innerHeight * 0.75); document.body.style.gridTemplateRows = `46px 1fr 6px ${h}px`; localStorage.setItem("xsheet.sheetH", h); resizeStage(); resizeSheet(); };
  const saved = +localStorage.getItem("xsheet.sheetH"); if (saved) apply(saved);
  sp.addEventListener("pointerdown", (ev) => { dy = ev.clientY + $("#sheet").clientHeight; sp.setPointerCapture(ev.pointerId); sp.classList.add("on"); });
  sp.addEventListener("pointermove", (ev) => { if (dy != null) apply(dy - ev.clientY); });
  sp.addEventListener("pointerup", () => { dy = null; sp.classList.remove("on"); });
  sp.addEventListener("dblclick", () => apply(240));
  on("changed", (o) => { $("#dirty").hidden = false; $("#ptitle").textContent = S.P.title; if (o.structure || o.audio) restartAudio(); });
  on("selectionEdited", restartAudio);          // a line / clip was dragged on the timesheet
  on("dropAsset", async ({ rel, x, y }) => {
    const sp2 = await spriteAsync(rel); if (!sp2 || sp2.missing) return;
    const scale = +Math.min(1, (S.P.size[1] * 0.3) / sp2.h).toFixed(3), id = "prop" + (S.P.props.length + 1) + "_" + Date.now().toString(36).slice(-3);
    pushUndo(); S.P.props.push({ id, name: rel.split("/").pop().replace(/\.[^.]+$/, ""), src: rel, x: Math.round(x - sp2.ax * scale), y: Math.round(y - sp2.ay * scale), scale, z: 45, t_in: 0 });
    changed({ structure: true }); select({ type: "prop", id });
  });
}

applyLang(); wire(); initPointer(); initSheet(seek); setExplode(0);
loadProject().then(() => requestAnimationFrame(loop)).catch((e) => { console.error(e); status(tr("載入失敗：", "Load failed: ") + e.message); });
