# 分層主持人與連續動作表（v2.2）

[English](host-mode.en.md) ・ 範例：`examples/host-demo`（角色 Mina，由 Nano Banana 3 生成）

![改圖與拆出來的圖層](host-layers.png)

Nano Banana 3 有兩件事做得很好，這個版本就是照著這兩件事設計的：

1. **改圖時，沒提到的線條幾乎不動。** 範例 18 張圖對回原圖，偏移最多 0.27 px。所以「有雙馬尾」減掉「沒有雙馬尾」，剩下的就是雙馬尾圖層，而且後面被擋住的地方已經畫好了。
2. **一張圖可以畫 16 個連續姿勢**，人物長相一致。給它火柴人姿勢表，它就照著每一格畫。

| 你要的 | 用哪個 | 需要幾張圖 |
|---|---|---|
| 正面半身主持人：講話、手勢、表情、頭髮飄動 | **分層主持人**（`gen` → `host-build`） | 範例 19 張（1 張基礎圖＋18 次修改） |
| 全身走路、跑步、跳躍、揮手 | **連續動作表**（`pose-sheet` → `sheet`） | 1 張 |

安裝：`pip install -r requirements-vlog.txt`（需要 OpenCV）。

## 一、先看範例

```bash
python examples/host-demo/make_project.py      # 用 repo 內的原圖重新拆層、切格、寫 project.json（不需要生圖 AI）
python -m xsheet serve examples/host-demo      # 編輯器
python -m xsheet render examples/host-demo     # 輸出 MP4
```

範例沒有配音，嘴型是假的節奏；自己的專案照常用 `xsheet build` 從聲音算嘴型。

## 二、分層主持人

### 1. 寫 `assets/characters/<id>/shots.json`

第一張 `base` 是完整描述，其他每一張都只改前面某一張圖的一個地方：

```jsonc
{"aspect": "3:4",
 "keep": "每次改圖都要保持的東西（角色、畫風、純綠背景）",
 "shots": {
   "base":    {"prompt": "完整描述，正面站立、雙手放下、純綠 #00FF00 背景"},
   "notails": {"ref": ["base"],    "do": "拿掉兩條雙馬尾，後面的外套畫完整"},
   "noarms":  {"ref": ["notails"], "do": "拿掉兩隻手臂，身體側面畫完整"},
   "plate":   {"ref": ["noarms"],  "do": "拿掉瀏海，露出額頭"},
   "wave":    {"ref": ["notails"], "do": "右手舉起揮手"},
   "mouth_o": {"ref": ["base"],    "do": "嘴巴變成 O 型"}}}
```

完整範本：[shots.json](../examples/host-demo/assets/characters/mina/shots.json)。

### 2. 生圖

```bash
python -m xsheet gen <專案> --char mina                    # agy（Antigravity CLI），用你的 Google 方案額度
python -m xsheet gen <專案> --char mina --backend print    # 只印提示詞，貼到任何生圖 AI
python -m xsheet gen <專案> --char mina --paste wave       # 把剪貼簿的圖存成 wave（Gemini 網頁按「複製」）
python -m xsheet gen <專案> --char mina --backend gemini --yes   # Gemini API（付費，需要 GEMINI_API_KEY）
```

已經有的圖不會重畫；`--redo` 會重畫，舊圖移到 `raw/takes/`。額度用完時，再執行同一行指令就會接著畫。

### 3. 在 shots.json 加上 `rig`，拆層

座標都是 `base` 圖上的像素。「L」是**畫面左邊**那隻手。

```jsonc
"rig": {
  "plate": "plate",
  "pivots": {"neck": [432,432], "shoulder_l": [288,492], "shoulder_r": [578,492], "hips": [432,1150]},
  "chin": 404, "neck": 458,                     // 下巴以上跟著頭動，neck 以下不動
  "hair": [
    {"id": "tail_l", "kind": "tail", "with": "base", "without": "notails", "box": [230,325,432,700], "pivot": [343,360], "reach": 290},
    {"id": "bangs", "kind": "bangs", "with": "noarms", "without": "plate", "box": [335,130,530,300], "freq": 2.0}],
  "arms": {"with": "notails", "without": "noarms", "gestures": {
    "raise1": {"side": "L", "tween": true},     // 中間動作，不會出現在手勢選單
    "raise2": {"side": "L", "tween": true},
    "wave": {"side": "L", "via": ["raise1", "raise2"], "wrist": [190,504], "hand": [180,424], "wag": {"deg": 13, "hz": 2.1}},
    "present": {"side": "B"}}},                 // B = 兩隻手
  "face_box": [352,235,514,405], "eyes_box": [352,255,514,322], "mouth_box": [392,338,482,392],
  "eyes": {"half": "eyes_half", "closed": "eyes_closed"},
  "mouths": {"s": "mouth_s", "mid": "mouth_mid", "wide": "mouth_wide", "o": "mouth_o", "e": "mouth_e"},
  "faces": {"laugh": {"shot": "face_laugh"}, "surprised": {"shot": "face_surprised"}}}
```

