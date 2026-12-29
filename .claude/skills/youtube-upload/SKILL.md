---
name: youtube-upload
description: Uploads ZenWarriorSounds music videos and Warrior's Path shorts to the YouTube channel via the YouTube Data API (title, description, tags, privacy, schedule, playlist, thumbnail). Normal flow - the tracker uploadDataTracking.xlsx picks the file - the first row with Status ready-to-upload (set by the user) whose Format is youtube / 1 hour (videos) or short (shorts), from to-upload\videos\<n>video.mp4 or to-upload\shorts\<n>short.mp4; then it is archived and logged Done. Use when the user asks to upload, publish, post, or schedule a video or short to YouTube ("upload-video", "upload-short", "upload the next short").
---

# ZenWarriorSounds - YouTube Upload Skill

Script: `.claude/skills/youtube-upload/scripts/upload.py` (run from the project root `Y:\13_YoutubeChannels\ZenWarriorSounds`).
Credentials are in `%USERPROFILE%\.zenwarrior\youtube\` (`client_secret.json`, `token.json`); **never** copy them into the repo.

## The review queue (how files get here)

| Step | Who | What |
|---|---|---|
| 1. Create | video-create / short-create | the mp4 is moved to `to-upload\videos\<n>video.mp4` or `to-upload\shorts\<n>short.mp4` (n counts up per kind, never reused) and its tracker row gets **File Path** and **Status `ready-for-review`** |
| 2. Review | **the user** | watches it and changes Status to **`ready-to-upload`** in `uploadDataTracking.xlsx` (drop-down in the Status column). Never set this yourself. |
| 3. Upload | this skill | `upload next-video` / `upload next-short` uploads the lowest-numbered ready row of the right Format, archives it and sets Status `Done` |

Next to each queued mp4 is `<n>video.info.json` / `<n>short.info.json` (original build name, which becomes the YouTube title for videos; the Video/Short number; the short's poster folder). Leave them there.

## Commands

```bash
python .claude/skills/youtube-upload/scripts/upload.py whoami                        # check auth + channel
python .claude/skills/youtube-upload/scripts/upload.py upload next-video --dry-run   # first ready-to-upload youtube / 1 hour row
python .claude/skills/youtube-upload/scripts/upload.py upload next-short --dry-run   # first ready-to-upload short row
python .claude/skills/youtube-upload/scripts/upload.py upload ready-videos|ready-shorts [options]   # every ready row of that kind
python .claude/skills/youtube-upload/scripts/upload.py upload "to-upload/shorts/3short.mp4" [options]   # a specific file
python _tools/uploadDataTracking.py ready video|short                                # just list what is ready
```
**Nothing ready:** `next-video` / `next-short` print `NONE_READY: ...` and exit with **code 3**. Then follow the upload-video / upload-short flow: create a new one (video-create / short-create). It lands as `ready-for-review`, so it is **not** uploaded in the same run; tell the user it is waiting for their review.

Legacy targets still work for files outside the queue: `latest`, `VideoN`, `shorts`, `short-latest`, a folder path.

| Request | Options |
|---|---|
| default / "upload it" | *(none)* - **private** (from config) |
| "unlisted" / "public" | `--privacy unlisted` / `--privacy public` |
| "schedule for tomorrow 6pm" | `--publish-at 2026-11-21T18:00:00Z` (convert the user's local time to UTC; forces private until then) |
| "add to playlist X" | `--playlist "X"` (created if missing) |
| custom title | `--title "..."` (max 100 chars) |
| thumbnail | `--thumbnail path.jpg` (≤2 MB; channel must be phone-verified) |
| re-upload | `--force` |
| don't move it to archive\ | `--no-archive` |

Portrait videos ≤3 min are uploaded as Shorts (`#Shorts` added).

## After a successful upload (automatic)

