"""Auto recolour any extracted enemy: find the colour constants in each material's cb0 (sensitivity bake),
group them into roles (main / dark / light) and swap them for an element theme; re-bake; write glb.
python recolor_auto.py <enemy dir> <out dir> <theme>"""
import sys, json, os, struct, io, colorsys, numpy as np
from PIL import Image
sys.path.insert(0, 'D:/作業用/D2Mobius/tools')
import d2shader_bake as B

THEMES = {
 'arc':    {'main': (0.10, 0.45, 1.00), 'dark': (0.01, 0.02, 0.10), 'light': (1.00, 0.80, 0.25)},
 'solar':  {'main': (1.00, 0.45, 0.02), 'dark': (0.15, 0.00, 0.00), 'light': (0.95, 0.92, 0.85)},
 'void':   {'main': (0.50, 0.10, 1.00), 'dark': (0.03, 0.00, 0.06), 'light': (0.20, 0.95, 0.85)},
 'strand': {'main': (0.10, 0.80, 0.15), 'dark': (0.00, 0.05, 0.02), 'light': (0.95, 0.95, 0.95)},
 'stasis': {'main': (0.35, 0.80, 1.00), 'dark': (0.02, 0.04, 0.15), 'light': (0.95, 0.98, 1.00)},
}
def lum(c): return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
def sat(c): mx = max(c); return 0 if mx < 1e-4 else (mx - min(c)) / mx

def load(D, mh):
    mj = json.load(open(f'{D}/materials/{mh}.json', encoding='utf-8'))
    px = mj['Material'].get('Pixel') or {}
    hp = f"{D}/shaders/HLSL/PS_{px.get('Hash')}.hlsl"
    if not os.path.exists(hp): return None
    tex = {}
    for s, t in (px.get('Textures') or {}).items():
        p = f"{D}/textures/{t['Hash']}.png"
        if os.path.exists(p) and t.get('Dimension') == '2D': tex[int(s)] = B.Tex(p, t.get('Colorspace') == 'sRGB')
    class M:
        def sample(self, uv): return np.full((4, uv.shape[1]), 0.5, np.float32)
    return open(hp, encoding='utf-8', errors='ignore').read(), px.get('CBuffers') or [], [tex.get(i, M()) for i in range(16)]

def colour_slots(h, cb, tx, res=96):
    base, _ = B.run(h, cb, tx, res); out = []
    for i, c in enumerate(cb):
        if c['W'] != 1.0 or not all(0 <= c[k] <= 4 for k in 'XYZ') or max(c[k] for k in 'XYZ') < 0.02: continue
        cb2 = [dict(x) for x in cb]; cb2[i].update(X=0.0, Y=1.0, Z=0.0)
        img, _ = B.run(h, cb2, tx, res)
        frac = float((np.abs(np.nan_to_num(img - base)).sum(-1) > 0.02).mean())
        if frac > 0.01: out.append((i, (c['X'], c['Y'], c['Z']), frac))
    return out

def colourise(rgb, pal, k=0.65):
    # keep luminance, pull hue toward the theme: dark -> theme dark, mid -> main, bright -> light
    L = (rgb @ np.array([0.2126, 0.7152, 0.0722], np.float32))[..., None]
    m, d, l = (np.array(pal[x], np.float32) for x in ('main', 'dark', 'light'))
    def norm(c): return c / max(0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2], 1e-4)
    t = np.clip(L / 0.35, 0, 1)
    tint = np.where(t < 0.5, norm(d) * (1 - 2 * t) + norm(m) * 2 * t, norm(m) * (2 - 2 * t) + norm(l) * (2 * t - 1))
    return np.clip(rgb * (1 - k) + np.clip(tint * L, 0, 1) * k, 0, 1)

if __name__ == '__main__':
    D, OUT, TH = sys.argv[1:4]; pal = THEMES[TH]; os.makedirs(OUT, exist_ok=True)
    b = open(f'{D}/model.glb', 'rb').read()
    jl = struct.unpack('<I', b[12:16])[0]; g = json.loads(b[20:20 + jl]); bin_ = b[20 + jl + 8:]
    ti = json.load(open(f'{D}/textures_index.json', encoding='utf-8'))
    mats = {}
    for im in g.get('images', []):
        mh = im['name']
        if ti.get(mh, {}).get('fx'): continue
        L = load(D, mh)
        if L: mats[mh] = (im, L, colour_slots(*L))
    # colour roles by luminance rank over the whole enemy: brightest = light, < 30% of it = dark, rest = main;
    # the theme colour is scaled to the geometric mean of the original and theme luminance (keeps the shading design)
    weight = {}
    for mh, (_, _, sl) in mats.items():
        for i, c, f in sl:
            k = tuple(round(x, 3) for x in c)
            if lum(k) > 0.004 and sat(k) >= 0.2: weight[k] = weight.get(k, 0) + f
    role = {}
    if weight:
        lmax = max(map(lum, weight)); top = max(weight, key=lum)
        for k in weight: role[k] = 'light' if k == top else 'dark' if lum(k) < 0.3 * lmax else 'main'
    def target(k):
        return pal[role[k]]
    print('roles', {str(k): (r, round(weight[k], 2), [round(x,3) for x in target(k)]) for k, r in role.items()})
    newimg = {}
    for mh, (im, (h, cb, tx), sl) in mats.items():
        cb2 = [dict(x) for x in cb]; n = 0
        for i, c, f in sl:
            r = role.get(tuple(round(x, 3) for x in c))
            if r: cb2[i]['X'], cb2[i]['Y'], cb2[i]['Z'] = target(tuple(round(x, 3) for x in c)); n += 1
        if not n and len(weight) >= 2: continue
        rgb, _ = B.run(h, cb2, tx, 512)
        if len(weight) < 2: rgb = colourise(np.nan_to_num(rgb), pal)
        a = (np.clip(B.lin_to_srgb(np.clip(np.nan_to_num(rgb), 0, 1)), 0, 1) * 255).astype(np.uint8)
        bio = io.BytesIO(); Image.fromarray(a).save(bio, 'PNG'); newimg[im['bufferView']] = bio.getvalue()
    chunks, off = [], 0
    for i, bv in enumerate(g['bufferViews']):
        data = newimg.get(i, bin_[bv.get('byteOffset', 0): bv.get('byteOffset', 0) + bv['byteLength']])
        pad = (-off) % 4; chunks.append(b'\0' * pad); off += pad
        bv['byteOffset'] = off; bv['byteLength'] = len(data); chunks.append(data); off += len(data)
    nb = b''.join(chunks); nb += b'\0' * ((-len(nb)) % 4); g['buffers'][0]['byteLength'] = len(nb)
    g.setdefault('asset', {})['extras'] = {'d2m_recolor': TH}
    js = json.dumps(g, separators=(',', ':')).encode(); js += b' ' * ((-len(js)) % 4)
    open(f'{OUT}/model.glb', 'wb').write(struct.pack('<III', 0x46546C67, 2, 28 + len(js) + len(nb)) + struct.pack('<I', len(js)) + b'JSON' + js + struct.pack('<I', len(nb)) + b'BIN\0' + nb)
    print('wrote', OUT, len(newimg), 'textures')
