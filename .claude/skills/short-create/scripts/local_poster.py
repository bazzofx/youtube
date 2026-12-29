#!/usr/bin/env python3
"""Warrior's Path poster with a LOCAL open-source image model ("warrior collection" style, 2026-11-28).
make_short.py runs this by default (unless --cloud).

The local model (SDXL / Juggernaut XL v9 via diffusers) paints only the scene from spec['scene_prompt'];
the quote is composited with Pillow in Palatino Linotype Bold, so the lettering is always exact.
The text band is placed automatically in the calmest part of the Shorts/Reels safe zone (preferring
spec['text_position']) in the outer third of the Shorts safe zone, away from the warrior; a palette-tinted shade keeps it readable.

Run with the local venv (has diffusers; reuses the system CUDA torch). Several specs share one model load:
  C:\\Users\\joker\\localimage\\.venv\\Scripts\\python.exe local_poster.py --spec a.json [b.json ...] --out <dir> [--video]
Re-typeset over an existing scene (no repaint): --spec x.json --scene x_scene.png --out <dir>
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = Path(os.path.abspath(__file__))
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[4] / '_tools'))
import local_image  # noqa: E402  (_tools/local_image.py, shared local SDXL engine)

W, H = 1080, 1920
FONT = r'C:\Windows\Fonts\palab.ttf'          # Palatino Linotype Bold: the series' only quote font
SAFE_L, SAFE_R = 80, W - 160                    # right column: like/comment/share buttons
SAFE_TOP, SAFE_BOTTOM = 190, 1560               # top: Shorts header; bottom 360 px: title/caption overlay
NEGATIVE = ('text, letters, words, caption, watermark, logo, signature, frame, border, ui, modern objects, '
            'multiple people, crowd, two people, deformed hands, extra fingers, extra limbs, distorted face, '
            'blood, gore, corpse, blurry, lowres')


def hexrgb(h, default):
    h = (h or '').strip().lstrip('#')
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4)) if re.fullmatch(r'[0-9A-Fa-f]{6}', h) else default


def scene_prompt(spec):
    p = spec.get('scene_prompt') or f'cinematic film still, lone {spec["warrior"]}, {spec["environment"]}'
    return f'{p}, masterpiece'     # CLIP reads only ~77 tokens: the spec's own words must come first


def generate_scene(prompt, seed, steps, out_path):
    """768x1344 scene from the shared local engine (_tools/local_image.py)."""
    local_image.generate(prompt, 768, 1344, out_path, NEGATIVE, steps, seed)
    return Image.open(out_path).convert('RGB')


def cover(scene):
    sc = scene.resize((round(scene.width * H / scene.height), H), Image.LANCZOS)
    if sc.width < W:
        sc = scene.resize((W, round(scene.height * W / scene.width)), Image.LANCZOS)
    x, y = (sc.width - W) // 2, (sc.height - H) // 2
    return sc.crop((x, y, x + W, y + H))


def layout(quote, highlight, f, max_w, d):
    """Greedy word wrap; returns lines of (word, is_highlight)."""
    words = quote.split()
    norm = lambda w: re.sub(r'\W', '', w).casefold()
    hl = [norm(w) for w in highlight.split()]
    flags = [False] * len(words)
    for i in range(len(words) - len(hl) + 1):
        if [norm(w) for w in words[i:i + len(hl)]] == hl:
            flags[i:i + len(hl)] = [True] * len(hl)
            break
    lines, cur = [], []
    for w, g in zip(words, flags):
        if cur and d.textlength(' '.join(x for x, _ in cur + [(w, g)]), font=f) > max_w:
            lines.append(cur); cur = []
        cur.append((w, g))
    lines.append(cur)
    return lines


BANDS = {'top': (SAFE_TOP, 570), 'bottom': (1170, SAFE_BOTTOM)}   # outer thirds inside the Shorts safe zone
MAX_BLOCK = 330                                                   # text height cap (ornament excluded)


def fit_text(spec, d):
    """Largest Palatino size giving <= 5 lines that fit the text band (MAX_BLOCK px high)."""
    max_w = SAFE_R - SAFE_L
    for size in range(100, 40, -2):
        f = ImageFont.truetype(FONT, size)
        lines = layout(spec['quote'], spec['highlight'], f, max_w, d)
        lh = round(size * 1.15)
        if len(lines) <= 5 and lh * len(lines) <= MAX_BLOCK and all(
                d.textlength(' '.join(w for w, _ in ln), font=f) <= max_w for ln in lines):
            return f, lines, lh
    return f, lines, lh


CALM_MAX = 0.8     # band detail / whole-image median; good scenes measured 0.60-0.76, a full-frame warrior 0.88


def band_costs(img):
    """Edge detail of each text band relative to the image's median row detail (low = calm, no warrior)."""
    g = np.asarray(img.convert('L').resize((W // 4, H // 4)).filter(ImageFilter.GaussianBlur(1)), np.float32)
    energy = np.abs(np.diff(g, axis=0)).mean(1)[1:] + np.abs(np.diff(g, axis=1)).mean(1)[1:-1]
    med = float(np.median(energy)) or 1.0
    return {k: float(energy[y0 // 4:y1 // 4].mean()) / med for k, (y0, y1) in BANDS.items()}


def pick_band(img, prefer):
    """'top' or 'bottom': the outer third with less edge detail (the warrior and busy ground score high),
    the spec's preferred one winning unless the other is clearly calmer."""
    cost = band_costs(img)
    other = 'bottom' if prefer == 'top' else 'top'
    return other if cost[other] * 1.3 < cost[prefer] else prefer


def shade(canvas, y0, y1, color, strength):
    """Palette-tinted vertical shade: full over the text block, fading out ~380 px either side."""
    ys = np.arange(H, dtype=np.float32)
    dist = np.maximum(np.maximum(y0 - ys, ys - y1), 0)
    a = np.clip(1 - dist / 380, 0, 1) ** 1.6 * strength
    mask = Image.fromarray(np.repeat((a * 255).astype(np.uint8)[:, None], W, 1))
    canvas.paste(Image.new('RGB', (W, H), color), (0, 0), mask)


def compose(scene, spec):
    canvas = cover(scene)
    d = ImageDraw.Draw(canvas)
    f, lines, lh = fit_text(spec, d)
    block_h = lh * len(lines) + 36                               # + ornament
    if spec.get('text_y'):                                       # pinned by an earlier run / by hand
        y0 = int(spec['text_y'])
    else:
        band = pick_band(canvas, spec.get('text_position', 'top'))
        b0, b1 = BANDS[band]
        y0 = b0 + 10 if band == 'top' else b1 - block_h - 10     # hug the frame edge, away from the warrior
        spec['text_band'] = band
    spec['text_y'] = y0                                          # saved so a re-typeset can pin it
    shade(canvas, y0 - 30, y0 + block_h + 30, hexrgb(spec.get('scrim'), (5, 5, 5)), float(spec.get('scrim_strength', 0.82)))
    text_c = hexrgb(spec.get('text_color'), (243, 238, 221))
    accent = hexrgb(spec.get('accent_color'), (232, 184, 74))
    cx = (SAFE_L + SAFE_R) / 2
    d = ImageDraw.Draw(canvas)
    glow = Image.new('L', (W, H), 0); gd = ImageDraw.Draw(glow)
    for pass_ in ('shadow', 'text'):
        y = y0
        for ln in lines:
            x = cx - d.textlength(' '.join(w for w, _ in ln), font=f) / 2
            for w, g in ln:
                if pass_ == 'shadow':
                    gd.text((x, y + 3), w, font=f, fill=210)
                else:
                    d.text((x, y), w, font=f, fill=accent if g else text_c)
                x += d.textlength(w + ' ', font=f)
            y += lh
        if pass_ == 'shadow':
            canvas.paste(Image.new('RGB', (W, H), (0, 0, 0)), (0, 0), glow.filter(ImageFilter.GaussianBlur(9)))
            d = ImageDraw.Draw(canvas)
    y += 16                                                      # thin accent rule with a centre diamond
    d.line([(cx - 90, y), (cx - 14, y)], fill=accent, width=2)
    d.line([(cx + 14, y), (cx + 90, y)], fill=accent, width=2)
    d.polygon([(cx, y - 7), (cx + 7, y), (cx, y + 7), (cx - 7, y)], fill=accent)
    return canvas


def base_name(spec):
    import make_short
    return spec.get('name') or make_short.slug(spec['quote'])


def make_poster(spec_path, out, seed=None, steps=30, scene_path=None, retries=2):
    """Paint (or reuse) the scene, typeset the quote, save <base>.png, and write the spec back.
    A new scene with no calm third (warrior fills the frame) is repainted with a new seed up to `retries`
    times; the calmest attempt is kept and flagged needs_review if none passes."""
    spec = json.loads(Path(spec_path).read_text(encoding='utf-8'))
    if seed is not None:
        spec['seed'] = seed
    spec.setdefault('seed', 7)
    base = base_name(spec)
    if scene_path:
        scene = Image.open(scene_path).convert('RGB')
    else:
        spec.pop('text_y', None)                                 # new scene: place the text afresh
        prompt = scene_prompt(spec)
        print('prompt:', prompt, file=sys.stderr)
        scene_file = out / f'{base}_scene.png'
        best = None
        for attempt in range(retries + 1):
            s = spec['seed'] if attempt == 0 else int(np.random.default_rng().integers(1, 2**31 - 1))
            scene = generate_scene(prompt, s, steps, scene_file)
            calm = min(band_costs(cover(scene)).values())
            print(f'  seed {s}: calmest text band {calm:.2f} (max {CALM_MAX})', file=sys.stderr)
            if best is None or calm < best[0]:
                best = (calm, s, scene)
            if calm <= CALM_MAX:
                break
        calm, spec['seed'], scene = best
        scene.save(scene_file)
        spec['text_band_detail'] = round(calm, 2)
        spec['needs_review'] = calm > CALM_MAX
        if spec['needs_review']:
            print(f'  WARNING: no calm third found; text may cover the warrior ({base})', file=sys.stderr)
    poster = compose(scene, spec)
    poster_path = out / f'{base}.png'
    poster.save(poster_path)
    spec.update({'scene_model': f'local:{local_image.MODEL}', 'font': 'Palatino Linotype Bold'})
    Path(spec_path).write_text(json.dumps(spec, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f'poster: {poster_path}', file=sys.stderr)
    return poster_path


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--spec', required=True, nargs='+', help='Spec JSON(s) (from generate.py / make_short.py)')
    ap.add_argument('--out', required=True, help='Output folder')
    ap.add_argument('--seed', type=int, help="Override the spec's seed (single spec only)")
    ap.add_argument('--steps', type=int, default=30)
    ap.add_argument('--scene', help='Reuse an existing scene PNG instead of generating (single spec only)')
    ap.add_argument('--video', action='store_true', help='Also render the 55 s short (make_short.render_video)')
    ap.add_argument('--song', help='Song for the video (name or path); default shorts music if absent')
    args = ap.parse_args()
    if len(args.spec) > 1 and (args.scene or args.seed is not None):
        ap.error('--scene and --seed work with a single --spec')
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    failed = 0
    for sp in args.spec:
        try:
            poster = make_poster(sp, out, args.seed, args.steps, args.scene)
        except Exception as e:                                   # keep a batch going
            failed += 1
            print(f'ERROR: poster for {sp} failed: {e}', file=sys.stderr)
            continue
        if args.video:
            import make_short
            song = make_short.pick_song(args.song)
            video = make_short.render_video(poster, song, poster.with_name(poster.stem + '_short.mp4'), 55.0, 1.06)
            print(f'video: {video} (song: {song.name})', file=sys.stderr)
    return 1 if failed == len(args.spec) else 0


if __name__ == '__main__':
    sys.exit(main())
