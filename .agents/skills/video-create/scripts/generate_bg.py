#!/usr/bin/env python3
r"""Generate a ZenWarriorSounds video background image - LOCALLY by default, OpenRouter with --cloud.

Default: the local open-source model (Juggernaut XL v9 on this PC's GPU, _tools/local_image.py,
~2 min, free). --cloud / --openrouter sends the request to the OpenRouter image model instead.

The image is saved into dropOff\ (by default) with a filename built from the
title, because run.ps1 takes the video title from the image filename:

    dropOff/Moonlit_Samurai_Meditation.png
      -> video title "Moonlit Samurai Meditation | Relaxing Zen Meditation Music | ..."

With --cloud this sends a PAID request to OpenRouter. Use --dry-run to see the
request (or the local prompt) without generating anything.

API key, first found wins:
  1. environment variable apiZenWarriorOpenRouter (or OPENROUTER_API_KEY)
  2. %USERPROFILE%\.zenwarrior\openrouter\api_key.txt   (never put it in the repo)

Run it with "python generate_bg.py ...", not ".\generate_bg.py": on this PC
.py files are associated with Python 2.7, which cannot run this script.

Usage (from the project root):
  python .claude/skills/video-create/scripts/generate_bg.py "samurai walking in a misty forest, seen from behind" --dry-run
  python .claude/skills/video-create/scripts/generate_bg.py --title "Moonlit Samurai Meditation" --dry-run
  python .claude/skills/video-create/scripts/generate_bg.py --title "Moonlit Samurai Meditation"
  python .claude/skills/video-create/scripts/generate_bg.py --title "Bamboo Rain" --prompt "a bamboo forest in soft rain at dawn"
  python .claude/skills/video-create/scripts/generate_bg.py --title "Koi Pond" --aspect 9:16      # Instagram

Only the Python standard library is used.
"""

import argparse
import base64
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

PROJECT_ROOT = Path(os.path.abspath(__file__)).parents[4]   # abspath keeps Y:\ (resolve() gives the UNC path)
sys.path.insert(0, str(PROJECT_ROOT / "_tools"))
import local_image  # noqa: E402  (shared local SDXL engine)
LOCAL_SIZES = {"16:9": (1344, 768), "9:16": (768, 1344)}
LOCAL_TEMPLATE = ("serene cinematic zen meditation background, {subject}, Japanese-inspired, tranquil spiritual mood, "
                  "soft atmospheric light, gentle mist, rich painterly detail, calm balanced composition, masterpiece")
API_URL = "https://openrouter.ai/api/v1/chat/completions"
DEFAULT_MODEL = "google/gemini-2.5-flash-image"
KEY_ENV_VARS = ("apiZenWarriorOpenRouter", "OPENROUTER_API_KEY")
KEY_FILE = Path.home() / ".zenwarrior" / "openrouter" / "api_key.txt"
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}
MIME_EXT = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}

PROMPT_TEMPLATE = (
    "A serene, cinematic background image for a meditative zen music video. "
    "Scene: {subject}. "
    "Japanese-inspired, tranquil and spiritual mood, soft atmospheric light, gentle mist, "
    "rich painterly detail, calm balanced composition with open space in the centre, "
    "{orientation} composition. "
    "No text, no letters, no captions, no watermark, no logos, no borders."
)


def load_api_key():
    for var in KEY_ENV_VARS:
        key = os.environ.get(var, "").strip()
        if key:
            return key
    if KEY_FILE.is_file():
        key = KEY_FILE.read_text(encoding="utf-8").strip()
        if key:
            return key
    sys.exit(
        f"No OpenRouter API key. Set {' or '.join(KEY_ENV_VARS)}, or put the key in\n"
        f"  {KEY_FILE}"
    )


def title_to_stem(title):
    """'Moonlit Samurai Meditation!' -> 'Moonlit_Samurai_Meditation'."""
    stem = re.sub(r"[^A-Za-z0-9 _-]+", "", title).strip()
    stem = re.sub(r"[\s_-]+", "_", stem)
    if not stem:
        sys.exit("The title has no usable characters for a filename.")
    return stem[:80]


def title_from_scene(scene):
    """'chilling in the forest, samurai walking' -> 'Chilling In The Forest'."""
    first = re.split(r"[,.;:!?\n]", scene, maxsplit=1)[0]
    words = first.split()[:6]
    return " ".join(w[:1].upper() + w[1:] for w in words)


def build_payload(args):
    subject = args.prompt or args.title
    orientation = "wide landscape 16:9" if args.aspect == "16:9" else "tall portrait 9:16"
    prompt = args.full_prompt or PROMPT_TEMPLATE.format(subject=subject, orientation=orientation)
    return {
        "model": args.model,
        "messages": [{"role": "user", "content": prompt}],
        "modalities": ["image", "text"],
        "image_config": {"aspect_ratio": args.aspect},
    }


