"""Catalogue an extracted Destiny entity folder (output of charm_export + charm_to_glb + d2shader_bake).

    python tools/d2_catalog.py <entity dir> [<entity dir> ...]

For each folder (model.glb, fbx/*_info.cfg, materials/*.json, shaders/HLSL/*.hlsl, textures/*.png):
  * model.glb  — node extras: d2_material (material hash) on every mesh node, d2_fx: true on FX parts
                 (blended materials: shields, energy, glass). Patched in place.
  * textures_index.json — per material: shader, FX flag, baked colour file, and for each texture slot its
                 format, colour space and what the pixel shader uses it for (traced through the HLSL:
                 SV_TARGET0 = colour, 1 = normal, 2 = surface: metal / smoothness / emission) + image statistics.
  * bones.json / bones.png — skeleton with rest positions (metres, +x forward, +z up, +y = the model's left)
                 and a guessed body-part name per bone (bone names are only hashes in the game data).
"""
import json
import math
import os
import re
import struct
import sys

import numpy as np
from PIL import Image, ImageDraw


def find(d, name):   # case-insensitive child lookup (repo uses Materials/, the delivery copy materials/)
    for f in os.listdir(d):
        if f.lower() == name.lower(): return os.path.join(d, f)
    return None


# ---------------------------------------------------------------- glb
def read_glb(p):
    b = open(p, 'rb').read()
    jl = struct.unpack('<I', b[12:16])[0]
    j = json.loads(b[20:20 + jl])
    return j, b[20 + jl:]


def write_glb(p, j, rest):
    js = json.dumps(j, separators=(',', ':')).encode()
    js += b' ' * ((4 - len(js) % 4) % 4)
    total = 12 + 8 + len(js) + len(rest)
    with open(p, 'wb') as f:   # same file (hard links keep pointing at it)
        f.write(struct.pack('<III', 0x46546C67, 2, total)); f.write(struct.pack('<II', len(js), 0x4E4F534A)); f.write(js); f.write(rest)


# ---------------------------------------------------------------- HLSL dataflow: which texture reaches which output
OPND = re.compile(r'(?<![\w.])([rvo]\d+|cb\d+\[[^\]]+\]|icb\[[^\]]+\])\.([xyzw]+)')
SAMP = re.compile(r'\bt(\d+)\.(?:Sample\w*|Load|Gather\w*)\(')


def trace_shader(hlsl):
    taint = {}   # 'r3.x' -> set(texture slots)
    for line in hlsl.splitlines():
        m = re.match(r'\s*([ro]\d+)\.([xyzw]+)\s*=\s*(.+);', line)
        if not m: continue
        dst, mask, expr = m.groups()
        texs = {int(t) for t in SAMP.findall(expr)}
        ops = OPND.findall(expr)
        for i, c in enumerate(mask):
            s = set(texs)
            for reg, swz in ops:
                if reg.startswith(('cb', 'icb')): continue
                comps = swz[i] if len(swz) == len(mask) else swz   # per-component or broadcast / dot
                for cc in comps: s |= taint.get(f'{reg}.{cc}', set())
            taint[f'{dst}.{c}'] = s
    use = {}
    for o, label in (('o0', 'colour'), ('o1', 'normal'), ('o2', 'surface')):
        for c in 'xyzw':
            for t in taint.get(f'{o}.{c}', ()): use.setdefault(t, set()).add(label)
    return use


def tex_stats(p):
    im = Image.open(p); im.thumbnail((128, 128))
    a = np.asarray(im.convert('RGBA'), np.float32) / 255
    m = a.reshape(-1, 4).mean(0); sd = a.reshape(-1, 4).std(0)
    normal_like = abs(m[0] - 0.5) < 0.12 and abs(m[1] - 0.5) < 0.12 and m[2] > 0.7 and sd[2] < 0.15
    return {'mean_rgba': [round(float(x), 2) for x in m], 'normal_map_like': bool(normal_like),
            'size': list(Image.open(p).size)}


