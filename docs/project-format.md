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
      "sfx": { "src": "assets/sfx/step.wav", "frames": [0, 4], "every": 1, "gain_db": -20, "jitter_db": 3, "pitch": 0.05 },
      "rate": 30,                 // optional: this action's own drawing rate (30 = on ones for smears / contacts / takes)
      "timing": [3, 1, 1, 4],     // optional: exposure per drawing in ticks of `rate`, like an x-sheet column
      "fx": [{ "frames": [0], "type": "puff", "dx": 150, "dy": 300 }]   // optional: ink effect fired when a drawing comes up
    }
  },
  // animation principles (see docs/animation-principles.md) — all optional
  "squash": [[1.2, 0.8], [1.29, 1.25, "out"], [1.5, 1.0], [1.76, 0.72, "in"], [1.98, 1.0]],  // [t, sy, ease?]; sx = 1/sy
  "squash_anchor": "bottom",      // "bottom" (feet, default) | "center"
  "squash_area": true,            // false = only the height changes
  "tremble": [{ "t0": 5.1, "t1": 5.9, "amp": 2, "head_y": 0.42, "head_lock": true, "seed": 3 }],  // strain tremor, head kept still
  "smear":   [{ "t0": 6.31, "t1": 6.345, "ghosts": 4, "stretch": 0.8, "alpha": 0.5, "dx": null, "dy": null }]  // fastest 1–2 frames
}
```

A character with no `faces.default` is only drawn while one of its action clips plays (e.g. an animal that walks through).

`squash` is evaluated on the real clock (every output frame), not the 12 fps drawing clock. `smear` direction and length
come from the movement itself unless `dx`/`dy` are given. The editor previews `squash`, `move.ease` and `move.arc`;
`tremble`, `smear`, `follow` springs, `fx` and impact shake are drawn by the renderer — check them with `render --preview`.

### Clips (the timesheet)

```jsonc
{ "char": "mina", "action": "walk", "t0": 0.4, "t1": 2.5, "move": { "from": [-1000, 0], "to": [0, 0] }, "flip": false }
{ "char": "mina", "face": "smile", "t0": 12.0, "t1": 15.0 }
```

- Clips are half-open `[t0, t1)`. If several overlap, the last one in the list wins.
- `move` slides the character from `from` to `to` (offsets from its x/y) over the clip. Optional keys:
  - `ease`: `linear` (default; right for walk/run cycles), `in`, `out`, `inOut`, `inQuad`, `outQuad`, `inExpo`, `outExpo`,
    `sine`, `outBack` (~10 % overshoot), `outBackSoft` (~6 %), `inBack`, `outElastic`.
  - `ease_x`, `ease_y`: a different ease per axis.
  - `arc`: px the path rises at mid-clip on a gravity parabola. With an arc and no `ease_x`, x stays linear.
  ```jsonc
  { "char": "mochi", "action": "jump", "t0": 1.25, "t1": 1.75, "move": { "from": [0, 0], "to": [370, -100], "arc": 200 } }
  { "char": "mochi", "action": "dash", "t0": 6.15, "t1": 6.35, "move": { "from": [730, -180], "to": [1750, -180], "ease": "inExpo" } }
  ```
- A `face` clip swaps the face set while the character talks or blinks as usual.

### Layered host

A character with `"host": {"rig": "assets/characters/<id>/rig/rig.json"}` is drawn from layers (made by `host-build`, see [host-mode.en.md](host-mode.en.md)).
Its `cels` stay as stills for the editor's playback. Whenever no `action` clip plays, the rig draws the character.

```jsonc
"host": {"rig": "...", "enabled": true, "move": "smooth",      // default transition: smooth | snap
         "tilt_deg": 1.5, "nod_px": 5, "lean_deg": 0.5, "breath": 0.005, "period": 5.2, "talk_gain": 0.6,
         "accent_deg": 1.3, "arm_sway_deg": 0.7, "hair_gain": 1.0, "wind_deg": 0.7}

{ "char": "mina", "gesture": "wave", "t0": 0.4, "t1": 2.7, "move_style": "snap" }   // clip; back to rest when none plays
```

The host has its own breathing and nods, so set the character's `breath.amp` and `nod.amp` to 0. `squash`, `hue_shift`, `clip_y`, `show`, and in vlog mode `track_bind`, `shadow`, `frame` and `relight` work as usual. Not used while the rig draws: `live`, `idle`, `smear`, `tremble`, and `flip` / `move` (they belong to action clips).
Gestures less than 0.46 s apart go straight from one to the next.

### Dialogue

```jsonc
{ "id": "03", "char": "mina", "text": "Hello!", "audio": "audio/lines/03_mina.mp3",
  "t": 5.2, "dur": 1.35, "cues": [[0.0, "half"], [0.083, "open"], ...], "gain_db": 0,
  "takes": { "a": { "audio": "...", "dur": 1.35, "cues": [...] }, "b": { ... } },   // optional
  "tts": { "provider": "fal-ai/minimax/speech-2.8-hd", "voice_id": "female-shaonv", "speed": 1.0, "emotion": "neutral" } }
