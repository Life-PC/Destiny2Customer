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


JA = {'root': 'ルート', 'pelvis': '腰', 'chest': '胸', 'neck': '首', 'head': '頭', 'head_end': '頭の先', 'spine': '背骨',
      'clavicle': '鎖骨', 'upperarm': '上腕', 'forearm': '前腕', 'hand': '手', 'finger': '指', 'thigh': '太もも',
      'knee': 'すね', 'ankle': '足首', 'toe': 'つま先'}


def _base(n):
    b = n.split('_')[0] if n else ''
    return 'spine' if b == 'spine' else b


def refine(names, pos, kids, parent, joints, root):
    """Second pass: neck status, auxiliary bones (named from parent + offset), non-humanoid limbs.
    Returns names, info {idx: (kind, reason)}, summary dict."""
    info = {i: ('main', '位置と親子関係から推定') for i in names}
    P = np.array([pos[i] for i in joints]); H = (P[:, 2].max() - P[:, 2].min()) or 1
    inv = {v: k for k, v in names.items() if v in ('chest', 'head', 'pelvis')}
    humanoid = 'pelvis' in inv and any(n.startswith('thigh') for n in names.values()) and any(n.startswith('upperarm') for n in names.values())
    summary = {'body_type': 'humanoid' if humanoid else 'non_humanoid'}
    # ---- neck
    if 'head' in inv and 'chest' in inv:
        k = parent.get(inv['head']); between = []
        while k is not None and k != inv['chest']: between.append(k); k = parent.get(k)
        if k is None: summary['neck'] = {'bone': None, 'reason': 'head が chest の子孫ではない'}
        elif between:
            for b in between: names[b] = 'neck'; info[b] = ('main', 'chest と head の間の骨')
            summary['neck'] = {'bone': [None] * 0 + [b for b in reversed(between)], 'reason': 'chest と head の間にある骨'}
        else:
            summary['neck'] = {'bone': None, 'reason': 'chest の直下が head（首の骨が無い骨格）。頭の向きは head で制御する'}
    else:
        summary['neck'] = {'bone': None, 'reason': '胸または頭が推定できない（人型でない体）'}
    # ---- non-humanoid: drop the humanoid labels, describe as core + limbs (branches) by direction
    if not humanoid:
        first_core = inv.get('pelvis')
        names = {i: v for i, v in names.items() if v == 'root'}
        info = {i: info[i] for i in names}
        summary['neck'] = {'bone': None, 'reason': '人型でない体（首・頭の区別なし）'}
        sub = {}
        def size(i):
            if i not in sub: sub[i] = 1 + sum(size(c) for c in kids.get(i, []))
            return sub[i]
        size(root)
        cen = P.mean(0)
        cand = [i for i in joints if sub.get(i, 0) >= 0.5 * sub[root] and i != root]
        core = first_core or (min(cand, key=lambda i: np.linalg.norm(pos[i] - cen)) if cand else root)
        names[core] = 'core'; info[core] = ('main', '人型でない体: 枝が集まる中心の骨＝中心核（浮遊体の本体など）')
        k = parent.get(core)
        while k is not None and k != root:
            names[k] = 'core_base'; info[k] = ('main', 'ルートと中心核の間の骨'); k = parent.get(k)
        JD = {'front': '前', 'back': '後ろ', 'left': '左', 'right': '右', 'up': '上', 'down': '下'}
        def dirname(v):
            ax = int(np.argmax(np.abs(v))); sgn = v[ax] >= 0
            return [('front', 'back'), ('left', 'right'), ('up', 'down')][ax][0 if sgn else 1]
        def label(i, lid, seg, start):
            # i continues limb lid; the largest child continues, others start sub-branches lid.N
            far = i
            stack = [i]
            while stack:
                x = stack.pop(); far = x if np.linalg.norm(pos[x] - pos[start]) > np.linalg.norm(pos[far] - pos[start]) else far
                stack += kids.get(x, [])
            dn = dirname(pos[far] - pos[core])
            names[i] = f'limb{lid}_{dn}_{seg}'
            info[i] = ('limb', f'人型でない体: 中心核から{JD[dn]}へ伸びる枝 {lid} の {seg} 節目（翼・触手・脚・装甲板など）')
            ch = sorted(kids.get(i, []), key=lambda c: -sub.get(c, 1))
            if ch:
                label(ch[0], lid, seg + 1, start)
                for n_, c in enumerate(ch[1:], 1): label(c, f'{lid}.{n_}', 1, c)
        n_limb = 0
        for c in sorted(kids.get(core, []), key=lambda c: -sub.get(c, 1)):
            n_limb += 1; label(c, n_limb, 1, c)
        summary['limbs'] = n_limb
        summary['note'] = (f'人型でない体。腰・腕・脚の名前は付けず、中心核（core）と、そこから伸びる枝 {n_limb} 本（limb番号_方向_節。枝分かれは 1.2 のように表す）で表す'
                           if n_limb else '人型でない体のため推定不可（中心核から枝が見つからない）')
    # ---- auxiliary bones: walk the tree, unnamed child of a named bone gets <parent part>_aux
    def side(i):
        y = pos[i][1]
        return '' if abs(y) < 0.02 * H else ('_L' if y > 0 else '_R')
    depth_of = {}
    changed = True
    while changed:
        changed = False
        for i in joints:
            if names.get(i) or (i in info and info[i][0] is None) or parent.get(i) is None or not names.get(parent[i]): continue
            pn = names[parent[i]]; b = _base(pn); off = pos[i] - pos[parent[i]]
            if pn == 'root':
                if np.linalg.norm(pos[i][:2]) < 0.05 * H and pos[i][2] < 0.05 * H:
                    nm, why = 'root_helper', 'ルート直下・原点付近の補助骨（移動量・IK・向きの基準など）'
                else:
                    nm, why = 'root_helper_free', 'ルート直下の補助骨（武器・エフェクト・カメラなどの取り付け位置の可能性）'
            elif b in ('ankle', 'toe'):
                nm, why = 'foot_sub' + side(i), '足首・つま先の下の小骨（足指・爪・かかと）'
            elif b in ('thigh', 'knee'):
                nm, why = 'leg_aux' + side(i), '太もも・すねの下の補助骨（ねじれ補正・装甲・装飾）'
            elif b in ('clavicle', 'upperarm', 'forearm'):
                nm, why = 'arm_aux' + side(i), '腕の下の補助骨（ねじれ補正・肩当て・装甲）'
            elif b in ('hand', 'finger'):
                nm, why = 'finger' + side(i), '手の下の骨'
            elif b in ('head', 'head_end', 'neck'):
                if off[2] > 0.03 * H: nm, why = 'head_top', '頭の上の骨（角・アンテナ・髪・冠）'
                elif off[0] > 0.02 * H: nm, why = 'face', '頭の前の骨（顎・口・目）'
                else: nm, why = 'head_sub', '頭の下の補助骨'
            elif b in ('chest', 'spine', 'pelvis'):
                if off[0] < -0.04 * H: nm, why = 'back_part' + side(i), '胴の後ろの骨（背中の部品・マント・背負い物）'
                elif off[0] > 0.04 * H: nm, why = 'front_part' + side(i), '胴の前の骨（胸の装甲・コア）'
                elif b == 'pelvis' and off[2] < 0: nm, why = 'hip_part' + side(i), '腰の下の骨（腰布・スカート・尾）'
                else: nm, why = 'torso_aux' + side(i), '胴の補助骨'
            elif b in ('core', 'limb1', 'limb2', 'limb3', 'limb4', 'limb5', 'limb6', 'limb7', 'limb8') or b.startswith('limb'):
                nm, why = pn.rsplit('_', 1)[0] + '_branch' if b.startswith('limb') else 'core_part', '枝の途中から分かれた骨' if b.startswith('limb') else '中心核の近くの骨'
            elif pn.endswith(('_aux', '_aux_L', '_aux_R')) or '_sub' in pn or '_part' in pn or pn in ('head_top', 'face') or 'helper' in pn or 'branch' in pn:
                depth = depth_of.get(parent[i], 0) + 1
                if depth > 3:
                    info[i] = (None, f'{pn} の先が4段以上続く（触手・布・髪・鎖などの可能性。部位は特定できない）'); continue
                depth_of[i] = depth
                nm, why = pn, f'{pn} の先の骨（同じ部品の続き、{depth}段目）'
            else:
                continue
            names[i] = nm; info[i] = ('aux', why); changed = True
    for i in joints:
        if not names.get(i) and not (i in info and info[i][0] is None and info[i][1]):
            if parent.get(i) is None: info[i] = (None, 'ほかの骨とつながっていない（別の骨格の骨）')
            else:
                a = parent[i]
                while a in parent and not names.get(a) and not (a in info and info[a][1]): a = parent[a]
                why = info.get(a, (None, ''))[1] if not names.get(a) else ''
                info[i] = (None, f'上の骨と同じく推定できない（{why}）' if why else '親の骨も推定できていない（どの部位の下か分からない）')
    return names, info, summary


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
    names, info, summary = refine(names, pos, kids, parent, joints, root)
    nm = lambda i: j['nodes'][i]['name']
    if summary.get('neck', {}).get('bone'): summary['neck']['bone'] = [nm(b) for b in summary['neck']['bone']]
    bones = []
    for i in joints:
        k, why = info.get(i, (None, ''))
        bones.append({'name': nm(i), 'parent': nm(parent[i]) if i in parent else None,
                      'pos_m': [round(float(x), 4) for x in pos[i]], 'guess': names.get(i), 'kind': k, 'reason': why})
    return bones, pos, parent, names, joints, summary


