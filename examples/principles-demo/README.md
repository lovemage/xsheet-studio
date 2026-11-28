# principles-demo — 12 動畫原則示範（BEFORE / AFTER）

一個用程式畫的冷面糰子（不笑），7.5 秒內把 `docs/animation-principles.md` 的原則全部用一遍。素材由 `make_assets.py` 產生，不靠任何 AI 或下載。

```bash
python examples/principles-demo/make_assets.py                                     # 重畫素材（可選）
python -m xsheet render examples/principles-demo --fps 30                          # AFTER
python -m xsheet render examples/principles-demo --fps 30 --variant style=before   # BEFORE：同樣的關鍵姿勢，線性等速
python -m xsheet audit examples/principles-demo                                    # 面積、弧線、可重現
python -m xsheet audit examples/principles-demo/out/principles-demo_30fps.mp4 --deshake --plot examples/principles-demo/out/audit.png
```

| 秒 | 原則 | 用到的欄位 |
|---|---|---|
| 0–1.0 | 動態停頓：呼吸、眨眼 | `breath`、`blinks` |
| 1.0–1.25 | 預備動作：蹲低壓扁 | `crouch` 原畫、`squash` 0.80 |
| 1.25–1.75 | 弧線＋拉伸：X 等速、Y 重力拋物線 | `move.arc`、`squash` 1.25 → 1.0 → 1.08 |
| 1.75 | 接觸格：落地壓扁＋揚塵＋衝擊震動 | `land` 動作的 `fx`、`squash` 0.72、`camera.shake` |
| 2.0–2.6 | 動態停頓：慢慢滑行 3 px，圍巾還在晃 | `move.ease: out`、`follow` 彈簧 |
| 2.6–3.6 | 第二跳，落地加衝擊環 | 同上，加上 `fx: impact` |
| 3.6–4.3 | 跟隨動作：身體停了，圍巾晃 2–3 次才停 | `follow`（240 Hz、阻尼 0.2） |
| 4.30 | 視線先行：眼睛比身體早 4 格 | `look` 原畫 |
| 4.42–5.1 | 冷面 take：驚嚇線、汗滴、小跳後停 8 格以上 | `fx: shock / sweat`、`move.arc`、`squash` |
| 5.1–5.9 | 重量：身體微震、頭不動 | `tremble`（`head_y`） |
| 5.9–6.35 | 緩急：蓄力後 `inExpo` 衝出，最快 2 格拖影 | `squash`、`dash`（`rate: 30`）、`smear`、`speedlines`、`fx: puff` |

BEFORE 版（`--variant style=before`）沿用同樣的關鍵位置和時間點，但改成線性移動，並拿掉擠壓、彈簧、微震、拖影、震動、漫符，用來對照 KANA 影片的左邊。實測 `audit` 結果：AFTER 0 段等速平台，BEFORE 3 段。
