# Layered hosts and motion sheets (v2.2)

[繁體中文](host-mode.md) · Example: `examples/host-demo` (Mina, generated with Nano Banana 3)

![edits and the layers made from them](host-layers.png)

This version is built around two things Nano Banana 3 does well:

1. **An edit barely moves the lines you did not mention.** The example's 18 edits land within 0.27 px of the picture they came from. So "with twintails" minus "without twintails" is the twintail layer, and what was behind it is already painted.
2. **One picture can hold 16 consecutive poses** of the same person. Give it a stick-figure pose sheet and it draws every cell.

| You want | Use | Pictures |
|---|---|---|
| A front-facing host who talks, gestures, reacts, with moving hair | **Layered host** (`gen` → `host-build`) | 19 in the example (1 base + 18 edits) |
| Full-body walk, run, jump, wave | **Motion sheet** (`pose-sheet` → `sheet`) | 1 |

Install: `pip install -r requirements-vlog.txt` (needs OpenCV).

## 1. Try the example

```bash
python examples/host-demo/make_project.py      # layers, cels and project.json from the pictures in the repo (no image AI)
python -m xsheet serve examples/host-demo      # editor
python -m xsheet render examples/host-demo     # MP4
```

The example has no voice, so its mouth follows a made-up rhythm. In your project `xsheet build` computes it from the audio as usual.

## 2. Layered host

### Write `assets/characters/<id>/shots.json`

`base` is a full description. Every other shot changes one thing about an earlier one:

```jsonc
{"aspect": "3:4",
 "keep": "what stays the same in every edit (character, style, flat green background)",
 "shots": {
   "base":    {"prompt": "full description: front view, arms down, flat #00FF00 background"},
   "notails": {"ref": ["base"],    "do": "the two twintails are removed, the jacket behind them is complete"},
   "noarms":  {"ref": ["notails"], "do": "both arms are removed, the sides of the body are complete"},
   "plate":   {"ref": ["noarms"],  "do": "the bangs are removed, the forehead is bare"},
   "wave":    {"ref": ["notails"], "do": "her right arm is raised and waves"},
   "mouth_o": {"ref": ["base"],    "do": "the mouth is a small O"}}}
```

Complete template: [shots.json](../examples/host-demo/assets/characters/mina/shots.json).

### Draw the shots

```bash
python -m xsheet gen <project> --char mina                    # agy (Antigravity CLI), uses your Google plan's quota
python -m xsheet gen <project> --char mina --backend print    # only print the prompts, for any image AI
python -m xsheet gen <project> --char mina --paste wave       # store the clipboard picture as "wave" (Gemini web: Copy image)
python -m xsheet gen <project> --char mina --backend gemini --yes   # Gemini API (paid, needs GEMINI_API_KEY)
```

Existing shots are skipped. `--redo` draws again and moves the old take to `raw/takes/`. If the quota runs out, run the same command later to continue.

### Add a `rig` block and build

Coordinates are pixels in `base`. "L" is the arm on the **left side of the picture**.

```jsonc
"rig": {
  "plate": "plate",
  "pivots": {"neck": [432,432], "shoulder_l": [288,492], "shoulder_r": [578,492], "hips": [432,1150]},
  "chin": 404, "neck": 458,                     // above chin: moves with the head; below neck: still
  "hair": [
    {"id": "tail_l", "kind": "tail", "with": "base", "without": "notails", "box": [230,325,432,700], "pivot": [343,360], "reach": 290},
    {"id": "bangs", "kind": "bangs", "with": "noarms", "without": "plate", "box": [335,130,530,300], "freq": 2.0}],
  "arms": {"with": "notails", "without": "noarms", "gestures": {
    "raise1": {"side": "L", "tween": true},     // an in-between, not offered as a gesture
    "raise2": {"side": "L", "tween": true},
    "wave": {"side": "L", "via": ["raise1", "raise2"], "wrist": [190,504], "hand": [180,424], "wag": {"deg": 13, "hz": 2.1}},
    "present": {"side": "B"}}},                 // B = both arms
  "face_box": [352,235,514,405], "eyes_box": [352,255,514,322], "mouth_box": [392,338,482,392],
  "eyes": {"half": "eyes_half", "closed": "eyes_closed"},
  "mouths": {"s": "mouth_s", "mid": "mouth_mid", "wide": "mouth_wide", "o": "mouth_o", "e": "mouth_e"},
  "faces": {"laugh": {"shot": "face_laugh"}, "surprised": {"shot": "face_surprised"}}}
```

