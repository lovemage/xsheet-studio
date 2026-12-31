---
name: xsheet
description: Make a 2D cel animation with XSheet Studio from still pictures - characters that move, blink and talk, with light, weather, camera moves, subtitles and MP4 export, no video model needed. Use when the user says "use XSheet", asks for a 2D or cel animation from AI stills or drawings, wants pictures of characters to move or lip-sync, or wants to edit a project.json animation. For a film made with a video model use h-link-film; for a game use h-link-game. Triggers - 用 XSheet, 使用 XSheet 完成這部 2D 動畫, xsheet, 2D 動畫, 2D 动画, 賽璐珞動畫, 讓圖片動起來, 角色對嘴, 靜態圖做動畫, cel animation, 2D animation, animate my character, lip-sync.
---

# XSheet Studio

The user wants a finished 2D animation and may never have used this tool. You run the commands; they decide and review.

All commands run from the XSheet Studio folder: the one with `AGENTS.md`, `requirements.txt` and `xsheet/`, three levels above this file.
Needs Python 3.9+, ffmpeg on the PATH, and `pip install -r requirements.txt`.

1. **Read first.** `AGENTS.md` (commands, "Mode A"), then `.claude/skills/animation-principles/SKILL.md` before you animate anything.
   Every field of `project.json` is in `docs/project-format.md`.
2. **Agree on the short.** Ask only for what is missing: the story or lines, the length, 16:9 or 9:16, and which pictures and voices the user has.
   Missing pictures: `docs/ai-image-guide.md`. Pictures and voices made with a paid service cost money: say how much and wait for a yes.
3. **Build it.**

```bash
python -m xsheet new my-short --title "My short" --duration 30
python -m xsheet build my-short --layout --blinks        # after the pictures and voice files are in place
python -m xsheet validate my-short --json                # fix every error
python -m xsheet render my-short --preview 1 5 10        # look at these pictures yourself
```

4. **Show it.** Run `python -m xsheet serve my-short` in the background and give the user the link. They can change position, light and timing there.
   Read `project.json` again before you edit it, because the user may have saved changes.
5. **Finish.** `python -m xsheet render my-short`, then `python -m xsheet audit my-short`. The MP4 is in `my-short/out/`.

To see a finished project first: `python -m xsheet serve examples/milk-tea`.
