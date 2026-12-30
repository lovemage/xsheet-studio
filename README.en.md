# XSheet Studio: the cel animation editor

This is the cel animation editor of [xsheet-studio](https://github.com/lovemage/xsheet-studio). To review films and games with an AI agent on one page, see [NoteBridge](https://github.com/lovemage/xsheet-studio/blob/main/README.en.md).

**Turn AI-generated *still images* into cel animation you can actually direct.**
Stop re-rolling video models: characters, sets, light, weather, blocking and even the script become sliders and swappable templates.

[中文說明](README.md)

![XSheet Studio example output](docs/cover.png)

## Quick start

You need Python 3.9+, [ffmpeg](https://ffmpeg.org/) on PATH, and Chrome, Edge or Firefox.

```bash
git clone -b cel-editor --single-branch --depth 1 https://github.com/lovemage/xsheet-studio.git
cd xsheet-studio
pip install -r requirements.txt
python -m xsheet serve examples/milk-tea
```

The editor opens at `http://127.0.0.1:8765/`.
- Press `Space` to play, adjust playback volume right in the transport bar (`M` to mute).
- Drag characters directly on stage; fine-tune scale, position, light, weather, and timeline clips in the streamlined 4-tab panel (**Scene / Inspector / Light / Camera**).
- **VS Code-style layout**: drag the vertical divider or press `Ctrl+B` to collapse the right sidebar (controls stay fixed-width and never reflow), press `Ctrl+J` to collapse the bottom timeline, press `?` for all shortcuts.
- **Export MP4** renders at 60 fps by default into `examples/milk-tea/out/`. On Windows you can also double-click `start.bat`.

### Templates in the example

| Slot | Options |
|---|---|
| Script | The ordering exam / Too-embarrassing drink names / Everything is sold out / The checkout gauntlet (each with its own defaults) |
| Weather & time | Sunny / Dusk / Rain / Night / Rainy night |
| Shop front | Classic stand / Japanese wood / Retro night market / Modern café |
| Flag | Iced bubble tea / Boba milk tea / Coconut jelly |
| Customer look | Ponytail & blue shirt / Pink bob & yellow hoodie / Harajuku decora / Glam influencer |
| Passing animal | Orange cat / Black cat / Shiba inu |
| Clerk | Man (cap, green apron) / Woman (bandana, brick-red apron; the voice is swapped too) |

```bash
python -m xsheet render examples/milk-tea --variant script=s3 --variant weather=rainy_night --variant pet=shiba
```

### Make your own (Agent-first, human-in-the-loop)

`xsheet-studio` is designed so an **AI Agent** (Claude Code, Codex, Antigravity, Cursor, etc.) builds the project, while you review and fine-tune position, scale, light, and timing in the browser. Point your agent to [AGENTS.md](./AGENTS.md) and [docs/agent-guide.md](docs/agent-guide.md):

```bash
python -m xsheet new my-scene                       # 1. Create a blank project
# 2. Agent adds background, transparent PNG character cels (docs/ai-image-guide.en.md), and audio, then writes project.json
python -m xsheet build my-scene --layout --blinks   # 3. Auto-compute lip-sync, line timing, and blinks
python -m xsheet validate my-scene --json           # 4. Verify all assets and references
python -m xsheet render my-scene --preview 1 10 25  # 5. Visual self-check on key frames
python -m xsheet serve my-scene                     # 6. Review & tweak in browser, then export at 60 fps
```

Character filename conventions (see [AI image guide](docs/ai-image-guide.en.md)):
```
stand_closed / stand_half / stand_open / stand_blink  → ☺ default face
smile_closed, smile_open …                            → ☺ smile
walk_01 … walk_08                                     → ▶ walk
wave_a, wave_b                                        → ▶ wave
```

### CLI

```bash
python -m xsheet render my-scene --fps 60
python -m xsheet render my-scene --preview 3.5 12
python -m xsheet render my-scene --variant weather=night
python -m xsheet render my-scene --vertical            # 9:16, the camera follows the speaker
python -m xsheet build  my-scene --layout --blinks   # re-measure lines, lay them out, make blinks
python -m xsheet tts    my-scene --yes               # optional: fal.ai MiniMax voices (needs FAL_KEY)
python -m xsheet gen my-scene --char mina            # draw the missing shots of shots.json with Nano Banana 3 (agy; --backend print = prompts only)
python -m xsheet host-build my-scene --char mina     # shots -> aligned layers + contact sheet, registered as a layered host
python -m xsheet pose-sheet poses.png --actions walk:8 jump:4 wave:4   # stick-figure pose sheet
python -m xsheet sheet my-scene --char mini --src motion.png --grid 4x4 --actions walk:8 jump:4 wave:4   # one picture -> actions
python -m xsheet live-check my-scene --char mina      # show what live motion will move
python -m xsheet validate my-scene --json            # verify assets, references, timing (+ 'anim:' principle hints)
python -m xsheet audit my-scene                      # squash keeps area, jump arcs, byte-identical re-render
python -m xsheet audit my-scene/out/my-scene_30fps.mp4 --deshake --plot audit.png   # motion curve: linear plateaus, short holds
python -m unittest discover -s tests                 # principle checks + editor/renderer parity
python -m xsheet layers poster.png --names "back hair" "body" --yes   # optional, paid: split a picture into transparent layers with the Gemini API
```

### AI Agent Automation

`xsheet-studio` is fully operable by CLI/coding agents, HTTP REST workflows, and browser/Playwright agents (via `window.__xsheet` and language-independent `data-testid` selectors). See [AGENTS.md](./AGENTS.md) and [docs/agent-guide.md](docs/agent-guide.md).

## v2.2, optimized for Nano Banana 3

![real output: a layered host and a motion sheet](docs/host-demo.gif)

This clip is rendered by code, with no video model. Every picture of Mina was generated with Nano Banana 3, and the originals are in the repo.

- **Layered host**: make a few edits of one picture and the code subtracts them into arm, hair, eye and mouth layers. Gestures pass through drawn in-betweens, hair hangs on springs, and faces and mouths change on their own.
- **Motion sheet**: one picture holds 16 poses. The code keys them, lines up the feet and turns them into walk, jump and wave actions.
- **New commands**: `gen`, `host-build`, `pose-sheet`, `sheet`, `layers`.

```bash
pip install -r requirements-vlog.txt
python -m xsheet serve examples/host-demo
```

Every step and the limits: [docs/host-mode.en.md](docs/host-mode.en.md)

![editor](docs/editor.jpg)

---

## Why cel animation?

Video models (Sora, Kling, Runway, Veo…) are impressive, but for short pieces with a story, dialogue and many rounds of notes, the same problems keep coming back:
characters look different from shot to shot, clothes change, backgrounds drift, lips don't match the voice, and every small fix means regenerating the whole clip and hoping for a better roll.

xsheet-studio does it the way Japanese TV animation has for decades, with an exposure sheet (X-sheet) and layered cels.
**AI only paints the still, layered artwork and the voices. Code does the moving.**

### 1. Everything is controllable, with no re-rolling
Position, size, layer order, colour, ambient light, weather (sunny / dusk / rain / night / rainy night), camera moves, when each action starts: all of it is a parameter.
**Drag a slider or a clip and see the result immediately.** You never go back to a video model to hope the next generation is better.

### 2. Characters and sets stay exactly the same
A character *is* its set of drawings, and the background *is* one image.
**No face drift, no costume changes, no extra fingers, no wobbling background.** Second 1 and second 60 show the same person, and so do episode 1 and episode 10.

### 3. One set of assets, hundreds of versions

![each script with its default combination, all from one set of assets](docs/variants.png)

A scene can become a **template**. Swap the script, the weather, the shop front, the flag, a character's look, the cat for a dog, or the clerk for someone else, with one click each, and mix them freely.
Each script comes with its own **default combination** (the checkout script, for example, defaults to night, the Japanese wood stand and the glam customer), and every slot can still be changed afterwards.
The example ships with 4 scripts × 5 weathers × 4 shop fronts × 3 flags × 4 customer looks × 3 animals × 2 clerks: **5,760 combinations**, each one ready to export.

### 4. Lip-sync is exact and stays exact
The voice track is the master clock. Mouth shapes (closed / half / open) are computed from loudness and aligned frame by frame.
Moving characters, changing the weather or adding props never breaks the sync.

### 5. Bring any TTS and any image AI
- **Voice**: your own recordings or any TTS (ElevenLabs, MiniMax, Azure, OpenAI, GPT-SoVITS…). Drop the audio file in and **the alignment and mouth shapes are done for you**.
  The example uses **MiniMax speech-2.8-hd** preset voices on [fal.ai](https://fal.ai), and a one-line generator is included.
- **Images**: Midjourney, GPT image, Gemini, Flux, Stable Diffusion, Codex… whatever you like.
xsheet-studio is just the skeleton. **The assets, characters, sets and style are yours.**

### 6. Fixed cost, free iterations
Each character is generated once: a base drawing, mouth and blink variants, and a few action sequences. After that, hundreds of revisions happen locally in real time with zero API cost.

### 7. Same project, same output, every time
One `project.json` describes the whole piece and always renders the same frames (even the raindrops). Put it in git, collaborate, and come back to it months later.

### 8. Not limited by video-model resolution or length
Native 1080p (or any size) at 30 / 60 fps, with none of the AI-video flicker or smear, and no "a few seconds per clip" limit.

### 9. Landscape or vertical
The same project exports 16:9 or **9:16 vertical** (Shorts / Reels / TikTok). In vertical mode the camera **automatically frames whoever is speaking**, pans smoothly when the speaker changes and cuts to reactions such as the speechless smile. Zoom, pan time and subtitle position are adjustable.

### 10. Keeps the hand-made feel
Drawings change "on twos" like traditional animation, while camera, light and cloth move smoothly at full frame rate, exactly as TV anime does.

### 11. Code-driven motion and effects
Inspired by Japanese layered cel-animation workflows, `project.json` supports declarative code-driven effects out of the box:
- **Animated Props & Sprite FX**: `props[].motion` (parabolic throws, bobbing, rotation, scaling) and `props[].frames` (multi-frame splash / spark / flame loops).
- **Dynamic Hue Shift**: `hue_shift` / `hue_keyframes` on any character or prop to recolor outfits or glowing objects on cue without redrawing.
- **Code-Driven Water Ripple**: `look.water_ripple` adds real-time horizontal sine-wave water displacement to any static river or ocean background.
- **CCTV Monitor Filter**: `look.cctv` adds monochrome surveillance tint, horizontal CRT scanlines, and subtle grain.
- **Anime Speedlines & Impact Shake**: `effects.speedlines` for high-energy action cuts and `camera[].shake` for decaying impact camera shake.
- **Bilingual Subtitles**: `dialogue[].text2` renders a clean secondary subtitle line underneath `text`.

### 12. Disney's 12 animation principles built in (not "key poses + linear tween")
Implemented after measuring KANA's "AI × Disney's 12 principles" BEFORE/AFTER video frame by frame — see [docs/animation-principles.md](docs/animation-principles.md):
- **Slow in / out & arcs**: `move.ease` / `ease_x` / `ease_y`, `move.arc` (jumps keep x linear, y on a gravity parabola with hang time).
- **Squash & stretch**: `squash` keyframes, feet-anchored, area kept (`sx = 1/sy`).
- **X-sheet timing**: per-action `rate` (30 = on ones for smears / contacts) and per-drawing `timing: [3, 1, 1, 4]`.
- **Follow-through**: `props[].follow` hangs hair / tails / scarves on a character with a 240 Hz spring that swings 2–3 times after a stop.
- **Weight & effort**: `tremble` — 1–2 px body tremor with the head locked.
- **Smears, impact shake, ink effects**: `smear` (fastest 1–2 frames), impact-style `camera[].shake`, `effects.fx` (dust puffs, shock lines, sweat, impact rings).
- **Automatic checks**: `anim:` hints in `validate`, `audit` for projects (area, arcs, determinism) and videos (finds constant-speed plateaus).
- **Demo**: `examples/principles-demo`; `--variant style=before` renders the same scene the linear way for an A/B.
- Agents load the workflow from `.claude/skills/animation-principles/SKILL.md`.

### 13. Live character motion: morphing eyes / mouth, a head that moves with the voice, hair on springs (v2.1)
Borrows the "don't swap the picture, change the shape" idea of [Keshin2D](https://github.com/rotejin/Keshin2D) (rotejin, MIT) without a part rig or redrawing: it works on the existing closed / half / open / blink drawings.
- **Mouth**: lip-sync cues become a continuous openness; in-betweens between closed → half → open are optical-flow morphs.
- **Blinks**: the open eye is squashed down onto the lower lid frame by frame before the closed drawing appears — no ghosting.
- **Head**: only the head moves (the body stays). Tilt / turn grow while talking; speech accents give a 2 px head-only nod.
- **Hair**: found by hair colour (or a mask PNG); roots follow the head, two springs (damping 0.27) swing the tips a beat later.
- **Ribbons, scarf ends, tassels**: `parts` (a colour + a box) swing on the hair springs (ornaments ride with the head, a scarf keeps its root).
- Add `"live": {}` to a character; options in [docs/vlog-mode.md](docs/vlog-mode.md#live-motion).


### 14. Use your own character (with live motion)
Any character can be swapped in without code. Live motion (smooth blinks / mouths, head motion, hair) needs to know where the head is and which pixels are hair, so follow these 5 steps:

1. **Drawings**: 4 per pose on the same canvas with the head in the same place: `stand_closed.png`, `stand_half.png`, `stand_open.png`, `stand_blink.png` (`pose_mouth`). Ask the image AI to "change only the mouth and eyes"; small shifts are auto-aligned.
2. **Into the project**: `characters.<id>.cels / faces` in `project.json`, then add `"live": {}`.
3. **One-command check**: `python -m xsheet live-check <project> --char <id>` writes `out/live_check_<id>.png`:
   yellow = mouth / eye boxes that morph, green = the head area that moves (dot = pivot, line = chin), magenta = hair that swings, cyan = ribbons / scarf parts.
   It prints a suggested `"live"` block and warnings; fix `head.pivot / chin / x0 / x1` (drawing px) if they are off.
4. **Hair**: the automatic rule is meant for silver / cool-toned long hair (like Yukino).
   - Short hair or no swing: `"hair": null`
   - Black / brown hair, or clothes of the hair's colour (warning "hair mask covers 70%"): give masks `"hair": {"mask": "assets/characters/<id>/hair_{pose}.png"}` (white = hair, one per pose)
5. **Ribbons, scarves, tassels**: `"parts": [{"box": [x0, y0, x1, y1], "rgb": {...}, "follow": "head" or "body"}]`; check the cyan overlay catches only them.

Glasses need nothing: blinks only change pixels that differ between the open / closed drawings, so a frame that is black in both never moves. Check a few frames with `python -m xsheet render <project> --preview 1.0 2.5` before the full render. With one-click host switching (`variants`), every character keeps its own `live` block.

### 15. Layered hosts and motion sheets (v2.2, Nano Banana 3)

![edits of one picture, and the layers made from them](docs/host-layers.png)

When Nano Banana 3 edits a picture, the lines you did not mention barely move (at most 0.27 px over the example's 18 edits). Subtracting two pictures therefore gives a clean layer, and what was hidden behind it is already painted.
- **Gestures**: `{"char": "mina", "gesture": "wave", "t0": 0.4, "t1": 2.7}`. `smooth` passes through in-betweens, for explaining; `snap` whips the arm in, for counting points.
- **Motion**: code draws a stick-figure pose sheet, Nano Banana 3 draws the character in every cell, and you get 16 frames at once. A cell is about 256 px, which suits a small full-body figure.
- **Ways to generate**: Antigravity CLI (`agy`), Gemini on the web plus the clipboard, the Gemini API, or printed prompts for any other image AI.
- **Note**: the Gemini API itself has no animation output; motion here means many poses in one picture. The API commands follow the official docs and have only been tested against fake responses so far.

> Great for dialogue sketches, short comedy series, explainer characters, VTuber-style shorts, ads, and bilingual interactive episodes.
> Not built for: big 3D camera rotations or complex continuous full-body fights — generate those shots with a video model and mix them in.

---

## How it works

- **Two clocks**: drawings change on a 12 fps clock (on twos), while camera, light, cloth and slides use real time and stay smooth at 30 or 60 fps.
- **Editor = renderer**: the browser preview is a line-by-line port of `xsheet/render.py`, so what you see is what you export.
- **Halo clean-up**: the semi-transparent fringe that AI cut-outs often have is removed on load.
- **Shared light**: every cel is multiplied by one ambient colour, then graded over time with sun dapple and lamp glow, so characters sit *in* the scene instead of looking pasted on.

Format reference: [docs/project-format.md](docs/project-format.md)

## Example assets

The images in `examples/milk-tea/` were generated with an OpenAI image model (via Codex CLI). The voices are MiniMax speech-2.8-hd presets via fal.ai. They are included for demonstration.

Mina in `examples/host-demo/` was generated with Nano Banana 3 (Antigravity CLI and Gemini web); the background is drawn by code.

## 🎬 Vlog mode (v2): a drawn character inside live-action footage

Video plate background, per-frame camera tracking, plate cut-out masks (text behind the trees, character behind the foreground), water-reflection and ground-perspective text, auto relight + light wrap + rim light, contact shadows, a 3D five-layer exploded render and transparent host overlays — no video-generation AI. Guide: [docs/vlog-mode.md](docs/vlog-mode.md) (`pip install -r requirements-vlog.txt`).

## License

The code is under the MIT License (see [LICENSE](./LICENSE)).
