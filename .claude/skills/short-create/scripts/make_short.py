#!/usr/bin/env python3
"""Warrior's Path shorts: spec (generate.py) -> poster image -> 1080x1920 video (ffmpeg).

Modes:
  (default)      one fresh short: new spec -> poster -> video in finalVideos\\Shorts\\Short<N>_<slug>\\
  --images N     bulk posters: N new posters into the queue finalVideos\\ShortImages\\ (no videos)
  --videos N     bulk shorts: the N oldest queued posters become shorts (posters move into their Short folder);
                 new posters are painted for any shortfall unless --no-generate. Music: --song, else the
                 default shorts music (_library\\shortsMusic\\default.*, else a random track there, else _library\\songs).
  --image PNG    one short from an existing poster (copied).
  --dropoff      one short per ready-made poster image in dropOff\\ (moved): quote from --quote-for "file=quote"
                 or the file name, a different _library\\shortsMusic song per short.

Poster image: LOCAL by default (local_poster.py: Juggernaut XL scene on this PC's GPU + exact composited
Palatino lettering, run in the local venv; a batch shares one model load); --cloud / --openrouter uses the
OpenRouter image model instead. Stdlib only. Needs ffmpeg on PATH and the apiZenWarriorOpenRouter key.
"""
import argparse
import base64
import json
import os
import random
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(os.path.abspath(__file__))  # abspath, not resolve(): keeps Y:\ instead of the UNC share path
sys.path.insert(0, str(HERE.parent))
import generate  # noqa: E402  (same folder)

ROOT = HERE.parents[4]          # ZenWarriorSounds project root
sys.path.insert(0, str(ROOT / '_tools'))
import local_image  # noqa: E402  (shared local engine; stdlib at import time)
SONGS_DIR = ROOT / '_library' / 'songs'
SHORTS_MUSIC = ROOT / '_library' / 'shortsMusic'   # default music for shorts (default.* wins, else random)
IMAGES_DIR = ROOT / 'finalVideos' / 'ShortImages'  # queue of finished posters waiting to become shorts
OUT_ROOT = ROOT / 'finalVideos' / 'Shorts'        # Short<N>_<slug>\ waiting for upload
ARCHIVE_ROOT = ROOT / 'archive' / 'Shorts'         # youtube-upload moves uploaded shorts here
AUDIO_EXT = {'.mp3', '.wav', '.m4a', '.aac', '.ogg', '.flac'}
IMAGE_EXT = {'.png', '.jpg', '.jpeg', '.webp'}
W, H, FPS = 1080, 1920, 30


def load_key():
    """Use the process env; fall back to the Windows User variable (sessions started before it was set)."""
    key = os.environ.get('apiZenWarriorOpenRouter')
    if not key and sys.platform == 'win32':
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, 'Environment') as k:
                key = winreg.QueryValueEx(k, 'apiZenWarriorOpenRouter')[0]
        except OSError:
            key = None
    if not key:
        raise RuntimeError('Set apiZenWarriorOpenRouter first.')
    os.environ['apiZenWarriorOpenRouter'] = key
    return key


def generate_image(prompt, model, out_path):
    """Draw the poster with an OpenRouter image model. Returns (path, usage) - usage holds OpenRouter's
    billed cost in USD ('cost') and the token counts, from usage accounting."""
    payload = {'model': model, 'modalities': ['image', 'text'],
               'image_config': {'aspect_ratio': '9:16'},
               'usage': {'include': True},
               'messages': [{'role': 'user', 'content': prompt}]}
    req = urllib.request.Request(generate.ENDPOINT, data=json.dumps(payload).encode(), method='POST',
        headers={'Authorization': f'Bearer {load_key()}', 'Content-Type': 'application/json',
                 'HTTP-Referer': 'https://openrouter.ai/', 'X-Title': 'Warriors Path Skill'})
    try:
        with urllib.request.urlopen(req, timeout=300) as resp:
            data = json.load(resp)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f'OpenRouter image HTTP {e.code}: {e.read().decode("utf-8", "replace")[:400]}') from e
    images = (data.get('choices') or [{}])[0].get('message', {}).get('images') or []
    if not images:
        raise RuntimeError(f'Image model returned no image: {json.dumps(data)[:400]}')
    url = images[0]['image_url']['url']
    m = re.match(r'data:image/(\w+);base64,(.+)', url, re.S)
    if not m:
        raise RuntimeError('Unexpected image payload (not a base64 data URL)')
    out_path.write_bytes(base64.b64decode(m.group(2)))
    usage = data.get('usage') or {}
    print(f'  {data.get("model", model)}: cost ${usage.get("cost", "?")} '
          f'(prompt {usage.get("prompt_tokens", "?")} / completion {usage.get("completion_tokens", "?")} tokens)',
          file=sys.stderr)
    return out_path, usage