def _anc(k, r):
    while k in parent:
        if k == r: return True
        k = parent[k]
    return k == r


def draw_bones(p, pos, parent, names, joints, title, kinds=None, j=None):
    kind = lambda i: (kinds or {}).get(j['nodes'][i]['name']) if j else ('main' if names.get(i) else None)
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
                col = {'main': (120, 200, 255), 'limb': (120, 230, 170), 'aux': (190, 150, 255)}.get(kind(i), (90, 90, 100))
                dr.line([tp(pos[parent[i]]), tp(pos[i])], fill=col, width=2)
        for i in joints:
            x, y = tp(pos[i]); n = names.get(i)
            dr.ellipse([x - 2, y - 2, x + 2, y + 2], fill={'main': (255, 210, 90), 'limb': (150, 255, 190), 'aux': (200, 170, 255)}.get(kind(i), (110, 110, 120)))
            if n and kind(i) in ('main', 'limb') and not n.startswith('finger') and ox == 0:
                dr.text((x + 4, y - 6), n, fill=(255, 230, 160))
    dr.text((10, Hh - 18), title + '   blue = main  /  green = limb (non-humanoid)  /  purple = auxiliary  /  grey = unknown', fill=(160, 160, 160))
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
    res = {}
    if not BONES_ONLY:
        ti = textures_index(d, part_mat)
        json.dump(ti, open(os.path.join(d, 'textures_index.json'), 'w', encoding='utf-8'), indent=1, ensure_ascii=False)
        fx = {mh for mh, e in ti.items() if e['fx']}
        res = {'materials': len(ti), 'fx_materials': len(fx)}
    if os.path.exists(gp):
        j, rest = read_glb(gp)
    if os.path.exists(gp) and not BONES_ONLY:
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
    if os.path.exists(gp):
        sk = skeleton(d, j)
        if sk:
            bones, pos, par, names, joints, summ = sk
            json.dump({'note': 'pos_m = 立ち姿の位置（m、+x 正面・+y がその体の左・+z 上）。guess = 推定した部位名（ゲームデータの骨名はハッシュのみ）。'
                               'kind: main = 主要な骨 / aux = 補助骨（親の部位と位置から推定）/ limb = 人型でない体の枝 / null = 推定できない（reason に理由）',
                       'rules': 'v3', **summ, 'named': sum(1 for b in bones if b['guess']), 'total': len(bones), 'bones': bones}, open(os.path.join(d, 'bones.json'), 'w', encoding='utf-8'), indent=1, ensure_ascii=False)
            draw_bones(os.path.join(d, 'bones.png'), pos, par, names, joints, os.path.basename(d.rstrip('/\\')), {j['nodes'][i]['name']: b['kind'] for i, b in zip(joints, bones)}, j)
            res.update(bones=len(bones), named=sum(1 for b in bones if b['guess']))
    return res


