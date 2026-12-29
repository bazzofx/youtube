#!/usr/bin/env python3
r"""Local open-source image generation (SDXL / Juggernaut XL v9 via diffusers) on this PC's GPU.

This is the DEFAULT image engine for short-create and video-create; OpenRouter is used only with --cloud.

It needs the local venv (diffusers; reuses the system CUDA torch):
    C:\Users\joker\localimage\.venv\Scripts\python.exe   (override with env LOCAL_IMAGE_PYTHON)
Stdlib scripts (make_short.py, generate_bg.py) call it through run_local(), which starts that venv.

CLI:
    <venv python> _tools/local_image.py --prompt "..." --width 1344 --height 768 --out dropOff/x.png
"""
import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

MODEL = os.environ.get('LOCAL_IMAGE_MODEL', 'RunDiffusion/Juggernaut-XL-v9')
VENV_PY = os.environ.get('LOCAL_IMAGE_PYTHON', r'C:\Users\joker\localimage\.venv\Scripts\python.exe')
HERE = Path(os.path.abspath(__file__))
_PIPE = None
DEFAULT_NEGATIVE = ('text, letters, words, caption, watermark, logo, signature, frame, border, ui, modern objects, '
                    'deformed hands, extra limbs, blurry, lowres, cartoon, anime, 3d render')


def free_vram():
    """Unload Ollama models from the GPU (8 GB card); they reload by themselves on the next request."""
    ollama = shutil.which('ollama')
    if not ollama:
        return
    try:
        ps = subprocess.run([ollama, 'ps'], capture_output=True, text=True, timeout=20).stdout.splitlines()[1:]
        for line in ps:
            if line.split():
                subprocess.run([ollama, 'stop', line.split()[0]], capture_output=True, timeout=60)
                print(f'unloaded Ollama model {line.split()[0]} to free VRAM', file=sys.stderr)
    except (OSError, subprocess.SubprocessError):
        pass


def generate(prompt, width, height, out, negative=DEFAULT_NEGATIVE, steps=28, seed=7, guidance=5.5):
    """Generate one image in-process (must run inside the venv) and save it to `out`."""
    import torch
    from diffusers import StableDiffusionXLPipeline, DPMSolverMultistepScheduler
    global _PIPE
    free_vram()
    if _PIPE is None:                    # loaded once per process, so batches skip the reload
        _PIPE = StableDiffusionXLPipeline.from_pretrained(MODEL, dtype=torch.float16, variant='fp16', use_safetensors=True)
        _PIPE.scheduler = DPMSolverMultistepScheduler.from_config(_PIPE.scheduler.config, use_karras_sigmas=True)
        _PIPE.enable_model_cpu_offload()      # keep only the active part on the GPU
        _PIPE.vae.enable_tiling()
    pipe = _PIPE
    t = time.time()
    img = pipe(prompt, negative_prompt=negative, width=width, height=height, num_inference_steps=steps,
               guidance_scale=guidance, generator=torch.Generator('cpu').manual_seed(seed)).images[0]
    print(f'local image ({MODEL}): {width}x{height}, {steps} steps, seed {seed}, {time.time() - t:.0f}s', file=sys.stderr)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out)
    return out


def run_local(script, *args):
    """Run `script` (a .py path) with the local venv python; raises RuntimeError if the venv is missing."""
    if not Path(VENV_PY).is_file():
        raise RuntimeError(f'Local image venv not found: {VENV_PY}. Set LOCAL_IMAGE_PYTHON, or use --cloud.')
    subprocess.run([VENV_PY, str(script), *map(str, args)], check=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--prompt', required=True)
    ap.add_argument('--negative', default=DEFAULT_NEGATIVE)
    ap.add_argument('--width', type=int, default=1344)
    ap.add_argument('--height', type=int, default=768)
    ap.add_argument('--steps', type=int, default=28)
    ap.add_argument('--seed', type=int, default=7)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    generate(a.prompt, a.width, a.height, a.out, a.negative, a.steps, a.seed)
    return 0


if __name__ == '__main__':
    sys.exit(main())
