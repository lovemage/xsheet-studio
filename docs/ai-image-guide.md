# AI 生圖指南

xsheet-studio 不限定用哪個 AI 生圖，但**圖要「可以換著播」**：同一個角色的每張圖必須疊得起來，不能跳動。照下面做就不會出問題。
[English](ai-image-guide.en.md)

## 生素材的小撇步

1. **角色：連續生成整組動作。** 先定一張基準圖，之後每個動作、每張差分都拿它當參考、用「編輯」接著做，不要每張重新生成，角色才會一致。
2. **背景要分層。** 生背景前先想好：前景（會擋住角色的東西，例如櫃檯前板、旗子）、中景（角色站的位置）、後景（店面、牆、天空）各是什麼。前景之後用「遮擋」切出來，角色就能站在櫃檯後面。
3. **動物要插在哪一層，心裡要有數。** 路過的貓、狗是在旗子後面還是客人前面？不確定就直接問 AI 怎麼放比較合理，再用前後 z 調整。
4. **請 AI 整理角色設定圖，但一定要先審過。** 角色生好後，可以請 AI 整理一張設定圖（正面、3/4 側面、側面、背面、嘴型與眨眼）。設定圖要自己先看過、確認跟原圖一致再拿去用，否則後面整批動作都要重來，最浪費時間。

範例設定圖（本專案由 AI 生成）：[客人](character-sheets/sheet_student.png)、[店員](character-sheets/sheet_clerk.png)。

這些步驟都可以交給你的 AI Agent（Codex、Gemini、Claude Code…）用它們的生圖模型完成，流程見 [AGENTS.md](../AGENTS.md)。

## 共通規則

1. **同一張畫布**：同一個角色的所有圖用相同尺寸（例如 1024×1536），角色在畫布上的位置和大小一樣，腳底在同一條線上。
2. **透明背景**（PNG 有 alpha）。工具沒辦法的話，用純白 `#FFFFFF`，地上不要影子，再用任何去背工具處理。邊緣的半透明白邊不用管，編輯器載入時會自動收邊。
3. **差分一定要用「編輯」做**：先生成基礎圖，再把它當成來源圖做編輯，「只改嘴」「只改眼睛」。不要每張都重新生成，否則臉和衣服會跟著變。
4. **同一個畫風**：第二個角色用第一個角色的圖當風格參考，線條粗細和上色方式才會一致。
5. 生成後**自己檢查**：差分之間除了嘴／眼，其他地方應該一模一樣。

## 角色：基礎圖＋差分

| 檔名 | 內容 |
|---|---|
| `stand_closed.png` | 基礎圖：全身、閉嘴、眼睛張開 |
| `stand_half.png` | 從 stand_closed 編輯：嘴巴微開（說話中） |
| `stand_open.png` | 從 stand_closed 編輯：嘴巴張開（發「啊」） |
| `stand_blink.png` | 從 stand_closed 編輯：眼睛閉上，嘴巴跟基礎圖一樣 |

基礎圖提示詞範例：

```
Japanese TV-anime cel style, clean even dark-brown lineart, flat colours with one hard-edged shadow tone.
Full body, standing, whole character visible head to shoes, centred, small margin above head and below feet.
Portrait canvas 1024x1536, TRANSPARENT background, no floor shadow, no text.
Character: <年齡、髮型、服裝、拿著什麼>, body turned 3/4 toward the viewer's RIGHT, looking right.
Expression: <表情>. Mouth closed, eyes open.
```

差分提示詞範例（編輯模式，來源圖＝stand_closed）：

```
Edit this image. Change ONLY the mouth: slightly open, as if speaking.
Pose, outline, colours, hair, clothes, framing, canvas size and position must stay identical.
```

想要另一組表情（例如笑臉），就照同樣方式做 `smile_closed` / `smile_open` …，匯入時會自動變成「☺ smile」表情組。只有一張的表情（例如傻眼）也可以，在角色設定裡把它設成某個表情組的「閉嘴」就好。

## 角色：動作

| 動作 | 建議張數 | 檔名 |
|---|---|---|
| 走路循環 | 8 張（一拍二播放＝每步約 0.33 秒） | `walk_01` … `walk_08` |
| 停步 | 1 張 | `walk_stop` |
| 轉身 | 2 張 | `turn_1`, `turn_2` |
| 做事循環 | 2 張 | `work_a`, `work_b` |

提示詞重點：

```
Using <stand_closed.png> as the character reference, draw frame <n> of an 8-frame side-view walk cycle
(contact, down, passing, up …). Same canvas size, same scale, feet on the same baseline, transparent background.
```

走路圖腳底位置會隨步伐變化，可以在動作設定把「對齊」設成「腳底對齊（整組平均）」，身體就不會上下抖。

## Nano Banana 3：分層主持人與 16 格動作表

- **一次只改一個地方**，並寫明「其他線條的位置和大小都不要動」。先拿掉前面的東西（馬尾 → 手臂 → 瀏海），再加手勢。
- 純綠 `#00FF00` 背景，不要漸層和影子；手要離開頭髮和身體，才切得乾淨。
- 動作表附兩張參考圖：圖 1 是 `pose-sheet` 的火柴人，圖 2 是角色。

步驟與可以直接複製的提示詞：[host-mode.md](host-mode.md)、[shots.json](../examples/host-demo/assets/characters/mina/shots.json)

## 背景

- **不要有人物**。
- 預留角色會站的位置，畫面要乾淨。
- 會「擋住角色」的東西（櫃檯、桌子），前緣最好是清楚的直線，在 `project.json` 的 `occluders` 加上多邊形，再到編輯器「場景 → 遮擋（進階）」微調。
- 跟角色同一個畫風（日系動畫背景美術）。

```
Background art for a 2D cel-animation scene, Japanese TV-anime background painting, <時段與光線>.
Front view at standing eye level, camera level. NO people anywhere.
Left 45%: empty space for a standing character. Right 55%: a counter whose top edge is a straight horizontal
line at about 60% of the image height. No text, no logos, no watermark.
```

## 模板用的替換圖

要做「同一個角色換衣服／換髮色」或「把貓換成狗」的模板，**拿原本的每一張圖去編輯**，叫 AI 保持姿勢、位置和大小，只換造型。檔名維持一樣，放到另一個資料夾（例如 `assets/variants/pet_shiba/walk_01.png`），再寫進 `variants.json`。

```
Edit this image. Replace the cat with a chubby shiba inu in exactly the same pose, size and position
(same leg positions, same facing direction). Transparent background.
```

## 配音

任何 TTS 或自己錄都可以，一句一個檔案（mp3／wav）。放進 `audio/lines/`，寫進 `project.json` 的 `dialogue`，再執行 `python -m xsheet build <專案>`，嘴型會自動計算。
想用指令一次生成，可以在台詞上加 `tts` 設定，然後執行 `python -m xsheet tts <專案>`（使用 fal.ai MiniMax，需要 `FAL_KEY`）。
