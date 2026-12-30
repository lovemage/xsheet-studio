# Vlog mode (v2) — put a drawn character *inside* live-action footage

Zero video-generation AI: a phone / gimbal clip is the background plate, the character is the same set of
still cels as any xsheet-studio project (pose × mouth × blink), and code does the rest — depth sandwich,
camera tracking, ground-perspective text, relighting and shadows.

```bash
pip install -r requirements-vlog.txt          # opencv-python-headless (rembg optional)
```

Every v1 project keeps rendering exactly as before (`tests/test_vlog_mode.py` compares 22 frames of the
examples pixel for pixel). The v2 path is used only when a project uses one of the fields below.

## The five layers

| z | layer | field |
|---:|---|---|
| — | live-action plate | `background: {type: "video", ...}` |
| 20 | code text (title, water reflection, ground perspective) | `texts[]` |
| 35 | plate cut-out: skyline / trees / buildings in front of the text | `masks[]` |
| 50 | character (+ contact & cast shadow at 49.5) | `characters.<id>` |
| 70 | plate cut-out: foreground stones, railings, audience heads | `masks[]` |

`python -m xsheet render <p> --explode "0:0,1:1,4:1,5:0"` renders this stack flying apart in 3D (labels from
`background_label`, `label` on texts / masks / characters). The editor's Explode slider does the same live.

## Workflow

```bash
python -m xsheet new shots/lake --duration 5
# edit project.json: background video, character, texts, masks (see below)
python -m xsheet track shots/lake --debug-video out/track_debug.mp4     # camera move per frame
python -m xsheet mask  shots/lake --mode sky --region 0,610             # trees/buildings vs sky, every frame
python -m xsheet mask  shots/lake --mode dark --id heads --region 1000,1080 --thresh 0.22  # dark foreground
python -m xsheet build shots/lake --blinks                              # lip-sync (+ natural blinks)
python -m xsheet validate shots/lake
python -m xsheet render shots/lake --preview 0.5 2.5 4.5
python -m xsheet render shots/lake --fps 30
```

## Fields

### `background` (video plate)
```json
"background": {"type": "video", "src": "assets/plates/lake.mp4", "in": 0.0, "rate": 1.0, "audio_gain_db": -20}
```
`in` / `rate` map project time to source time (`in + t·rate`); `audio_gain_db` > -60 mixes the plate's own
sound under the voice. A plate project gets a neutral `look` (no golden→dusk drift) unless `look` says otherwise.
For slow motion cut the plate from the high-fps original (e.g. 50 fps × 0.5) instead of `rate < 1` on a 30 fps file.

### `track`
```json
"track": {"src": "assets/tracks/lake.track.json", "enabled": true, "strength": 1.0, "ref": 2.7,
          "model": "no_roll", "include": [[[0, 330], [1920, 330], [1920, 620], [0, 620]]], "exclude": [], "shake_sigma": 0.12}
```
- `ref` — the moment positions in project.json are authored at (s).
- `model` — `similarity` (move + zoom + roll), `no_roll` (gimbal footage), `translation`.
- `include` / `exclude` — screen polygons where features may / may not be taken (parallax: track the far
  shore, not the trees sliding by in front).
- `enabled: false` renders the untracked "floating" version for comparisons.

Per layer `track_bind`: `true` (locked to the world), a number (partial follow), `"shake"` (only the handheld
jitter — a host who walks with the camera through a long pan), `false`.

### `masks[]`
```json
{"id": "skyline", "name": "trees", "src": "assets/masks/skyline", "z": 35, "feather": 1.2, "track_bind": false}
{"id": "wall", "poly": [[0, 880], [700, 1080], [0, 1080]], "z": 70, "track_bind": true}
```
`dark` masks keep only round-ish shapes that rise from the bottom edge (audience heads), so dark speakers,
truss or mic stands behind the character are never pasted over him.
`src` is a PNG (drawn on the `ref` frame; follows the track when `track_bind`) or a folder of per-frame PNGs
(`00000.png` … by plate frame — what `xsheet mask` writes; already follows the camera). `grow`, `feather`, `invert`.

### `texts[]`
```json
{"id": "title", "text": "Garden Fair", "subtext": "CHIANG MAI 2026", "font": "C:/Windows/Fonts/NotoSerif-Italic.ttf",
 "size": 230, "color": [34, 58, 44, 250], "x": 420, "y": 250, "z": 20, "t_in": 0.3, "t_out": 5.3,
 "anim": {"in": "fade_slide_up", "dur": 0.8}, "track_bind": true,
 "reflection": {"water_y": 625, "alpha": 0.42, "amp": 7, "freq": 0.07, "speed": 3.0, "fade": 300}}
{"id": "road", "text": "350+ 攤位大道", "perspective": [[930, 700], [1370, 700], [1560, 865], [800, 865]],
 "anim": {"in": "reveal", "dur": 0.8}, "track_bind": true}
{"id": "stage", "text": "大樹舞台", "vertical": true, "font": "C:/Windows/Fonts/NotoSerifTC-VF.ttf", "weight": "Bold"}
```
`anim.in`: `fade`, `fade_slide_up`, `typewriter`, `reveal`, `none` (`anim.out`: `fade` | `none`). `stroke`,
`shadow`, `spacing`, `subtext_*`. `perspective` = TL, TR, BR, BL (validate checks it is convex);
`render --grid` (or `"grid": {...}`) draws the yellow perspective grid.

