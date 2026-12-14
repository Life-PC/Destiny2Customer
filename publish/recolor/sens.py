import sys, json, os, numpy as np
sys.path.insert(0, 'D:/作業用/D2Mobius/tools')
import d2shader_bake as B
D = 'D:/D2Mobius_extract/enemies/hobgoblin'; RES = 128
def load(mh):
    mj = json.load(open(f'{D}/materials/{mh}.json', encoding='utf-8'))
    px = mj['Material']['Pixel']
    hp = f"{D}/shaders/HLSL/PS_{px['Hash']}.hlsl"
    tex = {}
    for s, t in (px.get('Textures') or {}).items():
        p = f"{D}/textures/{t['Hash']}.png"
        if os.path.exists(p) and t.get('Dimension') == '2D': tex[int(s)] = B.Tex(p, t.get('Colorspace') == 'sRGB')
    class M:
        def sample(self, uv): return np.full((4, uv.shape[1]), 0.5, np.float32)
    return open(hp, encoding='utf-8', errors='ignore').read(), px.get('CBuffers') or [], [tex.get(i, M()) for i in range(16)]
if __name__ == '__main__':
  out = {}
  for mh in sys.argv[2:]:
      h, cb, tx = load(mh)
      base, _ = B.run(h, cb, tx, RES)
      res = []
      for i, c in enumerate(cb):
          if c['W'] != 1.0 or not all(0 <= c[k] <= 4 for k in 'XYZ'): continue
          cb2 = [dict(x) for x in cb]; cb2[i].update(X=0.0, Y=1.0, Z=0.0)
          img, _ = B.run(h, cb2, tx, RES)
          d = np.abs(img - base).sum(-1)
          frac = float((d > 0.02).mean())
          if frac > 0.005: res.append((i, [round(c[k], 3) for k in 'XYZ'], round(frac, 3)))
      out[mh] = res
      print(mh, 'mean', np.round(B.lin_to_srgb(base).reshape(-1, 3).mean(0), 2).tolist(), res, flush=True)
  json.dump(out, open('sens.json', 'w'))
  