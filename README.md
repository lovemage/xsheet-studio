# NoteBridge 註記大師：影片版

在一個網頁上看圖、寫註記，按「結束註記」，AI Agent 就自己醒來修改。步驟：分鏡 → 提示詞 → 影片 → 定稿。
只需要 Python 3.9 以上，不用安裝其他套件。網頁只開在你的電腦上。

1. 把這個資料夾放在你的專案裡：`.claude/skills/notebridge-film/`。Claude Code 會自動讀到；其他 Agent 請它先讀 `SKILL.md`。
2. 對 Agent 說：「用 notebridge-film 幫我做一支 60 秒的短片，主題是＿＿。每一步都放到網頁讓我註記，我通過以後才做下一步。」
3. 打開 Agent 給你的網址，按「註記」、點畫面寫下要改的地方，最後按「結束註記」。

先看範例（單獨下載的版本附在 `example`，三合一版本在 `examples/notebridge-film`）：

```bash
python scripts/board.py serve example
```

# NoteBridge for films

Look at the work on one web page, leave notes on it, press "Finish notes", and your AI agent wakes up and fixes them. Steps: storyboard → prompt → video → final.
Python 3.9+ and nothing to install. The page opens only on your computer.

1. Put this folder into your project as `.claude/skills/notebridge-film/`. Claude Code finds it by itself; ask other agents to read `SKILL.md` first.
2. Tell the agent: "Use notebridge-film to make a 60-second short about ___. Put every step on the page for my notes, and go on only after I approve."
3. Open the address it gives you, press Note, click what should change, and press Finish notes at the end.

The example is in `example` (separate download) or `examples/notebridge-film` (all in one).

More, the game version and the cel animation editor: https://github.com/lovemage/xsheet-studio. MIT License.