### `relight`
```json
"relight": {"mode": "auto_plate", "strength": 0.4, "target": 0.46, "sample_box": null,
            "light_wrap": {"amount": 0.35, "radius": 5}, "rim_light": {"side": "left", "rgb": [255, 240, 215], "amount": 0.18, "width": 4},
            "dapple": {"amount": 0.35, "shade": 0.12}, "grain_match": 0.012}
```
A character can opt out with `"relight": false`.

### Character extras
```json
"track_bind": "shake",
"shadow": {"enabled": true, "contact_alpha": 0.6, "cast_alpha": 0.32, "angle_deg": 150, "scale_y": 0.24, "blur": 10},
"blink_auto": {"interval": [2.2, 4.6], "double_prob": 0.22, "on_pose_change": true, "talking": true},
"nod": {"amp": 3, "dur": 0.34, "min_gap": 0.9}
```
The shadow is the character's own silhouette flattened onto the ground from the soles; it is skipped
automatically when the feet are cut by the frame (half-body framing).

### Presenter frame (host explains from a window; the hand may break out)
```json
"frame": {"shape": "circle", "cx": 330, "cy": 630, "r": 255,      // or "shape": "rect", x, y, w, h, radius
          "fill": "glass", "tint": [255, 255, 255, 78], "blur": 20, "border": {"width": 9, "color": [255, 255, 255, 255]},
          "shadow": {"blur": 26, "alpha": 0.45, "dy": 12}, "pop": [[600, 0, 1024, 760]], "pop_floor": 12}
```
Three layers: backplate (glass = blurred plate + tint, or a colour) at z-0.6, the character clipped to the window
except its `pop` areas (drawing px of the free arm) above the window's lower edge, and the border at z+0.05 —
hidden under the hand that popped out, so the hand passes in front of the frame. Put the host on a high z (90) so
masks and texts never cover him, and leave `track_bind` off (the window does not shake with the camera).
The editor shows these layers from the Python renderer.

### Switching hosts
One character slot (e.g. `host`), each line with `takes` per host (`{"ivan": {audio, dur, cues}, "yukino": {...}}`),
and a `variants.json` slot whose options patch `characters.host` (`cels`, `name`, `take`, `scale`, `x`, `y`): one
click in the editor (or `render --variant host=yukino`) swaps drawings, voice and lip-sync together.

### 30 fps acting (export renderer)
```json
"lipsync": {"engine": "syllable", "rate": 30},
"idle": {"sway_deg": 1.2, "sway_px": 4, "period": 4.2, "pivot_y": 830, "accent": 0.022, "pose_bounce": 0.035, "xfade": 2},
"face_cycle": {"wave": {"sets": ["wave", "wave_a", "wave", "wave_b"], "hold": 4, "rate": 30}}
```
- `lipsync.engine: "syllable"` — mouths from the 30 Hz loudness envelope: every syllable peak opens, the dip
  between syllables falls back to half, breaths close; never frozen > `max_hold` (8) frames while voiced, never
  shorter than `min_hold` (2). `rate: 30` makes mouths change on the real clock instead of the 12 fps drawing grid.
- `idle` — weight-shift sway (rotation + side drift about the waist `pivot_y`, drawing px), a small stretch on
  each speech accent (with `nod`), a squash-and-settle when the pose changes, and a 2-frame dissolve from the
  previous pose (`xfade`) so arms never teleport. Export only (the editor preview shows the plain drawing).
- `face_cycle` — a face set that loops through drawings while lip-sync keeps working (each set has its own
  mouths): e.g. a waving hand in three positions.

