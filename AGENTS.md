# AGENTS.md — AI Agent Guide for `xsheet-studio`

`xsheet-studio` is designed to be **100% operable by any AI Agent** (CLI/Coding Agents, HTTP/Workflow Agents, or Browser/Playwright Agents). A whole animation project is defined by a single declarative `project.json` (plus optional `variants.json`), and every operation has a deterministic, headless interface.

Choose the lowest-friction mode your environment supports:
1. **Mode A — Files + CLI** *(Recommended for Claude Code, Codex, Antigravity, Cursor, Aider)*
2. **Mode B — Local HTTP REST API** *(Recommended for n8n, Dify, remote/sandboxed automation)*
3. **Mode C — Browser / Playwright** *(Recommended when visually driving or recording the editor UI)*

> **Pick the track first.** Animation from still drawings (`project.json`): load `animation-principles` and use Mode A, B or C below.
> Story film with a video model (Kling, Veo, Runway, Seedance…): load `ai-film-workflow` and `h-link-film`.
> Game, or anything else a person has to look at and approve: load `h-link-game` and start with `python -m xsheet board new <folder> --game`.

> **Before you animate anything in `project.json`, load the animation-principles skill** — `.claude/skills/animation-principles/SKILL.md`
> (Claude Code picks it up automatically; other agents: read the file). Full rationale and starting numbers:
> `docs/animation-principles.md`. Every field: `docs/project-format.md`. Worked example with a BEFORE/AFTER variant:
> `examples/principles-demo`. A project is not done until `validate` shows no `anim:` warnings (or each one is justified),
> `audit <project>` passes, and `audit <render.mp4> --deshake` shows no constant-speed `plateau`.

## Document index

