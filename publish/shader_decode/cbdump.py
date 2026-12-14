import sys, json, re, io, contextlib
sys.path.insert(0, '.')
from sh7 import *
with contextlib.redirect_stdout(io.StringIO()):
    from summary import TARGETS
for e, ms in TARGETS.items():
    for m in ms:
        ti = json.load(open(f'{R}/{e}/textures_index.json', encoding='utf-8'))[m]; ps = ti['pixel_shader']
        if ps == '80E13870': continue
        src = hlsl(e, ps); cb = cbv(e, m); Bd = dict(body(src))
        ks = set()
        for tgt in ['o2.x', 'o2.y', 'o2.z', 'o2.w', 'o0.w']:
            for ln, l in slice_for(src, tgt): ks |= {int(k) for k in re.findall(r'cb0\[(\d+)\]', l)}
        for ln, l in body(src):
            if ('0.125' in l and '0.375' in l) or '-0.25 + 0.375' in l:
                reg = re.match(r'\s*([ro]\d+\.[xyzw])', l).group(1)
                for _, l2 in slice_for(src, reg, ln + 1): ks |= {int(k) for k in re.findall(r'cb0\[(\d+)\]', l2)}
        print(f'{e} {m} PS_{ps}: ' + ' '.join(f'[{k}]={[round(x,3) for x in cb[k]]}' for k in sorted(ks) if k < len(cb)))