```bash
python -m xsheet host-build <project> --char mina
```

It keys the green, aligns every shot, subtracts them into layers, writes `rig/` and a contact sheet, `out/host_mina.png`. **Always look at the contact sheet**: missing fingers, leftovers and green edges show up there.
`moved` is how far a shot was off before alignment and `left` what remains, in px. Redraw a shot whose numbers stand out.
The PNGs in `rig/` can be retouched in any paint program. Running `host-build` again makes new layers and moves the old ones to `out/backups/`.

### Put it on the timesheet

```jsonc
"characters": {"mina": {"host": {"rig": "assets/characters/mina/rig/rig.json", "move": "smooth"}, "x": 908, "y": 22, "scale": 1.0}},
"clips": [
  {"char": "mina", "gesture": "wave", "t0": 0.4, "t1": 2.7},
  {"char": "mina", "gesture": "point_up", "t0": 3.3, "t1": 5.4, "move_style": "snap"},
  {"char": "mina", "face": "laugh", "t0": 11.0, "t1": 12.0}]
```

| `move_style` | Motion | For |
|---|---|---|
| `smooth` (0.46 s) | the arm dips, passes the `via` in-betweens and lands softly | explaining |
| `snap` (0.36 s) | the old arm whips out, the new one whips in and overshoots, motion blur all the way | counting points, punch lines |

The head leads a gesture by 0.1 s and the hair springs react to it. Hold a gesture for at least 0.8 s; `validate` warns about shorter ones.

Options of `host`: `tilt_deg`, `nod_px`, `lean_deg`, `breath`, `period`, `talk_gain`, `accent_deg`, `arm_sway_deg`, `hair_gain`, `wind_deg`.

### Editor

Playback shows the still drawing (`gesture_<name>`). **While paused**, Python draws the layered host exactly as in the export. Select a gesture clip to change the gesture or its transition.

## 3. Motion sheet

![stick-figure pose sheet and the generated picture](motion-sheet.png)

```bash
python -m xsheet pose-sheet poses.png --actions walk:8 jump:4 wave:4    # built in: idle, walk, run, jump, wave
# give poses.png (image 1) and the character (image 2) to Nano Banana 3: draw the character in every cell's pose, flat green, no grid lines
python -m xsheet sheet <project> --char mini --src motion.png --grid 4x4 --actions walk:8 jump:4 wave:4 --once jump --air jump
```

`sheet` keys the cells, gives them one size, puts the feet on one line and registers the `actions`. `--src` can also be a GIF or MP4 (for example a GIF from the Gemini app); frames are then picked evenly.
Prompt template: `motion` in the example's `shots.json`.

## 4. Split a picture with the Gemini API (optional)

For a finished picture that only needs taking apart, there is Nano Banana 3's layer decomposition:

```bash
python -m xsheet layers poster.png --names "back hair" "body" --size 2K --yes    # paid, needs GEMINI_API_KEY; without --yes it only shows the estimate
```

Name 2 to 5 elements. The result is in `poster_layers/`: `layer_0.png` is the filled-in background, each following file one element on transparency.
For a host that moves, `gen` → `host-build` is still the better way, because hidden parts and gestures have to be drawn anyway.

## 5. Limits

- **The Gemini API has no animation or GIF output.** Its documentation only covers still images, so motion here means many poses in one picture. The GIF format in the Gemini app is a separate feature and needs a Google AI plan.
- **Motion sheets are small.** A 1024 px 4×4 sheet has 256 px per cell: fine for a small full-body figure. Use a layered host for close shots.
- **`--backend gemini` and `layers` follow the official docs (read 2026-12-25) and were only tested against fake responses, not the real API.** The example's pictures came from agy and Gemini on the web.
- A host faces the camera. For turning or walking, switch to a motion-sheet character.
- Look at hands and faces yourself. Image AIs still get fingers wrong sometimes; that is what the contact sheet is for.