| File | Use it for |
|---|---|
| `AGENTS.md` (this file) | Entry point: modes, CLI, REST, browser bridge |
| `.claude/skills/xsheet/SKILL.md` | **"Use XSheet to make a 2D animation"**: the short route from request to MP4 |
| `.claude/skills/animation-principles/SKILL.md` | **How to animate**: timing table, easing, arcs, squash, follow-through, accents, acting, sound, verification |
| `.claude/skills/h-link-film/SKILL.md` | **How to work with the user on a film**: h-link page (`python -m xsheet board`), notes, approvals, `wait` (the user's "Finish notes" wakes you) |
| `.claude/skills/h-link-game/SKILL.md` | The same for a game: plan, visuals, build, final |
| `docs/cel-editor.en.md` (繁中: `docs/cel-editor.md`) | The cel animation editor: quick start, CLI, features |
| `tools/pack.py` | Builds the separate downloads. After changing `board/` or `scripts/` of h-link-film run `python tools/pack.py sync` |
| `.claude/skills/ai-film-workflow/SKILL.md` | Story films made with a video model: references, prompts, checking takes |
| `examples/h-link-film` | A small review board for a film, three scenes |
| `examples/h-link-game` | The same for a game, with the playable game in `play/index.html` |
| `docs/animation-principles.md` | The why and the numbers behind the skill (measured from KANA's BEFORE/AFTER video) |
| `docs/project-format.md` | Every `project.json` / `variants.json` field |
| `docs/agent-guide.md` | Copy-paste prompts and tutorials (繁中 / English) |
| `docs/ai-image-guide.md` | Making the still layers with image AI |
| `docs/vlog-mode.md` | **Vlog mode (v2)**: live-action plate + drawn character — track, masks, text, relight, shadows, explode, alpha |
| `docs/host-mode.en.md` (繁中: `docs/host-mode.md`) | **Layered hosts and motion sheets (v2.2)** with Nano Banana 3: `gen`, `host-build`, `pose-sheet`, `sheet`, `layers` |
| `examples/host-demo` | A layered host plus a motion-sheet character; `make_project.py` rebuilds it from the raw pictures |
| `examples/principles-demo` | Every principle in one 7.5 s scene; `--variant style=before` renders the linear version |
| `tests/test_animation.py` | `python -m unittest discover -s tests` — principle checks + editor/renderer parity |

---

## Mode A: Files + CLI Workflow (Zero Browser Needed)

### 1. Create a project
```bash
python -m xsheet new <project_dir> --title "My Short" --duration 30
```
Folder layout: `project.json`, `assets/bg/`, `assets/characters/<id>/`, `assets/props/`, `assets/sfx/`, `audio/lines/`, `out/`.

### 2. Add assets (auto-grouping naming convention)
- **Background**: character-free PNG/JPG in `assets/bg/`.
- **Character cels** (transparent PNGs, identical canvas size per character) in `assets/characters/<char_id>/`:
  - Default mouth/blink set: `stand_closed.png`, `stand_half.png`, `stand_open.png`, `stand_blink.png`
  - Extra face sets: `<face>_closed.png` (e.g. `smile_closed.png`, `speechless_closed.png`)
  - Action sequences: `<action>_01.png` … `<action>_08.png` or `<action>_a.png`, `<action>_b.png`
- **Voice lines**: drop `.mp3`/`.wav` into `audio/lines/`, or populate `dialogue[].tts` and run non-interactively:
  ```bash
  python -m xsheet tts <project_dir> --yes
  ```

### 3. Edit `project.json`
Full schema: see `docs/project-format.md`. Never hand-author lip-sync `cues` or `dur` — let `build` compute them from audio.

### 4. Auto-compute lip-sync, layout, and blinks
```bash
python -m xsheet build <project_dir> --layout --lead 1.0 --gap 0.35 --tail 1.5 --blinks
```

### 5. Validate before rendering (machine-readable JSON)
```bash
python -m xsheet validate <project_dir> --json
```
Exit code is `0` when `ok: true`, `1` when errors exist. Fix all `errors` before rendering.

### 6. Visual self-check with keyframe previews
Render 3–5 timestamps to PNG and inspect them visually (framing, occlusion, alpha edges, subtitles):
```bash
python -m xsheet render <project_dir> --preview 1.0 5.0 15.0 28.0
# Output: <project_dir>/out/preview_*.png
```

### 7. Render final MP4 (16:9, 9:16, or template variants)
```bash
python -m xsheet render <project_dir> --fps 30
python -m xsheet render <project_dir> --fps 30 --vertical
python -m xsheet render <project_dir> --fps 30 --variant script=s3 --variant weather=rainy_night
```

### 8. Motion audit (animation principles)
```bash
python -m xsheet audit <project_dir>                     # squash keeps area, jump arcs have gravity, re-render is identical
python -m xsheet audit <project_dir>/out/<name>_30fps.mp4 --deshake --plot <project_dir>/out/audit.png
```
`plateau` = the subject kept the same velocity vector (a linear slide: add an ease / arc / anticipation).
`short hold` = a pose held < 0.4 s between two big moves. `frozen` = ≥ 1 s with zero change.
Use `--crop x,y,w,h` when the background itself moves (rain, ripples). Works on any MP4, including AI-video cuts.

---

## Mode B: HTTP REST API

Start headless server (binds `127.0.0.1` only):
```bash
python -m xsheet serve <project_dir> --port 8765 --no-browser
```

| Endpoint | Purpose |
|---|---|
| `GET /api/project` | Read normalized `project.json` |
| `POST /api/project` | Save `project.json` (auto-backs up previous version to `out/backups/`) |
| `GET /api/validate` | Validate files, references, and timing → `{ok, errors, warnings}` |
| `GET /api/files?dir=assets` | List media files inside the project |
| `GET /api/variants` | Read `variants.json` slots and missing-file counts |
| `POST /api/upload?path=...&overwrite=1` | Upload raw image/audio binary into project |
| `POST /api/analyze?path=...` | Compute `{dur, cues}` for one audio file |
| `POST /api/blinks?seed=7` | Generate blink track from posted project JSON |
| `POST /api/build?layout=1&blinks=1&lead=1.0&gap=0.35&tail=1.5` | Recompute all dialogue `dur`/`cues`, optionally lay out & generate blinks |
| `POST /api/render?fps=30&vertical=0` | Start background MP4 render |
| `GET /api/render` | Poll render progress `{running, stage, frame, total, file, error}` |
| `GET /p/<relpath>` | Download rendered MP4 / preview PNG / project asset |

---

## Mode C: Browser / Playwright Agent

Open `http://127.0.0.1:8765/` and wait for `window.__xsheet?.ready === true`.

### Programmatic bridge (`window.__xsheet`)
- `window.__xsheet.getState()` — `{ready, t, playing, dirty, aspect, explode, lang, sel, duration}`
- `window.__xsheet.getProject()` / `window.__xsheet.setProject(P)` — read or replace `project.json` in memory (with Undo)
- `window.__xsheet.seek(t)` / `play()` / `pause()`
- `window.__xsheet.select(sel)` — e.g. `{type: "char", id: "clerk"}`, `{type: "clip", i: 0}`, `{type: "cam", i: 0}`
- `window.__xsheet.showTab(id)` — `"scene" | "inspect" | "look" | "camera"`
- `window.__xsheet.setExplode(0..1)` / `setAspect("16:9" | "9:16")`
- `await window.__xsheet.applyVariant(slotId, optId)`
- `await window.__xsheet.save()` / `await window.__xsheet.reload()` / `await window.__xsheet.validate()`
- `window.__xsheet.sheetRegions()` / `sheetMap()` / `sheetRect()` — exact canvas hitboxes on the timeline

### Stable `data-testid` selectors (language-independent)
- Header: `btn-toggle-sheet`, `btn-toggle-panel`, `btn-help`, `btn-lang`, `btn-undo`, `btn-redo`, `btn-reload`, `btn-save`, `select-aspect`, `btn-export` (always exports at 60fps)
- Transport: `btn-play`, `btn-prev`, `btn-next`, `btn-vol`, `slider-vol`, `btn-in`, `btn-out`, `btn-clr-loop`
- Tabs: `tab-scene`, `tab-inspect`, `tab-look`, `tab-camera`
- Variants & weather: `variant-<slot>-<opt>`, `preset-sunny|dusk|rainy|night|rainy_night`

For detailed tutorials and copy-paste user prompts, see [docs/agent-guide.md](docs/agent-guide.md).

---

## Code-Driven Motion & Effects

Zero video-generation AI required — combine static AI layers with declarative code-driven motion in `project.json`:
- **Animated Props (`props[].motion` & `props[].frames`)**:
  - `frames: ["assets/sfx/splash_1.png", ...], fps: 12` — cycle multi-frame sprite effects (splashes, sparks, flames).
  - `motion: {t0, t1, dx, dy, arc_y, ease, ease_x, ease_y, bob_amp, bob_period, rot_speed, scale_to}` — gravity-arc throws (x linear, y parabolic), eased slides, floating bobbing, spinning devices, or cloud parallax.
- **Dynamic Hue Shift (`hue_shift` / `hue_keyframes`)** on characters or props:
  - `hue_keyframes: [[0.0, 0], [4.0, 140]]` — shift outfit or glowing energy colors on cue without redrawing sprites.
- **Water Ripple (`look.water_ripple`)**:
  - `{y_from: 600, y_to: 1080, amp: 6, freq: 0.06, speed: 3.2}` — real-time horizontal sine-wave water surface animation on any static background.
- **CCTV Surveillance Filter (`look.cctv`)**:
  - `{tint_rgb: [130, 240, 175], scanline_alpha: 0.22, grain: 0.04, amount: 0.85}` — monochrome scanline security-monitor aesthetic.
- **Anime Speedlines (`effects.speedlines`)**:
  - `[{t0: 5.0, t1: 5.3, angle: -25, color: [255, 255, 255], density: 48, alpha: 0.65}]` — on the fastest beat only (≤ 0.4 s).
- **Camera Impact Shake (`camera[].shake`)**:
  - `{t0: 5.2, t1: 5.2, zoom: 1, cx: 960, cy: 540, shake: 12, shake_dur: 0.15}` — seeded, one jump per output frame, exponential decay, on the contact frame (`shake_style: "smooth"` = old wobble).
- **Bilingual Subtitles (`dialogue[].text2`)**:
  - Optional second line rendered cleanly underneath `text` (e.g. EN primary + ZH secondary, or TH primary + EN secondary).

## Animation-Principle Motion (Disney's 12 principles, measured from KANA's BEFORE/AFTER)

Read `.claude/skills/animation-principles/SKILL.md` first; all fields in `docs/project-format.md`.
- **Slow in / out & arcs (`clips[].move`)**: `ease` (`linear` default for walk cycles; `out`, `inOut`, `inExpo`, `outExpo`, `outBackSoft` …), `ease_x` / `ease_y` per axis, `arc` px gravity parabola (x stays linear).
- **Squash & stretch (`characters.<id>.squash`, `props[].squash`)**: `[[t, sy, ease?], ...]`, feet-anchored, area kept (sx = 1/sy). Start: crouch 0.8, take-off 1.25, land 0.72.
- **X-sheet timing (`actions.<a>.rate`, `actions.<a>.timing`)**: own drawing rate (30 = on ones for smears/contacts) and per-drawing exposures `[3, 1, 1, 4]`.
- **Follow-through (`props[].follow`)**: hair / tail / scarf hung on a character on a 240 Hz damped spring (`freq`, `damping: 0.2`, `swing`, `pivot`).
- **Weight (`characters.<id>.tremble`)**: seeded 1–2 px strain tremor with the head locked (`head_y`).
- **Smear (`smear`)**: ghosts + stretch on the fastest 1–2 frames.
- **Ink effects (`effects.fx`, `actions.<a>.fx`)**: `puff` dust, `shock` lines, `sweat` drops, `impact` ring + 1-frame flash — at a time or fired by a drawing.
- **Checks**: `validate` prints `anim:` hints; `audit <project>` / `audit <video> --deshake`; `python -m unittest discover -s tests`.

## Layered hosts and motion sheets (v2.2, Nano Banana 3)

Full guide: `docs/host-mode.en.md`. Needs `pip install -r requirements-vlog.txt`.
1. Write `assets/characters/<id>/shots.json` (copy the one in `examples/host-demo`): a `base` prompt, then single-change edits.
2. `python -m xsheet gen <p> --char <id>` (agy quota) or `--backend print` / `--paste SHOT`. `--backend gemini` and `layers` spend the user's money: ask before adding `--yes`.
3. Add the `rig` block (pivots, boxes, gestures) and run `python -m xsheet host-build <p> --char <id>`. **Open `out/host_<id>.png` and look at every hand and edge**; redraw bad shots with `gen --only <shot> --redo`.
4. Gesture clips: `{"char", "gesture", "t0", "t1", "move_style": "smooth"|"snap"}`, at least 0.8 s each. Expressions: `{"char", "face", "t0", "t1"}`.
5. Full-body motion: `pose-sheet` → one picture → `sheet <p> --char <id> --src <file> --grid 4x4 --actions walk:8 jump:4 wave:4 --once jump --air jump`. A GIF or MP4 works as `--src` too.
- REST: `GET /api/host?char=ID&t=T` returns the host alone as a transparent PNG (post the project to `/api/vlog/state` first).

## Vlog Mode (v2): drawn character inside live-action footage

Full guide: `docs/vlog-mode.md`. Extras: `pip install -r requirements-vlog.txt`.
- `background: {type: "video", src, in, rate, audio_gain_db}` — a phone/gimbal clip as the plate.
- `python -m xsheet track <p>` — per-frame camera move; layers follow with `track_bind: true | 0..1 | "shake"`.
- `python -m xsheet mask <p> --mode sky|dark|poly|rembg|magenta` — plate cut-outs drawn back over text (z 35) or the character (z 70).
- `texts[]` — titles with `reflection` (water) or 4-point `perspective` (ground), `vertical`, `anim`.
- `relight` — auto plate colour/exposure, light wrap, rim light, dapple, grain; character `shadow` (contact + cast).
- `lipsync: {engine: "v2"}`, character `blink_auto`, `nod` — for long narration hosts.
- `render --explode "0:0,1:1,4:1,5:0"`, `--alpha` (ProRes 4444), `--grid`, `--hide mask`, `--from/--to`.
- REST: `/api/plate-info`, `/api/plate-frame`, `/api/vlog/state`, `/api/layer`, `/api/frame`, `/api/track`, `/api/mask`.

