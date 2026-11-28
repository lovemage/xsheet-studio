# AGENTS.md — AI Agent Guide for `xsheet-studio`

`xsheet-studio` is designed to be **100% operable by any AI Agent** (CLI/Coding Agents, HTTP/Workflow Agents, or Browser/Playwright Agents). A whole animation project is defined by a single declarative `project.json` (plus optional `variants.json`), and every operation has a deterministic, headless interface.

Choose the lowest-friction mode your environment supports:
1. **Mode A — Files + CLI** *(Recommended for Claude Code, Codex, Antigravity, Cursor, Aider)*
2. **Mode B — Local HTTP REST API** *(Recommended for n8n, Dify, remote/sandboxed automation)*
3. **Mode C — Browser / Playwright** *(Recommended when visually driving or recording the editor UI)*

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

## Code-Driven Motion & Effects (Momotaro Cel-Animation Extensions)

Zero video-generation AI required — combine static AI layers with declarative code-driven motion in `project.json`:
- **Animated Props (`props[].motion` & `props[].frames`)**:
  - `frames: ["assets/sfx/splash_1.png", ...], fps: 12` — cycle multi-frame sprite effects (splashes, sparks, flames).
  - `motion: {t0, t1, dx, dy, arc_y, bob_amp, bob_period, rot_speed, scale_to}` — smooth parabolic throws, floating bobbing, spinning devices, or cloud parallax.
- **Dynamic Hue Shift (`hue_shift` / `hue_keyframes`)** on characters or props:
  - `hue_keyframes: [[0.0, 0], [4.0, 140]]` — shift outfit or glowing energy colors on cue without redrawing sprites.
- **Water Ripple (`look.water_ripple`)**:
  - `{y_from: 600, y_to: 1080, amp: 6, freq: 0.06, speed: 3.2}` — real-time horizontal sine-wave water surface animation on any static background.
- **CCTV Surveillance Filter (`look.cctv`)**:
  - `{tint_rgb: [130, 240, 175], scanline_alpha: 0.22, grain: 0.04, amount: 0.85}` — monochrome scanline security-monitor aesthetic.
- **Anime Speedlines (`effects.speedlines`)**:
  - `[{t0: 5.0, t1: 6.5, angle: -25, color: [255, 255, 255], density: 48, alpha: 0.65}]` — high-energy action background lines.
- **Camera Impact Shake (`camera[].shake`)**:
  - `{t0: 5.2, t1: 5.6, zoom: 1.15, cx: 960, cy: 540, shake: 18, shake_dur: 0.35}` — punchy decaying impact camera shake.
- **Bilingual Subtitles (`dialogue[].text2`)**:
  - Optional second line rendered cleanly underneath `text` (e.g. EN primary + ZH secondary, or TH primary + EN secondary).
