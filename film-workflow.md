---
name: ai-film-workflow
description: Make a story film with AI pictures and AI video clips, from idea to final cut, with a user who only reviews. Covers the order of work, character sheets, reference pictures, how to write prompts that leave the camera to the video model, second-model review, checking takes and fixing them by editing. Use when the user wants a film, trailer, music video or story short made with a video model (Kling, Seedance, Veo, Runway, MiniMax...). For cel animation made from stills in project.json use the animation-principles skill instead. Triggers - AI 影片, 動畫短片, 分鏡, 提示詞, 生成影片, make a film, video prompt, Kling prompt.
---

# AI film workflow

You make, the user reviews. Every step goes on the review board (`notebridge-film` skill) and waits for the user there.

| Step | You make | On the board |
|---|---|---|
| 0. Frame | Agree on picture shape (16:9 or 9:16), length, language, video model and the most it may cost | chat, then scene `look` |
| 1. Story | Scene list: what happens, what the viewer should feel, seconds | each scene, `storyboard` |
| 2. Look | One approved style picture, a sheet for each person, an empty picture of each place | scene `look`, `storyboard` |
| 3. Prompt | 2 or 3 reference pictures and one text per clip | `prompt` |
| 4. Draft | Cheapest resolution, one take | `video` |
| 5. Edit | Cuts and joins, then voice, music, sound effects, subtitles | `video` |
| 6. Final | Full resolution, the same edits again, final sound mix, one check of the whole film | `final` |

Do not skip ahead. A wrong story is free to fix in step 1 and expensive in step 6.

## Look

- Pick one style picture with the user. Every later picture and clip refers to it.
- For each person: one sheet with a large front face, a large side face and a small full body. A face that is small in the reference
  comes back as a different face. Give special expressions (crying, shouting) their own sheet if they matter.
- One place, one empty picture of that place. A person in the place picture turns up in the clip.

## Prompts for the video model

Write it like a page of a novel, not like a shot list.

- **Feeling first.** Open with what the viewer should feel, and how it changes from start to end.
- **Then what the person does and what happens inside them**: the hand that stops, the breath, the look that goes empty.
- **Leave the camera alone.** No shot sizes, angles, lenses, cuts or second-by-second timing. Good video models choose better shots
  than a list does. Fixed camera notes make a film dull. Step in only when a take got it wrong.
- **Style comes from the pictures.** Write "style, lines and colour follow the reference pictures" and nothing else. Words such as "realistic"
  or "hand drawn" pull it away from the references.
- **2 or 3 reference pictures**, each with one job: person, person, place. A picture of the staging freezes the staging.
- **Facts that must hold** go in one short paragraph: which shoulder is hurt, what the person wears, what is not there.
- **Dialogue** in quotation marks, in the language that is spoken, few and short. Say who is heard but not seen.
- **Sound**: what is heard and what is silent. Say "no music, no narration, no subtitles" if you add them later.
- One clip is one run of feeling. Use few long clips instead of many short ones, up to what your model can make in one go. Do not press
  more story into a clip than its seconds can hold.

```text
[Style] Style, lines and colour follow the reference pictures.
[What the viewer feels] Relief that turns into worry.
[People] Anna follows <picture 1>. Left hand bandaged the whole time.
[Place] The night bus follows <picture 2>. Empty, engine off.
[Story, 20 seconds] The hum she fell asleep to is gone. Anna opens her eyes ...
[Sound] Rain on the roof. One line only. No music, no subtitles.
```

## A second pair of eyes

Before the user sees a script or prompt, let a different model read it. If you have none, or it would cost money nobody agreed to, read it
again yourself as a viewer who knows nothing. Ask it to act as the viewer: where is it unclear, where
does the feeling stop, what looks like a scene from a known film. Ask for a polished version too. Then compare: dialogue and facts must
still be word for word the same. You decide what to keep, and fix physics and continuity yourself.

## Sending

- Show prompt and references on the board. Send only after the user agreed to that version **and** to its price.
- Read the text from the approved file. Do not retype it.
- Write down the job id and settings of every take. Some models can turn a draft into full resolution with it. If yours cannot, upscale the
  draft, or make a new take and let the user review that one again.
- If a request times out, look at the job list before you send again.

## Checking a take

1. Contact sheet, one frame per second. Look for: face, hands, left and right, things that appear or vanish, where people stand
   before and after a cut, logos and flags nobody asked for.
2. Speech-to-text, then compare with the script. Names that sound the same are fine. Missing or extra lines are not.
3. Play the joins with the scene before and after.

**Edit before you generate again.** Cut the bad half second, crop a logo, darken hair, move a line onto the next shot. Keep every edit as a
script, because the full resolution take needs exactly the same edit.

Then tell the user honestly what is good, what is still wrong and what it would cost to fix.
