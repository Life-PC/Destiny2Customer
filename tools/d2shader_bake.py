#!/usr/bin/env python3
"""Bake a Destiny 2 material's real albedo by running its decompiled pixel shader on the CPU (numpy).

    python tools/d2shader_bake.py <charm export dir> [--res 512] [--only <material hash>]
      → <dir>/Baked/<material>.png   (sRGB albedo = SV_TARGET0.rgb of Destiny's G-buffer pass)

Destiny enemy textures are mostly grey detail/mask maps; the colour (Vex bronze, Fallen cloth, Hive bone) is made
in the pixel shader from cbuffer constants. Charm exports the shader as 3Dmigoto HLSL (Shaders/HLSL/PS_<hash>.hlsl,
needs SaveShaderHLSL) and the constants in Materials/<hash>.json (CBuffers = cb0). This tool translates the HLSL
statement by statement to numpy and evaluates it for every texel of a UV grid, with a neutral camera:
  v0 = normal (0,0,1), v1 = tangent (1,0,0), v2 = bitangent (0,1,0), v3.xy = uv, v4 = world pos 0,
  v5 = (0,0,0,1), cb12[7] = camera position (in front of the surface), other view constants 0.
Unsupported statements (integer bit tricks, loops) are skipped and reported; the result is then approximate.
"""
import argparse
import json
import math
import os
import re
import sys

import numpy as np
from PIL import Image

SW = {'x': 0, 'y': 1, 'z': 2, 'w': 3, 'r': 0, 'g': 1, 'b': 2, 'a': 3}


def srgb_to_lin(c):
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def lin_to_srgb(c):
    c = np.clip(c, 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.power(c, 1 / 2.4) - 0.055)


class Tex:
    def __init__(self, path, srgb):
        a = np.asarray(Image.open(path).convert('RGBA'), np.float32) / 255.0
        if srgb: a[..., :3] = srgb_to_lin(a[..., :3])
        self.a = a
        self.h, self.w = a.shape[:2]

    def sample(self, uv):
        """bilinear, wrap; uv: (k>=2, N) → (4, N)"""
        u = (uv[0] % 1.0) * self.w - 0.5
        v = (uv[1] % 1.0) * self.h - 0.5
        x0 = np.floor(u).astype(int); y0 = np.floor(v).astype(int)
        fx = (u - x0)[:, None]; fy = (v - y0)[:, None]
        x0 %= self.w; y0 %= self.h; x1 = (x0 + 1) % self.w; y1 = (y0 + 1) % self.h
        a = self.a
        c = (a[y0, x0] * (1 - fx) + a[y0, x1] * fx) * (1 - fy) + (a[y1, x0] * (1 - fx) + a[y1, x1] * fx) * fy
        return c.T


def S(v, comps):
    """swizzle"""
    return v[[SW[c] for c in comps]]


def V(*xs):
    return np.stack([np.broadcast_to(np.asarray(x, np.float32).reshape(-1) if np.ndim(x) else np.float32(x), (N,)) if np.ndim(x) <= 1 else x.reshape(-1) for x in xs])


def vec(*args):
    rows = []
    for a in args:
        a = np.asarray(a, np.float32)
        if a.ndim == 0: rows.append(np.full((1, N), a, np.float32))
        else: rows.append(a.reshape(-1, N) if a.size != N else a.reshape(1, N))
    return np.concatenate(rows)


def dot(a, b):
    return np.sum(a * b, axis=0, keepdims=True)


def saturate(a): return np.clip(a, 0, 1)
def rsqrt(a): return 1.0 / np.sqrt(np.maximum(a, 1e-12))
def frac(a): return a - np.floor(a)
def log2(a): return np.log2(np.maximum(a, 1e-12))
def exp2(a): return np.exp2(a)
def sqrt(a): return np.sqrt(np.maximum(a, 0))
def lerp(a, b, t): return a + (b - a) * t
def cmp(a): return a.astype(np.float32) * -1.0 if isinstance(a, np.ndarray) and a.dtype == bool else a
def round_ne(a): return np.round(a)
def round_z(a): return np.trunc(a)
def round_ni(a): return np.floor(a)
def round_pi(a): return np.ceil(a)
def mad(a, b, c): return a * b + c


