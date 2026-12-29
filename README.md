# ZenWarriorSounds

YouTube channel workflow. Each step is a Claude Code skill in `.claude/skills/`. Ask Claude in plain words ("make a song", "new zen music video", "make 10 shorts", "upload-short") or type the skill name.

| Skill | Makes | Output |
|---|---|---|
| `song-create` | a song, via the YuE2 Studio MCP server | YuE2 library → `.mp3` in `dropOff\` |
| `song-create-nolyrics` | an instrumental song, via YuE2 Studio | YuE2 library → `.mp3` in `dropOff\` |
| `song-create-complex` | a song with your chords, melody and lyrics, via YuE2 Studio | YuE2 library → `.mp3` in `dropOff\` |
| `video-create` | a music video (1920x1080, or a 45 s 1080x1920 Instagram cut) | `to-upload\videos\<n>video.mp4` (ready-for-review) |
| `short-create` | Warrior's Path shorts (55 s, 1080x1920), one or in bulk | `to-upload\shorts\<n>short.mp4` (ready-for-review) |
| `upload-video` / `upload-short` | uploads the next row you marked `ready-to-upload`; if none, creates a new one | YouTube, then `archive\…` |
| `youtube-upload` | the uploader behind them (dry run, privacy, schedule, playlist) | `archive\Videos\…`, `archive\Shorts\…` |

**Review loop:** a skill creates a video/short → it lands in `to-upload\` with tracker status `ready-for-review` → **you** watch it on the review page and click **Approve** (or set the status to `ready-to-upload` in `uploadDataTracking.xlsx`) → `upload-video` / `upload-short` uploads it and sets `Done`.

**Making one yourself on the review page** (`reviewVideos.bat`): drop files anywhere on the page, then click Generate. One is made at a time, and it moves from Making to To review with its tracker row filled in.
- **Short** (55 s): one still picture, plus one song if you like. Without a song it uses `_library\shortsMusic\`; a song shorter than 55 s repeats.
- **Long video:** one picture, GIF or MP4 (looped, its own sound is dropped) plus one or more songs, played in name order. 1 hour by default, or the length of the music.
- Uploads wait in `webUploads\<id>\`, never in `dropOff\`, and are removed once the video is made. Keep the review window open while something is being made.

## Review page on the home network (Docker)

`docker/` runs the review page as a container on `0.0.0.0:8790`, so any device on your network can open `http://<machine's IP>:8790`. It asks for the password in `docker/.env` (any user name). Run it on the NAS that holds this folder:

```
cd /mnt/user/cyber/13_YoutubeChannels/ZenWarriorSounds/docker
docker compose up -d --build
```

- Check `PROJECT_PATH` in `docker/.env` first: the folder's real path on that machine. If it is wrong, the container stops and `docker logs zenwarrior-review` says why.
- **On a PC instead:** Docker can't see mapped drives like `Y:`. Fill in `NAS_USER` and `NAS_PASSWORD`, then `docker compose -f compose.yaml -f compose.pc.yaml up -d --build`.
- Use either the container or `reviewVideos.bat`, not both; the second one refuses to start.
- The container only runs the page and its builders. Uploading to YouTube stays with the scheduled tasks on the PC.
- The scripts come from this folder, so after changing one, run `docker compose restart`.
- Home network only: the connection isn't encrypted, so don't forward the port to the internet.

## YuE2 Studio (making the songs)

The music is made locally by **YuE2 Studio**, a desktop app on this PC that runs the song models on the graphics card (YuE2 by default; ACE-Step, MiniMax or Stable Audio when you name them). Claude drives it through the studio's **MCP server**, so everything Claude does shows up in the studio window and in its Activity journal.