BONES_ONLY = '--bones-only' in sys.argv

if __name__ == '__main__' and '--consensus' not in sys.argv and '--textures-v3' not in sys.argv:
    for d in [a for a in sys.argv[1:] if not a.startswith('--')]:
        try: print(d, process(d))
        except Exception as e: print(d, 'FAILED', repr(e))


def consensus(dirs, min_votes=5, share=0.8):
    """Bone names are hashes of Bungie's bone names, so the same hash is the same bone in every rig.
    Vote across all humanoid bones.json files and fix main-bone guesses that disagree with a clear majority
    (e.g. a Vex 'head' that every other rig calls 'neck')."""
    import collections
    files = [os.path.join(d, 'bones.json') for d in dirs if os.path.exists(os.path.join(d, 'bones.json'))]
    data = {f: json.load(open(f, encoding='utf-8')) for f in files}
    votes = collections.defaultdict(collections.Counter)
    for j in data.values():
        if j['body_type'] != 'humanoid': continue
        for b in j['bones']:
            if b['kind'] == 'main': votes[b['name']][b['guess']] += 1
    rule = {}
    for h, c in votes.items():
        g, n = c.most_common(1)[0]
        if n >= min_votes and n / sum(c.values()) >= share: rule[h] = (g, n, sum(c.values()))
    # numbered families: hashes that differ only in the first byte are the same name with another digit
    # (A152A6A2 / A252A6A2 / A352A6A2 = spine 1..3, 0D4EBB10 / 0E4EBB10 = neck 1..2). So 0E4EBB10 is the
    # second neck bone and 7E92D640 above it is the head in every rig, with or without the second neck bone.
    rule['0D4EBB10'] = ('neck', 0, 0); rule['0E4EBB10'] = ('neck', 0, 0); rule['7E92D640'] = ('head', 0, 0)
    report = {}
    for f, j in data.items():
        if j['body_type'] != 'humanoid': continue
        by = {b['name']: b for b in j['bones']}
        fixed = []
        for b in j['bones']:
            r = rule.get(b['name'])
            if r and b['kind'] in ('main', 'aux') and b['guess'] != r[0]:
                b['kind'] = 'main'
                fixed.append((b['name'], b['guess'], r[0])); b['guess'] = r[0]
                b['reason'] = (f'同じハッシュの骨を {r[2]} 体中 {r[1]} 体が {r[0]} と推定（ハッシュ＝元の骨名なので同じ骨）' if r[1] else
                               '番号違いの同じ名前のハッシュ（0D4EBB10＝首1、0E4EBB10＝首2）から、首と頭の並びを確定')
        gs = [b['guess'] for b in j['bones']]
        if 'neck' in gs and 'head' not in gs:   # neck was the old head: its upper child becomes the head
            nk = [b for b in j['bones'] if b['guess'] == 'neck'][-1]
            ch = [b for b in j['bones'] if b['parent'] == nk['name']]
            if ch:
                hd = max(ch, key=lambda b: b['pos_m'][2]); old = hd['guess']; hd['guess'] = 'head'; hd['kind'] = 'main'
                hd['reason'] = '首（多数決で確定）の上の骨'; fixed.append((hd['name'], old, 'head'))
                for b in j['bones']:
                    if b['parent'] == hd['name'] and b['guess'] in ('head_end', None, 'head_sub', 'head_top'):
                        pass
        necks = [b['name'] for b in j['bones'] if b['guess'] == 'neck']
        j['neck'] = {'bone': necks, 'reason': 'chest と head の間の骨（多数決で確認）'} if necks else j['neck']
        j['named'] = sum(1 for b in j['bones'] if b['guess'])
        if fixed:
            j['consensus_fixed'] = [{'bone': a, 'from': b_, 'to': c_} for a, b_, c_ in fixed]
            json.dump(j, open(f, 'w', encoding='utf-8'), indent=1, ensure_ascii=False)
            # redraw
            idx = {b['name']: n for n, b in enumerate(j['bones'])}
            pos = {n: np.array(b['pos_m']) for n, b in enumerate(j['bones'])}
            par = {idx[b['name']]: idx[b['parent']] for b in j['bones'] if b['parent'] in idx}
            names = {n: b['guess'] for n, b in enumerate(j['bones']) if b['guess']}
            fake = {'nodes': [{'name': b['name']} for b in j['bones']]}
            draw_bones(os.path.join(os.path.dirname(f), 'bones.png'), pos, par, names, list(range(len(j['bones']))),
                       os.path.basename(os.path.dirname(f)), {b['name']: b['kind'] for b in j['bones']}, fake)
            report[f] = fixed
    return rule, report