N = 0


def translate(line):
    """3Dmigoto statement → python statement string (or None if unsupported)"""
    s = line.strip().rstrip(';')
    m = re.match(r'^([ro]\d+)\.([xyzw]+)\s*=\s*(.+)$', s)
    if not m: return None
    dst, mask, e = m.groups()
    if re.search(r'\b(asuint|asint|bitfield|countbits|firstbit|imm|<<|>>|&|\||\^|f16tof32|f32tof16|uint|int)\b|\(int\)|\(uint\)|ddx|ddy|fwidth|GetDimensions|SampleLevel|SampleBias|SampleGrad|SampleCmp|Load\(', e):
        if not re.search(r'\.Sample(Level|Bias|Grad)?\(', e): return None
    # ternary at top level:  c ? a : b
    t = re.match(r'^(.+?)\s*\?\s*(.+?)\s*:\s*(.+)$', e)
    if t: e = f'np.where(({t.group(1)}) != 0, {t.group(2)}, {t.group(3)})'
    # texture sampling (SampleLevel/Bias/Grad treated like Sample)
    e = re.sub(r'\bt(\d+)\.Sample(?:Level|Bias|Grad)?\(\s*s\d+_s\s*,\s*([^,()]+(?:\([^()]*\))?[^,()]*)(?:,[^()]*)?\)(\.([xyzw]+))?',
               lambda mm: f"S(TX[{mm.group(1)}].sample({mm.group(2)}), '{mm.group(4) or 'xyzw'}')", e)
    # float literals vectors
    e = re.sub(r'\bfloat[234]\(', 'vec(', e)
    # constant buffers with swizzle
    e = re.sub(r'\b(cb\d+)\[(\d+)\]\.([xyzw]+)', lambda mm: f"S({mm.group(1)}[{mm.group(2)}], '{mm.group(3)}')", e)
    # register / input swizzles
    e = re.sub(r'\b([rvo]\d+)\.([xyzw]+)\b', lambda mm: f"S({mm.group(1)}, '{mm.group(2)}')", e)
    e = re.sub(r'\b(\d+\.?\d*(?:e[-+]?\d+)?)\b', r'\1', e)
    e = e.replace('cmp(', 'cmp(')
    return dst, mask, e


