#!/usr/bin/env python3
"""Generate a Warrior's Path poster spec with OpenRouter (stdlib only).

"Warrior collection" style (2026-11-28): every poster freely picks a warrior culture, environment,
palette, atmosphere, weather, time, art style, pose and camera, plus one original quote. The scene is
painted by the local model from `scene_prompt`; the quote is composited in Palatino by local_poster.py.
Pass `avoid` (recent specs) so consecutive posters differ substantially.
"""
import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

ENDPOINT = 'https://openrouter.ai/api/v1/chat/completions'
DEFAULT_MODEL = 'openai/gpt-6-luna'          # openrouter/auto sometimes returns empty content (memory I-031)
FALLBACK_MODEL = 'openrouter/auto'
FIELDS = ('quote', 'highlight', 'warrior', 'environment', 'palette', 'atmosphere', 'weather', 'time_of_day',
          'art_style', 'pose', 'camera', 'text_position', 'scene_prompt', 'text_color', 'accent_color', 'scrim')
HEX = re.compile(r'^#[0-9A-Fa-f]{6}$')

INSTRUCTIONS = '''You are the art director of an exclusive collection of premium, cinematic inspirational warrior posters for YouTube Shorts and Instagram Reels (vertical 9:16, 1080x1920).
Theme: warrior philosophy - courage, discipline, resilience, wisdom, patience, self-mastery, inner strength. Every poster has ONE warrior as the central subject and conveys emotional depth, determination, solitude and purpose.

For each poster independently choose a FRESH combination (examples are inspiration, not a fixed list):
- warrior: samurai, ronin, viking, spartan hoplite, mongol horse archer, medieval knight, celtic warrior, persian immortal, zulu or maasai warrior, shaolin or tibetan warrior monk, aztec jaguar warrior, fantasy guardian...
- environment: ancient forest, frozen tundra, desert dunes, abandoned temple, tropical jungle, stormy coastline, volcanic field, ancient city ruins, mystical realm, river ford, bamboo grove...
- palette (crimson and gold, emerald and black, purple and silver, turquoise and bronze, monochrome, icy blue, amber, pastel, vivid complementary...), atmosphere (peaceful, mysterious, heroic, melancholic, powerful, spiritual, hopeful, contemplative), weather (snow, rain, fog, thunderstorm, clear, strong wind, drifting embers or particles), time_of_day (sunrise, midday, sunset, twilight, midnight, moonlight)
- art_style: cinematic realism, oil painting, japanese ink wash, epic fantasy art, stylised illustration, anime-inspired, dramatic silhouette art
- pose: meditating, kneeling, walking, standing, resting, contemplating, travelling, training
- camera: vary angle, distance and placement (low angle, high angle, wide establishing shot, medium shot, over-the-shoulder, profile, from behind, off-centre).
AVOID the cliches: warrior standing on a cliff, overlooking mountains, or facing a sunset. No graphic violence, gore, blood or corpses.

Quote: ONE new original line, 6-12 words (max 15), about perseverance, courage, self-mastery, wisdom, patience, purpose or growth. Emotionally powerful and memorable, not a generic motivational cliche, no author attribution, correct spelling. If the user supplies a quote, keep it EXACTLY.
highlight: 1-3 consecutive words copied verbatim from the quote (the emotional core); shown in the accent colour.

text_position: "top" or "bottom" - the third of the frame reserved for the quote. The scene must leave that third calm and uncluttered (open sky, mist, dark water, plain ground, shadow) with the warrior in the other two thirds.
scene_prompt: an image-model prompt of 30-42 words MAXIMUM (the model reads only ~60 words), comma-separated visual phrases only, in this order: art style, camera with "full body, small figure", "lone <warrior>" placed in the other two thirds, then "calm empty <sky/mist/ground> in the upper third" (or lower third, matching text_position) within the first 25 words, then clothing, pose, environment, weather, light and palette. Exactly one person, not a close-up. No words, letters, text or signs in the image.
text_color: a light hex colour for the quote that fits the palette (e.g. #F3EEDD). accent_color: a saturated hex accent for the highlight (e.g. #E8B84A). scrim: a very dark hex tint of the palette for the shade behind the text (e.g. #03100A).

Return ONLY a JSON object with string fields: ''' + ', '.join(FIELDS) + '.'


def words(s):
    return re.findall(r"\b[\w]+(?:['’\-][\w]+)*\b", s, re.UNICODE)


def extract_object(s):
    s = s.strip()
    if s.startswith('```'):
        s = re.sub(r'^```(?:json)?\s*|\s*```$', '', s, flags=re.I).strip()
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        start, end = s.find('{'), s.rfind('}')
        if start < 0 or end < start:
            raise ValueError('OpenRouter did not return a JSON object')
        return json.loads(s[start:end + 1])


def avoid_text(avoid):
    """Short summary of recent posters so the model picks something substantially different."""
    rows = []
    for s in (avoid or [])[-12:]:
        rows.append(' | '.join(str(s.get(k, '')) for k in ('warrior', 'environment', 'palette', 'art_style', 'camera', 'quote')))
    return '\n'.join(f'- {r}' for r in rows) or '- (none yet)'