if __name__ == '__main__' and '--consensus' in sys.argv:
    rule, report = consensus([a for a in sys.argv[1:] if not a.startswith('--')])
    print('rules', len(rule))
    for f, fx in report.items(): print(f, fx)


# ---------------------------------------------------------------- texture roles v3 (confidence)
def sample_channels(hlsl):
    """texture slot -> set of channels read from its samples (t5.Sample(...).xyz -> {x,y,z})"""
    out = {}
    for m in re.finditer(r'\bt(\d+)\.(?:Sample\w*|Load|Gather\w*)\(', hlsl):
        i, depth = m.end(), 1
        while i < len(hlsl) and depth:
            depth += {'(': 1, ')': -1}.get(hlsl[i], 0); i += 1
        sw = re.match(r'\.([xyzw]+)', hlsl[i:])
        out.setdefault(int(m.group(1)), set()).update(sw.group(1) if sw else 'xyzw')
    return out


def tex_stats_v3(p, baked=None):
    im = Image.open(p).convert('RGBA'); im.thumbnail((128, 128))
    a = np.asarray(im, np.float32) / 255; rgb = a[..., :3].reshape(-1, 3)
    sat = float((rgb.max(1) - rgb.min(1)).mean())
    sd = rgb.std(0)
    if (sd > 0.01).sum() >= 2:
        c = np.corrcoef(rgb[:, sd > 0.01].T); corr = float(c[np.triu_indices_from(c, 1)].mean())
    else: corr = 1.0
    st = {'saturation': round(sat, 3), 'channel_corr': round(corr, 3), 'channel_std': [round(float(x), 3) for x in sd]}
    if baked and os.path.exists(baked):
        b = Image.open(baked).convert('RGB').resize((64, 64)); t = Image.open(p).convert('RGB').resize((64, 64))
        bl = np.asarray(b.convert('L'), np.float32).ravel(); tl = np.asarray(t.convert('L'), np.float32).ravel()
        st['baked_luma_corr'] = round(float(np.corrcoef(bl, tl)[0, 1]), 3) if bl.std() > 1 and tl.std() > 1 else None
        st['baked_mean_dist'] = round(float(np.abs(np.asarray(b, np.float32).reshape(-1, 3).mean(0) - np.asarray(t, np.float32).reshape(-1, 3).mean(0)).mean() / 255), 3)
    return st


