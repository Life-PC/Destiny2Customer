import sys, json, re
sys.path.insert(0, '.')
from sh7 import *
e, m = sys.argv[1], sys.argv[2]
ti = json.load(open(f'{R}/{e}/textures_index.json', encoding='utf-8'))[m]; ps = ti['pixel_shader']; src = hlsl(e, ps)
print(f'== {e} {m} PS_{ps}  lines={len(src.splitlines())}')
for t in ti['textures']: print(f"  slot{t['slot']} {t['file'][9:]} {t['colorspace']} role={t['role_guess'][:40]} ch={t.get('sampled_channels')}")
print('-- samples'); [print('  L%d t%d uv=%s .%s -> %s' % x) for x in samples_lines(src)]
print('-- outputs'); [print('  L%d %s' % x) for x in outputs(src)]
sm = [ln for ln, l in body(src) if '0.125' in l and '0.375' in l]
for tgt in ['o2.x', 'o2.y', 'o2.z', 'o2.w']:
    print(f'-- slice {tgt}'); [print('  L%d %s' % x) for x in slice_for(src, tgt)]
for ln in sm:
    l = dict(body(src))[ln].strip(); reg = re.match(r'([ro]\d+\.[xyzw])', l).group(1)
    print(f'-- slice smooth ({reg} @L{ln})'); [print('  L%d %s' % x) for x in slice_for(src, reg, ln + 1)]
cb = cbv(e, m); print('-- nonzero cb0:', {i: [round(x, 4) for x in c] for i, c in enumerate(cb) if any(abs(x) > 1e-6 for x in c)})
