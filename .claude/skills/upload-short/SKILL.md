---
name: upload-short
description: Uploads the next reviewed Warrior's Path short to YouTube - reads uploadDataTracking.xlsx for a row with Format short and Status ready-to-upload, uploads that File Path (to-upload\shorts\<n>short.mp4); if none is ready, creates a new short instead (short-create), which waits as ready-for-review. Use when the user says "upload-short", "upload the next short" or "upload a short".
---

# upload-short

Run from the project root `Y:\13_YoutubeChannels\ZenWarriorSounds`.

Only the user approves, on the review page (`reviewVideos.bat`, http://127.0.0.1:8790) or in Excel. Never click Approve there or call `set_status` yourself.

1. **Check the tracker** (`uploadDataTracking.xlsx`):
   ```powershell
   python .claude/skills/youtube-upload/scripts/upload.py upload next-short --dry-run
   ```
   It takes the lowest-numbered row whose **Format is `short`** and whose **Status is `ready-to-upload`** (only the user sets that status; never set it yourself), and uses its **File Path**.
2. **A short is ready** (exit code 0): show the user the file, title (the quote + `#Shorts`), privacy and description, then upload with the **youtube-upload** skill rules (private by default; get a yes for public or scheduled unless a scheduled task's prompt says it's pre-approved):
   ```powershell
   python .claude/skills/youtube-upload/scripts/upload.py upload next-short [--privacy ...] [--publish-at ...]
   ```
   It archives the short (mp4 + its poster folder) to `archive\Shorts\Short<N>_<slug>\` and sets the row to `Done`. Report the youtu.be link.
3. **None is ready** (prints `NONE_READY`, exit code 3): create a new short instead with the **short-create** skill (`make_short.py`, or `--videos 1` to use a queued poster first). It lands in `to-upload\shorts\<n>short.mp4` as `ready-for-review`. **Do not upload it**: tell the user it's waiting for their review, and that once they set it to `ready-to-upload`, the next upload-short run uploads it.