def call_openrouter(theme, quote, model, attempt, avoid):
    key = os.environ.get('apiZenWarriorOpenRouter')
    if not key:
        raise RuntimeError('Set apiZenWarriorOpenRouter first. No static defaults are substituted.')
    request_text = (f'Theme focus: {theme or "your choice"}. Supplied exact quote: '
                    f'{json.dumps(quote) if quote else "NONE; write a new one"}. Variation attempt: {attempt}.\n'
                    f'Recent posters (warrior | environment | palette | art style | camera | quote). Make this one '
                    f'substantially different in warrior, region, environment, palette, style, composition and message:\n'
                    f'{avoid_text(avoid)}')
    payload = {'model': model, 'temperature': 0.95, 'max_tokens': 1500,
               'messages': [{'role': 'system', 'content': INSTRUCTIONS}, {'role': 'user', 'content': request_text}]}
    req = urllib.request.Request(ENDPOINT, data=json.dumps(payload).encode(),
        headers={'Authorization': f'Bearer {key}', 'Content-Type': 'application/json', 'HTTP-Referer': 'https://openrouter.ai/', 'X-Title': 'Warriors Path Skill'}, method='POST')
    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            data = json.load(resp)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f'OpenRouter HTTP {e.code}: {e.read().decode("utf-8", "replace")[:400]}') from e
    choice = (data.get('choices') or [{}])[0]
    content = (choice.get('message') or {}).get('content')
    if not content:   # I-031: routed reasoning models can spend max_tokens and return None
        raise ValueError(f'empty content from {data.get("model")} (finish_reason {choice.get("finish_reason")})')
    result = extract_object(content)
    if not isinstance(result, dict) or any(not isinstance(result.get(k), str) or not result[k].strip() for k in FIELDS):
        missing = [k for k in FIELDS if not isinstance(result.get(k), str) or not result[k].strip()] if isinstance(result, dict) else FIELDS
        raise ValueError(f'Incomplete creative specification (missing {", ".join(missing)})')
    return result


def validate(data, exact_quote):
    if exact_quote and data['quote'].strip() != exact_quote.strip():
        raise ValueError('Generated response changed the exact supplied quote')
    n = len(words(data['quote']))
    if not 1 <= n <= 15:
        raise ValueError(f'Quote must have 1-15 words (received {n})')
    if not exact_quote and n < 5:
        raise ValueError(f'Generated quote is too short ({n} words)')
    hl = words(data['highlight'])
    if not 1 <= len(hl) <= 3 or data['highlight'].strip().rstrip('.,;:!').casefold() not in data['quote'].casefold():
        raise ValueError('Highlight must be 1-3 consecutive words in the quote')
    if data['text_position'].strip().lower() not in ('top', 'bottom'):
        raise ValueError('text_position must be top or bottom')
    for k in ('text_color', 'accent_color', 'scrim'):
        if not HEX.match(data[k].strip()):
            raise ValueError(f'{k} must be a #RRGGBB colour')


def build_prompt(d):
    """Prompt for the cloud image model (--cloud), which draws the lettering itself."""
    where = 'upper' if d['text_position'] == 'top' else 'lower'
    return (f'Create a premium, cinematic inspirational warrior poster. Vertical 9:16, 1080x1920. '
            f'Art style: {d["art_style"]}. Scene: {d["scene_prompt"]}. Palette: {d["palette"]}; atmosphere: {d["atmosphere"]}. '
            f'Exactly one warrior, unobstructed. Reserve the {where} third of the frame for typography over a calm, darkened area. '
            f'Render this quote EXACTLY, with no other wording, centred, in an elegant bold Palatino-style serif, '
            f'light colour {d["text_color"]}: \'{d["quote"].strip()}\'. Show the exact phrase \'{d["highlight"].strip()}\' '
            f'in {d["accent_color"]}. Keep text inside the central 80% width, away from the top 10% and bottom 18% of the frame. '
            f'No watermarks, logos, UI, author attribution, extra text, gore or distorted anatomy.')


def generate_spec(theme=None, quote=None, model=DEFAULT_MODEL, avoid=None):
    """One OpenRouter-generated poster spec (one quote). Retries, then falls back to FALLBACK_MODEL."""
    last_error, result = None, None
    models = [model] + ([FALLBACK_MODEL] if model != FALLBACK_MODEL else [])
    for m in models:
        for attempt in range(1, 4):
            try:
                result = call_openrouter(theme, quote, m, attempt, avoid)
                validate(result, quote)
                model = m
                break
            except ValueError as e:
                last_error, result = e, None
                print(f'spec attempt {attempt} with {m} failed: {e}', file=sys.stderr)
        if result:
            break
    if not result:
        raise RuntimeError(f'OpenRouter failed validation: {last_error}')
    for k in FIELDS:
        result[k] = result[k].strip()
    result['text_position'] = result['text_position'].lower()
    result['highlight'] = result['highlight'].rstrip('.,;:!')
    result['theme'] = theme or ''
    result['style'] = 'warrior-collection-v1'
    result['quote_origin'] = 'user_supplied_unverified' if quote else 'original_generated'
    result['format'] = '9:16 / 1080x1920'
    result['model_requested'] = model
    result['image_prompt'] = build_prompt(result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--theme', help='Optional focus, e.g. Courage, Discipline, Patience, Resilience, Wisdom')
    parser.add_argument('--quote', help='Exact quote to keep (max 15 words); if absent OpenRouter generates it')
    parser.add_argument('--model', default=os.environ.get('OPENROUTER_MODEL', DEFAULT_MODEL))
    parser.add_argument('--output', help='Optional path for JSON output')
    args = parser.parse_args()
    if args.quote and len(words(args.quote)) > 15:
        parser.error('Supplied quote exceeds the 15-word maximum')
    try:
        result = generate_spec(args.theme, args.quote, args.model)
        rendered = json.dumps(result, ensure_ascii=False, indent=2)
        if args.output:
            Path(args.output).write_text(rendered + '\n', encoding='utf-8')
        print(rendered)
    except (RuntimeError, KeyError, urllib.error.URLError) as e:
        print(f'ERROR: {e}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
