import json, struct, re, os, glob, sys, numpy as np
sys.path.insert(0, 'D:/作業用/D2Mobius/tools')
import d2shader_bake as B
R = 'D:/D2Mobius_extract/enemies'

# ---------- glb / surface samples ----------
def load_glb(e):
    b = open(f'{R}/{e}/model.glb', 'rb').read(); n = struct.unpack('<I', b[12:16])[0]; g = json.loads(b[20:20 + n])
    o = 20 + n; bl = struct.unpack('<I', b[o:o + 4])[0]; return g, b[o + 8:o + 8 + bl]
def acc(g, BIN, i):
    a = g['accessors'][i]; bv = g['bufferViews'][a['bufferView']]; nc = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4}[a['type']]
    dt = {5126: np.float32, 5123: np.uint16, 5125: np.uint32, 5121: np.uint8}[a['componentType']]; isz = np.dtype(dt).itemsize
    st = bv.get('byteStride') or nc * isz; off = bv.get('byteOffset', 0) + a.get('byteOffset', 0)
    raw = np.frombuffer(BIN, np.uint8, (a['count'] - 1) * st + nc * isz, off)
    idx = (np.arange(a['count'])[:, None] * st + np.arange(nc * isz)[None]).ravel()
    return raw[idx].view(dt).reshape(a['count'], nc).astype(np.float32)
def parts_cfg(e):
    P = {}
    for f in glob.glob(f'{R}/{e}/fbx/*_info.cfg'):
        for k, p in json.load(open(f, encoding='utf-8')).get('Parts', {}).items():
            m = p.get('Misc', {});
            if 'VertexScale' in m: P[k] = (m['VertexOffset'][2], m['VertexScale'][2])
    return P
def samples(e, mat, N=60000, seed=0):
    g, BIN = load_glb(e); P = parts_cfg(e); rng = np.random.default_rng(seed); TU, TH, A = [], [], []
    for nd in g['nodes']:
        if nd.get('extras', {}).get('d2_material') != mat or 'mesh' not in nd: continue
        part = nd['name'].split('_')[0]; off, sc = P.get(part, (None, None))
        for p in g['meshes'][nd['mesh']]['primitives']:
            Pp = acc(g, BIN, p['attributes']['POSITION']); T = acc(g, BIN, p['attributes']['TEXCOORD_0']); I = acc(g, BIN, p['indices']).astype(int).reshape(-1, 3)
            h = (Pp[:, 1] - off) / sc if off is not None else np.zeros(len(Pp))
            a = 0.5 * np.linalg.norm(np.cross(Pp[I[:, 1]] - Pp[I[:, 0]], Pp[I[:, 2]] - Pp[I[:, 0]]), axis=1)
            TU.append(T[I]); TH.append(h[I]); A.append(a)
    TU = np.concatenate(TU); TH = np.concatenate(TH); A = np.concatenate(A)
    k = rng.choice(len(A), N, p=A / A.sum()); r1, r2 = rng.random(N), rng.random(N); s = np.sqrt(r1)
    w = np.stack([1 - s, s * (1 - r2), s * r2], 1)
    return (TU[k] * w[:, :, None]).sum(1), (TH[k] * w).sum(1)

# ---------- material / shader ----------
def mat_json(e, m): return json.load(open(f'{R}/{e}/materials/{m}.json', encoding='utf-8'))['Material']['Pixel']
def hlsl(e, ps): return open(f'{R}/{e}/shaders/HLSL/PS_{ps}.hlsl', encoding='utf-8', errors='ignore').read()
def cbv(e, m): return [[c[k] for k in 'XYZW'] for c in (mat_json(e, m).get('CBuffers') or [])]
def textures(e, m):
    out = {}
    for slot, t in (mat_json(e, m).get('Textures') or {}).items():
        p = f"{R}/{e}/textures/{t['Hash']}.png"
        if os.path.exists(p) and t.get('Dimension', '2D') == '2D': out[int(slot)] = B.Tex(p, t.get('Colorspace') == 'sRGB')
    return out

class Missing:
    def sample(self, uv): return np.full((4, uv.shape[1]), 0.5, np.float32)

