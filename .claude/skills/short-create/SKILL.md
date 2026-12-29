---
name: short-create
description: Creates Warrior's Path 1080x1920 shorts (55 s) in the "warrior collection" style - OpenRouter art-directs ONE quote plus a fresh warrior/culture/environment/palette/art-style concept per poster, the scene is painted LOCALLY on this PC's GPU by default (Juggernaut XL) with the quote composited exactly in Palatino, and ffmpeg renders it with a slow push-in and the default shorts music. Supports bulk runs (N posters, or N shorts from queued posters) and turning each ready-made image in dropOff into a short. Use when asked for a short video, shorts in bulk ("make 10 shorts", "make 10 images for shorts"), "create a short for each image on dropOff", a Warrior's Path / inspirational warrior poster, or courage, discipline, patience, resilience or wisdom designs.
---

# Warrior's Path shorts ("warrior collection" style)

Each poster is a premium, cinematic 9:16 inspirational warrior artwork with **one original quote**, and each one tells a **different story**: different warrior culture, region, environment, palette, atmosphere, weather, time, art style, pose and camera.

## Trigger
A short video; bulk shorts or poster images ("10 shorts", "10 images for shorts"); an inspirational warrior poster; a new variation in the Warrior's Path series.

## Commands (run from the project root)
```powershell
python .claude/skills/short-create/scripts/make_short.py                     # one fresh short
python .claude/skills/short-create/scripts/make_short.py --images 10         # 10 posters into the queue, no videos
python .claude/skills/short-create/scripts/make_short.py --videos 10         # 10 shorts from queued posters (paints any shortfall)
python .claude/skills/short-create/scripts/make_short.py --videos 10 --no-generate   # only use posters already queued
python .claude/skills/short-create/scripts/make_short.py --image <poster.png> # one short from an existing poster
python .claude/skills/short-create/scripts/make_short.py --dropoff --quote-for "<file name>=<quote>" ...   # one short per image in dropOff\
```

