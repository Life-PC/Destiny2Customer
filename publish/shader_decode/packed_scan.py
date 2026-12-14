"""Per-channel taint trace: which texture channels reach o2.x / o2.y / smoothness (o1 length) / normal direction (o1.xyz)."""
import re, os, sys, json, glob
import numpy as np
from PIL import Image
OPND = re.compile(r'(?<![\w.])-?((?:icb|cb\d+\[\d+\]|[rvto]\d+))\.([xyzw]+)')
SMP = re.compile(r'\bt(\d+)\.(Sample\w*|Load|Gather\w*)\(')

def sample_reads(lines):
    """-> list of (lineno, slot, swizzle, dst, dstmask)"""
    out = []
    for n, l in enumerate(lines, 1):
        for m in SMP.finditer(l):
            i, d = m.end(), 1
            while i < len(l) and d: d += {'(': 1, ')': -1}.get(l[i], 0); i += 1
            sw = re.match(r'\.([xyzw]+)', l[i:]); sw = sw.group(1) if sw else 'xyzw'
            dm = re.match(r'\s*([ro]\d+)\.([xyzw]+)\s*=', l)
            out.append((n, int(m.group(1)), sw, dm.group(1) if dm else None, dm.group(2) if dm else None))
    return out

def trace(lines):
    """taint: 'r3.x' -> set of (slot, channel 'R/G/B/A', via_smooth_flag) ; also records outputs"""
    taint = {}; smooth_regs = {}  # line no -> reg comp written by *0.125+0.375
    RGBA = dict(zip('xyzw', 'RGBA'))
    for n, l in enumerate(lines, 1):
        m = re.match(r'\s*([ro]\d+)\.([xyzw]+)\s*=\s*(.+);', l)
        if not m: continue
        dst, mask, expr = m.groups()
        sm = SMP.search(expr)
        if sm:
            slot = int(sm.group(1)); sw = re.search(r'\)\.([xyzw]+)\s*;?\s*$', expr)
            sw = sw.group(1) if sw else 'xyzw'
            for i, c in enumerate(mask):
                taint[f'{dst}.{c}'] = {(slot, RGBA[sw[i] if i < len(sw) else sw[-1]], False)}
            continue
        ops = OPND.findall(expr)
        is_smooth = '0.125' in expr and '0.375' in expr
        for i, c in enumerate(mask):
            s = set()
            for reg, swz in ops:
                if reg.startswith(('cb', 'icb', 'v')): continue
                comps = swz[i] if len(swz) == len(mask) else swz
                for cc in comps: s |= taint.get(f'{reg}.{cc}', set())
            if is_smooth: s = {(a, b, True) for a, b, _ in s}
            taint[f'{dst}.{c}'] = s
    return taint

def channel_use(lines, slot):
    t = trace(lines); use = {}
    def add(ch, what): use.setdefault(ch, set()).add(what)
    for (o, c) in [('o2', 'x'), ('o2', 'y'), ('o2', 'z'), ('o2', 'w')]:
        for s, ch, _ in t.get(f'{o}.{c}', ()):
            if s == slot: add(ch, f'o2.{c}')
    for c in 'xyz':
        for s, ch, sm in t.get(f'o1.{c}', ()):
            if s == slot: add(ch, 'smooth(o1長さ)' if sm else 'normal方向(o1.xyz)')
    for c in 'xyzw':
        for s, ch, _ in t.get(f'o0.{c}', ()):
            if s == slot: add(ch, f'o0')
    return {k: sorted(v) for k, v in sorted(use.items())}

def line_of(lines, pat):
    return [n for n, l in enumerate(lines, 1) if re.search(pat, l)]

def len_dev(p):
    im = Image.open(p).convert('RGBA'); im.thumbnail((256, 256))
    a = np.asarray(im, np.float32)[..., :3].reshape(-1, 3) / 255 * 2 - 1
    return round(float(np.abs(np.sqrt((a ** 2).sum(1)) - 1).mean()), 3)