def guess_role(t, use, st):
    u = use or set()
    if st and st['normal_map_like']: return 'normal'
    if not u: return 'not used by the pixel shader outputs'
    if t.get('Colorspace') == 'sRGB': return 'colour (albedo / detail)' if 'colour' in u else 'colour-space texture (' + ', '.join(sorted(u)) + ')'
    if 'normal' in u and 'colour' not in u: return 'normal / detail normal'
    return 'mask / packed data (' + ', '.join(sorted(u)) + ')'


def textures_index(d, part_mat):
    md, td = find(d, 'materials'), find(d, 'textures')
    hd = find(find(d, 'shaders') or d, 'HLSL') if find(d, 'shaders') else None
    bd = find(d, 'textures_baked') or find(d, 'Baked')
    out = {}
    parts_of = {}
    for part, mh in part_mat.items(): parts_of.setdefault(mh, []).append(part)
    for mf in sorted(os.listdir(md)) if md else []:
        if not mf.endswith('.json'): continue
        mh = mf[:-5]
        mj = json.load(open(os.path.join(md, mf), encoding='utf-8'))
        px = (mj.get('Material') or {}).get('Pixel') or {}
        hp = os.path.join(hd, f"PS_{px.get('Hash')}.hlsl") if hd else None
        use = trace_shader(open(hp, encoding='utf-8', errors='ignore').read()) if hp and os.path.exists(hp) else {}
        ent = {'pixel_shader': px.get('Hash'), 'fx': (mj.get('RenderStates') or {}).get('Blend') is not None,
               'baked_colour': (os.path.basename(bd) + '/' + mh + '.png') if bd and os.path.exists(os.path.join(bd, mh + '.png')) else None,
               'parts': sorted(parts_of.get(mh, [])), 'textures': []}
        for slot in sorted(px.get('Textures') or {}, key=int):
            t = px['Textures'][slot]
            p = os.path.join(td, t['Hash'] + '.png') if td else ''
            st = tex_stats(p) if p and os.path.exists(p) else None
            u = use.get(int(slot))
            ent['textures'].append({'slot': int(slot), 'file': (os.path.basename(td) + '/' + t['Hash'] + '.png') if st else None,
                                    'format': t.get('Format'), 'colorspace': t.get('Colorspace'), 'dimension': t.get('Dimension'),
                                    'shader_output_use': sorted(u) if u else [], 'role_guess': guess_role(t, u, st), 'stats': st})
        out[mh] = ent
    return out