- **Connection:** MCP server `yue2-studio`, type `http`, at `http://127.0.0.1:8791/mcp`, registered for this project in your user Claude config (`%USERPROFILE%\.claude.json`). YuE2 Studio must be **running** for the song skills to work. If they can't reach it, start the studio, then reconnect the server in Claude.
- **How a song becomes an `.mp3`** (what the `song-create*` skills do with the MCP tools):
  1. `studio_status`: check the studio is up and the GPU is free (it runs one heavy job at a time; no songs while a LoRA trains).
  2. `writing_guide` / `writing_examples`: style and lyrics rules. The no-lyrics skill uses a fixed section-tag template so nothing is sung.
  3. `song_create`: title, style, lyrics, length → returns a job id.
  4. `studio_wait`: wait for the render (roughly 4 min for a 75 s song, 13 min for a 190 s song). The song lands in the YuE2 library.
  5. `song_export`: `format: "mp3"`, `mp3_kbps: 320`, folder `…\ZenWarriorSounds\dropOff`, then `song_export_get` until done.
- The `.mp3` in `dropOff\` is the hand-off to `video-create`. For shorts, copy the songs you like into `_library\songs\` (short-create picks one at random).

```mermaid
flowchart LR
    C["Claude<br/>song-create / -nolyrics / -complex"] -->|MCP over http<br/>127.0.0.1:8791/mcp| M["yue2-studio<br/>MCP server"]
    M --> Y2["YuE2 Studio app<br/>(GPU: YuE2 / ACE-Step / MiniMax / Stable Audio)"]
    Y2 -->|song_create → studio_wait| LIB[(YuE2 library)]
    LIB -->|song_export mp3 320 kbps| D[(dropOff/*.mp3)]
    D --> V[video-create]
    D -.->|manual copy| L[(_library/songs)] --> S[short-create]
```

## Folders

```
dropOff/                          songs + one background image for the next music video
to-upload/videos/<n>video.mp4     music videos waiting for review/upload (+ <n>video.info.json)
to-upload/shorts/<n>short.mp4     shorts waiting for review/upload (+ <n>short.info.json)
finalVideos/ShortImages/          queue of finished posters for bulk shorts (make_short.py --videos N)
finalVideos/Shorts/Short<N>_<slug>/  a queued short's poster png, spec json and scene
finalVideos/Videos/Video<N>/      transit only: run.ps1 copies here, then queues the mp4 to to-upload/videos
archive/Videos/Video<N>/          dropOff inputs of each video + its mp4 once uploaded
archive/Videos/Video<N>/project/  that video's build workspace, moved here once uploaded (no duplicate final mp4)
archive/Shorts/Short<N>_<slug>/   uploaded shorts (mp4 + poster folder)
archive/_old/                     pre-pipeline projects (video1, video2)
video<N>/                         build workspace while a music video is in progress (songs, work, final, manifest.txt)
_library/                         shared songs, shortsMusic (default.* = shorts music), backgrounds, overlays
reviewVideos.bat                  opens the review board (http://127.0.0.1:8790): To review, Approved, Failed, Uploaded; drag or click Approve, undo; make shorts and videos from dropped files (code: _tools/reviewUI/)
docker/                           the review page as a container for the home network
webUploads/<id>/                  files dropped on the review page while their video is being made
uploadDataTracking.xlsx           one row per video/short: ready-for-review -> (you) ready-to-upload -> Done / Failed
```

Rule of thumb: **`to-upload\` = waiting for your review or for upload, `archive\` = done.** `<n>video` / `<n>short` numbers (and Video<N> / Short<N>) are never reused.

## All skills at a glance

```mermaid
flowchart LR
    subgraph Songs
        S1[song-create]
        S2[song-create-nolyrics]
        S3[song-create-complex]
    end
    S1 & S2 & S3 <-->|MCP| YS["YuE2 Studio<br/>(yue2-studio MCP)"]
    YS -->|song_export .mp3| D[(dropOff)]
    S1 & S2 & S3 -.->|manual copy| L[(_library/songs)]
    D --> V[video-create]
    L --> SC[short-create]
    V --> TV[(to-upload/videos)]
    SC --> TS[(to-upload/shorts)]
    V -.->|ready-for-review| X[(uploadDataTracking.xlsx)]
    SC -.->|ready-for-review| X
    ME([you]) -.->|ready-to-upload| X
    X --> U[upload-video / upload-short]
    TV & TS --> U
    U --> YT((YouTube))
    U --> AR[(archive/Videos + archive/Shorts)]
    U -.->|Done| X
```

## Music video: create and upload

1. **Song(s):** `song-create`, `song-create-nolyrics` or `song-create-complex` make the song in YuE2 Studio over its MCP server and export it as a 320 kbps `.mp3` to `dropOff\` (see [YuE2 Studio](#yue2-studio-making-the-songs)). You can also drop your own mp3/wav files there.
2. **Background image:** put one image in `dropOff\`. Its file name becomes the video title. `video-create` can generate one with OpenRouter (`generate_bg.py`, asks first) or reuse one from `_library\backgrounds\`.
3. **Build:** `video-create` picks the next `Video<N>`, builds it in `video<N>\`, moves the mp4 to `to-upload\videos\<n>video.mp4`, moves the dropOff files to `archive\Videos\Video<N>\` and logs the video as `ready-for-review` with its File Path.
4. **Review:** you watch it and set its Status to `ready-to-upload` in `uploadDataTracking.xlsx`.
5. **Upload:** `upload-video` picks the first `ready-to-upload` row with Format `youtube` or `1 hour`, does a dry run (title from the original build name, privacy, description), then uploads (private by default). It moves the mp4 + sidecars to `archive\Videos\Video<N>\` and sets the row to `Done` with the link. If nothing is ready, it makes a new video instead (which then waits for your review).

```mermaid
flowchart TD
    A["song-create / song-create-nolyrics / song-create-complex"] -->|yue2-studio MCP| YS["YuE2 Studio<br/>song_create → studio_wait"]
    YS -->|song_export .mp3| B[(dropOff)]
    I["background image<br/>(generate_bg.py or _library/backgrounds)"] --> B
    B --> C["video-create<br/>run.ps1 → buildVideo.ps1"]
    C --> D["to-upload/videos/&lt;n&gt;video.mp4"]
    C --> E["archive/Videos/VideoN/<br/>(dropOff inputs)"]
    C -.-> X[(uploadDataTracking.xlsx<br/>ready-for-review)]
    ME([you]) -.->|ready-to-upload| X
    X --> F["upload-video<br/>upload next-video --dry-run → upload next-video"]
    D --> F
    F --> Y((YouTube))
    F -->|mp4 + .youtube.json| E
    F --> X2[(uploadDataTracking.xlsx<br/>Done / Failed)]
```

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .claude/skills/video-create/scripts/run.ps1
```
```powershell
python .claude/skills/youtube-upload/scripts/upload.py upload next-video --dry-run
```

Builder modes (`video-create` options, or `buildVideo.ps1 video<N>` to rebuild an existing project):

| Option | Result |
|---|---|
| *(none)* | all songs at natural length (or `target_duration` from manifest.txt) |
| `-Minutes 5` | capped at 5 minutes, audio fades out |
| `-Loop` | songs repeated in order to 1 hour (file gets a `1_hour_` prefix) |
| `-Instagram` | 45 s 1080x1920 cut from the first song |
| `-Fast` | quick low-quality draft |

## Short: create and upload

1. **Quote (optional):** OpenRouter writes an original quote and a fresh warrior concept for every poster (any culture, setting, palette and art style). You can pass your own `--quote` and `--theme`. Quotes are never credited to Lao Tzu or anyone else.
2. **Create:** `short-create` runs `make_short.py` (one short, `--images N` posters into `finalVideos\ShortImages\`, or `--videos N` shorts from those posters):
   - `generate.py`: OpenRouter writes the poster spec and the scene prompt.
   - **Local by default:** Juggernaut XL v9 paints the scene on this PC's GPU (~2 min, free; re-rolled automatically if the warrior fills the frame) and `local_poster.py` composites the exact quote in Palatino in the calmer top or bottom third. With `--cloud`, the OpenRouter image model draws the whole poster (paid).
   - ffmpeg renders a 55 s 1080x1920 video with a slow push-in and the default shorts music (`_library\shortsMusic\default.*`, else random).
   - The mp4 goes to `to-upload\shorts\<n>short.mp4` (`ready-for-review`). The poster, spec and scene stay in `finalVideos\Shorts\Short<N>_<slug>\`.
3. **Review:** watch it; set its Status to `ready-to-upload` in `uploadDataTracking.xlsx`.
4. **Upload:** `upload-short` picks the first `ready-to-upload` row with Format `short`, uses the quote + `#Shorts` as the title and `description_short.txt` as the description, then moves the mp4 and its poster folder to `archive\Shorts\` and sets the row to `Done`. If nothing is ready, it makes a new short instead (which then waits for your review).

```mermaid
flowchart TD
    Q["quote + theme (optional)"] --> SC["short-create<br/>make_short.py"]
    SC --> G["generate.py<br/>OpenRouter text → spec + scene prompt"]
    G --> P["local_poster.py (default)<br/>Juggernaut XL on GPU + Palatino quote"]
    G -.->|--cloud| PC["OpenRouter image model"]
    PC --> R
    P --> R["ffmpeg<br/>55 s 1080x1920 + shorts music"]
    R --> TS["to-upload/shorts/&lt;n&gt;short.mp4"]
    SC -.-> X[(uploadDataTracking.xlsx<br/>ready-for-review)]
    ME([you]) -.->|ready-to-upload| X
    X --> U["upload-short<br/>upload next-short --dry-run → upload next-short"]
    TS --> U
    U --> Y((YouTube Shorts))
    U -->|mp4 + poster folder| AR["archive/Shorts/ShortN_slug/"]
    U --> X2[(uploadDataTracking.xlsx<br/>Done / Failed)]
```

```powershell
python .claude/skills/short-create/scripts/make_short.py --videos 10
```
```powershell
python .claude/skills/youtube-upload/scripts/upload.py upload next-short --dry-run
```

## Setup

- **OpenRouter key:** User environment variable `apiZenWarriorOpenRouter` (short-create's spec text, plus images only with `--cloud`).
- **Local image model (default for all images):** venv `C:\Users\joker\localimage\.venv` (diffusers; reuses the system CUDA torch, so never let pip install torch into it) with `RunDiffusion/Juggernaut-XL-v9` (~6.5 GB, CreativeML OpenRAIL-M) in the Hugging Face cache. Shared engine: `_tools\local_image.py`. To rebuild the venv:
  ```powershell
  uv venv --python C:\Python312\python.exe --system-site-packages C:\Users\joker\localimage\.venv
  ```
  ```powershell
  uv pip install --python C:\Users\joker\localimage\.venv\Scripts\python.exe diffusers peft safetensors; uv pip uninstall --python C:\Users\joker\localimage\.venv\Scripts\python.exe torch
  ```
- **YouTube:** OAuth files in `%USERPROFILE%\.zenwarrior\youtube\` (never in this folder). Check with `upload.py whoami`. See the youtube-upload skill for re-authorizing.
- **YuE2 Studio:** the app must be running, with its MCP server `yue2-studio` at `http://127.0.0.1:8791/mcp` (http). It's already registered for this project; to add it on another machine run `claude mcp add --transport http yue2-studio http://127.0.0.1:8791/mcp` from this folder.
- **Tools:** Python 3.12 with `openpyxl`, `google-api-python-client`, `google-auth-oauthlib`; ffmpeg/ffprobe on PATH.
- **Tracking sheet:** close `uploadDataTracking.xlsx` in Excel before creating or uploading (you can edit Status in Excel any time in between, then save and close). If a row was missed, run `python _tools/uploadDataTracking.py sync`; it queues anything left in `finalVideos\` and keeps every Status.