```bash
python -m xsheet host-build <專案> --char mina
```

它會去綠幕、把每張圖對齊、相減出圖層，寫出 `rig/`，並產生 `out/host_mina.png` 檢查表。**一定要打開檢查表看**：缺手指、殘影、綠邊都會在這裡看到。
每一行的 `moved` 是對齊前偏了幾 px，`left` 是對齊後剩多少；數字特別大的那張就重畫。
`rig/` 裡的 PNG 可以用繪圖軟體手修。重跑 `host-build` 會重新產生圖層，舊的會移到 `out/backups/`。

### 4. 放進時間表

```jsonc
"characters": {"mina": {"host": {"rig": "assets/characters/mina/rig/rig.json", "move": "smooth"}, "x": 908, "y": 22, "scale": 1.0}},
"clips": [
  {"char": "mina", "gesture": "wave", "t0": 0.4, "t1": 2.7},
  {"char": "mina", "gesture": "point_up", "t0": 3.3, "t1": 5.4, "move_style": "snap"},
  {"char": "mina", "face": "laugh", "t0": 11.0, "t1": 12.0}]
```

| `move_style` | 動作 | 用在 |
|---|---|---|
| `smooth`（0.46 秒） | 手先沉一下，經過 `via` 的中間動作，再柔和落定 | 解釋、介紹 |
| `snap`（0.36 秒） | 舊手勢甩出、新手勢甩入並過衝，全程有動態殘影 | 數重點、笑點 |

換手勢時，頭會先動 0.1 秒，頭髮的彈簧會跟著晃。手勢至少停 0.8 秒，太短 `validate` 會提醒。

`host` 可調：`tilt_deg`、`nod_px`、`lean_deg`、`breath`、`period`、`talk_gain`、`accent_deg`、`arm_sway_deg`、`hair_gain`、`wind_deg`。

### 編輯器

播放時顯示定格圖（`gesture_<名稱>`），**暫停時**由 Python 算出和匯出相同的分層主持人。點時間表的手勢片段可以換手勢和過場。

## 三、連續動作表

![火柴人姿勢表與生成結果](motion-sheet.png)

```bash
python -m xsheet pose-sheet poses.png --actions walk:8 jump:4 wave:4    # 內建 idle、walk、run、jump、wave
# 把 poses.png（圖 1）和角色圖（圖 2）交給 Nano Banana 3，請它照每一格的姿勢畫角色，純綠背景、不要畫格線
python -m xsheet sheet <專案> --char mini --src motion.png --grid 4x4 --actions walk:8 jump:4 wave:4 --once jump --air jump
```

`sheet` 會去背、統一大小、對齊腳底，並寫進 `actions`。`--src` 也可以是 GIF 或 MP4（例如 Gemini App 匯出的 GIF），會平均抽格。
提示詞範本：範例 `shots.json` 裡的 `motion`。

## 四、用 Gemini API 直接拆圖層（選用）

已經有一張完成的圖、只想把它拆開時，可以用 Nano Banana 3 的圖層拆解：

```bash
python -m xsheet layers poster.png --names "back hair" "body" --size 2K --yes    # 付費，需要 GEMINI_API_KEY；沒加 --yes 只顯示估價
```

`--names` 寫 2 到 5 個元素。結果在 `poster_layers/`：`layer_0.png` 是補好的背景，之後每張是一個元素的透明圖。
會動的主持人仍然建議用上面的 `gen` → `host-build`，因為被擋住的部分和手勢都要另外畫。

## 五、已知限制

- **Gemini API 沒有動畫或 GIF 輸出。** 官方文件只有靜態圖，所以這裡的連續動作是「一張圖畫很多格」。Gemini App 的 GIF 格式是另一個功能，需要 Google AI 方案。
- **動作表的解析度有限。** 1024 px 的 4×4 表，每格只有 256 px，適合畫面中較小的全身角色。大特寫請用分層主持人。
- **`--backend gemini` 和 `layers` 指令是依官方文件（2026-12-25 查閱）寫的，只用模擬回應測過，沒有對真正的 API 跑過。** 範例的圖來自 agy 和 Gemini 網頁。
- 主持人是正面固定視角。要轉身、走動，請換成動作表的角色。
- 手和臉要自己看過。生圖 AI 偶爾會畫錯手指，檢查表就是為了這件事。
