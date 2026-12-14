"""Recolour an extracted enemy: swap the shader's colour constants (cb0) per a palette, re-bake albedo, write a new glb.
python recolor.py <enemy dir> <out dir> <theme>"""
import sys, json, os, struct, io, numpy as np
from PIL import Image
sys.path.insert(0, 'D:/作業用/D2Mobius/tools')
import d2shader_bake as B
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sens import load  # noqa (sens.py guarded below)

# original colour (linear, from cb0) -> role
ROLES = {(0.946, 0.546, 0.371): 'main', (0.216, 0.05, 0.05): 'dark', (0.381, 0.799, 0.644): 'light',
         (0.419, 0.204, 0.08): 'metal'}
THEMES = {   # linear RGB, luminance kept close to the original roles
 'arc':   {'main': (0.30, 0.66, 1.00), 'dark': (0.02, 0.05, 0.22), 'light': (0.62, 0.78, 0.92), 'metal': (0.20, 0.30, 0.50)},
 'solar': {'main': (1.00, 0.58, 0.10), 'dark': (0.40, 0.02, 0.01), 'light': (0.95, 0.76, 0.45), 'metal': (0.50, 0.22, 0.05)},
 'void':  {'main': (0.62, 0.32, 1.00), 'dark': (0.10, 0.01, 0.20), 'light': (0.74, 0.66, 0.96), 'metal': (0.30, 0.15, 0.45)},
 'strand':{'main': (0.25, 0.85, 0.30), 'dark': (0.01, 0.14, 0.06), 'light': (0.70, 0.90, 0.62), 'metal': (0.18, 0.35, 0.12)},
 'arc2':   {'main': (0.10, 0.45, 1.00), 'dark': (0.01, 0.02, 0.10), 'light': (1.00, 0.80, 0.25), 'metal': (0.80, 0.60, 0.15)},
 'solar2': {'main': (1.00, 0.45, 0.02), 'dark': (0.15, 0.00, 0.00), 'light': (0.95, 0.92, 0.85), 'metal': (0.70, 0.70, 0.72)},
 'void2':  {'main': (0.50, 0.10, 1.00), 'dark': (0.03, 0.00, 0.06), 'light': (0.20, 0.95, 0.85), 'metal': (0.25, 0.85, 0.75)},
 'strand2':{'main': (0.10, 0.80, 0.15), 'dark': (0.00, 0.05, 0.02), 'light': (0.95, 0.95, 0.95), 'metal': (0.85, 0.85, 0.85)},
}
def role(c):
    for k, r in ROLES.items():
        if all(abs(c[a] - k[i]) < 2e-3 for i, a in enumerate('XYZ')): return r
D, OUT, TH = sys.argv[1:4]; pal = THEMES[TH]
os.makedirs(OUT, exist_ok=True)
b = open(f'{D}/model.glb', 'rb').read()
jl = struct.unpack('<I', b[12:16])[0]; g = json.loads(b[20:20 + jl]); bin_ = b[20 + jl + 8:]
newimg = {}
for im in g['images']:
    mh = im['name']
    h, cb, tx = load(mh)
    cb2 = [dict(x) for x in cb]; n = 0
    for c in cb2:
        if c['W'] == 1.0 and (r := role(c)): c['X'], c['Y'], c['Z'] = pal[r]; n += 1
    if not n: continue
    rgb, _ = B.run(h, cb2, tx, 512)
    a = (np.clip(B.lin_to_srgb(np.clip(rgb, 0, 1)), 0, 1) * 255).astype(np.uint8)
    Image.fromarray(a).save(f'{OUT}/{mh}.png')
    bio = io.BytesIO(); Image.fromarray(a).save(bio, 'PNG'); newimg[im['bufferView']] = bio.getvalue()
    print(mh, 'swapped', n, flush=True)
# rebuild BIN with replaced image bufferViews
chunks, off = [], 0
for i, bv in enumerate(g['bufferViews']):
    data = newimg.get(i, bin_[bv.get('byteOffset', 0): bv.get('byteOffset', 0) + bv['byteLength']])
    pad = (-off) % 4; chunks.append(b'\0' * pad); off += pad
    bv['byteOffset'] = off; bv['byteLength'] = len(data); chunks.append(data); off += len(data)
nb = b''.join(chunks); nb += b'\0' * ((-len(nb)) % 4); g['buffers'][0]['byteLength'] = len(nb)
g.setdefault('asset', {})['extras'] = {'d2m_recolor': TH}
js = json.dumps(g, separators=(',', ':')).encode(); js += b' ' * ((-len(js)) % 4)
out = struct.pack('<III', 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(nb)) + struct.pack('<I', len(js)) + b'JSON' + js + struct.pack('<I', len(nb)) + b'BIN\0' + nb
open(f'{OUT}/model.glb', 'wb').write(out); print('wrote', OUT, len(out))
