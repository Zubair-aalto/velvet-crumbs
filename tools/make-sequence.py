#!/usr/bin/env python3
"""Build the frames for the scroll-played "Inside the cookie" section.

From Sara's own video (recommended: 4-8 s of a cookie being pulled apart):
    python3 tools/make-sequence.py --video clip.mov
From the shop photos (the stand-in used until a video exists):
    python3 tools/make-sequence.py --photos

Writes seq/f001.webp ... and seq/meta.json. The website reads meta.json,
so nothing in index.html needs to change when the frames are replaced.
Needs Pillow (pip install pillow); --video also needs ffmpeg.
"""
import argparse, json, os, shutil, subprocess, sys, tempfile
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'seq')
SIZE = 860           # frames are square, SIZE x SIZE; the page crops to fit
QUALITY = 62

# photo stand-in: (image, focal x, focal y, zoom start, zoom end) in 0-1 image fractions
STAGES = [
    ('nutella_choch_chip', .47, .60, 1.00, 1.30),
    ('main',               .52, .50, 1.05, 1.40),
    ('ruby_velvet_bliss',  .30, .56, 1.10, 1.45),
    ('mix_and_match_duo',  .50, .50, 1.20, 1.00),
]
PER_STAGE, FADE = 30, 10


def crop_square(im, fx, fy, zoom):
    """Square crop centred on (fx, fy), shrunk by zoom, kept inside the image."""
    w, h = im.size
    side = min(w, h) / zoom
    cx = min(max(fx * w, side / 2), w - side / 2)
    cy = min(max(fy * h, side / 2), h - side / 2)
    box = (cx - side / 2, cy - side / 2, cx + side / 2, cy + side / 2)
    return im.resize((SIZE, SIZE), Image.LANCZOS, box=box)


def ease(t):
    return t * t * (3 - 2 * t)


def from_photos():
    imgs = [Image.open(os.path.join(ROOT, 'img', s[0] + '.jpg')).convert('RGB') for s in STAGES]
    frames = []
    step = PER_STAGE - FADE
    total = step * (len(STAGES) - 1) + PER_STAGE
    for i in range(total):
        layers = []
        for k, (name, fx, fy, z0, z1) in enumerate(STAGES):
            start = k * step
            if start <= i < start + PER_STAGE:
                t = (i - start) / (PER_STAGE - 1)
                layers.append((k, start, crop_square(imgs[k], fx, fy, z0 + (z1 - z0) * ease(t))))
        frame = layers[0][2]
        if len(layers) > 1:     # cross-fade into the next stage
            a = ease((i - layers[1][1]) / FADE)
            frame = Image.blend(layers[0][2], layers[1][2], min(1, a))
        frames.append(frame)
    return frames


def from_video(path, count):
    if not shutil.which('ffmpeg'):
        sys.exit('ffmpeg is needed for --video')
    tmp = tempfile.mkdtemp()
    dur = float(subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
                                         '-of', 'csv=p=0', path]).strip())
    subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-vf',
                    f'fps={count / dur},crop=min(iw\\,ih):min(iw\\,ih),scale={SIZE}:{SIZE}',
                    os.path.join(tmp, 'v%04d.png')], check=True)
    files = sorted(os.listdir(tmp))[:count]
    frames = [Image.open(os.path.join(tmp, f)).convert('RGB') for f in files]
    shutil.rmtree(tmp)
    return frames


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument('--video')
    g.add_argument('--photos', action='store_true')
    ap.add_argument('--frames', type=int, default=120, help='frames to take from the video')
    a = ap.parse_args()
    frames = from_video(a.video, a.frames) if a.video else from_photos()
    shutil.rmtree(OUT, ignore_errors=True)
    os.makedirs(OUT)
    for i, f in enumerate(frames, 1):
        f.save(os.path.join(OUT, f'f{i:03d}.webp'), 'WEBP', quality=QUALITY, method=6)
    with open(os.path.join(OUT, 'meta.json'), 'w') as fh:
        json.dump({'count': len(frames), 'size': SIZE, 'source': 'video' if a.video else 'photos'}, fh)
    mb = sum(os.path.getsize(os.path.join(OUT, x)) for x in os.listdir(OUT)) / 1e6
    print(f'{len(frames)} frames written to seq/ ({mb:.1f} MB)')


if __name__ == '__main__':
    main()
