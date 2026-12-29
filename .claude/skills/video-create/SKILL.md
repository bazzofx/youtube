---
name: video-create
description: ZenWarriorSounds music video production - builds a YouTube (1920x1080) or Instagram (1080x1920, 45 s) music video from the songs and background image in dropOff\ into finalVideos\Videos\VideoN. Use when the user asks for a new youtube/zen/music video, an Instagram cut of a music video, or a video of N minutes / 1 hour. For a Warrior's Path quote short use short-create instead.
---

# ZenWarriorSounds - Video Production Skill

## How to run (one command does everything)

From the project root `Y:\13_YoutubeChannels\ZenWarriorSounds`:

```bash
powershell -NoProfile -ExecutionPolicy Bypass -File .claude/skills/video-create/scripts/run.ps1 [options]
```

Map the user's request to options:

| Request | Options |
|---|---|
| "new youtube music video" / "new zen music video" | *(none)* - all songs, natural length |
| "... 5 minutes" / "... 10 minutes" | `-Minutes 5` - capped, audio fades out at the end |
| "... 1 hour" / "long version" | `-Loop` - songs repeated in order to 60 min |
| "new zen music instagram video" / short / reel | `-Instagram` - 45 s portrait, first song |
| quick draft / test | add `-Fast` |
| "no crossfade" / hard cuts | `-Crossfade 0` (default is 3 s between songs) |

Run with a long timeout (up to 600000 ms). Long renders (`-Loop`) should use `run_in_background`.

## Before running - check

