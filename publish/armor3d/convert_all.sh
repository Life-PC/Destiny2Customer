#!/bin/sh
# Convert every exported armour piece (D:/Tools/CharmExportArmor/<hash>/) to a game glb and publish the list.
#   sh convert_all.sh [jobs]      (default 3 Blender processes)
# Output: _work/armor3d/parts_d/<hash>.glb (Draco), then copied to battle/art/armor3d/parts/ + parts.json
set -e
cd "$(dirname "$0")"
ROOT=D:/Tools/CharmExportArmor
OUT=D:/作業用/D2Mobius/_work/armor3d/parts_d
GAME=D:/作業用/D2Mobius/battle/art/armor3d
BL="D:/Tools/blender-5.2.2-windows-x64/blender.exe"
J=${1:-3}
mkdir -p "$OUT/_tex" "$GAME/parts"
python tex_prep.py $ROOT "$OUT" 2>/dev/null
ls $ROOT | grep -E '^[0-9]+$' | while read h; do [ -f "$OUT/$h.glb" ] || [ ! -f "$ROOT/$h/$h.fbx" ] || echo $h; done > "$OUT/todo.txt"
echo "todo $(wc -l < "$OUT/todo.txt")"
split -n l/$J -d "$OUT/todo.txt" "$OUT/chunk_"
for c in "$OUT"/chunk_*; do
  "$BL" -b --factory-startup -P piece_convert.py -- $ROOT "$OUT" $(cat "$c") > "$c.log" 2>&1 &
done
wait
cat "$OUT"/chunk_*.log | grep -E '^(OK|MISSING|NOARM)' | awk '{print $1}' | sort | uniq -c
cp "$OUT"/*.glb "$GAME/parts/"
python -c "
import json,glob,os; json.dump(sorted(os.path.basename(f)[:-4] for f in glob.glob('$GAME/parts/*.glb')),open('$GAME/parts.json','w'))"
du -sh "$GAME"
