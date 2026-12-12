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


IDLE_NAMES = {'idle', 'dps_idle'}
DEATH_NAMES = {'land_dead_front', 'land_dead_back', 'vehicle_death_fall'}
HIT_NAMES = {'flinch'}
# pelvis ratios only mean something when the pelvis stands clearly above the ground at rest
# (not for floating / sunken bodies such as Oryx, Gorgon, Harpy)
PELVIS_OK = st.get('rest_pelvis_z', 0) >= 0.2 * st.get('height_m', 1)


def kind(n, s):
    """-> (kind, score, reason)"""
    if 'error' in s: return 'other', 0, 'error'
    name = n.split('_', 1)[1] if '_' in n else None
    if name:   # Bungie's own clip names win over statistics
        if name in IDLE_NAMES: return 'idle', 5, f'名前 {name}'
        if name in DEATH_NAMES: return 'death', 5, f'名前 {name}'
        if name in HIT_NAMES: return 'hit', 5, f'名前 {name}'
    sec = max(s['seconds'], 0.01); mps = s['motion'] / sec
    pe = s.get('pelvis_end_ratio') if PELVIS_OK else None
    pm = s.get('pelvis_min_ratio') if PELVIS_OK else None
    if pe is not None and not (0 <= (pm if pm is not None else pe) and pe <= 1.6):
        pe = pm = None   # the clip moves the whole body up/down (arena pits, flying): height ratio is meaningless
    he = s.get('head_end_ratio') or 1
    if s['motion'] < 0.02 or s['frames'] <= 2:
        return 'pose', 1, '動きがほぼ無い'
    if name:
        return 'attack_or_action', 0, f'名前 {name}（攻撃・演出などの名前付き。待機・死亡・被弾にはしない）'
    low_end = (pe is not None and pe < 0.55) or he < 0.5
    if s['loop_error'] > 0.08 and low_end and s['motion'] > 0.3:
        return 'death', (1 - min(pe if pe is not None else 1, he)) + min(s['motion'], 3) / 3, '最後に低い姿勢で終わり、ループしない'
    looping = s['loop_error'] < 0.02
    if looping and s['travel_m'] > 0.4: return 'move', s['travel_m'], 'ループして移動する'
    if looping and mps < 0.12 and s['travel_m'] < 0.15:
        if pe is not None and (pe < 0.8 or (pm is not None and pm < 0.7)):
            return 'pose', 0.5, f'動きの小さいループだが腰が低い（最後 {pe}）＝しゃがみ・屈み姿勢'
        if s['seconds'] < 1.5:
            return 'pose', 0.4, f"動きの小さいループだが短い（{s['seconds']}秒）＝構え・照準・加算用の可能性"
        return 'idle', s['seconds'] / 3 + (1 if pe is None or pe > 0.9 else 0) - mps, '動きの小さいループ' + ('' if PELVIS_OK else '（腰の高さは判定に使えない体）')
    if sec <= 1.4 and s['travel_m'] < 0.4 and s['loop_error'] < 0.08 and s['motion'] > 0.05 \
            and (pm is None or pm > 0.7):
        return 'hit', (1.4 - sec) + (0.08 - s['loop_error']) * 5, '短く、元の姿勢に戻る'
    return 'attack_or_action', 0, 'その他の動き'


old, shown = {}, {}   # old = 2nd-edition kind (baseline for 'previous_kind'), shown = kind printed on the current sheet
op = os.path.join(out, 'index.json')
if os.path.exists(op):
    oj = json.load(open(op, encoding='utf-8'))
    for r in oj['clips']:
        old[r['file']] = r.get('previous_kind', r['kind_guess']) if oj.get('rules') == 'v3' else r['kind_guess']
        shown[r['file']] = r['kind_guess']
rows = []
for n, s in st['anims'].items():
    named = n.split('_', 1)[1] if '_' in n else None
    k, score, why = kind(n, s)
    f = f'animations_fbx/{n}.fbx'
    rows.append({'file': f, 'hash': n.split('_')[0], 'name': named, 'kind_guess': k,
                 'kind_guess_ja': KIND_JA[k], 'reason': why, 'score': round(score, 3),
                 **({'previous_kind': old[f]} if f in old and old[f] != k else {}), **s})
