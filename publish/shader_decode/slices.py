import sys,re,json; sys.path.insert(0,'.')
from sh7 import *
from summary import TARGETS
seen=set()
for e,ms in TARGETS.items():
    for m in ms:
        ti=json.load(open(f'{R}/{e}/textures_index.json',encoding='utf-8'))[m]; ps=ti['pixel_shader']
        if ps in seen or ps=='80E13870': continue
        seen.add(ps); src=hlsl(e,ps); Bd=dict(body(src))
        print(f'\n######## PS_{ps} ({e} {m})')
        for x in samples_lines(src): print('  S L%d t%d uv=%s .%s -> %s'%x)
        o2x=[ln for ln,l in body(src) if re.match(r'\s*o2\.x',l)]
        if o2x and not re.search(r'= (cb0|0;)',Bd[o2x[0]]): print('  [o2.x]'); [print('    L%d %s'%x) for x in slice_for(src,'o2.x') if not re.search(r'ddx|ddy',x[1])]
        oy=[ln for ln,l in body(src) if re.match(r'\s*o2\.y',l)]
        if oy:
            # AO source = the operand added to the log-encoded emission right before o2.y
            prev=[(ln,l.strip()) for ln,l in body(src) if ln<oy[0] and re.match(r'\s*r\d+\.\w = r\d+\.\w \+ r\d+\.\w;',l)]
            if prev:
                ln,l=prev[-1]; regs=re.findall(r'(r\d+\.\w)',l)
                for rg in regs[1:]:
                    sl=slice_for(src,rg,ln)
                    if any('Sample' in x[1] for x in sl) and not any('0.0769' in x[1] for x in sl): print(f'  [AO via {rg} @L{ln}]'); [print('    L%d %s'%x) for x in sl]
        sm=[ln for ln,l in body(src) if ('0.125' in l and '0.375' in l) or '-0.25 + 0.375' in l]
        for ln in sm:
            reg=re.match(r'\s*([ro]\d+\.[xyzw])',Bd[ln]).group(1); sl=slice_for(src,reg,ln+1)
            print(f'  [smooth {reg} @L{ln}]'); [print('    L%d %s'%x) for x in sl if not re.search(r'ddx|ddy',x[1])][:40]
