"""Batch headless Charm export of armour pieces: python export_armor_batch.py <item list file> <out dir> [limit]
One Charm boot; masculine entity only (index 1, or 0 when there is only one), skinned to the guardian rig; skips done items."""
import sys, os, time; sys.path.insert(0, 'D:/作業用/D2Mobius/tools')
import charm_export as C
Tiger = C.boot()
import System
from System.Collections.Generic import List
from System.Reflection import BindingFlags as BF
from Tiger.Schema.Entity import Entity
from Tiger.Schema.Investment import Investment
System.Type.GetType('Tiger.Schema.Investment.Investment, Tiger').BaseType.GetMethod('LazyInit', BF.Public | BF.NonPublic | BF.Static).Invoke(None, None)
inv = Investment.Get(); skel = Tiger.FileResourcer.Get().GetFile[Entity]('80C304B9').Skeleton
items = [int(x) for x in open(sys.argv[1]).read().split()]; OUT = sys.argv[2]; os.makedirs(OUT, exist_ok=True)
lim = int(sys.argv[3]) if len(sys.argv) > 3 else None
done = 0; t0 = time.time()
for h in items:
    if os.path.exists(f'{OUT}/{h}/{h}.fbx') or os.path.exists(f'{OUT}/{h}.failed'): continue
    if lim is not None and done >= lim: break
    try:
        ents = list(inv.GetEntitiesFromHash(inv.GetInventoryItem(Tiger.TigerHash(System.UInt32(h)))) or [])
        if not ents: raise Exception('no entities')
        lst = List[Entity](); lst.Add(ents[1] if len(ents) > 1 else ents[0])
        Entity.Export(lst, str(h), OUT, skel, False)
        print('OK', h, len(ents), round(time.time() - t0, 1), flush=True)
    except Exception as ex:
        open(f'{OUT}/{h}.failed', 'w').write(str(ex)); print('FAIL', h, str(ex).splitlines()[0][:120], flush=True)
    done += 1
print('DONE', done, round(time.time() - t0, 1), flush=True)