def role_v3(t, use, chans, st, st2):
    """-> (role, confidence, evidence list)"""
    u = set(use or ()); ev = []
    ch = ''.join(sorted(chans or ''))
    if chans: ev.append(f'シェーダーが読むチャンネル: {ch}')
    if u: ev.append('出力先: ' + '・'.join({'colour': '色(SV_TARGET0)', 'normal': '法線(SV_TARGET1)', 'surface': '質感(SV_TARGET2)'}[x] for x in sorted(u)))
    srgb = t.get('Colorspace') == 'sRGB'
    if st and st['normal_map_like']:
        return 'normal', 'high', ev + ['画像が法線マップの特徴（平均 RG≈0.5、B が高い）']
    if not u:
        return 'not used by the pixel shader outputs', 'medium', ev + ['ピクセルシェーダの出力に届かない（頂点・エフェクト・別パス用の可能性）']
    single = chans is not None and len(chans) == 1
    gray = st2['saturation'] < 0.04 or st2['channel_corr'] > 0.98 and st2['saturation'] < 0.08
    packed = st2['channel_corr'] < 0.5 and (np.array(st2['channel_std']) > 0.02).sum() >= 2
    bc, bd = st2.get('baked_luma_corr'), st2.get('baked_mean_dist')
    if gray: ev.append(f"ほぼ灰色（彩度 {st2['saturation']}）")
    if packed: ev.append(f"RGB がばらばら（相関 {st2['channel_corr']}）＝別々のマスクを詰め込んだ画像")
    if bc is not None: ev.append(f'焼き出した色との模様の相関 {bc}、平均色の差 {bd}')
    if u == {'normal'} or (u <= {'normal', 'surface'} and 'normal' in u and not srgb and len(chans or 'xyzw') == 2):
        conf = 'high' if chans and len(chans) == 2 else 'medium'
        return 'normal / detail normal', conf, ev + (['2チャンネル（xy）だけ読む＝法線の典型'] if conf == 'high' else [])
    if single:
        return f'mask (single channel {ch})', 'high', ev + ['1チャンネルだけ読む＝マスク・数値データ（色としては使われない）']
    if chans is not None and len(chans) == 2 and 'colour' not in u:
        return f'mask pair ({ch})', 'medium', ev + ['2チャンネルだけ読む＝マスク2枚分']
    if 'colour' in u:
        if srgb and not gray and not packed:
            if (bc is not None and bc > 0.5) or (bd is not None and bd < 0.15):
                return 'albedo / colour', 'high', ev + ['色空間 sRGB・色付き・焼き出した色と一致']
            return 'colour (detail / dye / overlay)', 'medium', ev + ['色付きだが焼き出した色とは一致しない（重ねる模様・染色用の可能性）']
        if srgb and gray and bc is not None and bc > 0.5:
            return 'albedo (grayscale; colour comes from shader dye)', 'high', ev + ['sRGB の灰色画像で、焼き出した色と模様が一致＝明暗の元絵。色はシェーダーの染色値で付く']
        if chans is not None and len(chans) == 2:
            return f'mask pair ({ch})', 'medium', ev + ['2チャンネルだけ読む＝マスク2枚分']
        if srgb and gray:
            return 'grayscale detail / colour mask', 'medium' if bc is not None else 'low', ev + ['sRGB だが灰色＝明暗の模様か、色を乗せる範囲のマスク' + ('' if bc is not None else '（焼き出した色が無く照合できない）')]
        if packed or not srgb:
            return 'mask / packed data (' + ', '.join(sorted(u)) + ')', 'medium' if packed or single else 'low', ev
        return 'colour (unclear)', 'low', ev
    if u == {'surface'}:
        return 'surface (metal / smoothness / emission)', 'high' if (not srgb and (single or packed or gray)) else 'medium', ev
    return 'mask / packed data (' + ', '.join(sorted(u)) + ')', 'low', ev


