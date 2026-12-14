"""指示7: 8体の主装甲 smooth / ao / metal 簡約式（render_enemy.py の surface_params() 用の参照実装）
各式は HLSL の行番号つき読解（第3版_指示7 メモ）に対応。cb[k] = material json の CBuffers[k] (X,Y,Z,W)。
tex(i, uv) は slot i の線形値 (4,N)。uv はシェーダ側 v3.xy（glb v − 1 仮説, 未確認）。"""
import numpy as np
sat = lambda x: np.clip(x, 0.0, 1.0)
def lerp(a, b, t): return a + (b - a) * t
def clamp(x, lo, hi): return np.minimum(np.maximum(x, lo), hi)

def caps(tex, cb, uv, spec):
    """法線マップごとの上限 min_i saturate(map_i.B + cb[k_i].z)。spec: [(slot, uvcb or None or ('rows',a,b)), kcap]"""
    c = np.ones(uv.shape[1])
    for slot, tr, k in spec:
        if tr is None: u = uv
        elif isinstance(tr, tuple): u = np.stack([cb[tr[1]][0] * uv[0] + cb[tr[1]][1] * uv[1] + cb[tr[1]][2], cb[tr[2]][0] * uv[0] + cb[tr[2]][1] * uv[1] + cb[tr[2]][2]])
        else: u = np.stack([uv[0] * cb[tr][0] + cb[tr][2], uv[1] * cb[tr][1] + cb[tr][3]])
        c = np.minimum(c, sat(tex(slot, u)[2] + cb[k][2]))
    return c

def remap(cb, k, x): return cb[k][1] * x + cb[k][0]

FAMILIES = {}
def fam(name):
    def d(f): FAMILIES[name] = f; return f
    return d

@fam('SIMPLE_CONST')      # .yzx: G=smooth, B=AO, R=色 / metal は cb 定数
def simple_const(tex, cb, uv, p, h=None, ndv=1.0):
    P = tex(p['tP'], uv); s = sat(P[1]); return dict(smooth=np.minimum(s, caps(tex, cb, uv, p['caps'])), ao=sat(P[2]), metal=np.full(uv.shape[1], cb[p['kMetal']][0]))

@fam('SIMPLE_TEXMETAL')   # .yzx: R=metal, G=smooth, B=AO
def simple_texmetal(tex, cb, uv, p, h=None, ndv=1.0):
    P = tex(p['tP'], uv); return dict(smooth=np.minimum(sat(P[1]), caps(tex, cb, uv, p['caps'])), ao=sat(P[2]), metal=P[0])

@fam('ARMOUR_REMAP')      # .zxy: R=metal, G→clamp(a·G+b), B=AO
def armour_remap(tex, cb, uv, p, h=None, ndv=1.0):
    P = tex(p['tP'], uv); s = sat(clamp(remap(cb, p['kS'], P[1]), cb[p['kLo']][0], cb[p['kHi']][0]))
    return dict(smooth=np.minimum(s, caps(tex, cb, uv, p['caps'])), ao=sat(P[2]), metal=P[0])

@fam('ARMOUR_STEP')       # .zxy: m = R>=閾値 (0/1)、金属/非金属で G の曲線を切替、albedo.A で非金属曲線へ
def armour_step(tex, cb, uv, p, h=None, ndv=1.0):
    P = tex(p['tP'], uv); A = tex(p['tAlb'], uv)[3]; m = (P[0] >= cb[p['kT']][0]).astype(float)
    kM, kA, kB = p['kM'], p['kA'], p['kB']
    metal = np.minimum(cb[kM[2]][0], np.maximum(cb[kM[1]][0], remap(cb, kM[0], m)))
    a = np.minimum(cb[kA[2]][0], np.maximum(cb[kA[1]][0], remap(cb, kA[0], P[1])))
    b = np.minimum(cb[kB[2]][0], np.maximum(cb[kB[1]][0], remap(cb, kB[0], P[1])))
    s = sat(lerp(b, a, m)); s = sat(lerp(s, b, A))
    return dict(smooth=np.minimum(s, caps(tex, cb, uv, p['caps'])), ao=sat(P[2]), metal=metal)

@fam('ARMOUR_DUAL')       # .zxyw (vandal 1A473): albedo.A で2本の G 曲線を補間、metal=clamp(R)
def armour_dual(tex, cb, uv, p, h=None, ndv=1.0):
    P = tex(p['tP'], uv); A = tex(p['tAlb'], uv)[3]; kM, kA, kB = p['kM'], p['kA'], p['kB']
    metal = np.minimum(cb[kM[2]][0], np.maximum(cb[kM[1]][0], remap(cb, kM[0], P[0])))
    a = np.minimum(cb[kA[2]][0], np.maximum(cb[kA[1]][0], remap(cb, kA[0], P[1])))
    b = sat(np.minimum(cb[kB[2]][0], np.maximum(cb[kB[1]][0], remap(cb, kB[0], P[1]))))
    return dict(smooth=np.minimum(sat(lerp(b, a, A)), caps(tex, cb, uv, p['caps'])), ao=sat(P[2]), metal=metal)

