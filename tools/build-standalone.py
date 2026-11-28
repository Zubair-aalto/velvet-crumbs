#!/usr/bin/env python3
"""Build velvet-crumbs-standalone.html: one file with every image embedded.
Pause banner and coupons need server.py, so they are inactive in this file."""
import base64, io, json, os, re
from PIL import Image
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
s = open('index.html', encoding='utf-8').read()
imgs = {}
for f in sorted(os.listdir('img')):
    if f.endswith('.jpg'):
        im = Image.open('img/' + f).convert('RGB'); im.thumbnail((1000, 1000))
        b = io.BytesIO(); im.save(b, 'JPEG', quality=74, optimize=True)
        imgs[f[:-4]] = 'data:image/jpeg;base64,' + base64.b64encode(b.getvalue()).decode()
meta = json.load(open('seq/meta.json'))
frames = []
for i in range(1, meta['count'] + 1, 3):              # every 3rd frame keeps the file small
    im = Image.open(f'seq/f{i:03d}.webp'); im.thumbnail((720, 720))
    b = io.BytesIO(); im.save(b, 'WEBP', quality=60)
    frames.append('data:image/webp;base64,' + base64.b64encode(b.getvalue()).decode())
assert "img:`img/${img}.jpg`" in s
s = s.replace("img:`img/${img}.jpg`", "img:IMGS[img]")
s = re.sub(r'<link[^>]*rel="preload"[^>]*img/[^>]*>\n?', '', s)
s = re.sub(r'img/([A-Za-z0-9_]+)\.jpg', lambda m: imgs.get(m.group(1), m.group(0)), s)
s = s.replace('<script>\n/* =====', '<script>\nconst IMGS = ' + json.dumps(imgs) + ';\nconst SEQ_FRAMES = ' + json.dumps(frames) + ';\n/* =====', 1)
assert 'const IMGS' in s and 'const SEQ_FRAMES' in s
open('velvet-crumbs-standalone.html', 'w', encoding='utf-8').write(s)
print(f'{len(s) / 1e6:.1f} MB, {len(frames)} sequence frames')
