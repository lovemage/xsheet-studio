# AI image guide

Use any image AI you like, but the images must be **swappable**: every drawing of a character has to sit exactly on top of the others.
[中文](ai-image-guide.md)

## Tips

1. **Characters: generate the whole set in a row.** Fix one base drawing, then make every action and variant by *editing* with it as the reference, never from scratch, so the character stays consistent.
2. **Layer the background.** Before generating it, decide what is foreground (things characters stand behind, like a counter front or a flag), midground (where characters stand) and background (shop front, wall, sky). Cut the foreground out later as an occluder.
3. **Know which layer the animal goes in.** Behind the flag or in front of the customer? If unsure, ask the AI what makes sense, then set its depth (z).
4. **Let the AI make a character sheet, but review it first.** Ask for front / 3/4 / side / back views plus mouth shapes and a blink. Check it against the original before using it; a wrong sheet means redoing every action later.

Example sheets made by AI for this project: [customer](character-sheets/sheet_student.png), [clerk](character-sheets/sheet_clerk.png).

All of this can be done by your AI agent (Codex, Gemini, Claude Code…) with its image model; see [AGENTS.md](../AGENTS.md).

## Rules for every image

1. **Same canvas**: all drawings of a character share one size (e.g. 1024×1536). The figure keeps the same position and scale, with the feet on the same baseline.
2. **Transparent background** (PNG with alpha). If your tool can't do that, use flat white with no floor shadow and cut it out. The faint glow halo AI cut-outs have is removed automatically on load.
3. **Make variants by EDITING**: generate the base drawing, then edit *it* ("change only the mouth"). Re-generating each variant makes the face and clothes drift.
4. **One style**: use the first character as a style reference for the next one.
5. **Check the results yourself**: between variants, only the mouth or eyes should change.

## Characters: base + variants

| File | Content |
|---|---|
| `stand_closed.png` | base: full body, mouth closed, eyes open |
| `stand_half.png` | edit of stand_closed: mouth slightly open |
| `stand_open.png` | edit of stand_closed: mouth open ("ah") |
| `stand_blink.png` | edit of stand_closed: eyes closed |

```
Japanese TV-anime cel style, clean even dark-brown lineart, flat colours with one hard-edged shadow tone.
Full body, standing, whole character visible head to shoes, centred, small margin above head and below feet.
Portrait canvas 1024x1536, TRANSPARENT background, no floor shadow, no text.
Character: <age, hair, outfit, props>, body turned 3/4 toward the viewer's RIGHT, looking right.
Expression: <expression>. Mouth closed, eyes open.
```

```
Edit this image. Change ONLY the mouth: slightly open, as if speaking.
Pose, outline, colours, hair, clothes, framing, canvas size and position must stay identical.
```

Extra expressions follow the same pattern (`smile_closed`, `smile_open`, …) and become a "☺ smile" face set on import. A single-image expression also works: set it as the *closed* image of a face set.

## Characters: actions

| Action | Frames | Names |
|---|---|---|
| walk cycle | 8 (played on twos ≈ 0.33 s per step) | `walk_01` … `walk_08` |
| stop | 1 | `walk_stop` |
| turn around | 2 | `turn_1`, `turn_2` |
| working loop | 2 | `work_a`, `work_b` |

```
Using <stand_closed.png> as the character reference, draw frame <n> of an 8-frame side-view walk cycle.
Same canvas size and scale, feet on the same baseline, transparent background.
```

For walk cycles, set the action's alignment to "feet, averaged" so the body doesn't bob between drawings.

## Nano Banana 3: layered hosts and 16-pose sheets

- **Change one thing per edit**, and say that every other line keeps its place and size. First remove what is in front (twintails → arms → bangs), then add gestures.
- Flat `#00FF00` background without gradient or shadow. Keep hands clear of hair and body so they cut out cleanly.
- For a motion sheet attach two pictures: image 1 the stick figures from `pose-sheet`, image 2 the character.

Steps and prompts to copy: [host-mode.en.md](host-mode.en.md), [shots.json](../examples/host-demo/assets/characters/mina/shots.json)

## Backgrounds

- No people in the background.
- Leave clean space where characters will stand.
- Anything characters stand behind (a counter, a table) should have a clear straight front edge. Add a polygon to `occluders` in `project.json`, then adjust it under **Scene → Occluders (advanced)**.

## Template replacements

To swap a costume, hair colour or animal, **edit each original drawing**: keep the pose, position and size and change only the look. Keep the file names, put the results in another folder (e.g. `assets/variants/pet_shiba/walk_01.png`), and list them in `variants.json`.

## Voices

Use any TTS or your own recordings, one file per line. Put them in `audio/lines/`, list them under `dialogue` in `project.json`, then run `python -m xsheet build <project>` to compute the mouth shapes.
`python -m xsheet tts <project>` can generate lines that carry a `tts` block (fal.ai MiniMax, needs `FAL_KEY`).
