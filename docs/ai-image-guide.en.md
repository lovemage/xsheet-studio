# AI image guide

Use any image AI you like, but the images must be **swappable**: every drawing of a character has to sit exactly on top of the others.
[中文](ai-image-guide.md)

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

## Backgrounds

- No people in the background.
- Leave clean space where characters will stand.
- Anything characters stand behind (a counter, a table) should have a clear straight front edge. Cut it out later with **Scene → Occluders**.

## Template replacements

To swap a costume, hair colour or animal, **edit each original drawing**: keep the pose, position and size and change only the look. Keep the file names, put the results in another folder (e.g. `assets/variants/pet_shiba/walk_01.png`), and list them in `variants.json`.

## Voices

Use any TTS or your own recordings, one file per line. Add them under **Assets → Dialogue** and the mouth shapes are computed for you.
`python -m xsheet tts <project>` can generate lines that carry a `tts` block (fal.ai MiniMax, needs `FAL_KEY`).
