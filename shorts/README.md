# shorts/

This folder holds everything for your YouTube Shorts.

| Path | Purpose |
| --- | --- |
| `quotes.txt` | One quote per line; `makeShort.ps1` uses the first non-comment line |
| `music\` | Drop your own royalty-free tracks here (used automatically) |
| `work\` | Scratch: wrapped quote file, ffmpeg logs, temp bat |
| `final\` | Finished shorts: `short_<title>_<date>_youtube.mp4` |

## Make a short

```
_tools\makeShort.ps1 -Background bg_zen_1.jpg -Music "video1\songs\song (1).mp3" -Duration 45
```

Options: `-QuoteFile`, `-Background`, `-Music`, `-MusicStart` (seconds into the
song), `-Duration`, `-Title`, `-Font`, `-Scope` (audio-reactive polar
vectorscope overlay), `-Fast` (ultrafast preview).

Defaults: background = first image in `_library\backgrounds`, music = first mp3
in `shorts\music\` (then `_library\songs\`), quote = first line of `quotes.txt`,
font = Segoe UI Light, duration 45s.

## Style (single quote, minimal zen)

- Slow Ken Burns zoom on the background
- Quote fades in softly, holds, fades out (auto-wrapped to ~28 chars/line)
- Mild cinematic grade + vignette
- Music ducked to 25% volume with fade in/out

⚠️ For published shorts use your own generated/royalty-free tracks
(`shorts\music\` or your Suno songs) - the commercial songs in
`_library\songs\` are not cleared for YouTube.
