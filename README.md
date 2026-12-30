# NoteBridge 註記大師：遊戲版

在一個網頁上看圖、寫註記，按「結束註記」，AI Agent 就自己醒來修改。步驟：計畫 → 畫面 → 製作 → 定稿。
只需要 Python 3.9 以上，不用安裝其他套件。網頁只開在你的電腦上。

1. 把這個資料夾放在你的專案裡：`.claude/skills/notebridge-game/`。Claude Code 會自動讀到；其他 Agent 請它先讀 `SKILL.md`。
2. 對 Agent 說：「用 notebridge-game 幫我做一個小遊戲：＿＿。先寫計畫，再出畫面，我通過以後才開始寫程式。」
3. 打開 Agent 給你的網址，按「註記」、點畫面寫下要改的地方，最後按「結束註記」。

先看範例（單獨下載的版本附在 `example`，三合一版本在 `examples/notebridge-game`）：

```bash
python scripts/board.py serve example
```

# NoteBridge for games

Look at the work on one web page, leave notes on it, press "Finish notes", and your AI agent wakes up and fixes them. Steps: plan → visuals → build → final.
Python 3.9+ and nothing to install. The page opens only on your computer.

1. Put this folder into your project as `.claude/skills/notebridge-game/`. Claude Code finds it by itself; ask other agents to read `SKILL.md` first.
2. Tell the agent: "Use notebridge-game to make a small game: ___. Plan first, then the screens. Write code only after I approve them."
3. Open the address it gives you, press Note, click what should change, and press Finish notes at the end.

The example is in `example` (separate download) or `examples/notebridge-game` (all in one).

More, the film version and the cel animation editor: https://github.com/lovemage/xsheet-studio. MIT License.
