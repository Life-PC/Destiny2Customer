import sys, json, numpy as np, io, contextlib, warnings; warnings.filterwarnings('ignore')
sys.path.insert(0, '.')
from sh7 import *
from surf7 import surface_params, SHADERS
with contextlib.redirect_stdout(io.StringIO()):
    from summary import TARGETS
for e, ms in TARGETS.items():
    for m in ms:
        ti = json.load(open(f'{R}/{e}/textures_index.json', encoding='utf-8'))[m]; ps = 'PS_' + ti['pixel_shader']
        if ps not in SHADERS: continue
        src = hlsl(e, ti['pixel_shader']); cb = cbv(e, m); tx = textures(e, m); uv, h = samples(e, m, N=20000)
        r = run_at(src, cb, tx, uv, h)
        T = lambda i, u: (tx[i].sample(u) if i in tx else np.full((4, u.shape[1]), .5))
        f = surface_params(ps, T, cb, np.stack([uv[:, 0], uv[:, 1] - 1.0]), h)
        out = []
        if f['smooth'] is not None: out.append(f"smooth MAE {np.nanmean(np.abs(f['smooth'] - r['smooth'])):.4f}")
        else: out.append(f"lenf {0.375 - 0.25 * f['cloth_c']:.4f} vs exec {np.median(r['lenf']):.4f}")
        out.append(f"nan {np.isnan(r['smooth']).mean():.3f}"); out.append(f"metal MAE {np.nanmean(np.abs(np.clip(f['metal'],0,1) - r['metal'])):.4f}"); out.append(f"ao MAE {np.nanmean(np.abs(f['ao'] - r['ao'])):.4f}")
        print(f'{e:8s} {m} {ps:12s} ' + ' | '.join(out))