@fam('ARMOUR_WET')        # .zxyw (vandal 11226): G=clamp, wet lerp (cb0[1]=0 で無効), R=metal, B=AO, A→o2.z
def armour_wet(tex, cb, uv, p, h=None, ndv=1.0):
    P = tex(p['tP'], uv); s = clamp(remap(cb, p['kS'], P[1]), cb[p['kLo']][0], cb[p['kHi']][0])
    w = sat(cb[p['kWet']][1] * (h if h is not None else 0) + cb[p['kWet']][0]); s = sat(lerp(s, cb[p['kWetT']][0] + cb[p['kWetT']][1], w))
    return dict(smooth=np.minimum(s, caps(tex, cb, uv, p['caps'])), ao=sat(P[2]), metal=P[0])

@fam('PACKED_XYZW')       # .xyzw: R=metal, G→lerp(g0,g1,A), B=AO
def packed_xyzw(tex, cb, uv, p, h=None, ndv=1.0):
    P = tex(p['tP'], uv); w = sat(remap(cb, 0, P[3])); s = sat(lerp(remap(cb, p['kL0'], P[1]), remap(cb, p['kL'], P[1]), w))
    return dict(smooth=np.minimum(s, caps(tex, cb, uv, p['caps'])), ao=sat(remap(cb, p['kAO'], P[2])), metal=P[0])

@fam('VEX_VIEW')          # harpy 1A0B8 .zxyw（v<1 側の分岐）。ndv = 最終法線と視線の内積（法線マップ込み）
def vex_view(tex, cb, uv, p, h=None, ndv=1.0):
    P = tex(1, uv); A0 = tex(0, uv)[3]; R, G, Bc, A = P[0], P[1], P[2], P[3]
    d12 = tex(2, np.stack([uv[0] * cb[14][0] + cb[14][2], uv[1] * cb[14][1] + cb[14][3]]))[1]
    f = sat((np.asarray(ndv) ** 2) * cb[2][0] + cb[2][1])                  # L110-112: sat(1-(N·V)^2)
    x = remap(cb, 69, f)                                                    # L116: 0.8 - 1.8 f
    m0 = sat(lerp(R, 4.59478998 * remap(cb, 67, R) * d12, A))              # L150-156
    mx = lerp(m0, x, cb[70][0])                                             # L157-158
    metal = lerp(R, mx, A)                                                  # L160-161（saturate なし）
    s = sat(lerp(G, remap(cb, 71, G), A))                                   # L177-180
    s = lerp(s, remap(cb, 73, s), A0)                                       # L182-184
    w = remap(cb, 9, h if h is not None else 0); s = sat(lerp(s, cb[57][0], w))   # L144,186-187（cb0[9]=0 で無効）
    return dict(smooth=np.minimum(s, caps(tex, cb, uv, p['caps'])), ao=sat(Bc), metal=metal)

@fam('SHANK_DETAIL')      # shank 109AA .zxyw: A マスク域は detail(×6) の G で smooth/metal を作り直す（v<1 側の分岐）
def shank_detail(tex, cb, uv, p, h=None, ndv=1.0):
    P = tex(1, uv); R, G, Bc, A = P[0], P[1], P[2], P[3]
    d6 = tex(2, np.stack([uv[0] * cb[4][0] + cb[4][2], uv[1] * cb[4][1] + cb[4][3]]))[1]
    m58 = remap(cb, 58, R); X = sat(remap(cb, 57, d6)) * sat(4 * m58) + sat(m58 - 0.25)      # L129-132
    metal = sat(lerp(R, X, A))                                                              # L135-136
    k = 4.59478998 * remap(cb, 63, G) * d6                                                  # L92-95
    s = sat(lerp(G, k, A))                                                                  # L99-100
    return dict(smooth=np.minimum(s, caps(tex, cb, uv, p['caps'])), ao=sat(Bc), metal=metal)

@fam('CLOTH')             # o1 長さ = 0.375 − 0.25·saturate(cb[kc].x)：標準の smooth 符号化ではない別モデル
def cloth(tex, cb, uv, p, h=None, ndv=1.0):
    n = uv.shape[1]; c = float(np.clip(cb[p['kc']][0], 0, 1))
    metal = tex(p['tMetal'], uv)[p['chMetal']] if 'tMetal' in p else np.full(n, cb[p['kMetal']][0] if 'kMetal' in p else 0.0)
    ao = sat(remap(cb, p['kAOr'], tex(p['tAO'], uv)[p['chAO']])) if 'kAOr' in p else (sat(tex(p['tAO'], uv)[p['chAO']]) if 'tAO' in p else np.ones(n))
    return dict(smooth=None, cloth_c=c, lenf=0.375 - 0.25 * c, ao=ao, metal=metal)

@fam('CONST')             # 定数のみ（harpy 251FC/25200, wizard 80A79DB0）
def const(tex, cb, uv, p, h=None, ndv=1.0):
    n = uv.shape[1]; s = np.full(n, cb[p['kS']][0])
    if 'caps' in p: s = np.minimum(s, caps(tex, cb, uv, p['caps']))
    return dict(smooth=s, ao=np.full(n, sat(cb[p['kAO']][0]) if 'kAO' in p else 1.0), metal=np.full(n, cb[p['kMetal']][0]))