def textures_v3(d):
    p = os.path.join(d, 'textures_index.json')
    ti = json.load(open(p, encoding='utf-8'))
    hd = find(find(d, 'shaders') or d, 'HLSL') if find(d, 'shaders') else None
    changed = 0
    for mh, e in ti.items():
        hp = os.path.join(hd, f"PS_{e['pixel_shader']}.hlsl") if hd else None
        hl = open(hp, encoding='utf-8', errors='ignore').read() if hp and os.path.exists(hp) else ''
        sc = sample_channels(hl)
        baked = os.path.join(d, e['baked_colour']) if e.get('baked_colour') else None
        for t in e['textures']:
            prev = t.get('previous_role_guess', t['role_guess']) if t.get('rules') == 'v3' else t['role_guess']
            fp = os.path.join(d, t['file']) if t.get('file') else None
            if not fp or not os.path.exists(fp):
                role, conf, ev = t['role_guess'], 'low', ['テクスチャ画像が無い']
            else:
                st2 = tex_stats_v3(fp, baked)
                t['stats'].update(st2)
                ch = sc.get(t['slot'])
                t['sampled_channels'] = ''.join(sorted(ch)) if ch else None
                role, conf, ev = role_v3({'Colorspace': t['colorspace']}, t['shader_output_use'], ch, t['stats'], st2)
            t['role_guess'], t['confidence'], t['evidence'], t['rules'] = role, conf, ev, 'v3'
            t.pop('previous_role_guess', None)
            if role != prev: t['previous_role_guess'] = prev; changed += 1
    json.dump(ti, open(p, 'w', encoding='utf-8'), indent=1, ensure_ascii=False)
    return changed


if __name__ == '__main__' and '--textures-v3' in sys.argv:
    for d in [a for a in sys.argv[1:] if not a.startswith('--')]:
        try: print(d, 'changed', textures_v3(d))
        except Exception as ex: print(d, 'FAILED', repr(ex))