def send(payload, api_key, timeout):
    req = urllib.request.Request(
        API_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        sys.exit(f"OpenRouter HTTP {e.code}: {body[:1000]}")
    except urllib.error.URLError as e:
        sys.exit(f"Could not reach OpenRouter: {e.reason}")


def extract_image(data):
    """Return (bytes, extension) of the first image in an OpenRouter response."""
    if "error" in data:
        sys.exit(f"OpenRouter error: {json.dumps(data['error'])[:1000]}")
    try:
        message = data["choices"][0]["message"]
    except (KeyError, IndexError):
        sys.exit(f"Unexpected response: {json.dumps(data)[:1000]}")

    for img in message.get("images") or []:
        url = (img.get("image_url") or {}).get("url", "")
        m = re.match(r"data:(image/[\w.+-]+);base64,(.+)", url, re.S)
        if m:
            return base64.b64decode(m.group(2)), MIME_EXT.get(m.group(1), ".png")

    text = message.get("content") or ""
    sys.exit(
        "The model returned no image. Make sure the model supports image output.\n"
        f"Model text: {str(text)[:500]}"
    )


def main():
    ap = argparse.ArgumentParser(description="Generate a ZenWarriorSounds background (local GPU by default, --cloud for OpenRouter).")
    ap.add_argument("scene", nargs="?", help="scene description (same as --prompt)")
    ap.add_argument("--title", help="video title; becomes the filename (and the YouTube title). "
                                    "Left out, it is made from the first part of the scene.")
    ap.add_argument("--prompt", help="scene description; defaults to the title")
    ap.add_argument("--full-prompt", help="replace the whole built-in prompt template with this text")
    ap.add_argument("--aspect", choices=["16:9", "9:16"], default="16:9", help="16:9 YouTube (default), 9:16 Instagram")
    ap.add_argument("--cloud", "--openrouter", dest="cloud", action="store_true",
                    help="use the OpenRouter image model (paid) instead of the local GPU model")
    ap.add_argument("--seed", type=int, help="local model seed (random if absent)")
    ap.add_argument("--model", default=DEFAULT_MODEL, help=f"OpenRouter image model with --cloud (default {DEFAULT_MODEL})")
    ap.add_argument("--out-dir", default=str(PROJECT_ROOT / "dropOff"), help="folder to save into (default dropOff)")
    ap.add_argument("--allow-existing", action="store_true",
                    help="save even if the folder already has an image (run.ps1 uses only the first one)")
    ap.add_argument("--timeout", type=int, default=180, help="request timeout in seconds")
    ap.add_argument("--dry-run", action="store_true", help="print the request and target file; send nothing")
    args = ap.parse_args()

    if args.scene and args.prompt:
        ap.error("give the scene either as the plain argument or as --prompt, not both")
    args.prompt = args.prompt or args.scene
    if not args.prompt and not args.title and not args.full_prompt:
        ap.error("give a scene description, --prompt or --title")
    if not args.title:
        args.title = title_from_scene(args.prompt or args.full_prompt)
        print(f"Title    : {args.title}  (made from the scene; use --title to choose your own)")

    out_dir = Path(args.out_dir)
    out_stem = title_to_stem(args.title)
    payload = build_payload(args)

    existing = [p.name for p in out_dir.glob("*") if p.suffix.lower() in IMAGE_EXTS] if out_dir.is_dir() else []

    if not args.cloud:
        prompt = args.full_prompt or LOCAL_TEMPLATE.format(subject=args.prompt or args.title)
        width, height = LOCAL_SIZES[args.aspect]
        out_path = out_dir / f"{out_stem}.png"
        n = 2
        while out_path.exists():
            out_path = out_dir / f"{out_stem}_{n}.png"
            n += 1
        if args.dry_run:
            print(f"DRY RUN - nothing generated.\nEngine   : local {local_image.MODEL} {width}x{height}\n"
                  f"Target   : {out_path}\nPrompt   : {prompt}")
            if existing:
                print(f"WARNING  : {out_dir} already has image(s): {', '.join(existing)}")
            return
        if existing and not args.allow_existing:
            sys.exit(f"{out_dir} already has image(s): {', '.join(existing)}\n"
                     "run.ps1 uses only the first image. Remove them or pass --allow-existing.")
        import random
        seed = args.seed if args.seed is not None else random.randint(1, 2**31 - 1)
        print(f"Generating locally with {local_image.MODEL} ({args.aspect}, seed {seed}, ~2 min) ...")
        try:
            local_image.run_local(Path(local_image.__file__), "--prompt", prompt, "--width", width,
                                  "--height", height, "--seed", seed, "--out", out_path)
        except (RuntimeError, OSError) as e:
            sys.exit(str(e))
        except Exception as e:  # CalledProcessError
            sys.exit(f"Local image generation failed: {e}. Re-run with --cloud to use OpenRouter.")
        print(f"Saved    : {out_path}")
        return

    if args.dry_run:
        print("DRY RUN - nothing sent.")
        print(f"Endpoint : {API_URL}")
        print(f"Target   : {out_dir / out_stem}.<png|jpg|webp>")
        if existing:
            print(f"WARNING  : {out_dir} already has image(s): {', '.join(existing)}")
        print("Payload  :")
        print(json.dumps(payload, indent=2))
        return

    if existing and not args.allow_existing:
        sys.exit(
            f"{out_dir} already has image(s): {', '.join(existing)}\n"
            "run.ps1 uses only the first image. Remove them or pass --allow-existing."
        )

    api_key = load_api_key()
    print(f"Requesting image from {args.model} ({args.aspect}) ...")
    data = send(payload, api_key, args.timeout)
    img_bytes, ext = extract_image(data)

    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{out_stem}{ext}"
    n = 2
    while out_path.exists():
        out_path = out_dir / f"{out_stem}_{n}{ext}"
        n += 1
    out_path.write_bytes(img_bytes)

    print(f"Saved    : {out_path} ({len(img_bytes) // 1024} KB)")
    usage = data.get("usage") or {}
    if usage.get("cost") is not None:
        print(f"Cost     : ${usage['cost']}")


if __name__ == "__main__":
    main()