# シェーダ → (family, params)。caps: (slot, uv変換cb or None(=v3.xy) or ('rows',a,b), cap cb)
SHADERS = {
 'PS_80E1E576': ('SIMPLE_CONST', dict(tP=1, kMetal=56, caps=[(3, None, 14), (4, 15, 16)])),               # thrall
 'PS_80E14664': ('SIMPLE_CONST', dict(tP=1, kMetal=51, caps=[(3, None, 10), (4, 9, 11)])),                # acolyte
 'PS_80E143DE': ('SIMPLE_CONST', dict(tP=1, kMetal=51, caps=[(2, None, 9), (3, 10, 11)])),                # wizard
 'PS_80E11089': ('SIMPLE_TEXMETAL', dict(tP=1, caps=[(2, None, 2)])),                                     # shank
 'PS_80E1A466': ('SIMPLE_TEXMETAL', dict(tP=2, caps=[(3, None, 7), (4, 1, 9)])),                          # vandal
 'PS_80E1A46D': ('ARMOUR_REMAP', dict(tP=1, kS=48, kLo=46, kHi=47, caps=[(2, None, 4), (3, 5, 6)])),      # vandal
 'PS_80E15804': ('ARMOUR_REMAP', dict(tP=1, kS=47, kLo=45, kHi=46, caps=[(2, None, 3), (3, 4, 5)])),      # dreg
 'PS_80E1628B': ('ARMOUR_STEP', dict(tP=2, tAlb=0, kT=2, kM=(53, 51, 52), kA=(59, 57, 58), kB=(56, 54, 55),
                                     caps=[(3, None, 6), (4, 7, 8), (5, 9, 10), (6, 7, 11)])),             # captain
 'PS_80E1628E': ('ARMOUR_STEP', dict(tP=2, tAlb=0, kT=3, kM=(54, 52, 53), kA=(60, 58, 59), kB=(57, 55, 56),
                                     caps=[(3, None, 7), (4, 8, 9), (5, 10, 11), (6, 8, 12)])),            # dreg
 'PS_80E1A473': ('ARMOUR_DUAL', dict(tP=2, tAlb=1, kM=(64, 62, 63), kA=(70, 68, 69), kB=(67, 65, 66),
                                     caps=[(3, None, 18), (4, 19, 20), (5, 21, 22)])),                     # vandal
 'PS_80E11226': ('ARMOUR_WET', dict(tP=1, kS=51, kLo=49, kHi=50, kWet=1, kWetT=52, caps=[(2, None, 5), (3, 6, 7), (4, 8, 9)])),  # vandal
 'PS_80E1109F': ('PACKED_XYZW', dict(tP=1, kL0=55, kL=56, kAO=11, caps=[(2, None, 12), (3, ('rows', 13, 14), 15)])),  # dreg
 'PS_80E1888B': ('PACKED_XYZW', dict(tP=1, kL0=54, kL=55, kAO=10, caps=[(2, None, 11), (3, ('rows', 12, 13), 14)])),  # vandal
 'PS_80E1A0B8': ('VEX_VIEW', dict(caps=[(4, None, 19), (5, 15, 20), (6, 21, 26)])),                       # harpy
 'PS_80E109AA': ('SHANK_DETAIL', dict(caps=[(4, None, 8), (5, 5, 9), (6, 10, 11)])),                      # shank
 'PS_80E106D1': ('CLOTH', dict(kc=48, kMetal=47, tAO=2, chAO=2)),                                         # acolyte (t2.zx → B)
 'PS_80E1434D': ('CLOTH', dict(kc=47, tAO=1, chAO=2)),                                                    # wizard (metal=0 L167)
 'PS_80E159A0': ('CLOTH', dict(kc=41, tMetal=2, chMetal=0, tAO=2, chAO=2)),                               # captain (t2.zxw)
 'PS_80E162A5': ('CLOTH', dict(kc=56)),                                                                   # captain (AO なし)
 'PS_80E157F5': ('CLOTH', dict(kc=63, tAO=3, chAO=2, kAOr=19)),                                           # dreg (metal 下記)
 'PS_80E1A498': ('CLOTH', dict(kc=49, kMetal=48, tAO=2, chAO=2)),                                         # vandal (t2.zw)
 'PS_80E1BECF': ('CLOTH', dict(kc=57)),                                                                   # vandal
 'PS_80E251FC': ('CONST', dict(kS=43, kMetal=9)),                                                         # harpy
 'PS_80E25200': ('CONST', dict(kS=42, kMetal=8)),                                                         # harpy
 'PS_80A79DB0': ('CONST', dict(kS=47, kMetal=46, kAO=5, caps=[(2, None, 6)])),                            # wizard
}
def surface_params(ps, tex, cb, uv, h=None, ndv=1.0):
    f, p = SHADERS[ps]; return FAMILIES[f](tex, cb, uv, p, h, ndv)
