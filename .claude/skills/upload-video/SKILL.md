---
name: upload-video
description: Uploads the next reviewed ZenWarriorSounds music video to YouTube - reads uploadDataTracking.xlsx for a row with Format youtube or 1 hour and Status ready-to-upload, uploads that File Path (to-upload\videos\<n>video.mp4); if none is ready, creates a new video instead (video-create), which waits as ready-for-review. Use when the user says "upload-video", "upload the next video" or "upload a video".
---

# upload-video

Run from the project root `Y:\13_YoutubeChannels\ZenWarriorSounds`.

Only the user approves, on the review page (`reviewVideos.bat`, http://127.0.0.1:8790) or in Excel. Never click Approve there or call `set_status` yourself.

1. **Check the tracker** (`uploadDataTracking.xlsx`):
   ```powershell
   python .claude/skills/youtube-upload/scripts/upload.py upload next-video --dry-run
   ```
   It takes the lowest-numbered row whose **Format is `youtube` or `1 hour`** and whose **Status is `ready-to-upload`** (only the user sets that status; never set it yourself), and uses its **File Path**.
2. **A video is ready** (exit code 0): show the user the file, title, privacy and description from the dry run, then upload with the **youtube-upload** skill rules (private by default; get a yes for public or scheduled; `run_in_background` for 1-hour files over ~500 MB):
   ```powershell
   python .claude/skills/youtube-upload/scripts/upload.py upload next-video [--privacy ...] [--publish-at ...]
   ```
   It archives the file to `archive\Videos\Video<N>\` and sets the row to `Done`. Report the youtu.be link.
3. **None is ready** (prints `NONE_READY`, exit code 3): create a new video instead with the **video-create** skill (needs songs + an image in `dropOff\`; ask the user for anything missing, e.g. length: 1 hour = `-Loop`). The builder moves it to `to-upload\videos\<n>video.mp4` and logs it as `ready-for-review`. **Do not upload it**: tell the user it's waiting for their review, and that once they set it to `ready-to-upload`, the next upload-video run uploads it.

Instagram cuts (Format `instagram`) are queued too but are never picked by upload-video.
