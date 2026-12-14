#!/bin/bash
O=D:/作業用/D2Mobius/_work/battle3d; BL="D:/Tools/blender-5.2.2-windows-x64/blender.exe"
ex() { "$BL" -b --factory-startup -P export_anim.py -- $O/$1/model.glb D:/D2Mobius_extract/enemies/$1 $O/$1/anim.glb 2>&1 | grep -E "CLIPS|Error" | sed "s/^/$1 /"; }
export -f ex; export O BL
ls -d $O/*/ | xargs -n1 basename | grep -v hobgoblin | xargs -P 3 -I{} bash -c 'ex {}'
python - <<'P'
import json, os, re
O = 'D:/作業用/D2Mobius/_work/battle3d'
src = open('D:/作業用/D2Mobius/battle/content.js', encoding='utf-8').read()
names = dict(re.findall(r"^\s+(\w+):\s*\{ n: '([^']+)'", src, re.M))
L = [{'key': k, 'name': names.get(k, k), 'glb': f'{k}/anim.glb'} for k in sorted(os.listdir(O)) if os.path.exists(f'{O}/{k}/anim.glb')]
json.dump(L, open(f'{O}/models.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1); print(len(L), 'models')
P
