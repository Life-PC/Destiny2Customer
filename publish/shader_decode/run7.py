import sys, json, re, numpy as np, io, contextlib
sys.path.insert(0, '.')
from sh7 import *
with contextlib.redirect_stdout(io.StringIO()):
    from summary import TARGETS
WET = {'PS_80E1A0B8': 9, 'PS_80E11226': 1}
res = {}
def q(a): return [round(float(x), 3) for x in np.percentile(a, [10, 50, 90])]
for e, ms in TARGETS.items():
    for m in ms:
        ti = json.load(open(f'{R}/{e}/textures_index.json', encoding='utf-8'))[m]; ps = 'PS_' + ti['pixel_shader']
        if ps == 'PS_80E13870': continue
        src = hlsl(e, ti['pixel_shader']); cb = cbv(e, m); tex = textures(e, m)
        try: uv, h = samples(e, m, N=30000)
        except Exception as ex: print(e, m, 'sample fail', ex); continue
        r = run_at(src, cb, tex, uv, h)
        d = dict(ps=ps, n=len(uv), h=q(h), smooth=q(r['smooth']), lenf=q(r['lenf']), metal=q(r['metal']), ao=q(r['ao']),
                 metal_frac=round(float((r['metal'] > 0.5).mean()), 3), skipped=r['skipped'][:12])
        if ps in WET:
            cb2 = [list(c) for c in cb]; cb2[WET[ps]] = [0, 0, cb2[WET[ps]][2], cb2[WET[ps]][3]]
            r2 = run_at(src, cb2, tex, uv, h); d['smooth_nowet'] = q(r2['smooth'])
            d['wet_cb'] = [round(x, 3) for x in cb[WET[ps]]]
        mm = r['metal'] > 0.5
        if 0.02 < mm.mean() < 0.98:
            d['metal_part'] = dict(smooth=q(r['smooth'][mm]), metal=q(r['metal'][mm]), ao=q(r['ao'][mm]))
            d['nonmetal_part'] = dict(smooth=q(r['smooth'][~mm]), metal=q(r['metal'][~mm]), ao=q(r['ao'][~mm]))
        res[f'{e}/{m}'] = d
        print(e, m, json.dumps(d, ensure_ascii=False))
json.dump(res, open('run7.json', 'w'), indent=1)