1. `ls dropOff` - there must be at least one audio file (mp3/wav/m4a/aac/ogg/flac/wma). If it is empty, stop and ask the user to drop songs in; the script exits without creating a project.
2. **There must be a background image in dropOff.** The video title (and the YouTube title) comes from the image filename. Without an image the script falls back to `bg1.png` and titles the video `video<N>`, which gives a bad YouTube title. If there is no image, do one of these:
   - **Generate one - LOCALLY by default** (free, on this PC's GPU; agree on the title with the user):
     ```bash
     python .claude/skills/video-create/scripts/generate_bg.py --title "Moonlit Samurai Meditation" --prompt "a samurai meditating by a moonlit stream" --dry-run
     python .claude/skills/video-create/scripts/generate_bg.py --title "Moonlit Samurai Meditation" --prompt "a samurai meditating by a moonlit stream"
     ```
     The default engine is the open-source model **Juggernaut XL v9** (SDXL) through `_tools\local_image.py`, run in the venv `C:\Users\joker\localimage\.venv`: 1344×768 (16:9) or 768×1344 (9:16), ~2 min on the GTX 1070, random seed (`--seed` to reproduce/vary); Ollama models are unloaded first to free VRAM. Look at the image before building; if it's off, re-run with another `--seed`.
     **LOCAL GPU ONLY for now (user decision, 2026-11-28):** don't use `--cloud`, and don't offer it as a fallback when local generation fails. Report the failure instead, until the user explicitly lifts this.
     **Cloud (currently not used):** when the user asks for cloud, OpenRouter, Gemini, or "not on the local GPU/CPU", add `--cloud` (alias `--openrouter`). That is a paid request, so get the user's yes first. The key comes from the env var `apiZenWarriorOpenRouter` (or `OPENROUTER_API_KEY`) or `%USERPROFILE%\.zenwarrior\openrouter\api_key.txt`; if neither exists, tell the user and stop. The cloud model is `google/gemini-2.5-flash-image` (`--model` changes it). If local generation fails, say so and offer `--cloud`; don't switch silently.
     The title should match the song's mood, about 3–8 words. The image is saved as `dropOff\<Title_With_Underscores>.png`. Add `--aspect 9:16` for an Instagram-only video. Always run it with `python`, never as `.\generate_bg.py` (on this PC `.py` opens with Python 2.7, which fails). The builder scales and crops any size to 1920x1080.
   - **Or reuse a library image**: copy one from `_library\backgrounds\` into dropOff, renamed to the title (e.g. `Bamboo_Rain_Meditation.png`).
   Never leave more than one image in dropOff, because only the first one is used.
   **A looping `.mp4`/`.mov`/`.webm` also works** when dropOff has no picture or GIF (its own sound is dropped). It is archived in `archive\Videos\Video<N>\background\`, because every mp4 directly in `Video<N>\` counts as a finished video.
   **Animated GIF backgrounds work:** the builder loops a `.gif` endlessly (`-stream_loop -1`; still images use `-loop 1`) at 30 fps. Warn the user if the GIF is small (e.g. under 1280 px wide): it is upscaled to 1920x1080 and will look soft.
3. Optionally sum song durations with `ffprobe -v error -show_entries format=duration -of csv=p=0 <file>`, and tell the user if a `-Minutes` cap will cut songs short, or if the songs are shorter than what they asked for (in that case suggest `-Loop` or adding a `target_duration` to the manifest).

## What the script does

1. **Picks the next video number.** It scans `video*` folders in the root, `finalVideos\Videos\`, `archive\Videos\` and `archive\_old\`, so numbers are never reused (video1/video2 live only in `archive\_old\`).
2. **Creates `video<N>\`** with `songs\ work\ final\` and `manifest.txt` copied from `_tools\manifest.template.txt`. It does this itself and does not call `Initialize.ps1`, which only scans the root and would pick a wrong number.
3. **Copies audio** from dropOff into `video<N>\songs\`.
4. **Copies the first image** from dropOff to `_library\backgrounds\bg<N>.<ext>`.
5. **Updates the manifest:** sets `title` to the image filename (sanitized, e.g. `Moonlit_Samurai_Meditation_by_the_Stream`), sets `background` and `background_instagram`, and sets `crossfade`.
6. **Runs `buildVideo.ps1 video<N>`** with the options. Output goes to `video<N>\final\`.
7. **Copies the MP4(s)** to `finalVideos\Videos\Video<N>\`.
8. **Moves everything** in dropOff to `archive\Videos\Video<N>\`, which clears dropOff. (After the upload, youtube-upload moves the mp4 there too.)

## After running - verify and report

- `ffprobe -v error -show_entries format=duration:stream=codec_name,width,height -of compact <mp4>`: confirm the resolution and duration.
- **Upload queue + tracker (automatic)**: run.ps1 calls `python _tools/uploadDataTracking.py created Video<N>`, which moves each mp4 to **`to-upload\videos\<n>video.mp4`** (n counts up, never reused; a `<n>video.info.json` keeps the original name for the YouTube title) and gives its row in `uploadDataTracking.xlsx` the **File Path** and **Status `ready-for-review`**, plus the music titles, image and background. Check the output for `Queued to-upload\videos\...`. If it warns that the sheet is open in Excel, ask the user to close Excel and run `python _tools/uploadDataTracking.py sync`. The user reviews the video and sets the status to `ready-to-upload`. Never set that yourself.
- Report the queued path (`to-upload\videos\<n>video.mp4`), the duration, and the size.
- Next step: once the user has reviewed it and set it to `ready-to-upload`, the **upload-video** skill uploads it.
- Tell the user the follow-ups: `_tools\mergeMP4 video<N> -Full | -Loop | -Instagram`.

## Output filenames

`<title>_<ddMMyyyy>_<youtube|instagram>[_<N>m].mp4`. A `-Minutes` cap adds `_<N>m`. A loop render is prefixed with `1_hour_`.

## Manifest options (video<N>\manifest.txt)

`title`, `background`, `background_instagram`, `overlay` (comma-separated, from `_library\overlays`), `crossfade` (s), `fade_out` (s, default 4, 0 = off; applies to any capped render), `target_duration` (s, loop to this length).

## Rebuilding an existing project

Don't re-run run.ps1 (it would make a new number). If the workspace was already archived (`archive\Videos\Video<N>\project\`), move it back to `video<N>\` in the project root first. Then call the builder directly:

```bash
powershell -NoProfile -ExecutionPolicy Bypass -File buildVideo.ps1 video<N> [-Minutes N] [-Full] [-Loop] [-Instagram] [-Fast]
```

Then copy the new MP4 to `finalVideos\Videos\Video<N>\` and queue it: `python _tools/uploadDataTracking.py created Video<N>` (it gets the next `to-upload\videos\<n>video.mp4` and status `ready-for-review`).

## Project structure

```
ZenWarriorSounds/
├── buildVideo.ps1          ← video builder
├── Initialize.ps1          ← manual project init (NOT used by the skill)
├── dropOff/                ← songs + background image go here
├── to-upload/videos/<n>video.mp4       ← built, waiting for review/upload (+ .info.json)
├── to-upload/shorts/<n>short.mp4       ← made by short-create, waiting for review/upload
├── finalVideos/Videos/Video<N>/        ← transit only (run.ps1 copies here, then queues to to-upload)
├── finalVideos/Shorts/Short<N>_<slug>/ ← a short's poster, spec and scene (until uploaded)
├── archive/Videos/Video<N>/            ← dropOff inputs + the mp4 once uploaded
├── archive/Shorts/Short<N>_<slug>/     ← uploaded shorts
├── archive/_old/video1, video2         ← pre-pipeline projects
├── _library/backgrounds|overlays|fonts|songs
├── video<N>/songs|work|final + manifest.txt
└── _tools/mergeMP4.bat, manifest.template.txt
```