def pick_song(song=None):
    """Explicit song (name in _library\\shortsMusic or _library\\songs, or a path); otherwise the default shorts
    music: a file named default.* in _library\\shortsMusic, else a random track there, else a random library song."""
    if song:
        p = Path(song)
        if not p.is_absolute():
            p = next((d / song for d in (SHORTS_MUSIC, SONGS_DIR) if (d / song).exists()), Path.cwd() / song)
        if not p.exists():
            raise RuntimeError(f'Song not found: {song}')
        return p
    for d in (SHORTS_MUSIC, SONGS_DIR):
        songs = sorted(p for p in d.iterdir() if p.suffix.lower() in AUDIO_EXT) if d.is_dir() else []
        default = [p for p in songs if p.stem.lower().startswith('default')]
        if default:
            return default[0]
        if songs:
            return random.choice(songs)
    raise RuntimeError(f'No songs in {SHORTS_MUSIC} or {SONGS_DIR}; pass --song or --no-audio')


def render_video(image, song, out_path, duration, zoom):
    ff = shutil.which('ffmpeg')
    if not ff:
        raise RuntimeError('ffmpeg not found on PATH')
    frames = int(duration * FPS)
    fade_out = duration - 1.5
    # Cover-crop to 9:16, upscale 2x so the slow push-in doesn't jitter, then ease from 1.0 to `zoom`.
    vf = (f'scale={W*2}:{H*2}:force_original_aspect_ratio=increase,crop={W*2}:{H*2},setsar=1,'
          f"zoompan=z='1+({zoom}-1)*on/{frames}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
          f':d={frames}:s={W}x{H}:fps={FPS},'
          f'fade=t=in:st=0:d=1.5,fade=t=out:st={fade_out}:d=1.5,format=yuv420p')
    cmd = [ff, '-y', '-hide_banner', '-loglevel', 'error', '-loop', '1', '-i', str(image)]
    if song:
        af = f'afade=t=in:st=0:d=2,afade=t=out:st={duration - 3}:d=3'
        cmd += ['-stream_loop', '-1', '-i', str(song), '-filter_complex', f'[0:v]{vf}[v];[1:a]{af}[a]', '-map', '[v]', '-map', '[a]',
                '-c:a', 'aac', '-b:a', '192k']
    else:
        cmd += ['-vf', vf]
    cmd += ['-t', str(duration), '-r', str(FPS), '-c:v', 'libx264', '-preset', 'medium', '-crf', '19',
            '-movflags', '+faststart', str(out_path)]
    subprocess.run(cmd, check=True)
    return out_path


def slug(text, n=5):
    return '_'.join(generate.words(text)[:n]).lower() or 'short'


def next_short_number():
    """Short numbers are never reused: scan finalVideos\\Shorts and archive\\Shorts (like VideoN)."""
    nums = [int(m.group(1)) for d in (OUT_ROOT, ARCHIVE_ROOT) if d.is_dir()
            for p in d.iterdir() if (m := re.match(r'(?i)short(\d+)_', p.name))]
    return max(nums, default=0) + 1


def recent_specs(extra=()):
    """Specs of the latest posters (queue, shorts, archive) so new ones can be told to differ."""
    files = [p for d in (IMAGES_DIR, OUT_ROOT, ARCHIVE_ROOT) if d.is_dir() for p in d.rglob('*.json')]
    specs = []
    for p in sorted(files, key=lambda p: p.stat().st_mtime)[-12:]:
        try:
            specs.append(json.loads(p.read_text(encoding='utf-8')))
        except (OSError, ValueError):
            pass
    return specs + list(extra)


