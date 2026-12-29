---
name: song-create
description: Makes a new song with the local YuE2 Studio MCP server (yue2-studio). Use when the user says "make a song", "make song", "create a track", or asks for new music, with or without details such as genre, mood, vocals, instruments, language, tempo, length, lyrics, instrumental, or a named engine (YuE2, ACE-Step, MiniMax, Stable Audio).
---

# Make a Song (YuE2 Studio MCP)

Always try the **yue2-studio** MCP server first. Every tool runs the same code as a studio button, and the user watches it happen in the studio window.

## 1. Load the tools

The yue2-studio tools are deferred. Load the core set with a single ToolSearch call:

```
select:mcp__yue2-studio__studio_status,mcp__yue2-studio__song_defaults,mcp__yue2-studio__song_create,mcp__yue2-studio__studio_wait,mcp__yue2-studio__song_job_get,mcp__yue2-studio__writing_guide,mcp__yue2-studio__writing_examples
```

If the user names another engine, add `mcp__yue2-studio__music_installed_package_list`, `mcp__yue2-studio__ace_music_profiles` and `mcp__yue2-studio__minimax_music_profiles` to the same call.

If the tools or the server can't be reached, tell the user that YuE2 Studio must be running and stop. Do not switch to some other generator without asking.

## 2. Check the studio

- Call `studio_status`. If a song job or a training run is already busy, tell the user: the GPU runs one heavy job at a time, so the new song will wait in the queue. While a LoRA is training, no song is made at all.
- Call `song_defaults` only when you need the engine, version or default values.

## 3. Write the request

Read `writing_guide` (topic `song`) and `writing_examples` (pass the user's idea as `brief`) before writing anything. Follow these rules:

- **style**: English, comma-separated descriptors, 12–50 words, **always in this order**:
  1. language first
  2. genre and era
  3. vocals (gender, timbre, delivery), or `instrumental`
  4. instruments and textures
  5. mood
  6. production quality
  7. the tempo last, as `N BPM`

  Example: `English, 2010s synth pop, bright female vocals, confident delivery, punchy drums, guitars, analog synth bass, shimmering pads, upbeat and defiant, polished radio mix, 118 BPM`

  If the user doesn't name a production quality, **always use `polished radio mix`**. Use descriptors only; never write instructions to the model.
- **lyrics**: sections tagged `[Verse 1]`, `[Chorus]`, `[Bridge]`, `[Outro]` and so on, each tag on its own line, with a blank line between sections. Put only words that are sung: no stage directions. Sing in the language of the user's request. For an instrumental, leave the lyrics empty.
- **Length**: about 2–3 sung words per second. Set `duration_seconds` to match the length the user asked for (30–360).
- **title**: 2–5 words. Add `fade_out` (about 3–5 s) for a soft ending.
- Keep every explicit user constraint: vocal gender, instrument, tempo, language, and anything the user excluded.

**When the user gives no details**, write for the ZenWarriorSounds channel: meditative zen ambient, soft vocal or instrumental, shakuhachi or bamboo flute, koto, warm pads, gentle hand drum, about 60–75 BPM, about 2–3 minutes.

**When the user supplies their own lyrics**, keep them word for word. Add section tags only if the lyrics have none.

## 4. Choose the engine (`music_source`)

- Leave `music_source` out for the default local YuE2 engine. Use YuE2 unless the user names an engine.
- For a named engine, look up what is installed (`music_installed_package_list`, `ace_music_profiles`, `minimax_music_profiles`) and pass the matching `music_source`. Never guess a model id.
- **OpenRouter** sends a paid request. Use it only when the user explicitly asks for it, and confirm first.
- A LoRA named by the user goes in `adapters` (look up its id with `lora_list`).

## 5. Create and wait

1. Call `song_create` with title, style, lyrics, duration_seconds and fade_out, plus any other fields from steps 3–4.
2. Call `studio_wait` with the returned `job_id` and `seconds: 55`, and repeat until `done: true`. Don't poll `song_job_get` in a loop. Rendering time grows faster than song length on this machine: a 75 s song took about 4 minutes, and a 190 s song about 13 minutes (each rendering step took about 4 s at 75 s and 16 s at 190 s). The model also reloads for every song, because it doesn't fit in VRAM between songs. Tell the user the expected wait. If `engine_logs` shows `Semantic ... (truncated)`, the song filled the whole `duration_seconds`, so the ending may be cut: next time give the song more seconds or fewer lyrics.
3. If the job fails, check `song_job_get` with `response_format: detailed` and report the reason to the user.

## 6. Report

Tell the user the title, the library song id, the style used, the length and how long it took. Offer to play it (`player_play`) or to make another take (`song_job_again`). If the user wants the song for a ZenWarriorSounds video (or asked for a video or a YouTube upload), export it into dropOff: `song_export` with `folder: "Y:\13_YoutubeChannels\ZenWarriorSounds\dropOff"` and `format: "mp3"` (`mp3_kbps: 320`), then `song_export_get` until it is done. Then hand over to the `video-create` skill, which also needs a background image in dropOff and can generate one; pass the song's title and mood along so the image and the video title match the song.