rows.sort(key=lambda r: r['file'])
for i, r in enumerate(rows): r['sheet'] = f'sheet_{i // 20 + 1:02d}.png'; r['row'] = i % 20 + 1
changed = [r for r in rows if 'previous_kind' in r]
json.dump({'note': 'kind_guess は動きの統計とクリップ名からの推定（reason に根拠）。sheet の該当行で目視確認すること。loop_error≈0 は最初と最後の姿勢が同じ（ループ）、'
                   'pelvis_end_ratio は最後の腰の高さ／立ち姿の腰の高さ、travel_m は腰の水平移動量。previous_kind は第2版での推定（変わったものだけ）。',
           'rules': 'v3', 'pelvis_ratio_usable': PELVIS_OK, 'fps': st['fps'], 'height_m': st['height_m'], 'clips': rows},
          open(op, 'w', encoding='utf-8'), indent=1, ensure_ascii=False)

F = 160; LW = 250
redo = {r['sheet'] for r in rows if shown.get(r['file']) != r['kind_guess']} if old and '--all-sheets' not in sys.argv else None
for p in range(0, len(rows), 20):
    chunk = rows[p:p + 20]
    if redo is not None and f'sheet_{p // 20 + 1:02d}.png' not in redo: continue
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
md = [f'# {key} アニメーション候補（自動推定・第3版ルール）', '',
      f'全 {len(rows)} 本。推定は動きの統計とクリップ名から（根拠は index.json の reason）。**シートで目視確認してから使うこと。** 各行の画像は左から右へ時間順（6コマ）。', '']
if not PELVIS_OK:
    md += ['※ この体は立ち姿でも腰が地面近くにある（浮いている・沈んでいる等）ため、腰の高さは判定に使っていない。', '']
if old:
    md += ['## 第3版での変更', '', f'第2版から種類が変わったもの: **{len(changed)} 本**（全 {len(rows)} 本中）', '']
    from collections import Counter
    for (a_, b_), c in Counter((r['previous_kind'], r['kind_guess']) for r in changed).most_common():
        md.append(f'- {KIND_JA.get(a_, a_)} → {KIND_JA[b_]}: {c} 本')
    ex = sorted(changed, key=lambda r: (r['previous_kind'] != 'idle', r['name'] is None, r['file']))[:6]
    if ex:
        md += ['', '代表例:']
        for r in ex:
            md.append(f"- {os.path.basename(r['file'])}: {KIND_JA.get(r['previous_kind'])} → {r['kind_guess_ja']}（{r['reason']}）")
    md.append('')
for k in ['idle', 'hit', 'death', 'move', 'attack_or_action', 'pose', 'other']:
    rs = sorted([r for r in rows if r['kind_guess'] == k], key=lambda r: -r['score'])
    if not rs:
        if k in ('idle', 'hit', 'death'):
            md += [f'## {KIND_JA[k]}（0 本）', '', '**候補なし**（統計・名前のどちらでも該当なし。アニメーションが少ない、人型でない、演出で消える等。シートで目視確認すること）', '']
        continue
    md += [f'## {KIND_JA[k]}（{len(rs)} 本）', '', '| ファイル | 名前 | 秒 | 腰（最後） | シート・行 | 根拠 |', '|---|---|---:|---:|---|---|']
    for r in rs[:25 if k in ('idle', 'hit', 'death', 'move') else 12]:
        md.append(f"| {os.path.basename(r['file'])} | {r['name'] or ''} | {r.get('seconds', '')} | {r.get('pelvis_end_ratio', '')} | {r['sheet']} {r['row']}行目 | {r['reason']} |")
    if len(rs) > 25: md.append(f'| …ほか {len(rs) - 25} 本（index.json 参照） | | | | | |')
    md.append('')
open(os.path.join(out, 'candidates.md'), 'w', encoding='utf-8').write('\n'.join(md))
print(key, 'changed', len(changed), {k: sum(r['kind_guess'] == k for r in rows) for k in KIND_JA}, 'sheets_redrawn', len(redo) if redo is not None else 'all')