# ---------------------------------------------------------------- skeleton
def node_mats(j):
    n = j['nodes']; par = {}
    for i, nd in enumerate(n):
        for c in nd.get('children', []): par[c] = i
    loc = []
    for nd in n:
        if 'matrix' in nd: M = np.array(nd['matrix'], float).reshape(4, 4).T
        else:
            t = nd.get('translation', [0, 0, 0]); q = nd.get('rotation', [0, 0, 0, 1]); s = nd.get('scale', [1, 1, 1])
            x, y, z, w = q
            R = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                          [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                          [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
            M = np.eye(4); M[:3, :3] = R * np.array(s); M[:3, 3] = t
        loc.append(M)
    W = {}
    def world(i):
        if i not in W: W[i] = (world(par[i]) @ loc[i]) if i in par else loc[i]
        return W[i]
    return par, world


def name_bones(pos, kids, root):
    """pos: idx -> np(3) (x fwd, y left, z up); kids: idx -> [idx]. Returns idx -> name."""
    names = {}
    size = {}
    def sub(i):
        if i not in size: size[i] = 1 + sum(sub(c) for c in kids.get(i, []))
        return size[i]
    def desc(i):
        r = [i]
        for c in kids.get(i, []): r += desc(c)
        return r
    def ext(i, f): return max(desc(i), key=lambda k: f(pos[k]))
    sub(root)
    H = max(p[2] for p in pos.values()) - min(p[2] for p in pos.values()) or 1
    names[root] = 'root'
    # pelvis: walk down the biggest branch until a node with >=3 sizeable branches (2 legs + spine) or 2 (legs+spine)
    cur = root
    for _ in range(64):
        big = [c for c in kids.get(cur, []) if sub(c) >= 3]
        if len(big) >= 3 or (len(big) == 2 and cur != root and min(pos[ext(c, lambda p: -p[2])][2] for c in big) < pos[cur][2] - 0.2 * H): break
        if not big: break
        cur = max(big, key=sub)
    pelvis = cur
    if pelvis != root: names[pelvis] = 'pelvis'
    branches = [c for c in kids.get(pelvis, []) if sub(c) >= 2]
    if not branches: return names
    spine = max(branches, key=lambda c: pos[ext(c, lambda p: p[2])][2])
    legs = [c for c in branches if c != spine and pos[ext(c, lambda p: -p[2])][2] < pos[pelvis][2] - 0.15 * H]

    def chain_to(i, target):   # path from i down to target
        path = [target]
        while path[-1] != i:
            p = parent[path[-1]]; path.append(p)
        return path[::-1]

    def label_chain(path, labels, side, minlen):
        # keep joints that are a real distance apart, assign labels in order
        keep = [path[0]]
        for k in path[1:]:
            if np.linalg.norm(pos[k] - pos[keep[-1]]) > minlen: keep.append(k)
        for k, lab in zip(keep, labels): names.setdefault(k, f'{lab}_{side}' if side else lab)
        return keep

    def side_of(i):
        y = pos[ext(i, lambda p: abs(p[1]))][1]
        return 'L' if y > 0 else 'R'

    for lg in legs:
        foot = ext(lg, lambda p: -p[2] * 10 + p[0])     # lowest, forward-most
        label_chain(chain_to(lg, foot), ['thigh', 'knee', 'ankle', 'toe'], side_of(lg), 0.05 * H)
    # spine up to the chest branch (arms + neck)
    cur = spine; sp = []
    for _ in range(64):
        sp.append(cur)
        big = [c for c in kids.get(cur, []) if sub(c) >= 3]
        if len(big) >= 3 or not big: break
        if len(big) == 2 and all(abs(pos[ext(c, lambda p: abs(p[1]))][1]) > 0.12 * H for c in big): break
        cur = max(big, key=sub)
    chest = sp[-1]
    for n_, k in enumerate(sp[:-1]): names.setdefault(k, f'spine_{n_ + 1}')
    names.setdefault(chest, 'chest')
    up = [c for c in kids.get(chest, []) if sub(c) >= 1]
    if up:
        head_b = max(up, key=lambda c: pos[ext(c, lambda p: p[2])][2] - 2 * abs(pos[ext(c, lambda p: p[2])][1]))
        top = ext(head_b, lambda p: p[2] - 2 * abs(p[1]))
        path = chain_to(head_b, top)
        if len(path) >= 2:
            for k in path[:-1]: names.setdefault(k, 'neck')
            names[path[-2]] = 'head'; names.setdefault(path[-1], 'head_end')
        else: names.setdefault(path[0], 'head')
        for c in up:
            if c == head_b: continue
            far = ext(c, lambda p: abs(p[1]))
            if abs(pos[far][1] - pos[chest][1]) < 0.12 * H: continue
            lab = label_chain(chain_to(c, far), ['clavicle', 'upperarm', 'forearm', 'hand'], side_of(c), 0.04 * H)
            hand = [k for k in lab if names.get(k, '').startswith('hand')]
            if hand:
                for k in desc(hand[0])[1:]: names.setdefault(k, f'finger_{side_of(c)}')
    return names


parent = {}


def skeleton(d, j):
    global parent
    skins = j.get('skins') or []
    if not skins: return None
    sk = max(skins, key=lambda s: len(s['joints']))
    par, world = node_mats(j)
    joints = sk['joints']; js = set(joints)
    parent = {i: par[i] for i in joints if par.get(i) in js}
    kids = {}
    for c, p in parent.items(): kids.setdefault(p, []).append(c)
    roots = [i for i in joints if i not in parent]
    pos = {}
    for i in joints:
        g = world(i)[:3, 3]
        pos[i] = np.array([g[0], -g[2], g[1]])        # glTF (y up) -> Destiny / Blender (z up, +y left)
    root = max(roots, key=lambda r: len([k for k in joints if _anc(k, r)]))
    names = name_bones(pos, kids, root)
    bones = []
    for i in joints:
        bones.append({'name': j['nodes'][i]['name'], 'parent': j['nodes'][parent[i]]['name'] if i in parent else None,
                      'pos_m': [round(float(x), 4) for x in pos[i]], 'guess': names.get(i)})
    return bones, pos, parent, names, joints


def _anc(k, r):
    while k in parent:
        if k == r: return True
        k = parent[k]
    return k == r


def draw_bones(p, pos, parent, names, joints, title):
    W, Hh = 900, 620
    im = Image.new('RGB', (W, Hh), (24, 26, 32)); dr = ImageDraw.Draw(im)
    P = np.array([pos[i] for i in joints])
    lo, hi = P.min(0), P.max(0); ext = max(hi - lo) or 1
    views = [('front (looking at its face)', lambda q: (q[1], q[2]), 0), ('side (its left)', lambda q: (q[0], q[2]), W // 2)]
    for label, f, ox in views:
        sc = (Hh - 80) / ext
        cx = ox + W // 4
        def tp(q):
            a, b = f(q); ca, cb = f((lo + hi) / 2)
            return cx + (a - ca) * sc, Hh / 2 + 15 - (b - cb) * sc
        dr.text((ox + 10, 8), label, fill=(200, 200, 200))
        for i in joints:
            if i in parent:
                col = (120, 200, 255) if names.get(i) else (90, 90, 100)
                dr.line([tp(pos[parent[i]]), tp(pos[i])], fill=col, width=2)
        for i in joints:
            x, y = tp(pos[i]); n = names.get(i)
            dr.ellipse([x - 2, y - 2, x + 2, y + 2], fill=(255, 210, 90) if n else (110, 110, 120))
            if n and not n.startswith('finger') and ox == 0:
                dr.text((x + 4, y - 6), n, fill=(255, 230, 160))
    dr.text((10, Hh - 18), title, fill=(160, 160, 160))
    im.save(p)


# ---------------------------------------------------------------- main
def process(d):
    gp = os.path.join(d, 'model.glb')
    fb = find(d, 'fbx')
    part_mat = {}
    for cf in (os.listdir(fb) if fb else []):
        if cf.endswith('_info.cfg'):
            cfg = json.load(open(os.path.join(fb, cf), encoding='utf-8'))
            for part in (cfg.get('Parts') or {}).values(): part_mat.update(part.get('PartMaterials') or {})
    ti = textures_index(d, part_mat)
    json.dump(ti, open(os.path.join(d, 'textures_index.json'), 'w', encoding='utf-8'), indent=1, ensure_ascii=False)
    fx = {mh for mh, e in ti.items() if e['fx']}
    res = {'materials': len(ti), 'fx_materials': len(fx)}
    if os.path.exists(gp):
        j, rest = read_glb(gp)
        nfx = nmat = 0
        for nd in j['nodes']:
            if 'mesh' not in nd: continue
            mh = part_mat.get(nd['name'].split('.')[0])
            ex = nd.setdefault('extras', {})
            if mh: ex['d2_material'] = mh; nmat += 1
            ex['d2_fx'] = bool(mh in fx)
            nfx += ex['d2_fx']
            m = j['meshes'][nd['mesh']]; m.setdefault('extras', {})['d2_fx'] = ex['d2_fx']
        write_glb(gp, j, rest)
        res.update(fx_nodes=nfx, tagged_nodes=nmat)
        sk = skeleton(d, j)
        if sk:
            bones, pos, par, names, joints = sk
            json.dump({'note': 'pos_m = rest position in metres, +x forward, +y the model\'s left, +z up. guess = estimated body part (bone names are hashes in the game data)',
                       'bones': bones}, open(os.path.join(d, 'bones.json'), 'w', encoding='utf-8'), indent=1)
            draw_bones(os.path.join(d, 'bones.png'), pos, par, names, joints, os.path.basename(d.rstrip('/\\')))
            res.update(bones=len(bones), named=sum(1 for b in bones if b['guess']))
    return res


if __name__ == '__main__':
    for d in sys.argv[1:]:
        try: print(d, process(d))
        except Exception as e: print(d, 'FAILED', repr(e))