def run(hlsl, cbuffer, textures, res):
    global N
    N = res * res
    gy, gx = np.mgrid[0:res, 0:res].astype(np.float32)
    uv = np.stack([(gx + 0.5) / res, (gy + 0.5) / res])
    env = dict(np=np, S=S, vec=vec, dot=dot, saturate=saturate, rsqrt=rsqrt, frac=frac, log2=log2, exp2=exp2,
               sqrt=sqrt, lerp=lerp, cmp=cmp, min=np.minimum, max=np.maximum, abs=np.abs, sin=np.sin, cos=np.cos,
               floor=np.floor, ceil=np.ceil, round_ne=round_ne, round_z=round_z, round_ni=round_ni, round_pi=round_pi,
               mad=mad, sign=np.sign, trunc=np.trunc)
    ones = np.ones(N, np.float32); zeros = np.zeros(N, np.float32)
    env['v0'] = np.stack([zeros, zeros, ones, ones])          # normal
    env['v1'] = np.stack([ones, zeros, zeros, zeros])         # tangent
    env['v2'] = np.stack([zeros, ones, zeros, zeros])         # bitangent
    env['v3'] = np.stack([uv[0].ravel(), uv[1].ravel(), uv[0].ravel(), uv[1].ravel()])
    env['v4'] = np.stack([zeros, zeros, zeros, ones])         # world position
    env['v5'] = np.stack([zeros, zeros, zeros, ones])
    env['v6'] = np.stack([uv[0].ravel() * 1920, uv[1].ravel() * 1080, zeros + 0.5, ones])
    env['v7'] = ones
    def cb(arr, n):
        a = np.zeros((max(n, len(arr)), 4, N), np.float32)
        for i, c in enumerate(arr): a[i] = np.array([c['X'], c['Y'], c['Z'], c['W']], np.float32)[:, None]
        return a
    env['cb0'] = cb(cbuffer, 256)
    cam = np.zeros((16, 4, N), np.float32); cam[7, 0] = 2.0; cam[7, 2] = 1.0   # camera in front (+x, above)
    for k in range(1, 16):
        env[f'cb{k}'] = cam if k == 12 else np.zeros((256, 4, N), np.float32)
    env['TX'] = textures
    for i in range(16):
        env[f'r{i}'] = np.zeros((4, N), np.float32)
    for i in range(4):
        env[f'o{i}'] = np.zeros((4, N), np.float32)
    skipped = 0
    body = hlsl.split('{', 1)[1] if '{' in hlsl else hlsl
    for line in hlsl.splitlines():
        ls = line.strip()
        if not ls or ls.startswith('//') or ls.startswith('#'): continue
        if re.match(r'^(if|else|endif|loop|discard|return|\}|\{|float4 r|uint4|float4 fDest|Texture|SamplerState|cbuffer|void|out |float|uint )', ls):
            continue
        tr = translate(ls)
        if tr is None:
            if re.match(r'^[ro]\d+\.', ls): skipped += 1
            continue
        dst, mask, e = tr
        try:
            val = eval(e, env)
            val = np.asarray(val, np.float32)
            if val.ndim == 0: val = np.full((1, N), val, np.float32)
            if val.ndim == 1: val = val.reshape(1, N) if val.size == N else val.reshape(-1, 1).repeat(N, 1)
            tgt = env[dst]
            for j, c in enumerate(mask):
                tgt[SW[c]] = val[j if val.shape[0] > 1 else 0]
        except Exception:
            skipped += 1
    o0 = env['o0']
    rgb = np.nan_to_num(o0[:3].reshape(3, res, res).transpose(1, 2, 0))
    return rgb, skipped


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('dir'); ap.add_argument('--res', type=int, default=512); ap.add_argument('--only')
    a = ap.parse_args()
    out = os.path.join(a.dir, 'Baked'); os.makedirs(out, exist_ok=True)
    report = {}
    for mf in sorted(os.listdir(os.path.join(a.dir, 'Materials'))):
        mh = mf[:-5]
        if a.only and mh != a.only: continue
        mj = json.load(open(os.path.join(a.dir, 'Materials', mf), encoding='utf-8'))
        px = mj.get('Material', {}).get('Pixel') or {}
        hp = os.path.join(a.dir, 'Shaders', 'HLSL', f"PS_{px.get('Hash')}.hlsl")
        if not os.path.exists(hp): report[mh] = 'no shader'; continue
        tex = {}
        for slot, t in (px.get('Textures') or {}).items():
            p = os.path.join(a.dir, 'Textures', t['Hash'] + '.png')
            if os.path.exists(p) and t.get('Dimension') == '2D':
                tex[int(slot)] = Tex(p, t.get('Colorspace') == 'sRGB')
        class Missing:
            def sample(self, uv): return np.full((4, uv.shape[1]), 0.5, np.float32)
        textures = [tex.get(i, Missing()) for i in range(16)]
        try:
            rgb, skipped = run(open(hp, encoding='utf-8', errors='ignore').read(), px.get('CBuffers') or [], textures, a.res)
        except Exception as e:
            report[mh] = f'error {e}'; continue
        Image.fromarray((lin_to_srgb(rgb) * 255).astype(np.uint8)).save(os.path.join(out, mh + '.png'))
        report[mh] = f'ok (skipped {skipped}) mean {np.round(lin_to_srgb(rgb).reshape(-1, 3).mean(0), 2).tolist()}'
    json.dump(report, open(os.path.join(out, 'bake_report.json'), 'w'), indent=1)
    for k, v in report.items(): print(k, v)


if __name__ == '__main__':
    main()
