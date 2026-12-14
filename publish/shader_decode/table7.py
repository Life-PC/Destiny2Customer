import sys, json, numpy as np, io, contextlib, warnings; warnings.filterwarnings('ignore')
sys.path.insert(0, '.')
from sh7 import *
from surf7 import surface_params, SHADERS
with contextlib.redirect_stdout(io.StringIO()):
    from summary import TARGETS
q = lambda a: '/'.join(f'{x:.2f}' for x in np.percentile(a, [10, 50, 90]))
rows = {}
for e, ms in TARGETS.items():
    for m in ms:
        ti = json.load(open(f'{R}/{e}/textures_index.json', encoding='utf-8'))[m]; ps = 'PS_' + ti['pixel_shader']
        if ps not in SHADERS: continue
        cb = cbv(e, m); tx = textures(e, m); uv, h = samples(e, m, N=30000)
        T = lambda i, u: (tx[i].sample(u) if i in tx else np.full((4, u.shape[1]), .5))
        f = surface_params(ps, T, cb, np.stack([uv[:, 0], uv[:, 1] - 1.0]), h, 1.0)
        mt = np.clip(f['metal'], 0, 1); mm = mt > 0.5
        if f['smooth'] is None: line = f"cloth c={f['cloth_c']:.2f} (len {f['lenf']:.4f}) | metal {np.median(mt):.2f} | ao {q(f['ao'])}"
        else:
            line = f"smooth {q(f['smooth'])} | metal med {np.median(mt):.2f} >0.5: {mm.mean()*100:.0f}% | ao {q(f['ao'])}"
            if 0.01 < mm.mean() < 0.99: line += f" | 金属部 smooth {np.median(f['smooth'][mm]):.2f} / 非金属部 {np.median(f['smooth'][~mm]):.2f}"
        print(f'{e:8s} {m} {ps:12s} {SHADERS[ps][0]:16s} {line}')