### Live motion
<a id="live-motion"></a>
Keshin2D-style motion for one flat drawing per state (no part rig). Export renderer; see `xsheet/live.py`.
```json
"live": {"head": {"pivot": [512, 288], "chin": 262, "x0": 400, "x1": 625, "neck": 55,
                  "tilt_deg": 2.0, "turn_px": 3.0, "nod_px": 2.0, "period": 5.2, "talk_gain": 0.65, "accent_deg": 1.1},
         "hair": {"mask": "auto", "rule": {"b_minus_r": 6, "min_luma": 110}, "root_y": 250, "tip_y": 760,
                  "amp": 4.0, "freq": 1.25, "damping": 0.27, "lag": 0.16, "follow_tip": 0.35, "wind_px": 1.5},
         "parts": [{"name": "ribbon_l", "box": [372, 128, 452, 272], "follow": "head", "root_y": 150, "tip_y": 272,
                    "amp": 3.0, "lag": 0.08, "spring": "left", "rgb": {"r": [140, 255], "g": [0, 110], "b": [0, 120]}},
                   {"name": "scarf", "box": [536, 318, 622, 700], "follow": "body", "root_y": 320, "tip_y": 690,
                    "amp": 2.5, "lag": 0.2, "spring": "right"}],
         "mouth": {"tau_open": 0.035, "tau_close": 0.055}, "blink": {"close": 0.06, "open": 0.10}}
```
- Coordinates are drawing px of the full-size cels. Without `head.pivot` / `chin` / `x0` / `x1` they are guessed
  from where the eye and mouth drawings differ.
- **Mouth / eyes**: the boxes where `closed` differs from `half` / `open` (mouth) and from `blink` (eyes) are found
  automatically; the mouth is an optical-flow morph at the continuous openness (colours switch near the middle, so
  no see-through double mouths); the eyes close by an eyelid wiping down over the upper half of each eye, then the
  closed drawing. Only pixels that differ between the open / closed drawings change, and lines that are black in both
  (a glasses frame, even redrawn 1–2 px off) never move. Pose changes, `face_cycle` and the presenter frame keep working.
- **Padding**: `warp()` adds a transparent border (`live.pad`, 32 px) so a tilted head or an edge hand is never cut;
  OpenCV is imported lazily (plain 2D projects without `live` don't need it).
- **Head**: rotation about `pivot` + side shift, weighted 1 above `chin` → 0 over `neck` px and inside `x0..x1`
  (feathered) so a raised hand is not dragged along. The whole-body `nod` is replaced by a head-only `nod_px`.
- **Hair**: `mask: "auto"` keeps big connected areas of hair-coloured pixels (`b - r >= b_minus_r`, brighter than
  `min_luma`) — tuned for silver / cool-toned hair like 雪乃's. For black / brown hair, or clothes of the hair's
  colour, give a PNG (`"hair_{pose}.png"` for one per pose) or `"hair": null` (short hair). Roots follow the head, tips keep `follow_tip` of it plus the spring
  swing (`amp` x spring, rows delayed by up to `lag` s towards `tip_y`). Springs are simulated once over the project
  at 240 Hz, so any frame renders the same in any order.
- **Parts** (ribbons, a scarf end, tassels): the pixels of `rgb` inside `box` (or a `mask` PNG) swing on the hair's
  left / right spring (`spring`: left / right / auto), tips more than roots. `follow: "head"` also carries them with
  the head (hair ornaments); `"body"` keeps the roots still (a scarf hanging from the neck).

### Use your own character
1. Cels: `<pose>_closed / _half / _open / _blink.png` per pose, same canvas, head in the same place.
2. Add them to `characters.<id>` (`cels`, `faces`) and set `"live": {}`.
3. `python -m xsheet live-check <project> [--char id] [--pose stand]` -> `out/live_check_<id>.png`
   (yellow mouth / eye boxes, green head weight with pivot + chin, magenta hair, cyan parts) and a suggested
   `"live"` block. Warnings: missing drawings, no mouth / eye difference (unaligned drawings), hair mask covering
   > 45 % of the drawing (the colour rule is catching clothes) or < 1 % (dark hair: give a mask or `"hair": null`).
4. Hair: `null` (short hair), `{}` (auto rule, silver / cool hair), or `{"mask": "assets/characters/<id>/hair_{pose}.png"}`.
5. Parts: a colour range + a box per ribbon / scarf end; `follow: "head"` for hair ornaments, `"body"` for a scarf.

### Lip-sync v2
`"lipsync": {"engine": "v2"}` — hysteresis thresholds, pauses snap closed, every mouth held ≥ 2 drawings,
long vowels flutter. Tunables: `open`, `open_off`, `half`, `half_off`, `pause`, `min_hold`, `flutter`.

## Overlay host (no plate)
`"background": null` + `render --alpha` writes a ProRes 4444 `.mov` with transparency: the talking, blinking
character to lay over any screen recording.

## Editor
Plate frames and text / mask / shadow layers come from the Python server (`/api/plate-frame`, `/api/layer`) so the
preview is the export; characters are drawn in the browser and follow the track. Scene tab → *Live-action
mode*: track on/off and strength, relight, light wrap, rim, per-character follow mode and shadow, *Run camera
tracking*, *Exact preview (Python)*. Bridge: `window.__xsheet.setExact(true)`, `setHidden("mask:skyline")`.