### Shorts from your own images in dropOff ("create a short for each image on dropOff")
For ready-made 9:16 posters the user drops into `dropOff\` (quote already lettered on them). Nothing is painted:
1. `ls dropOff` and **Read every image**. Note the quote lettered on each one exactly (spelling, punctuation), leaving out any byline such as "— Samurai Spirit". The quote becomes the YouTube title. Tell the user if an image isn't 9:16 (it gets cover-cropped), or if its text sits in the right ~15% / bottom ~18% where the Shorts buttons and caption cover it.
2. Run once with a `--quote-for "<file name without extension>=<quote>"` per image (if omitted, the file name is used as the quote):
   ```powershell
   python .claude/skills/short-create/scripts/make_short.py --dropoff --quote-for "Discipline Turns Struggle Into Strength=Discipline turns struggle into strength."
   ```
   Each image moves to `finalVideos\Shorts\Short<N>_<slug>\` as the poster (with a spec JSON holding the quote), gets a **different song from `_library\shortsMusic\`** (shuffled; `--song` forces one), is rendered at 55 s with a gentle 1.03 push-in so edge text isn't cropped, and is queued as **`to-upload\shorts\<n>short.mp4`** with tracker status **`ready-for-review`**. `dropOff\` ends up empty of images (audio files there are left alone). `--dropoff <folder>` uses another folder.
3. Check the output: every image should print `queued to-upload\shorts\...`. If it prints `WARNING: tracking sheet not updated` (Excel has the file open), the videos are still queued; ask the user to close Excel and run `python _tools/uploadDataTracking.py sync`.
4. Report: image → quote → `<n>short.mp4` + song. The user reviews them and sets `ready-to-upload`; `upload-short` then uploads them.
Common options: `--theme Courage` (optional focus), `--quote '...'` (exact, max 15 words; single poster), `--song <name or path>`, `--no-audio`, `--duration 55`, `--zoom 1.06`, `--seed <n>` (single local poster), `--cloud`/`--openrouter`, `--image-model`, `--model` (spec text model, default `openai/gpt-6-luna`, falls back to `openrouter/auto`), `--out-dir` (single short).
Bulk runs take ~2 min per poster on the GTX 1070: use a long timeout (10 posters ≈ 20–25 min; run it in the background).

## Folders
- **Poster queue:** `finalVideos\ShortImages\` holds `<slug>.png` (poster), `<slug>.json` (spec) and `<slug>_scene.png` (scene without text). `--videos` takes the **oldest** posters first and **moves** them (with their JSON and scene) into the new short folder, so a poster is never used twice. Any finished 1080×1920 poster dropped into this folder is used too, even without a JSON (the file name becomes the slug).
- **Shorts:** the video goes to the upload queue as **`to-upload\shorts\<n>short.mp4`** (n counts up, never reused) with a `<n>short.info.json`, and its row in `uploadDataTracking.xlsx` gets the **File Path** and **Status `ready-for-review`**. The poster, spec and scene stay in `finalVideos\Shorts\Short<N>_<slug>\` (N never reused; counts `finalVideos\Shorts` and `archive\Shorts`). The user reviews it and sets the status to `ready-to-upload`. Never set that yourself. If the output says the sheet wasn't updated (Excel open), ask the user to close Excel and run `python _tools/uploadDataTracking.py sync`.
- **Default shorts music:** `_library\shortsMusic\`. A file named `default.*` (e.g. `default.mp3`) is always used; otherwise a random track from that folder; if it is empty, a random song from `_library\songs`. `--song` overrides (looked up in shortsMusic, then songs, then as a path).

## Pipeline
1. **Spec** (`generate.py`, OpenRouter text): quote, highlight, warrior, environment, palette, atmosphere, weather, time_of_day, art_style, pose, camera, text_position (top/bottom), scene_prompt (45–65 words for the image model), text_color, accent_color, scrim. The last ~12 posters (queue, shorts, archive) plus the rest of the batch are sent as "avoid", so each poster differs substantially.
2. **Poster: LOCAL by default** (`local_poster.py` in the venv `C:\Users\joker\localimage\.venv`): Juggernaut XL v9 paints the 768×1344 scene from `scene_prompt` (one model load per batch), which is cover-scaled to 1080×1920. The quote is composited in **Palatino Linotype Bold** (always; mixed case, centred), highlight in the accent colour, with a soft shadow, a palette-tinted shade behind it and a thin accent rule with a diamond. The text goes in the **outer third** (top: y 190–570, or bottom: y 1170–1560) inside the Shorts safe zone (x 80–920), on whichever of the two has less detail (the spec's `text_position` wins unless the other is clearly calmer). `text_band`/`text_y` are saved in the JSON.
   **LOCAL GPU ONLY for now (user decision, 2026-11-28):** don't use `--cloud`, and don't offer it as a fallback when local generation fails. Report the failure instead. Only use cloud again if the user explicitly lifts this.
   **Cloud** (`--cloud`, currently not used): `image_prompt` goes to the OpenRouter image model, which draws the lettering itself (read the poster and check the spelling). Default model: `google/gemini-3.1-flash-image`. For the "ChatGPT" model use `--image-model openai/gpt-5.4-image-2`: tested 2026-11-28 at **$0.133 per poster** (≈3,800 image tokens), 720×1280 output (upscaled to 1080×1920), clean exact lettering. The billed cost is saved in the spec JSON as `image_cost_usd` (`image_usage` has the token details); report it.
3. **Video:** ffmpeg, 55 s 1080×1920 H.264 30 fps, slow 1.0→1.06 push-in, 1.5 s fades, music faded in and out.

## Inspect before reporting
A new scene whose calmer third still has detail above 0.8× the image median (the warrior fills the frame) is automatically repainted with a new seed, up to 2 times. If none passes, the calmest attempt is kept with `"needs_review": true` in its JSON (`text_band_detail` holds the score). Check those posters first.
Read each poster PNG. Check: one warrior, no distorted anatomy/hands/weapons, **text not covering the warrior's face or body**, quote readable, no gore. If bad, re-do that poster:
```powershell
C:\Users\joker\localimage\.venv\Scripts\python.exe .claude/skills/short-create/scripts/local_poster.py --spec <folder>\<slug>.json --out <folder> --seed 123
```
To move only the text over the same scene: set `"text_y"` (top of the text block, px) in the JSON, then add `--scene <folder>\<slug>_scene.png` (no repaint). Delete `text_y` to let it place the text again.
Report: posters/videos made (paths), the song used, engine (local + seeds, or the OpenRouter model) and anything off. If local generation fails (venv missing, out of GPU memory), say so and stop. Local GPU only for now: don't offer or use `--cloud`. Don't claim content came from OpenRouter unless the call succeeded.

## Creative rules (enforced in generate.py's prompt)
- **Warrior** always the central subject, exactly one person; emotional depth, determination, solitude, purpose. Vary culture freely: samurai, ronin, viking, spartan, mongol, medieval knight, celtic, persian, african (zulu, maasai), warrior monk, aztec, fantasy guardian…
- Vary environment (forest, tundra, desert, abandoned temple, jungle, stormy coast, volcanic field, ruins, mystical realm…), palette, atmosphere, weather, time of day, art style (cinematic realism, oil painting, ink wash, epic fantasy, stylised illustration, anime-inspired, silhouette art), pose and camera.
- **Avoid** warriors on cliffs, overlooking mountains or facing sunsets; graphic violence or gore.
- **Quote:** original, 6–12 words (max 15), perseverance, courage, self-mastery, wisdom, patience, purpose or growth; no clichés, no author attribution. Never invent or falsely attribute quotations to real people. `highlight` is 1–3 consecutive words from the quote.
- No watermarks, logos, UI, extra text.

To publish, use the **upload-short** skill (`upload.py upload next-short`): it uploads the first short the user marked `ready-to-upload`, logs it `Done` and moves it with its poster folder to `archive\Shorts\`.