def unique_base(folder, base):
    name, i = base, 2
    while (folder / f'{name}.png').exists() or (folder / f'{name}.json').exists():
        name, i = f'{base}_{i}', i + 1
    return name


def new_specs(n, args):
    """n OpenRouter specs, each told about the previous ones so the batch varies."""
    specs = []
    for i in range(n):
        print(f'  spec {i + 1}/{n}...', file=sys.stderr)
        spec = generate.generate_spec(args.theme, args.quote, args.model, recent_specs(specs))
        spec['seed'] = args.seed if (args.seed is not None and n == 1) else random.randint(1, 2**31 - 1)
        specs.append(spec)
    return specs


def paint(specs, folder, args):
    """Write each spec as <base>.json in `folder` and draw its poster <base>.png (local: one model load for all).
    Returns the poster paths that were made."""
    folder.mkdir(parents=True, exist_ok=True)
    jobs = []
    for spec in specs:
        spec['name'] = unique_base(folder, slug(spec['quote']))
        j = folder / f"{spec['name']}.json"
        j.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        jobs.append(j)
    if args.cloud:
        for spec, j in zip(specs, jobs):
            try:
                _, usage = generate_image(spec['image_prompt'], args.image_model, j.with_suffix('.png'))
                spec['image_model'] = args.image_model
                spec['image_cost_usd'] = usage.get('cost')
                spec['image_usage'] = usage
                j.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
            except RuntimeError as e:
                print(f'ERROR: cloud poster for {j.name} failed: {e}', file=sys.stderr)
    else:
        print(f'  painting {len(jobs)} poster(s) locally with {local_image.MODEL} (~2 min each)...', file=sys.stderr)
        try:
            local_image.run_local(HERE.parent / 'local_poster.py', '--spec', *jobs, '--out', folder)
        except subprocess.CalledProcessError as e:
            print(f'WARNING: local_poster exited with {e.returncode}', file=sys.stderr)
    return [j.with_suffix('.png') for j in jobs if j.with_suffix('.png').exists()]


def queued_images():
    """Posters waiting in finalVideos\\ShortImages, oldest first (scene-only PNGs excluded)."""
    if not IMAGES_DIR.is_dir():
        return []
    return sorted((p for p in IMAGES_DIR.glob('*.png') if not p.stem.endswith('_scene')),
                  key=lambda p: p.stat().st_mtime)


