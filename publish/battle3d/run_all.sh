#!/bin/bash
# recolour (theme = weak element in battle/content.js) + pose + right-facing render + crop for the battle screen
cd "$(dirname "$0")"
O=D:/作業用/D2Mobius/_work/battle3d; G=D:/作業用/D2Mobius/battle/art/enemies_3d; BL="D:/Tools/blender-5.2.2-windows-x64/blender.exe"
mkdir -p $G
one() {
  k=$1; th=$2; E=D:/D2Mobius_extract/enemies/$k
  python recolor_auto.py $E $O/$k $th > $O/$k.recolor.log 2>&1
  "$BL" -b --factory-startup -P battle_render.py -- $O/$k/model.glb $E $O/$k/battle_raw.png ${3:--} ${4:-0.3} 2>&1 | grep -E "CLIP|Error" > $O/$k.render.log
  python -c "
from PIL import Image
im=Image.open('$O/$k/battle_raw.png').convert('RGBA'); im=im.crop(im.getbbox())
s=320/im.height
if im.width*s>480: s=480/im.width
im.resize((round(im.width*s),round(im.height*s)),Image.LANCZOS).save('$G/$k.png')"
  echo "$k $th $(cat $O/$k.render.log)"
}
export -f one; export O G BL
LIST="thrall:solar acolyte:arc knight:solar wizard:void dreg:arc vandal:arc captain:arc servitor:void goblin:void fanatic:arc hobgoblin:solar harpy:solar minotaur:void hydra:arc legionary:solar phalanx:arc psion:void centurion:solar"
echo $LIST | tr ' ' '\n' | tr ':' ' ' | xargs -P 4 -L 1 bash -c 'one "$0" "$1"'
