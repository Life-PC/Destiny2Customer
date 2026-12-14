import sys, json, re
sys.path.insert(0, '.')
from sh7 import *
from packed_scan import channel_use
TARGETS = {'thrall': ['80E2366A'], 'harpy': ['80E1F9B2', '80E1FAB2', '80E1FAB6'], 'acolyte': ['80E23690', '80E23DDF', '80E23DE6', '80E23694'],
           'shank': ['80E1D04F', '80E1D066', '80E13300'], 'wizard': ['80E2BC9D', '80E2BEAB', '80E2BEBE', '80E15DC1', '80E2BC79'],
           'captain': ['80E12108', '80E1210F', '80E120F7', '80E12161'],
           'dreg': ['80E12193', '80E1219D', '80E120E0', '80E1216D', '80E12150', '80E120ED', '80E1215B'],
           'vandal': ['80E1A474', '80E1A46E', '80E1BE16', '80E1D357', '80E1A4C2', '80E1A4C8', '80E1A468', '80E1BED0']}
def summ(e, m):
    ti = json.load(open(f'{R}/{e}/textures_index.json', encoding='utf-8'))[m]; ps = ti['pixel_shader']; src = hlsl(e, ps); L = src.splitlines()
    cb = cbv(e, m); files = {t['slot']: (t['file'][9:17], t['role_guess'][:22]) for t in ti['textures']}
    out = [f'### {e} {m} PS_{ps} ({len(L)} lines)']
    for ln, t, uvx, sw, dst in samples_lines(src):
        u = channel_use(L, t); uses = {ch: '/'.join(sorted(v)) for ch, v in u.items()}
        k = re.search(r'cb0\[(\d+)\]', ''); 
        # uv transform
        uvdesc = uvx
        mm = re.match(r'(r\d+)\.(\w+)', uvx)
        if mm:
            for ln2, l2 in body(src)[::-1]:
                if ln2 < ln and re.match(rf'\s*{mm.group(1)}\.\w*\s*=\s*v3\.xy\s*\*\s*cb0\[(\d+)\]', l2):
                    kk = int(re.search(r'cb0\[(\d+)\]', l2).group(1)); uvdesc = f'uv*cb0[{kk}]={[round(x,3) for x in cb[kk][:2]] if kk < len(cb) else "?"}'; break
        out.append(f"  t{t} L{ln} .{sw} {uvdesc} slot{t}={files.get(t, ('-', '-'))} use={uses}")
    o = dict((l.strip().split('=')[0].strip(), (ln, l.strip())) for ln, l in body(src) if re.match(r'\s*o2\.', l))
    out.append('  o2: ' + ' | '.join(f'L{v[0]} {v[1]}' for v in o.values()))
    sm = [ln for ln, l in body(src) if '0.125' in l and '0.375' in l]
    for ln in sm:
        reg = re.match(r'\s*([ro]\d+\.[xyzw])', L[ln - 1]).group(1); sl = slice_for(src, reg, ln + 1)
        caps = [(x[0], x[1]) for x in sl if re.search(r'saturate\(cb0\[\d+\]\.z \+ r\d+\.[xyzw]\)', x[1])]
        out.append(f"  smooth L{ln}: wet={'YES' if any('v1.w' in x[1] for x in sl) else 'no'} caps=" + '; '.join(f'L{a} {b}' for a, b in caps))
    if not sm: out.append('  smooth: no 0.125/0.375 line -> ' + ' | '.join(f'L{ln} {l.strip()}' for ln, l in body(src) if re.match(r'\s*o1\.', l)))
    em = [(ln, l.strip()) for ln, l in body(src) if '0.0078125' in l]
    for ln, l in em:
        k = re.search(r'cb0\[(\d+)\]', l); k = int(k.group(1)) if k else None
        out.append(f"  emission L{ln} {l}  cb0[{k}].x={cb[k][0] if k is not None and k < len(cb) else '?'}")
    return '\n'.join(out)
for e, ms in TARGETS.items():
    for m in ms: print(summ(e, m))