def short_from_poster(poster, args, move=True):
    """Make Short<N>_<slug>\\ from a finished poster (its .json / _scene.png travel with it) and render the video."""
    spec_file = poster.with_suffix('.json')
    spec = (json.loads(spec_file.read_text(encoding='utf-8')) if spec_file.exists()
            else {'quote': poster.stem.replace('_', ' ')})
    base = slug(spec['quote'])
    out = Path(args.out_dir) if args.out_dir else OUT_ROOT / f'Short{next_short_number()}_{base}'
    out.mkdir(parents=True, exist_ok=True)
    image = out / f'{base}{poster.suffix.lower()}'
    for src, dst in ((poster, image), (spec_file, out / f'{base}.json'),
                     (poster.with_name(poster.stem + '_scene.png'), out / f'{base}_scene.png')):
        if src.exists() and src.resolve() != dst.resolve():
            (shutil.move if move else shutil.copy2)(str(src), str(dst))
    song = None if args.no_audio else pick_song(args.song)
    print(f'  rendering {args.duration:g}s {W}x{H} video' + (f' with {song.name}' if song else ' (silent)'),
          file=sys.stderr)
    video = render_video(image, song, out / f'{base}_short.mp4', args.duration, args.zoom)
    # saved before queueing: the tracker row takes its music and image from this file
    spec.update({'image_file': str(image), 'song_file': str(song) if song else None, 'duration_s': args.duration})
    (out / f'{base}.json').write_text(json.dumps(spec, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    if out.parent == OUT_ROOT:  # queue as to-upload\shorts\<n>short.mp4 + sheet row 'ready-for-review'
        import uploadDataTracking
        video, row, warn = uploadDataTracking.register(video, 'short')
        print(f'  queued {uploadDataTracking.rel(video)}' + (f' (sheet row {row}: ready-for-review)' if row
              else f'\nWARNING: tracking sheet not updated: {warn}'), file=sys.stderr)
    spec['video_file'] = str(video)
    (out / f'{base}.json').write_text(json.dumps(spec, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return video, spec


def shorts_music_rotation():
    """Tracks of _library\\shortsMusic (else _library\\songs), shuffled, so a batch uses different songs."""
    for d in (SHORTS_MUSIC, SONGS_DIR):
        songs = [p for p in d.iterdir() if p.suffix.lower() in AUDIO_EXT] if d.is_dir() else []
        if songs:
            random.shuffle(songs)
            return songs
    raise RuntimeError(f'No songs in {SHORTS_MUSIC} or {SONGS_DIR}; pass --song or --no-audio')


def shorts_from_images(folder, args):
    """Each ready-made poster image in `folder` (e.g. dropOff\\) becomes a short: the image moves into
    finalVideos\\Shorts\\Short<N>_<slug>\\ as the poster, a song from _library\\shortsMusic is added (a different one
    per short while they last), and the video is queued as to-upload\\shorts\\<n>short.mp4 (ready-for-review).
    The quote (= YouTube title) comes from --quote-for "<file name>=<quote>", else from the file name."""
    images = sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXT)
    if not images:
        raise RuntimeError(f'No images (.png/.jpg/.jpeg/.webp) in {folder}')
    quotes = {}
    for item in args.quote_for or []:
        name, sep, quote = item.partition('=')
        if not sep or not quote.strip():
            raise RuntimeError(f'--quote-for needs "<file name>=<quote>", got: {item}')
        quotes[name.strip().lower()] = quote.strip()
    rotation = [] if (args.song or args.no_audio) else shorts_music_rotation()
    print(f'Making {len(images)} short(s) from the images in {folder}', file=sys.stderr)
    done = []
    for i, img in enumerate(images, 1):
        quote = quotes.get(img.name.lower()) or quotes.get(img.stem.lower()) or img.stem.replace('_', ' ').strip()
        spec = {'quote': quote, 'highlight': '', 'theme': args.theme or '', 'style': 'supplied-poster',
                'quote_origin': 'from_quote_for' if (img.name.lower() in quotes or img.stem.lower() in quotes)
                else 'from_file_name', 'original_image': img.name, 'source_folder': str(folder)}
        spec_file = img.with_suffix('.json')
        spec_file.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        if rotation:
            args.song = str(rotation[(i - 1) % len(rotation)])
        print(f'[{i}/{len(images)}] {img.name}  ->  "{quote}"', file=sys.stderr)
        try:
            done.append(str(short_from_poster(img, args)[0]))
        except (RuntimeError, OSError, subprocess.CalledProcessError) as e:
            print(f'ERROR: short from {img.name} failed: {e}', file=sys.stderr)
        finally:
            if rotation:
                args.song = None
    return done


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument('--images', type=int, metavar='N', help='Bulk: make N posters into finalVideos\\ShortImages')
    mode.add_argument('--videos', type=int, metavar='N',
                      help='Bulk: make N shorts from the oldest queued posters, painting any shortfall')
    mode.add_argument('--image', help='Make one short from this poster image (copied, not moved)')
    mode.add_argument('--dropoff', nargs='?', const=str(ROOT / 'dropOff'), metavar='FOLDER',
                      help='One short per ready-made poster image in dropOff\\ (or FOLDER); the images are moved')
    ap.add_argument('--quote-for', action='append', metavar='"FILE=QUOTE"',
                    help='With --dropoff: the quote (YouTube title) for an image, by file name; repeat per image. '
                         'Default: the file name')
    ap.add_argument('--no-generate', action='store_true', help='With --videos: only use queued posters, paint none')
    ap.add_argument('--theme', help='Optional focus (Courage, Discipline, Patience, Resilience, Wisdom...)')
    ap.add_argument('--quote', help='Exact quote to keep (max 15 words); generated if absent')
    ap.add_argument('--model', default=os.environ.get('OPENROUTER_MODEL', generate.DEFAULT_MODEL),
                    help='Text model for the spec')
    ap.add_argument('--cloud', '--openrouter', dest='cloud', action='store_true',
                    help='Draw posters with the OpenRouter image model instead of the local GPU model')
    ap.add_argument('--seed', type=int, help='Local model seed for a single poster (random if absent; saved in the JSON)')
    ap.add_argument('--image-model', default=os.environ.get('OPENROUTER_IMAGE_MODEL', 'google/gemini-3.1-flash-image'),
                    help='OpenRouter image model (only with --cloud)')
    ap.add_argument('--song', help='Audio (name in _library\\shortsMusic or _library\\songs, or a path); '
                                   'default: _library\\shortsMusic\\default.*, else random')
    ap.add_argument('--no-audio', action='store_true')
    ap.add_argument('--duration', type=float, default=55.0)
    ap.add_argument('--zoom', type=float, default=1.06, help='End zoom of the slow push-in (1.0 = static)')
    ap.add_argument('--out-dir', help='Output folder for a single short (default finalVideos\\Shorts\\Short<N>_<slug>)')
    args = ap.parse_args()
    if args.quote and len(generate.words(args.quote)) > 15:
        ap.error('Supplied quote exceeds the 15-word maximum')
    if (args.images or args.videos) and args.out_dir:
        ap.error('--out-dir is for a single short')
    if (args.images is not None and args.images < 1) or (args.videos is not None and args.videos < 1):
        ap.error('N must be at least 1')
    try:
        if args.image:
            video, spec = short_from_poster(Path(args.image), args, move=False)
            print(json.dumps(spec, ensure_ascii=False, indent=2))
            return 0
        if args.dropoff:
            if args.zoom == ap.get_default('zoom'):
                args.zoom = 1.03          # supplied posters have text near the edges; a gentler push-in keeps it whole
            done = shorts_from_images(Path(args.dropoff), args)
            print(json.dumps({'videos': done}, indent=2))
            return 0 if done else 1
        if args.images or not args.videos or (not args.no_generate and len(queued_images()) < args.videos):
            load_key()
        if args.images:
            print(f'Making {args.images} poster(s) into {IMAGES_DIR}', file=sys.stderr)
            made = paint(new_specs(args.images, args), IMAGES_DIR, args)
            print(json.dumps({'posters': [str(p) for p in made], 'requested': args.images}, indent=2))
            return 0 if len(made) == args.images else 1
        if args.videos:
            queue = queued_images()[:args.videos]
            missing = args.videos - len(queue)
            print(f'Making {args.videos} short(s): {len(queue)} from queued posters'
                  + (f', {missing} new' if missing and not args.no_generate else ''), file=sys.stderr)
            if missing and not args.no_generate:
                queue += paint(new_specs(missing, args), IMAGES_DIR, args)
            done = []
            for i, poster in enumerate(queue, 1):
                print(f'[{i}/{len(queue)}] {poster.name}', file=sys.stderr)
                try:
                    done.append(str(short_from_poster(poster, args)[0]))
                except (RuntimeError, OSError, subprocess.CalledProcessError) as e:
                    print(f'ERROR: short from {poster.name} failed: {e}', file=sys.stderr)
            print(json.dumps({'videos': done, 'requested': args.videos}, indent=2))
            return 0 if len(done) == args.videos else 1
        # single short: fresh spec -> poster -> video in finalVideos\Shorts\Short<N>_<slug>
        print('1/3 Generating poster spec...', file=sys.stderr)
        spec = new_specs(1, args)[0]
        out = Path(args.out_dir) if args.out_dir else OUT_ROOT / f'Short{next_short_number()}_{slug(spec["quote"])}'
        print('2/3 Drawing poster...', file=sys.stderr)
        made = paint([spec], out, args)
        if not made:
            raise RuntimeError('poster was not created (see the errors above)')
        print('3/3 Rendering video...', file=sys.stderr)
        args.out_dir = str(out)
        video, spec = short_from_poster(made[0], args)
        print(json.dumps(spec, ensure_ascii=False, indent=2))
    except (RuntimeError, KeyError, urllib.error.URLError, subprocess.CalledProcessError) as e:
        print(f'ERROR: {e}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
