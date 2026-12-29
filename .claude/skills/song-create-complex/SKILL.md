---
name: song-create-complex
description: Writes a full song with lyrics together with the user in YuE2 Studio (yue2-studio MCP), step by step - choose the style, write the chord sequence, bring in a harmonized melody played on a keyboard, let the AI find the lead (solo) line over that harmony, then write lyrics for each vocal part and sing it. Use when the user says "make a complex song", "song-create-complex", wants to be the author of the chords/melody/lyrics, or brings their own chords or a keyboard recording. For a quick one-shot song use the song-create skill instead.
---

# Make a Complex Song (author + AI, YuE2 Studio)

The user is the author and the AI is the co-writer. Work through the five stages **in order**. Stop at the end of each stage, show the result and get the user's OK (or their changes) before going on. Never skip a stage the user wants to do themselves. If they say "you choose" for a stage, make the choice, say what you chose and carry on.

## 0. Setup

Load the tools with one ToolSearch call:

```
select:mcp__yue2-studio__studio_status,mcp__yue2-studio__writing_guide,mcp__yue2-studio__writing_examples,mcp__yue2-studio__score_chord_bed,mcp__yue2-studio__score_from_midi,mcp__yue2-studio__score_transcribe,mcp__yue2-studio__score_compose,mcp__yue2-studio__score_job_get,mcp__yue2-studio__score_mark,mcp__yue2-studio__score_vocal_octave,mcp__yue2-studio__score_to_midi,mcp__yue2-studio__lyrics_syllables,mcp__yue2-studio__song_create,mcp__yue2-studio__studio_wait,mcp__yue2-studio__song_job_get
```