```

`cues` are offsets from the start of the line. `python -m xsheet build` computes `dur` and `cues` from the audio.
`"text2": "…"` adds a second, smaller subtitle line (its size is `subtitles.size2`).

### Props and occluders

```jsonc
{ "id": "flag", "src": "assets/props/flag.png", "x": 55, "y": 339, "scale": 0.44, "z": 30, "tint": 0.6,
  "flip": false, "t_in": 0, "t_out": null,
  "flutter": { "pole_x": 342, "cloth_right": 704, "cloth_top": 50, "cloth_bottom": 1382, "wind": 1.0 } }  // source-image px

{ "id": "counter", "poly": [[914, 645], [1920, 645], [1920, 972], [914, 972]], "z": 20 }   // cut from the background
```

A prop can also play several pictures and change colour: `"frames": ["assets/sfx/splash_1.png", "assets/sfx/splash_2.png"], "fps": 12` (instead of `src`), `"hue_shift": 40` or `"hue_keyframes": [[0, 0], [4, 140]]` (seconds, degrees). Characters take the two hue fields too.

Animated props (all optional, see docs/animation-principles.md):

```jsonc
{ "id": "acorn", "src": "assets/props/acorn.png", "x": 600, "y": 700, "scale": 0.5, "t_in": 3.0, "t_out": 4.2,
  "motion": { "t0": 3.0, "t1": 4.2, "dx": 500, "dy": -300, "arc_y": 260,   // gravity arc; x linear unless ease_x
              "ease": "out", "ease_x": null, "ease_y": null,
              "bob_amp": 0, "bob_period": 2.2, "scale_to": null, "rot_speed": 360 },
  "squash": [[4.1, 1.0], [4.15, 0.7, "in"], [4.3, 1.0]], "squash_anchor": "bottom",
  "smear": [{ "t0": 3.0, "t1": 3.04 }] }

// follow-through: a part hung on a character that lags and swings 2–3 times before it settles (240 Hz spring)
{ "id": "scarf", "src": "assets/props/scarf.png", "scale": 1.0, "z": 55, "flip": true,
  "follow": { "char": "mochi", "dx": 72, "dy": 200,          // attach point, px from the character's top-left (base drawing)
              "pivot": [14, 30],                              // rotation point in source-image px (default: centre)
              "freq": 2.6, "damping": 0.2,                    // Hz, damping ratio
              "swing": 0.45, "swing_y": 0.35, "max_deg": 40,  // degrees per px of sideways / vertical lag
              "lag": 0.0, "hysteresis": null } }              // lag: 0–1 also shift by the lag; hysteresis: 0.75 for pixel art
```

### Camera shake

`camera[]` keys may carry an impact shake: `{ "t0": 3.41, "t1": 3.41, "zoom": 1, "cx": 960, "cy": 540, "shake": 10,
"shake_dur": 0.15, "shake_style": "impact", "seed": 3 }`. `impact` (default) jumps to a new seeded direction every output
frame and decays exponentially (whole pixels); `smooth` is the older continuous wobble. Keep it to 0.1–0.25 s, on the
contact frame.

### Effects

```jsonc
"effects": {
  "speedlines": [{ "t0": 6.18, "t1": 6.4, "angle": 0, "density": 36, "alpha": 0.55, "color": [255, 255, 255] }],
  "fx": [                                                     // 2D ink-line comic effects, drawn in code
    { "t": 1.25, "type": "puff",   "char": "mochi", "dx": 150, "dy": 300, "side": "both", "scale": 0.9 },
    { "t": 4.42, "type": "shock",  "char": "mochi", "dx": 150, "dy": 150, "lines": 8, "scale": 1.3 },
    { "t": 4.44, "type": "sweat",  "char": "mochi", "dx": 215, "dy": 110, "drops": 2, "dir": 1 },
    { "t": 3.41, "type": "impact", "x": 1130, "y": 640, "scale": 0.8, "life": 0.22 }
  ]
}
```

`char` + `dx`/`dy` places the effect relative to the character at the moment it fires; `x`/`y` are screen pixels.

### Checks

- `python -m xsheet validate <project>` also prints `anim:` warnings: linear slides on non-cycle actions, unknown eases,
  extreme squash, smears longer than 0.1 s, shakes longer than 0.3 s, speedlines longer than 0.6 s.
- `python -m xsheet audit <project>`: squash keeps the area, jump arcs rise–peak–fall with gravity, re-render is byte-identical.
- `python -m xsheet audit <video.mp4> [--deshake] [--crop x,y,w,h] [--plot png]`: constant-speed plateaus, too-short holds, frozen holds.

### Look

| key | meaning |
|---|---|
| `golden_gain`, `dusk_gain` | RGB gain at the start and at the end; eased over the whole piece |
| `saturation`, `haze`, `haze_rgb`, `vignette` | grade |
| `dapple_amount`, `dapple_box`, `sun_rgb` | moving leaf-shadow sunlight inside a box |
| `lamps` | `[[x, y, radius, strength], ...]` warm glows |
| `water_ripple` | `{ "y_from": 600, "y_to": 1080, "amp": 6, "freq": 0.06, "speed": 3.2 }` waves on water in the background |
| `cctv` | `{ "tint_rgb": [130, 240, 175], "scanline_alpha": 0.22, "grain": 0.04, "amount": 0.85 }` security camera look |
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