| | moves to |
|---|---|
| `to-upload\videos\<n>video.mp4` (+ `.info.json`, `.youtube.json`) | `archive\Videos\Video<N>\` (next to that video's dropOff inputs) |
| `to-upload\shorts\<n>short.mp4` (+ sidecars) | `archive\Shorts\Short<N>_<slug>\`, together with the short's poster folder from `finalVideos\Shorts\` |

The tracker row becomes `Done` / `Success` with the link, title, privacy and tags, and its File Path points to the archive. A failed upload sets `Failed` + the error. If the output prints a move WARNING (file open in a player), close it, move the files by hand, then run `python _tools/uploadDataTracking.py sync`.

## Titles and descriptions (automatic)

- **Video**: from the original build name in the `.info.json` (e.g. `Twilight_Celtic_Valley_Musical_Journey_26112026_youtube_5m.mp4`): date/format suffix stripped, `_` → spaces, title-cased, plus ` | Relaxing Zen Meditation Music | Zen Warrior Sounds` (or ` | 1 Hour Meditation Music | ...` for ≥55 min). Description: `config/description.txt` (`{title}`, `{duration_text}`).
- **Short**: the quote from the short's spec JSON + ` #Shorts` (trimmed to 100 chars on a word boundary). Description: `config/description_short.txt` (`{quote}`, `{theme}`). Never attribute the quote to Lao Tzu or anyone else.
- **Tags**: `tags.txt` at the project root, trimmed to YouTube's 500-char limit.
- **Defaults** (`config/defaults.json`): category 10 (Music), not made for kids, `containsSyntheticMedia: true` (AI-generated music disclosure), language `en`, optional default `playlist`.

## Steps

1. Run `whoami`. If it says "Not authorized" or refresh failed, re-authorize with the **copy-paste flow** (the local-listener `auth` command did not receive the browser callback on this machine):
   - `upload.py auth-url` → give the user the printed link. They sign in with the channel account, and the browser ends on a "This site can't be reached" page at `http://localhost:9987/?state=…&code=…` (expected).
   - The user pastes that full URL → `upload.py auth-finish "<url>"` (quote it). It saves the token and prints the channel.
   - The OAuth client is a **Web application** client with redirect URI `http://localhost:9987/`, and the channel account is a Test user. Never connect to port 9987 yourself while a sign-in is pending.
2. Always run `--dry-run` first and show the user the file, title, privacy and description. Publishing is outward-facing: get a yes before uploading anything **public** or **scheduled** (unless a scheduled task's prompt says the owner pre-approved it). Private uploads after a dry run the user has seen are fine.
3. Upload. Use `run_in_background` for files over ~500 MB (1-hour videos are 1 GB+); otherwise a 600000 ms timeout.
4. Report the `https://youtu.be/<id>` link and the Studio edit link. The `.youtube.json` record prevents duplicate uploads.
5. **Tracker**: check the output for `Tracking sheet updated`. If it prints `WARNING: tracking sheet not updated` (usually Excel has the file open), ask the user to close Excel, then run `python _tools/uploadDataTracking.py sync` (it rebuilds rows from `to-upload\` + `archive\` and keeps every Status, including the user's `ready-to-upload`). A failure is only recorded by the live hook, so after a failed upload with the warning, run `python _tools/uploadDataTracking.py failed "<mp4>" --error "<reason>"`.

## Troubleshooting

- **Video locked as private / "unverified app"**: Google locks API uploads from unaudited projects to private. Fix = submit the YouTube API audit form (https://support.google.com/youtube/contact/yt_api_form) or publish manually in Studio.
- **Re-auth every 7 days**: the OAuth consent screen is in "Testing" mode. Set it to "In production" in Google Cloud Console → Google Auth Platform → Audience.
- **quotaExceeded**: default quota is 10,000 units/day; one upload ≈ 1,600 units (~6 uploads/day). Wait until midnight Pacific time.
- **access_denied / 403 on sign-in**: add the channel's Google account as a Test user under Audience.
- **"ready-to-upload but its file is missing"**: the row's File Path no longer exists (moved by hand). Fix the path in the sheet or run `sync`.
