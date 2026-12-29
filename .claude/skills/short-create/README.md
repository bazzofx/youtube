# short-create (Warrior's Path)

Makes 55 s 1080x1920 shorts in the "warrior collection" style. OpenRouter writes the poster spec (`scripts/generate.py`); the scene is painted **locally by default** (`scripts/local_poster.py`: Juggernaut XL v9 on the GPU), with the quote composited in Palatino; ffmpeg renders the video (`scripts/make_short.py`). Each short is queued as `to-upload\shorts\<n>short.mp4` with tracker status `ready-for-review`. Its poster, spec and scene stay in `finalVideos\Shorts\Short<N>_<slug>\`.

```powershell
python .claude/skills/short-create/scripts/make_short.py                 # one short
python .claude/skills/short-create/scripts/make_short.py --images 10     # 10 posters into finalVideos\ShortImages\
python .claude/skills/short-create/scripts/make_short.py --videos 10     # 10 shorts from queued posters
```
Cloud poster (OpenRouter image model, paid) instead of the local GPU: add `--cloud`.

Needs Python 3.9+ (stdlib only), ffmpeg on PATH and the `apiZenWarriorOpenRouter` key (spec text). Text model: `openai/gpt-6-luna`, falling back to `openrouter/auto` (`--model` / `OPENROUTER_MODEL`).
- **Local image (default):** venv `C:\Users\joker\localimage\.venv` (diffusers, reuses the system CUDA torch; override with `LOCAL_IMAGE_PYTHON`), model `RunDiffusion/Juggernaut-XL-v9` in the Hugging Face cache (`LOCAL_IMAGE_MODEL`), shared engine `_tools\local_image.py`. ~2 min per poster on the GTX 1070; Ollama models are unloaded first to free VRAM.
- **Cloud image (`--cloud` / `--openrouter`):** `google/gemini-3.1-flash-image` (`--image-model` / `OPENROUTER_IMAGE_MODEL`).
- **Music:** `_library\shortsMusic\default.*`, else a random track there, else `_library\songs` (`--song` overrides).

- How the skill runs: [SKILL.md](SKILL.md)
- The whole pipeline: [project README](../../../README.md)
