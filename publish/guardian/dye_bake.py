"""Colour Guardian armour from its gear textures with our own dye palette.
albedo (grey detail) x dye colour chosen by the dyemap: alpha splits armour (>= .5) from undersuit/cloth,
R / G / B = primary / secondary / worn-metal masks. python dye_bake.py <charm export root> <out dir> [palette]"""
import sys, os, glob, json, numpy as np
from PIL import Image
# dye slot by the dyemap colour (seen on the model): black = armour plates, red = armour accents, yellow = cloth,
# green = cloth accents, cyan = undersuit / boots, blue = undersuit accents. Pixels blend between the nearest slots.
SLOTS = {'armor': (0, 0, 0), 'armor2': (1, 0, 0), 'cloth': (1, 1, 0), 'cloth2': (0, 1, 0), 'suit': (0, 1, 1), 'suit2': (0, 0, 1)}
PALETTES = {   # linear RGB
 'titan_hero': {'armor': (0.80, 0.78, 0.72), 'armor2': (0.50, 0.03, 0.03), 'cloth': (0.05, 0.05, 0.06),
                'cloth2': (0.22, 0.01, 0.01), 'suit': (0.09, 0.10, 0.12), 'suit2': (0.30, 0.31, 0.34)},
}
def _hex(h): c = np.array([int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]); return tuple(np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4))
# hunter / warlock follow the game's pixel-sprite palettes (battle/sprites.js GUARDIAN_PALETTES), given in sRGB
for _n, _p in {'hunter_hero': {'armor': '#aeb6c4', 'armor2': '#3aa0e8', 'cloth': '#3a4766', 'cloth2': '#2b3550', 'suit': '#232a3e', 'suit2': '#c9ced8'},
               'warlock_hero': {'armor': '#f0b42a', 'armor2': '#2f78e0', 'cloth': '#232236', 'cloth2': '#f0b42a', 'suit': '#1d1d29', 'suit2': '#ffe08a'}}.items():
    PALETTES[_n] = {k: _hex(v) for k, v in _p.items()}
def lin(a): return np.where(a <= 0.04045, a / 12.92, ((a + 0.055) / 1.055) ** 2.4)
def srgb(a): a = np.clip(a, 0, 1); return np.where(a <= 0.0031308, a * 12.92, 1.055 * a ** (1 / 2.4) - 0.055)
root, out = sys.argv[1], sys.argv[2]; P = PALETTES[sys.argv[3] if len(sys.argv) > 3 else 'titan_hero']
os.makedirs(out, exist_ok=True)
json.dump({k: [float(x) for x in srgb(np.array(v))] for k, v in P.items()}, open(f'{out}/palette.json', 'w'))   # sRGB, for assemble.py
for alb in glob.glob(f'{root}/*_1/Textures/*_albedo.png'):
    part = os.path.basename(alb)[:-11]
    a = np.asarray(Image.open(alb).convert('RGB')).astype(np.float32) / 255
    H, W = a.shape[:2]
    if not os.path.exists(alb.replace('_albedo', '_dyemap')):   # exotics: fixed colours, no dye slots → keep the albedo
        L = lin(a).mean(-1); det = np.clip(L / max(float(np.median(L)), 1e-3), 0, 1.6) * 0.8   # grey detail ~0.8: assemble.py multiplies the per-vertex slot colour
        Image.fromarray((srgb(det) * 255).astype(np.uint8)).convert('RGB').resize((1024, 1024), Image.LANCZOS).save(f'{out}/{part}.png')
        open(f'{out}/{part}.nodye', 'w').close(); print(part, 'no dyemap: vertex slots'); continue
    d = np.asarray(Image.open(alb.replace('_albedo', '_dyemap')).convert('RGBA').resize((W, H), Image.BILINEAR)).astype(np.float32) / 255
    L = lin(a).mean(-1, keepdims=True)
    detail = np.clip(L / max(float(np.median(L)), 1e-3), 0, 2.5)          # albedo as shading detail around 1
    proto = np.array(list(SLOTS.values()), np.float32); cols = np.array([P[k] for k in SLOTS], np.float32)
    d2 = ((d[..., None, :3] - proto) ** 2).sum(-1)                      # H x W x 6
    wgt = np.exp(-d2 / 0.08); wgt /= wgt.sum(-1, keepdims=True)
    col = wgt @ cols
    rgb = srgb(col * detail)
    Image.fromarray((rgb * 255).astype(np.uint8)).resize((1024, 1024), Image.LANCZOS).save(f'{out}/{part}.png')
    print(part, 'done')
