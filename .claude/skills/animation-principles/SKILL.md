---
name: animation-principles
description: Apply Disney's 12 animation principles (anticipation, squash & stretch, slow in/out, arcs, follow-through, timing, staging, exaggeration…) when animating or editing motion — xsheet-studio project.json cel animation, code-driven motion (Canvas / CSS / GSAP / HyperFrames), cutting AI video (Flow, MiniMax H3), UI pop-ins and subtitles. Use before writing any keyframes, clips, `move`, easing, camera shake or effect timing, and to audit a render for stiff "linear, key-poses-only" motion. Triggers: 動畫原則, 12 原則, 預備動作, 擠壓拉伸, 慢入慢出, 跟隨動作, 時間表, 動作太僵, 像 BEFORE, 動畫升級, animate, easing, timing, motion feels stiff/floaty.
---

# Animation principles — make motion read as alive, not "key poses + linear tween"

The failure this prevents: you pick good key poses, spread them evenly in time and interpolate linearly. It looks like
the BEFORE side of KANA's comparison (measured: 6 constant-speed plateaus vs 0, no impact shake, frozen holds).
Full rationale and numbers: `docs/animation-principles.md`. Field reference: `docs/project-format.md`.

## Workflow (do these in order)

1. **Write a timing table first.** For every beat list frames/seconds: anticipation : action : hold ≈ **3 : 1 : 4**.
   Holds ≥ **0.4 s** (12 frames at 30 fps). Mark the contact frame of each landing / hit / grab.
2. **Pose & exposure.** Drawings on twos (project `fps: 12`). Fast actions, smears and contact drawings on ones:
   action `"rate": 30`. Uneven exposures like an x-sheet: `"timing": [3, 1, 1, 4]`.
3. **Spacing.** Every non-cycle `move` gets an ease. Walk/run cycles stay `linear` (feet planted). Jumps/throws:
   `arc: px` — x stays linear automatically, y follows gravity. Never the same ease on x and y of a jump.
   Zip off: `inExpo`. Dash in & brake: `outExpo`. Arrive/settle: `out` / `outBackSoft` (~6 % overshoot).
4. **Squash & stretch** on elastic bodies only: `squash` keys around the feet, area kept (sx = 1/sy).
   Start: crouch 0.80 → take-off 1.25–1.30 → 1.0 in the air → 1.08 falling → land **0.72** → 1.05 → 1.0.
5. **Follow-through:** hair / tail / strap / scarf / leaf as a `follow` prop (240 Hz spring, `damping: 0.2`,
   `freq: 2.5–3.5`): it swings 2–3 times after the body stops.
6. **Weight & effort:** the object barely moves, the body strains: `tremble` (1–2 px per frame, head locked by
   `head_y`), optional "slip" beat (short `outBack` move + squash 1.1, then back). Support foot never slides.
7. **Accents only where they hit:** `smear` on the fastest 1–2 frames (≤ 0.07 s), `camera[].shake` at the contact
   frame (impact style, ~0.15 s), `effects.fx` / action `fx`: `puff` (take-off, landing, skid), `shock` (take),
   `sweat` (strain, caught), `impact` (heavy hits only, 1 frame flash). Speedlines ≤ 0.4 s on the fastest beat.
8. **Acting beats (deadpan comedy, no smiles):** eye/head lead the body by 2–4 frames (`look` drawing first);
   the take = turn to camera + sweat + hold 4–6+ frames, *then* the big action; moving holds (keep `breath`, a 2–3 px
   `ease: "out"` drift, blinks every 2.5–4 s). Exaggerate with timing and posture, not facial expression.
9. **Staging & silhouette:** one focus at a time; arms/props never cross the speaking character's face or mouth.
10. **Sound:** hit SFX on the contact frame (±1 frame); anticipation SFX (breath, scuff) 2–4 frames early; a
    0.2–0.4 s BGM silence drop right before a reversal or a deadpan punchline.
11. **Verify — don't eyeball only:**
    ```bash
    python -m xsheet validate <project>                 # fix every 'anim:' warning or justify it
    python -m xsheet audit <project>                    # area kept, jump arcs, byte-identical re-render
    python -m xsheet render <project> --preview <contact times...>   # look at contact / smear / take frames
    python -m xsheet audit out/<name>_30fps.mp4 --deshake --plot out/audit.png   # no 'plateau' lines
    ```
    `plateau` = constant velocity vector (a linear slide). `short hold` = < 0.4 s between two big moves.
    `frozen` = ≥ 1 s of zero change. Crop to the acting area if the background moves (`--crop x,y,w,h`).

## Editing AI footage (Flow, MiniMax H3) and live cuts

- Speed-ramp clips to add slow-in/out: a little faster into the impact, slower (or a freeze) after it.
- Keep the anticipation frames; cut on action (end of anticipation → first frame of the action).
- Reaction shots get 0.5–1 s; deadpan comedy lives in the pause.
- Shake / flash / speedlines only on the impact frame, decayed within 2–5 frames, added in post.
- First-person hands: a small pull-back before reaching (anticipation), fingers settle a few frames late (follow-through).
- Run `xsheet audit <video> --deshake` on the final cut too — it works on any MP4.

## UI and subtitles

- Pop-in: scale 0.85 → ~1.05 → 1.0 in ~0.25 s (`outBackSoft`). Exit faster (~0.15 s, `in`).
- Subtitles never bounce (readability first); only an onomatopoeia / key word may get an impact.
- One new UI element at a time; others step back.

## Don'ts

- No even spacing between key poses; no linear tween on anything that is not a cycle.
- No shake longer than 0.25 s, no smear longer than 2 frames, no speedlines on a whole scene.
- Don't squash rigid objects. Don't rotate/scale a whole character to fake a pose that needs a drawing.
- Don't let a hold freeze completely; don't let a contact frame fall between drawings.
