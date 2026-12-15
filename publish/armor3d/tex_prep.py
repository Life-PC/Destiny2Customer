"""python tex_prep.py <charm root> <out dir> [hash ...]  (no hashes = every exported item)
→ <out>/_tex/<part>_detail.png (grey detail, 512) and <part>_dye.png (dyemap, 256) for piece_convert.py"""
import sys, os, glob, numpy as np
from PIL import Image
ROOT, OUT = sys.argv[1], sys.argv[2]; os.makedirs(f'{OUT}/_tex', exist_ok=True)
hs = sys.argv[3:] or [os.path.basename(d) for d in glob.glob(f'{ROOT}/*') if os.path.isdir(d)]
def lin(x): return np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4)
def srgb(x): x = np.clip(x, 0, 1); return np.where(x <= 0.0031308, x * 12.92, 1.055 * x ** (1 / 2.4) - 0.055)
n = 0
for h in hs:
    for alb in glob.glob(f'{ROOT}/{h}/Textures/*_albedo.png'):
        part = os.path.basename(alb)[:-11]; dp = f'{OUT}/_tex/{part}_detail.png'
        if not os.path.exists(dp):
            x = np.asarray(Image.open(alb).convert('RGB').resize((512, 512), Image.LANCZOS)).astype(np.float32) / 255
            L = lin(x).mean(-1); d = np.clip(L / max(float(np.median(L)), 1e-3), 0, 1.6) * 0.8
            Image.fromarray((srgb(d) * 255).astype(np.uint8)).convert('RGB').save(dp); n += 1
        dye = alb.replace('_albedo', '_dyemap'); mp = f'{OUT}/_tex/{part}_dye.png'
        if os.path.exists(dye) and not os.path.exists(mp):
            Image.open(dye).convert('RGB').resize((256, 256), Image.BILINEAR).save(mp)
print('textures', n)