- Call `studio_status`. If a training run or another song is busy, tell the user that jobs wait their turn on the GPU.
- Read `writing_guide` for the topics `style`, `lyrics` and `score`. The score guide holds the ABC rules every score must follow: header, `V: Vocal` and `V: Ins` blocks, native chord qualities only, legal durations, and bars that add up to the meter.
- Keep every version of the score as a file in `complexSongs\<Title>\` in the project: `01-chords.abc`, `02-melody.abc`, `03-lead.abc`, `lyrics.txt`. That way nothing is lost between turns and the user can go back to any stage.

## 1. Choose the style

Ask for the genre, mood, vocal (gender, timbre, solo or duet), language, the key instruments, the tempo, and the length. Run `writing_examples` with the brief and write one style line of comma-separated descriptors, **always in this order**:
1. language first
2. genre and era
3. vocals (gender, timbre, delivery)
4. instruments and textures
5. mood
6. production quality
7. the tempo last, as `N BPM`

Example: `English, 2010s synth pop, bright female vocals, confident delivery, punchy drums, guitars, analog synth bass, shimmering pads, upbeat and defiant, polished radio mix, 118 BPM`

If the user doesn't name a production quality, **always use `polished radio mix`**.

From the same answers, fix **key**, **meter** and **BPM**, and agree on the **song form**: which sections, and how many lines each (for example Intro, Verse 1 ×4, Chorus ×4, Verse 2 ×4, Chorus ×4, Bridge ×2, Chorus ×4, Outro). Write a **lyric skeleton**: real lines or placeholder lines, with the line counts fixed. The skeleton sets the number of bars in each section and is revised in stage 5.

**Checkpoint:** style line, key/meter/BPM, song form.

## 2. Write the chord sequence

- **User's own chords** (for example "verse Am F C G, chorus F G Em Am"): run `score_chord_bed` with the BPM, key, meter and lyric skeleton to get a correctly laid-out bed. Then replace its quoted chord symbols with the user's chords, section by section: chords go in the Vocal voice, before the rest they start on. Keep every bar the right length, and use native chord qualities only (convert maj9 → maj7, add9 → plain or sus2, and so on, and tell the user).
- **"You choose"**: use the `score_chord_bed` result as it stands (or pick a different `seed` for another bed). Show each section's chords.
- Show the progression per section in plain text, not just the ABC. Optionally, use `score_to_midi` to write a .mid file into the song folder so the user can audition the chords in their DAW.

Save as `01-chords.abc`. **Checkpoint:** the chord sequence.

## 3. Record the harmonized melody on a keyboard

The user plays the melody with its harmony (right hand melody, left hand chords) over the stage-2 progression. Claude can't record, so ask for the take in one of these forms:

- **A MIDI file** (preferred, exact): from a DAW or MIDI keyboard, saved as `.mid`. Run `score_from_midi` with the `path`. Use `vocal` and `instrument` to name the tracks when there are several, `sections: true` to mark sections, and `vocal_octaves` or `instrument_octaves` when the melody sits out of range.
- **An audio recording** (`.wav` or `.mp3` of the keyboard): run `score_transcribe` with `path` (and `melody_only: false` so the chords come back too), then wait with `score_job_get` or `studio_wait`.
- **No take yet**: the user can play the part in the studio's own MIDI editor, or skip this stage and go straight to stage 4 with the chord bed only.

Then check the result against the score guide and against stage 2. The tempo, key and meter must match. The chord symbols should match the user's progression: if the transcription misheard a chord, put the stage-2 chord back and tell the user which bars changed. If the melody's middle leaves a singable range, use `score_vocal_octave`.

Save as `02-melody.abc`. **Checkpoint:** "this is your melody and harmony as the studio reads it".

## 4. Let the AI find the solo (lead) part

The user's material becomes the harmony, and the model writes the lead line over it.

- **Lead over the user's whole take**: run `score_compose` with `style`, the lyric skeleton, `abc` (stage 3, or the stage-2 bed), `cot: "full"`, `harmony: {follow_lyrics: true}` and `lm_batch_size: 3`, so you get three candidate plans. Wait for each with `score_job_get` or `studio_wait`.
- **The user's take is only an opening or hook**: pass it as `abc`. The model carries on in its key and meter, and the opening comes back as the hook.
- If a plan loops the same chords, set `harmony.strength` to about 6–10 and run it again.
- Describe each plan in words: where the melody rises, the range, how the chorus lifts. The user picks one, or asks for another round. The `V: Ins` voice is the instrumental theme or solo; keep it unless the user wants changes.
- Run `score_mark` (`keep: true`) on the chosen plan so the sections are marked for singing.

Save as `03-lead.abc`. **Checkpoint:** the chosen lead.

## 5. Write the lyrics for each vocal part

- Run `lyrics_syllables` on the skeleton that the chosen plan was written to. Those counts are the melody's slots: **new lines with the same syllable count keep the melody, and a line with a different count moves it.**
- Write the lyrics section by section, or polish the user's own. Each section tag (`[Verse 1]`, `[Chorus]`, `[Bridge]`…) goes on its own line, with a blank line between sections. The sung lines are in the language of the request. Put the stressed syllables on the long notes. Leave out stage directions and singer cues.
- **Duet or several voices**: YuE2 has one Vocal line and no singer tags. Name both singers in the style (for example "male and female duet, warm baritone and airy soprano") and let the sections carry the exchange: verse 1 for one voice, verse 2 for the other, the chorus shared.
- Run `lyrics_syllables` on the final lyrics and compare the counts line by line with the skeleton. Fix any line that differs, or tell the user that this line's melody will shift.

Save as `lyrics.txt`. **Checkpoint:** the final lyrics.

## 6. Sing it

Run `song_create` with:
- `title`, `style` (from stage 1), `lyrics` (from stage 5)
- `abc`: the stage-4 score, `cot: "full"` (lyric timing stays on, so each section waits for its place in the score)
- `duration_seconds`: the score's length at its BPM (30–360), and `fade_out` 3–5 s
- add `synth_batch_size: 2` if the user wants two performances to choose from

Wait with `studio_wait` on the `job_id` (55 s each call) until it's done. A 75 s song took about 3–4 minutes on this machine. Report the library song id(s). Then offer:
- `song_job_again` for another take
- `transpose` (−24…24) if the key sits wrong for the voice
- going back to any stage: new chords, a new lead, or a lyric fix
- exporting to `dropOff\` (`song_export`) for the `video-create` skill

Changing one stage only needs the stages after it run again, so reuse the saved files.