def run_at(src, cbuffer, tex, uv, h, ndv=1.0, vshift=-1.0):
    """execute the pixel shader at given glb uv (shader v = glb v + vshift) and heights h (v1.w)."""
    N = len(uv); B.N = N
    env = dict(np=np, S=B.S, vec=B.vec, dot=B.dot, saturate=B.saturate, rsqrt=B.rsqrt, frac=B.frac, log2=B.log2, exp2=B.exp2,
               sqrt=B.sqrt, lerp=B.lerp, cmp=B.cmp, min=np.minimum, max=np.maximum, abs=np.abs, sin=np.sin, cos=np.cos,
               floor=np.floor, ceil=np.ceil, round_ne=B.round_ne, round_z=B.round_z, round_ni=B.round_ni, round_pi=B.round_pi,
               mad=B.mad, sign=np.sign, trunc=np.trunc)
    one = np.ones(N, np.float32); z = np.zeros(N, np.float32)
    u, v = uv[:, 0].astype(np.float32), (uv[:, 1] + vshift).astype(np.float32)
    env['v0'] = np.stack([z, z, one, z]); env['v1'] = np.stack([one, z, z, h.astype(np.float32)]); env['v2'] = np.stack([z, one, z, z])
    env['v3'] = np.stack([u, v, u, v]); env['v4'] = np.stack([z, z, z, one]); env['v5'] = np.stack([z, z, z, one])
    env['v6'] = np.stack([u * 1920, v * 1080, z + 0.5, one]); env['v7'] = one
    a = np.zeros((max(256, len(cbuffer)), 4, N), np.float32)
    for i, c in enumerate(cbuffer): a[i] = np.array(c, np.float32)[:, None]
    env['cb0'] = a
    cam = np.zeros((16, 4, N), np.float32); s = np.sqrt(max(0.0, 1 - ndv ** 2)); cam[7, 0] = 2 * s; cam[7, 2] = 2 * ndv
    for k in range(1, 16): env[f'cb{k}'] = cam if k == 12 else np.zeros((256, 4, N), np.float32)
    env['TX'] = [tex.get(i, Missing()) for i in range(16)]
    for i in range(16): env[f'r{i}'] = np.zeros((4, N), np.float32)
    for i in range(4): env[f'o{i}'] = np.zeros((4, N), np.float32)
    skipped = []
    for ln, line in enumerate(src.splitlines(), 1):
        ls = line.strip()
        if not ls or ls.startswith(('//', '#')): continue
        if re.match(r'^(if|else|endif|loop|discard|return|\}|\{|float4 r|uint4|float4 fDest|Texture|SamplerState|cbuffer|void|out |float|uint )', ls): continue
        tr = B.translate(ls)
        if tr is None:
            if re.match(r'^[ro]\d+\.', ls): skipped.append(ln)
            continue
        dst, mask, ex = tr
        try:
            val = np.asarray(eval(ex, env), np.float32)
            if val.ndim == 0: val = np.full((1, N), val, np.float32)
            if val.ndim == 1: val = val.reshape(1, N) if val.size == N else val.reshape(-1, 1).repeat(N, 1)
            for j, c in enumerate(mask): env[dst][B.SW[c]] = val[j if val.shape[0] > 1 else 0]
        except Exception: skipped.append(ln)
    o1, o2 = env['o1'], env['o2']
    L = np.sqrt(((o1[:3] * 2 - 1) ** 2).sum(0))
    return dict(o0=env['o0'], o1=o1, o2=o2, smooth=np.clip((L / 2 - 0.375) / 0.125, 0, 1), lenf=L / 2,
                metal=np.clip(o2[0], 0, 1), ao=np.clip(2 * o2[1], 0, 1), emis=np.clip(2 * o2[1] - 1, 0, 1), skipped=skipped)

# ---------- static reading helpers ----------
OP = re.compile(r'(?<![\w.])(cb\d+\[\d+\]|icb|[rvo]\d+)\.([xyzw]+)')
def body(src):
    L = src.splitlines(); st = next(i for i, l in enumerate(L) if l.strip().startswith('void main')) 
    return [(i + 1, L[i]) for i in range(st, len(L))]
def slice_for(src, target, before=None):
    """target like 'o2.x' -> lines (in order) that it depends on. before: only lines < before (for an intermediate reg)."""
    need = {target}; keep = []
    lines = [x for x in body(src) if before is None or x[0] < before]
    for ln, l in reversed(lines):
        s = l.strip()
        m = re.match(r'([ro]\d+)\.([xyzw]+)\s*=\s*(.+);', s)
        if m:
            d, mask, ex = m.groups(); hit = [c for c in mask if f'{d}.{c}' in need]
            if not hit: continue
            keep.append((ln, s))
            for c in hit: need.discard(f'{d}.{c}')
            ops = OP.findall(ex)
            for c in hit:
                i = mask.index(c)
                for reg, sw in ops:
                    if reg.startswith(('cb', 'icb', 'v')): continue
                    comps = sw[i] if len(sw) == len(mask) else sw
                    for cc in comps: need.add(f'{reg}.{cc}')
        elif s.startswith('if (') or s.startswith('discard'):
            pass
    return list(reversed(keep))
def samples_lines(src):
    out = []
    for ln, l in body(src):
        for m in re.finditer(r'\bt(\d+)\.(Sample\w*|Load)\(\s*s\d+_s\s*,\s*([^;]*?)\)\.?([xyzw]*)\s*;', l):
            out.append((ln, int(m.group(1)), m.group(3).strip(), m.group(4) or 'xyzw', l.strip().split('=')[0].strip()))
    return out
def outputs(src): return [(ln, l.strip()) for ln, l in body(src) if re.match(r'\s*o[012]\.', l)]
