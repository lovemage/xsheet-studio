# AI Agent 使用教學（繁體中文 / English）

`xsheet-studio` 的核心是純文字的 `project.json`（＋選用 `variants.json`），搭配無頭 CLI、本機 REST API 與瀏覽器 `window.__xsheet` 控制介面，因此 **任何 AI Agent（Claude Code、Codex、Antigravity、Cursor、Playwright Agent、n8n / Dify 工作流）** 都可以完整操作，從建專案、算嘴型、視覺自檢到匯出 16:9 與 9:16 成片全自動完成。

---

## 一、給使用者：一行召喚 Agent 範本

直接把以下其中一段貼給你的 AI Agent 即可：

### 1. 從零建立一支新短片
> 「請先閱讀這個 repo 的 `AGENTS.md` 和 `docs/project-format.md`。在 `my-scene/` 建立新的 xsheet-studio 專案，把我準備好的圖片和語音放進去，寫好 `project.json` 後執行 `python -m xsheet build my-scene --layout --blinks` 和 `python -m xsheet validate my-scene --json`。確認無錯誤後先用 `--preview` 抽 4 個關鍵時間點截圖自我檢查站位和字幕，最後幫我匯出 16:9 和 9:16 兩個 30fps MP4。」

### 2. 用範例模板批次出片
> 「請用 `xsheet-studio` 的 `examples/milk-tea` 專案，幫我把劇本 `s1` 到 `s4` 各自輸出 16:9 橫式和 9:16 直式兩個版本，檔案放到 `examples/milk-tea/out/`。」

### 3. 用 Nano Banana 3 做分層主持人
> 「請先閱讀 `docs/host-mode.md`，參考 `examples/host-demo` 的 `shots.json`，幫我的專案做一個新主持人：＿＿（描述角色）。先用 `gen` 生出基礎圖給我看，我確認後再生其他圖。`host-build` 完成後打開 `out/host_<id>.png` 檢查每一隻手和邊緣，有問題的圖用 `--redo` 重畫。需要付費的 `--yes` 先問我。」

### 4. 用審片板做影片或遊戲
> 影片：「請先閱讀 `.claude/skills/ai-film-workflow/SKILL.md` 和 `.claude/skills/notebridge-film/SKILL.md`，幫我做一支＿＿秒的短片，主題是＿＿。每一步都放到審片板，我通過後才做下一步。需要花點數的先問我。」

> 遊戲：「請先閱讀 `.claude/skills/notebridge-game/SKILL.md`，參考 `examples/notebridge-game`，幫我做一個小遊戲：＿＿。先把玩法計畫放上審片板，我通過後再出畫面，畫面通過後才寫程式。」

---

## 二、三種 Agent 操作模式

### 模式 A：檔案＋CLI Agent（最推薦，不需開瀏覽器）

1. **建立空白專案**
   ```bash
   python -m xsheet new my-scene --title "我的短片" --duration 30
   ```
2. **放入圖片與聲音**
   * 背景：`my-scene/assets/bg/bg.png`（建議 1920×1080、無人物）
   * 角色圖：`my-scene/assets/characters/<id>/`（透明 PNG，同角色畫布尺寸一致）
     * `stand_closed.png`、`stand_half.png`、`stand_open.png`、`stand_blink.png`
     * 其他表情：`smile_closed.png`、`speechless_closed.png`
     * 動作：`walk_01.png`～`walk_08.png`、`turn_1.png`、`turn_2.png`
   * 台詞語音：`my-scene/audio/lines/01_<char>.mp3`（或填好 `dialogue[].tts` 後執行 `python -m xsheet tts my-scene --yes`）
3. **編寫 `project.json`**（格式見 [project-format.md](project-format.md)）
4. **自動計算嘴型、對齊時間與眨眼**
   ```bash
   python -m xsheet build my-scene --layout --lead 1.0 --gap 0.35 --tail 1.5 --blinks
   ```
5. **結構與缺檔自檢**
   ```bash
   python -m xsheet validate my-scene --json
   ```
6. **抽幀視覺驗收（強烈建議）**
   ```bash
   python -m xsheet render my-scene --preview 1.0 6.0 15.0 28.0
   ```
   檢查 `my-scene/out/preview_*.png` 確認角色大小、位置、遮擋線與字幕是否正確。
7. **正式輸出 MP4**
   ```bash
   python -m xsheet render my-scene --fps 30
   python -m xsheet render my-scene --fps 30 --vertical
   ```

---

### 模式 B：HTTP REST API Agent（適合遠端腳本 / n8n / Dify）

啟動本機無頭伺服器：
```bash
python -m xsheet serve my-scene --port 8765 --no-browser
```

常用流程範例（`curl`）：
```bash
# 1. 上傳配音檔
curl -X POST "http://127.0.0.1:8765/api/upload?path=audio/lines/01_student.mp3&overwrite=1" \
  --data-binary "@01_student.mp3"

# 2. 更新 project.json
curl -X POST "http://127.0.0.1:8765/api/project" \
  -H "Content-Type: application/json" \
  --data-binary "@my-scene/project.json"

# 3. 一鍵重算全片對嘴、排版與眨眼
curl -X POST "http://127.0.0.1:8765/api/build?layout=1&blinks=1&lead=1.0&gap=0.35"

# 4. 驗證專案完整性
curl "http://127.0.0.1:8765/api/validate"

# 5. 啟動背景渲染並輪詢進度
curl -X POST "http://127.0.0.1:8765/api/render?fps=30&vertical=0"
curl "http://127.0.0.1:8765/api/render"
```

---

### 模式 C：Browser / Playwright Agent（視覺操作或錄製教學畫面）

打開 `http://127.0.0.1:8765/` 後，可直接透過 `window.__xsheet` 與語系無關的 `data-testid` 精準操控：

```js
// 等待編輯器載入完成
await page.waitForFunction(() => window.__xsheet?.ready === true);

// 套用模板、切換 3D 分解檢視或 9:16 直式
await page.evaluate(async () => {
  await window.__xsheet.applyVariant("script", "s2");
  window.__xsheet.setExplode(0.8);
  window.__xsheet.seek(12.5);
});

// 切換語系無關的分頁按鈕
await page.click('[data-testid="tab-look"]');
await page.click('[data-testid="preset-rainy"]');

// 存檔並驗證
const report = await page.evaluate(async () => {
  await window.__xsheet.save();
  return window.__xsheet.validate();
});
```

---

## English Quick Reference

See [AGENTS.md](../AGENTS.md) at the repository root for the compact English specification of all CLI commands, REST endpoints, `window.__xsheet` methods, and `data-testid` selectors.

Layered host prompt: "Read `docs/host-mode.en.md`. Using `examples/host-demo` as the template, make a new host for my project: ___. Draw the base picture first and show it to me before the other shots. After `host-build`, open `out/host_<id>.png`, check every hand and edge, and redraw bad shots with `--redo`. Ask before anything that needs `--yes`."
