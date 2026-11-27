# Project format

A project is a folder:

```
my-scene/
  project.json      the whole scene (this document)
  variants.json     optional: templates
  assets/           images and sound effects (any layout; paths in project.json are relative to the folder)
  audio/            voice lines
  out/              renders, previews, backups (safe to delete)
```

All coordinates are in output pixels (default 1920×1080). Times are in seconds.

## project.json

```jsonc
{
  "format": "xsheet-studio/1",
  "title": "My scene",
  "fps": 12,                      // drawing rate: cels change on this grid (12 = "on twos" at 24)
  "size": [1920, 1080],
  "duration": 30.0,
  "background": "assets/bg/street.png",
  "light":   { "rgb": [255, 214, 178], "amount": 0.3 },   // ambient tint multiplied into every cel
  "look":    { ... },             // see "Look"
  "weather": { "rain": 0, ... },  // see "Weather"
  "characters": { "<id>": { ... } },
  "props":      [ { ... } ],
  "occluders":  [ { ... } ],
  "clips":      [ { ... } ],
  "dialogue":   [ { ... } ],
  "blinks":     [ { "char": "mina", "t": 2.4, "frames": 2 } ],
  "camera":     [ { "t0": 20, "t1": 22, "zoom": 1.15, "cx": 960, "cy": 540 } ],
  "subtitles":  { "show": true, "size": 54, "margin": 60, "font": null },
  "vertical":   { "zoom": 1.0, "ease": 0.35, "lead": 0.15, "react": true, "offset_x": 0, "sub_y": 0.74, "sub_size": 64 },  // 9:16 export
  "variants":   { "<slot>": "<option>" }     // which template options are applied (informational)
}
```

### Character

```jsonc
"mina": {
  "name": "Mina",
  "x": 400, "y": 200,             // top-left of the base drawing on screen
  "scale": 0.55,
  "z": 60,                        // draw order (higher = nearer)
  "breath": { "period": 3.6, "amp": 2, "phase": 0 },
  "clip_y": null,                 // crop everything below this screen y (stands behind a counter)
  "show": [0.4, null],            // only visible from 0.4 s (null = no limit)
  "sub_color": [255, 255, 255],
  "take": "a",                    // which voice take to use for this speaker (see dialogue.takes)
  "cels": { "stand_closed": "assets/characters/mina/stand_closed.png", ... },
  "faces": {
    "default": { "closed": "stand_closed", "half": "stand_half", "open": "stand_open", "blink": "stand_blink" },
    "smile":   { "closed": "smile_closed", "open": "smile_open" }   // missing mouths fall back to "closed"
  },
  "actions": {
    "walk": {
      "frames": ["walk_01", "walk_02", ...],
      "hold": 2,                  // drawings are held for 2 frames of the 12 fps clock
      "loop": true,
      "align": "average",         // "topleft" (same canvas) | "average" (feet, averaged) | "each" (feet, per drawing)
      "breath": false,
      "bob": 0,                   // px of step bounce
      "flip": false,
      "sfx": { "src": "assets/sfx/step.wav", "frames": [0, 4], "every": 1, "gain_db": -20, "jitter_db": 3, "pitch": 0.05 }
    }
  }
}
```

A character with no `faces.default` is only drawn while one of its action clips plays (e.g. an animal that walks through).

### Clips (the timesheet)

```jsonc
{ "char": "mina", "action": "walk", "t0": 0.4, "t1": 2.5, "move": { "from": [-1000, 0], "to": [0, 0] }, "flip": false }
{ "char": "mina", "face": "smile", "t0": 12.0, "t1": 15.0 }
```

- Clips are half-open `[t0, t1)`. If several overlap, the last one in the list wins.
- `move` slides the character linearly from `from` to `to` (offsets from its x/y) over the clip.
- A `face` clip swaps the face set while the character talks or blinks as usual.

### Dialogue

```jsonc
{ "id": "03", "char": "mina", "text": "Hello!", "audio": "audio/lines/03_mina.mp3",
  "t": 5.2, "dur": 1.35, "cues": [[0.0, "half"], [0.083, "open"], ...], "gain_db": 0,
  "takes": { "a": { "audio": "...", "dur": 1.35, "cues": [...] }, "b": { ... } },   // optional
  "tts": { "provider": "fal-ai/minimax/speech-2.8-hd", "voice_id": "female-shaonv", "speed": 1.0, "emotion": "neutral" } }
```

`cues` are offsets from the start of the line. The editor fills `dur` and `cues` when you add a line, and `python -m xsheet build` recomputes them.

### Props and occluders

```jsonc
{ "id": "flag", "src": "assets/props/flag.png", "x": 55, "y": 339, "scale": 0.44, "z": 30, "tint": 0.6,
  "flip": false, "t_in": 0, "t_out": null,
  "flutter": { "pole_x": 342, "cloth_right": 704, "cloth_top": 50, "cloth_bottom": 1382, "wind": 1.0 } }  // source-image px

{ "id": "counter", "poly": [[914, 645], [1920, 645], [1920, 972], [914, 972]], "z": 20 }   // cut from the background
```

### Look

| key | meaning |
|---|---|
| `golden_gain`, `dusk_gain` | RGB gain at the start and at the end; eased over the whole piece |
| `saturation`, `haze`, `haze_rgb`, `vignette` | grade |
| `dapple_amount`, `dapple_box`, `sun_rgb` | moving leaf-shadow sunlight inside a box |
| `lamps` | `[[x, y, radius, strength], ...]` warm glows |
| `lamp_min`, `lamp_max`, `lamp_rgb` | lamp strength at start / end, colour |

### Vertical 9:16

`--vertical` (or the 9:16 switch in the editor) renders 1080×1920. The window follows the speaker: it re-frames `lead` seconds before each line and at every face clip when `react` is true, easing over `ease` seconds. `zoom` scales the window (it is multiplied by any camera move), `offset_x` shifts it, and `sub_y` / `sub_size` place the subtitles, which wrap automatically.

### Weather

`rain` (0–1), `rain_wind` (slant), `rain_speed`, `splash`, `rain_rgb`, `rain_db` (rain ambience level in the export).

## variants.json — templates

```jsonc
{ "slots": [
  { "id": "pet", "name": { "zh": "寵物", "en": "Pet" }, "options": [
      { "id": "cat",   "name": { "zh": "貓", "en": "Cat" },   "patch": { "characters": { "pet": { "cels": { "walk_01": "assets/characters/pet/walk_01.png", ... } } } } },
      { "id": "shiba", "name": { "zh": "柴犬", "en": "Shiba" }, "patch": { "characters": { "pet": { "name": "Shiba", "cels": { "walk_01": "assets/variants/shiba/walk_01.png", ... } } } } }
  ] }
] }
```

A `patch` is deep-merged into the project: objects merge, other values are replaced, and lists of objects with an `id` (props, occluders, dialogue lines) can be patched by id, e.g. `{"props": {"flag": {"src": "..."}}}`.
Give every option of a slot the same keys, so that switching back restores the original values.

An option may also bring **defaults for other slots**, e.g. each script with its own look:

```jsonc
{ "id": "s4", "name": { "zh": "結帳篇", "en": "Checkout" }, "patch": { ... },
  "defaults": { "weather": "night", "bg": "wood", "student": "d", "clerk": "b" } }
```

Choosing it applies those options too, and the user can change any of them afterwards. On the command line, an explicit `--variant` always wins over a default.

Apply options in the editor (**Scene → Templates**) or on the command line: `python -m xsheet render <project> --variant pet=shiba`.
