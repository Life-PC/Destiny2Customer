"""Turn tools/blender/anim_catalog.py output into contact sheets + a candidate index.

    python tools/anim_sheet.py <catalog dir (anim_stats.json, frames/)> <entity dir>

Writes <entity dir>/animations_catalog/: index.json (stats + candidate kind per clip), sheet_NN.png
(one row per clip: 6 frames spread over the clip, oldest left) and candidates.md (best guesses for idle / hit / death …).
The kind is a guess from motion statistics; confirm on the sheet.
"""
import json
import os
import sys

from PIL import Image, ImageDraw, ImageFont

cat, ent = sys.argv[1], sys.argv[2]
st = json.load(open(os.path.join(cat, 'anim_stats.json')))
out = os.path.join(ent, 'animations_catalog'); os.makedirs(out, exist_ok=True)
fonts = ['C:/Windows/Fonts/meiryo.ttc', 'C:/Windows/Fonts/msgothic.ttc']
font = next((ImageFont.truetype(f, 15) for f in fonts if os.path.exists(f)), ImageFont.load_default())
small = next((ImageFont.truetype(f, 12) for f in fonts if os.path.exists(f)), ImageFont.load_default())

KIND_JA = {'death': '死亡', 'idle': '待機（ループ）', 'move': '移動（ループ）', 'hit': '被弾・ひるみ', 'pose': '静止ポーズ／加算用',
           'attack_or_action': '攻撃・動作', 'other': 'その他'}


def kind(n, s):
    if 'error' in s: return 'other', 0
    sec = max(s['seconds'], 0.01); mps = s['motion'] / sec
    pe, he = s.get('pelvis_end_ratio') or 1, s.get('head_end_ratio') or 1
    if s['motion'] < 0.02 or s['frames'] <= 2: return 'pose', 1
    if s['loop_error'] > 0.08 and (pe < 0.55 or he < 0.5) and s['motion'] > 0.3:
        return 'death', (1 - min(pe, he)) + min(s['motion'], 3) / 3
    if s['loop_error'] < 0.02 and s['travel_m'] > 0.4: return 'move', s['travel_m']
    if s['loop_error'] < 0.02 and mps < 0.12 and s['travel_m'] < 0.15:
        return 'idle', s['seconds'] / 3 + (1 if pe > 0.8 else 0) - mps
    if sec <= 1.4 and s['travel_m'] < 0.4 and s['loop_error'] < 0.08 and s['motion'] > 0.05:
        return 'hit', (1.4 - sec) + (0.08 - s['loop_error']) * 5
    return 'attack_or_action', 0


rows = []
for n, s in st['anims'].items():
    named = n.split('_', 1)[1] if '_' in n else None
    k, score = kind(n, s)
    rows.append({'file': f'animations_fbx/{n}.fbx', 'hash': n.split('_')[0], 'name': named, 'kind_guess': k,
                 'kind_guess_ja': KIND_JA[k], 'score': round(score, 3), **s})
rows.sort(key=lambda r: r['file'])
for i, r in enumerate(rows): r['sheet'] = f'sheet_{i // 20 + 1:02d}.png'; r['row'] = i % 20 + 1
json.dump({'note': 'kind_guess は動きの統計からの推定。sheet の該当行で目視確認すること。loop_error≈0 は最初と最後の姿勢が同じ（ループ）、'
                   'pelvis_end_ratio は最後の腰の高さ／立ち姿の腰の高さ、travel_m は腰の水平移動量。',
           'fps': st['fps'], 'height_m': st['height_m'], 'clips': rows},
          open(os.path.join(out, 'index.json'), 'w', encoding='utf-8'), indent=1, ensure_ascii=False)

F = 160; LW = 250
for p in range(0, len(rows), 20):
    chunk = rows[p:p + 20]
    im = Image.new('RGB', (LW + F * 6, F * len(chunk)), (30, 32, 38)); dr = ImageDraw.Draw(im)
    for i, r in enumerate(chunk):
        y = i * F
        stem = os.path.basename(r['file'])[:-4]
        for kf in range(6):
            fp = os.path.join(cat, 'frames', f'{stem}_{kf}.png')
            if os.path.exists(fp): im.paste(Image.open(fp).convert('RGB').resize((F, F)), (LW + kf * F, y))
        col = {'death': (255, 120, 120), 'idle': (140, 220, 140), 'hit': (255, 200, 100), 'move': (130, 190, 255)}.get(r['kind_guess'], (200, 200, 200))
        dr.text((8, y + 8), f"{r['row']:02d}  {stem}", fill=(255, 255, 255), font=font)
        dr.text((8, y + 34), f"推定: {r['kind_guess_ja']}", fill=col, font=font)
        if 'seconds' in r:
            dr.text((8, y + 62), f"{r['seconds']} 秒 / {r['frames']} フレーム", fill=(190, 190, 190), font=small)
            dr.text((8, y + 80), f"ループ誤差 {r['loop_error']}  移動 {r['travel_m']} m", fill=(190, 190, 190), font=small)
            dr.text((8, y + 98), f"腰の高さ 最後 {r['pelvis_end_ratio']}  最低 {r['pelvis_min_ratio']}", fill=(190, 190, 190), font=small)
        dr.line([(0, y + F - 1), (im.width, y + F - 1)], fill=(60, 62, 70))
    im.save(os.path.join(out, f'sheet_{p // 20 + 1:02d}.png'), optimize=True)

key = os.path.basename(os.path.normpath(ent))
md = [f'# {key} アニメーション候補（自動推定）', '',
      f'全 {len(rows)} 本。推定は動きの統計から。**シートで目視確認してから使うこと。** 各行の画像は左から右へ時間順（6コマ）。', '']
for k in ['idle', 'hit', 'death', 'move', 'attack_or_action', 'pose', 'other']:
    rs = sorted([r for r in rows if r['kind_guess'] == k], key=lambda r: -r['score'])
    if not rs:
        if k in ('idle', 'hit', 'death'):
            md += [f'## {KIND_JA[k]}（0 本）', '', '**候補なし**（動きの統計では該当なし。全体が少ない・人型でない等。シートで目視確認すること）', '']
        continue
    md += [f'## {KIND_JA[k]}（{len(rs)} 本）', '', '| ファイル | 名前 | 秒 | シート・行 |', '|---|---|---:|---|']
    for r in rs[:25 if k in ('idle', 'hit', 'death', 'move') else 12]:
        md.append(f"| {os.path.basename(r['file'])} | {r['name'] or ''} | {r.get('seconds', '')} | {r['sheet']} {r['row']}行目 |")
    if len(rs) > 25: md.append(f'| …ほか {len(rs) - 25} 本（index.json 参照） | | | |')
    md.append('')
open(os.path.join(out, 'candidates.md'), 'w', encoding='utf-8').write('\n'.join(md))
print(key, {k: sum(r['kind_guess'] == k for r in rows) for k in KIND_JA})
