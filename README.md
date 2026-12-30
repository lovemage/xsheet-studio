# XSheet Studio：賽璐珞動畫編輯器

這是 [xsheet-studio](https://github.com/lovemage/xsheet-studio) 裡的賽璐珞動畫編輯器。想在網頁上註記、和 AI Agent 一起做影片或遊戲，請看 [NoteBridge](https://github.com/lovemage/xsheet-studio#readme)。

**用 AI 生成的「靜態圖」做出可以精細調整的賽璐珞動畫。**
不用再對影片生成模型一抽再抽：角色、場景、光線、天氣、走位、劇本全部變成可以拉的滑桿和可以換的模板。

[English README](README.en.md)

![XSheet Studio 的輸出範例](docs/cover.png)

## 快速開始

需要：Python 3.9+、[ffmpeg](https://ffmpeg.org/)（在 PATH 裡）、Chrome／Edge／Firefox。

```bash
git clone -b cel-editor --single-branch --depth 1 https://github.com/lovemage/xsheet-studio.git
cd xsheet-studio
pip install -r requirements.txt

# 打開範例（奶茶店對話）
python -m xsheet serve examples/milk-tea
```

瀏覽器會自動打開 `http://127.0.0.1:8765/`。按空白鍵播放，再試試拖動角色、在「場景 → 模板」換劇本／換天氣／把貓換成柴犬、拉分解檢視。
按右上角「匯出 MP4」，影片會出現在 `examples/milk-tea/out/`。

Windows 也可以直接點兩下 `start.bat`。

### 範例裡的模板

| 模板 | 選項 |
|---|---|
| 劇本 | 點餐考試篇／飲料名字太羞恥篇／什麼都賣完了篇／結帳連環套路篇（各自帶預設組合） |
| 天氣與時段 | 晴天／傍晚／雨天／晚上／雨夜 |
| 店面 | 奶茶小鋪／和風木屋／復古夜市／現代咖啡館 |
| 廣告旗 | 冰珍珠奶茶／波霸奶茶／椰果珍珠 |
| 客人造型 | 馬尾淺藍襯衫／粉色鮑伯黃帽 T／原宿糖果風／豹紋名媛風 |
| 路過的動物 | 胖橘貓／黑貓／柴犬 |
| 店員 | 男店員（棒球帽、綠圍裙）／女店員（頭巾、磚紅圍裙，連配音一起換） |

指令列也能直接組合輸出，例如批次做不同版本：

```bash
python -m xsheet render examples/milk-tea --variant script=s3 --variant weather=rainy_night --variant pet=shiba
```

### 做你自己的片（推薦交給 AI Agent 執行，人類負責審核）

把專案交給任何 Coding Agent（Claude Code、Codex、Antigravity、Cursor…），請它閱讀 [AGENTS.md](./AGENTS.md) 與 [AI Agent 使用教學](docs/agent-guide.md)，就能自動完成以下流程：

```bash
python -m xsheet new my-scene          # 1. 建立空白專案
# 2. Agent 放入背景、角色透明 PNG 差分（見 docs/ai-image-guide.md）與台詞音檔，寫入 project.json
python -m xsheet build my-scene --layout --blinks   # 3. 自動量台詞長度、算嘴型、排時間軸、生眨眼
python -m xsheet validate my-scene --json           # 4. 驗證無缺檔與參考錯誤
python -m xsheet render my-scene --preview 1 10 25  # 5. 抽幀讓 Agent 視覺自檢
python -m xsheet serve my-scene                     # 6. 人類打開編輯器審核：調位置／大小／光線／時間軸，一鍵 60fps 匯出
```

角色圖片命名規則（詳見 [AI 生圖指南](docs/ai-image-guide.md)）：
```
stand_closed / stand_half / stand_open / stand_blink  → ☺ default（平常的臉）
smile_closed, smile_open …                            → ☺ smile（另一組表情）
walk_01 … walk_08                                     → ▶ walk
wave_a, wave_b                                        → ▶ wave
```

### 指令列

```bash
python -m xsheet render my-scene --fps 60           # 輸出 out/my-scene_60fps.mp4（編輯器預設 60fps）
python -m xsheet render my-scene --preview 3.5 12   # 只輸出這幾秒的單張圖
python -m xsheet render my-scene --variant weather=night   # 套用模板後輸出
python -m xsheet render my-scene --vertical            # 9:16 直式，鏡頭自動跟著說話的人
python -m xsheet build  my-scene --layout --blinks  # 重新量台詞長度與嘴型、依序排好、產生眨眼
python -m xsheet tts    my-scene --yes              # （選用）用 fal.ai MiniMax 生成台詞語音，需要 FAL_KEY
python -m xsheet gen my-scene --char mina            # 用 Nano Banana 3 畫 shots.json 裡缺的圖（agy；--backend print 只印提示詞）
python -m xsheet host-build my-scene --char mina     # 原圖 → 對齊的圖層＋檢查表，登記成分層主持人
python -m xsheet pose-sheet poses.png --actions walk:8 jump:4 wave:4   # 火柴人姿勢表
python -m xsheet sheet my-scene --char mini --src motion.png --grid 4x4 --actions walk:8 jump:4 wave:4   # 一張圖 → 連續動作
python -m xsheet live-check my-scene --char mina     # 檢查 Live 動作會動到哪些地方
python -m xsheet validate my-scene --json           # 檢查缺檔、參考與時間範圍（含 anim: 動畫原則提醒）
python -m xsheet audit my-scene                     # 擠壓面積守恆、跳躍弧線、同一格重渲是否一致
python -m xsheet audit my-scene/out/my-scene_30fps.mp4 --deshake --plot audit.png   # 動作曲線：抓出線性等速與太短的停頓
python -m unittest discover -s tests                # 動畫原則與編輯器預覽一致性的自動測試
python -m xsheet layers poster.png --names "back hair" "body" --yes   # （選用、付費）用 Gemini API 把一張圖拆成透明圖層
```

### AI Agent 自動化操作

本專案完全支援 CLI / Coding Agent、HTTP REST API 與 Browser / Playwright Agent（內建 `window.__xsheet` 與 `data-testid`），詳見 [AGENTS.md](./AGENTS.md) 與 [AI Agent 使用教學](docs/agent-guide.md)。

## v2.2 專為 Nano Banana 3 最佳化

![分層主持人與連續動作表的實際輸出](docs/host-demo.gif)

上面這段由程式渲染，沒有用影片生成模型。角色 Mina 的圖都由 Nano Banana 3 生成，原圖就在 repo 裡。

- **分層主持人**：對同一張圖做幾次修改，程式就能相減出手臂、頭髮、眼睛、嘴巴等圖層。手勢會經過中間動作再落定，頭髮有彈簧，表情和嘴型各自切換。
- **連續動作表**：一張圖畫 16 格姿勢，程式去背、對齊腳底，直接變成走路、跳躍、揮手。
- **新指令**：`gen`、`host-build`、`pose-sheet`、`sheet`、`layers`。

```bash
pip install -r requirements-vlog.txt
python -m xsheet serve examples/host-demo
```

完整步驟與限制：[docs/host-mode.md](docs/host-mode.md)

![editor](docs/editor.jpg)

---

## 為什麼選擇賽璐珞動畫？

影片生成模型（Sora、Kling、Runway、Veo…）很強，但拿來做「有劇情、有對白、要改很多次」的短片時，會一直遇到同樣的問題：
人物每一段長得不一樣，衣服會變，背景會飄，嘴型對不上。想改一個小地方，只能整段重新生成，一直抽卡。

xsheet-studio 換一個方法：**AI 只負責畫「靜態的分層原畫」和配音，動起來這件事交給程式。** 這就是日本商業動畫用了幾十年的工法：律表（X-sheet）＋賽璐珞分層。

### 1. 全部都能控制，不用再抽卡
位置、大小、前後順序、顏色、受光、天氣（晴天／傍晚／雨天／晚上／雨夜）、鏡頭推拉、每個動作從第幾秒開始⋯⋯全部都是參數。
要改的話，**拉一下滑桿、拖一下時間表就好，馬上看到結果**。不必回到影片模型重新生成，也不用祈禱這次運氣好。

### 2. 角色和場景絕對一致
每個角色就是那幾張圖，背景就是那一張圖。**不會變臉、不會換衣服、不會多一根手指、背景不會飄移。**
第 1 秒和第 60 秒是同一個人，第 1 集和第 10 集也是。

### 3. 一套素材，變出幾百個版本

![四個劇本各自的預設組合，全部來自同一套素材](docs/variants.png)

同一個場景可以做成**模板**：換劇本、換天氣、換店面、換廣告旗、換角色造型、把貓換成狗、換一位店員，都是點一下的事，而且可以混搭。
每個劇本都有自己的**預設組合**（例如「結帳篇」預設是晚上的和風木屋、豹紋名媛風客人），選了之後每一項還能自己再換。
範例專案內建 4 個劇本 × 5 種天氣 × 4 種店面 × 3 款旗子 × 4 種客人造型 × 3 種動物 × 2 位店員，一共 **5,760 種組合**，每一種都能直接匯出成片。

### 4. 對嘴準確，改畫面也不會動到對嘴
聲音是整支片的時間主軸（聲音鎖定）。嘴型（閉／半開／全開）由音量自動算出、逐格對齊。
你移動角色、換天氣、加道具，對嘴都不會跑掉。

### 5. 任何 TTS、任何生圖 AI 都能用
- **配音**：自己錄、或任何 TTS 模型（ElevenLabs、MiniMax、Azure、OpenAI、GPT-SoVITS⋯⋯）都可以。把聲音檔丟進來，**對齊和嘴型由程式自動處理**，不必另外標時間。
  範例使用 [fal.ai](https://fal.ai) 上的 **MiniMax speech-2.8-hd** 預設聲線（也附了一鍵生成指令）。
- **圖片**：Midjourney、GPT image、Gemini、Flux、Stable Diffusion、Codex⋯⋯哪個順手就用哪個。
xsheet-studio 只提供骨架，**素材、角色、背景、風格都是你的**。

### 6. 成本固定，之後的修改全部免費
每個角色只要生成一次（一張基礎圖＋嘴型／眨眼差分＋幾組動作）。之後不管改幾百次，都在本機即時完成，不花任何 API 費用。

### 7. 同一份專案，每次輸出都一模一樣
一個 `project.json` 描述整支片。同樣的檔案永遠渲染出同樣的畫面（連雨滴位置都一樣），可以放進 git 做版本管理、跟別人協作、日後再改。

### 8. 畫質和長度不受影片模型限制
原生 1080p（或你要的尺寸）、30／60 fps 輸出，沒有 AI 影片常見的閃爍和糊化，片長也不受「每段幾秒」的限制。

### 9. 橫式、直式一鍵切換
同一個專案可以輸出 16:9，也可以輸出 **9:16 直式**（Shorts／Reels／TikTok）。直式的鏡頭會**自動對準正在說話的人**，換人說話時平順地移過去，表情反應（例如三條線）也會切過去；放大倍率、切換速度、字幕位置都能調整。

### 10. 保留手作動畫的質感
角色換圖照傳統的「一拍二」（每張圖停 2 格）。運鏡、光線、布料飄動則以 30fps 以上的全幀率平滑運算，跟日本 TV 動畫的做法一樣。

### 11. 內建「程式碼驅動動態與特效」（零影片 AI 也能拍出動作感）
在 `project.json` 裡用參數就能直接加上以下動態與特效：
- **道具拋物線／漂浮／旋轉／特效輪播**：`props[].motion`（位移、拋物線、正弦浮動、旋轉、縮放）與 `props[].frames`（多張水花／火花／煙霧 Sprite 循環）。
- **色相動態變色**：角色與道具支援 `hue_shift` / `hue_keyframes`（不必重畫圖就能讓服裝或發光物件即時變色）。
- **水面程式碼波動**：`look.water_ripple` 讓單張靜態河面／海面背景即時產生自然水波紋。
- **CCTV 監視器濾鏡**：`look.cctv` 一鍵套用單色冷綠／青監視器色調＋水平掃描線＋微噪點。
- **日漫速度線與撞擊震動**：`effects.speedlines` 動作集中線＋`camera[].shake` 撞擊衰減震動。
- **雙語字幕**：`dialogue[].text2` 原生支援主副兩行雙語字幕（例如英主中副、泰主英副）。

### 12. 內建迪士尼 12 動畫原則（不再是「只排姿勢＋線性補間」）
依 KANA「AI × 迪士尼 12 原則」對照影片逐格量測後實作，見 [docs/animation-principles.md](docs/animation-principles.md)：
- **慢入慢出與弧線**：`move.ease`／`ease_x`／`ease_y`、`move.arc`（跳躍 X 等速、Y 走重力拋物線，自帶滯空感）。
- **擠壓與拉伸**：`squash` 關鍵格，以腳底為錨點、面積守恆（`sx = 1/sy`）。
- **攝影表時間**：動作可設 `rate`（30＝一拍一，給拖影／接觸格）與逐張 `timing: [3, 1, 1, 4]`。
- **跟隨動作**：`props[].follow` 把頭髮、尾巴、圍巾掛在角色上，240 Hz 彈簧，停下後再晃 2–3 次。
- **重量與發力**：`tremble` 身體 1–2 px 微震、頭部鎖定不動。
- **拖影、衝擊震動、墨線漫符**：`smear`（最快 1–2 格）、衝擊式 `camera[].shake`、`effects.fx`（揚塵／驚嚇線／汗滴／衝擊環）。
- **自動驗收**：`validate` 的 `anim:` 提醒、`audit` 專案檢查（面積、弧線、可重現）與影片動作曲線（抓出線性等速平台）。
- **示範**：`examples/principles-demo`，加上 `--variant style=before` 就能輸出同一場戲的線性 BEFORE 版做對照。
- Agent 會自動載入 `.claude/skills/animation-principles/SKILL.md` 的動畫流程。

### 13. Live 角色動作：眼睛、嘴巴連續變形，頭跟著語氣動，髮絲有彈簧（v2.1）
借用 [Keshin2D](https://github.com/rotejin/Keshin2D)（ろてじん，MIT）「不換圖、改形狀」的想法，但不用拆部件、不用重畫：直接用現有的「閉嘴／半開／張嘴／眨眼」差分。
- **嘴巴**：對嘴 cue 變成連續的張口值，在閉嘴→半開→張嘴之間用光流變形補中間格，不再一格跳一格。
- **眨眼**：上眼瞼往下壓（張開的眼睛逐格壓扁到下眼瞼），最後才換成閉眼圖，沒有半透明殘影。
- **頭部**：只動頭（身體不動）。說話時傾頭、轉頭幅度變大，語氣重音會點一下頭（頭部 2 px，不是全身上下跳）。
- **頭髮**：自動依髮色找出頭髮（也可給遮罩 PNG），髮根跟著頭，左右兩條阻尼 0.27 的彈簧讓髮梢晚半拍甩、回彈 1.5–2 下。
- **髮帶、圍巾、流蘇**：`parts` 指定顏色＋範圍，跟著頭髮的彈簧左右微擺（髮飾跟著頭、圍巾根部固定）。
- 角色加上 `"live": {}` 就能用，參數見 [docs/vlog-mode.md](docs/vlog-mode.md#live-motion)。


### 14. 換成你自己的角色（含 Live 動作）
任何角色都能換進來，不用改程式。Live 動作（連續眨眼／嘴型、擺頭、髮絲）會用到「頭在哪、頭髮是哪些像素」，所以換角色時照這 5 步走：

1. **準備圖**：每個姿勢 4 張、同一張畫布、頭的位置一致：`stand_closed.png`、`stand_half.png`、`stand_open.png`、`stand_blink.png`（`姿勢_嘴型`）。叫 AI「其他地方都不要動，只改嘴巴跟眼睛」；有點偏也沒關係，工具會對齊。
2. **放進專案**：寫進 `project.json` 的 `characters.<id>.cels / faces`，角色加上 `"live": {}`。
3. **一鍵檢查**：`python -m xsheet live-check <專案> --char <id>` → 產生 `out/live_check_<id>.png`：
   黃框＝會變形的嘴／眼、綠色＝會擺動的頭（點＝轉軸、橫線＝下巴）、洋紅＝會甩的頭髮、青色＝髮帶／圍巾。
   終端機會印出建議的 `"live"` 設定與警告；位置不對就改 `head.pivot / chin / x0 / x1`（原圖像素）。
4. **頭髮**：自動規則是給銀白、偏冷色的長髮（例如雪乃）。
   - 短髮或不想甩：`"hair": null`
   - 黑髮、棕髮，或衣服跟頭髮同色（警告「hair mask covers 70%」）：給遮罩 `"hair": {"mask": "assets/characters/<id>/hair_{pose}.png"}`（白＝頭髮，每個姿勢一張）
5. **髮帶、圍巾、流蘇**：`"parts": [{"box": [x0, y0, x1, y1], "rgb": {...}, "follow": "head" 或 "body"}]`，用 live-check 的青色確認只抓到它們。

眼鏡不用設定：眨眼只動「張眼／閉眼圖不一樣的像素」，兩張都黑的鏡框永遠不動。檢查完用 `python -m xsheet render <專案> --preview 1.0 2.5` 抽幾格看，再正式輸出。一鍵換主持人（`variants`）時，每個角色各自帶自己的 `live` 設定。

### 15. 分層主持人與連續動作表（v2.2，Nano Banana 3）

![對同一張圖的修改，以及拆出來的圖層](docs/host-layers.png)

Nano Banana 3 改圖時，沒提到的線條幾乎不動（範例 18 張圖的偏移最多 0.27 px），所以兩張圖相減就是一個圖層，被擋住的地方也已經畫好。
- **手勢**：`{"char": "mina", "gesture": "wave", "t0": 0.4, "t1": 2.7}`。`smooth` 經過中間動作，適合解釋；`snap` 俐落甩手，適合數重點。
- **連續動作**：先用程式畫火柴人姿勢表，再請 Nano Banana 3 照著畫，一次得到 16 格。每格約 256 px，適合畫面中較小的全身角色。
- **生圖方式**：Antigravity CLI（`agy`）、Gemini 網頁＋剪貼簿、Gemini API，或只印提示詞貼到其他生圖 AI。
- **要注意**：Gemini API 本身沒有動畫輸出，連續動作是「一張圖畫很多格」。API 相關指令依官方文件撰寫，目前只用模擬回應測過。

> 適合：對話劇、短劇、系列梗圖短片、教學角色、Vtuber 風格短片、廣告短片、雙語互動動畫。
> 不適合單獨完成的：大幅度 3D 轉鏡或超複雜連續格鬥。這些鏡頭可以用影片模型做，之後再接進來混合剪輯。

---

## 畫面裡有什麼（為「Agent 製作＋人類審核微調」設計）

編輯器預設只保留人類審核與微調最常用的功能；進階設定預設收合，建置專案與素材管理交給 AI Agent 透過 CLI／API 完成。

| 區塊 | 功能 |
|---|---|
| 舞台 | 即時預覽；直接拖曳角色、道具調整位置；支援即時**播放音量調整（`M` 靜音）** |
| 分解檢視 | 滑桿從 0 拉到 1，所有圖層展開成 3D，看清楚整個結構 |
| 場景 | **模板（一鍵換版本）**、圖層順序與眼睛預覽（背景／遮擋／專案資訊收在進階區） |
| 物件 | 角色／道具的**大小、位置 X/Y、前後順序**，以及片段／台詞／鏡頭時間微調（其餘收在進階區） |
| 光線 | **天氣一鍵切換**（晴天／傍晚／雨天／晚上／雨夜）與**角色受光顏色／強度**（細部調色與燈光收在進階區） |
| 鏡頭 | 推拉鏡頭、**9:16 直式（自動跟拍說話的人）**、字幕開關與字級 |
| 時間表（律表） | 聲音波形、台詞、每個角色的動作片段、鏡頭；可拖曳、裁切邊緣、點兩下加動作／加推鏡、區間循環 |
| 介面操作 | **VS Code 風格佈局**：`Ctrl+B` 收合／拖曳右側欄寬度（按鈕不重排）、`Ctrl+J` 收合下方時間表、`?` 看全部快捷鍵；右上角**一鍵 60fps 匯出 MP4** |

---

## 運作方式

```
AI 生成（一次）                     xsheet-studio（不限次數、本機）
────────────────                  ─────────────────────────────────────────────
角色基礎圖 + 嘴型／眨眼差分   ─┐
動作連續圖                     ├─▶  project.json (+ variants.json) ─▶ 編輯器（即時預覽、調整、換模板）
背景（無人物）                 │         │
台詞語音（任何 TTS）           ─┘         └──────▶ 渲染器 ─▶ PNG 影格 ─▶ ffmpeg ─▶ MP4
```

- **兩個時鐘**：換圖用 12fps 作畫時鐘（一拍二的手感）；運鏡、光線、布料、位移用真實時間（30／60fps 平滑）。
- **編輯器＝渲染器**：瀏覽器預覽是 `xsheet/render.py` 的逐行移植，看到什麼就輸出什麼。
- **去光暈**：AI 去背圖常有半透明白邊，載入時會自動收邊。
- **環境光**：所有角色乘上同一個環境色，再整體套用隨時間變化的調色、光斑和燈光，人物不會像貼上去的。

專案格式說明：[docs/project-format.md](docs/project-format.md)

---

## 範例素材

`examples/milk-tea/` 的角色、背景、旗子、動物圖由 OpenAI 圖像模型（透過 Codex CLI）生成。配音使用 MiniMax speech-2.8-hd（經 fal.ai）的預設聲線。這些素材僅供示範。

`examples/host-demo/` 的角色 Mina 由 Nano Banana 3 生成（Antigravity CLI 與 Gemini 網頁），背景由程式繪製。

## 🎬 實拍 Vlog 虛實融合模式（v2）

把卡通角色「站進」手機實拍的影片裡：影片底板、逐格鏡頭追蹤、從實拍切出的樹林／前景遮罩（字藏在樹後、人被前景擋住）、水面倒影字、地面透視字、自動環境光＋Light Wrap＋輪廓光、腳底陰影，以及 3D 五層爆炸拆解與透明背景主持人輸出。全程不用影片生成 AI。說明：[docs/vlog-mode.md](docs/vlog-mode.md)（`pip install -r requirements-vlog.txt`）。

## 授權

程式碼：MIT License（見 [LICENSE](./LICENSE)）。
