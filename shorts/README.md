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
song), `-Duration`, `-Title`, `-Font`, `-Fast` (ultrafast preview).

Scope options (with `-Scope`):
- `-ScopeColor #RRGGBB` — line/ring color (default `#A55200` burnt orange)
- `-ScopeFade #RRGGBB` — trail color (default `#050A0F` near-black)
- `-ScopeZoom <n>` — pattern zoom (default 5)
- `-ScopeMode polar|lissajous|lissajous_xy` (default polar)
- `-ScopeDot` — draw dots instead of lines
- `-ScopeNoMirror` — disable the mirrored look

Example: `-Scope -ScopeColor "#4FC3F7" -ScopeZoom 3 -ScopeDot`

**Fonts:** drop any `.ttf` into `_library\fonts\` — the script uses the first one
alphabetically, or pick one with `-Font EagleLake-Regular.ttf`. Falls back to
Segoe UI Light if the folder is empty.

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
