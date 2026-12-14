"""Headless Charm export of Guardian armour pieces (inventory item hash → its entities → FBX), offline."""
import sys, os; sys.path.insert(0, 'D:/作業用/D2Mobius/tools')
import charm_export as C
Tiger = C.boot()
import System
from System.Collections.Generic import List
from Tiger.Schema.Entity import Entity
from Tiger.Schema.Investment import Investment
OUT = os.environ.get('OUT', r'D:\Tools\CharmExportGuardianSk'); os.makedirs(OUT, exist_ok=True)
from System.Reflection import BindingFlags as BF
lz = System.Type.GetType('Tiger.Schema.Investment.Investment, Tiger').BaseType
lz.GetMethod('LazyInit', BF.Public | BF.NonPublic | BF.Static).Invoke(None, None)   # Charm initialises Investment on first use
inv = Investment.Get()
fr = Tiger.FileResourcer.Get()
skel = fr.GetFile[Entity]('80C304B9').Skeleton   # the guardian body rig: armour is skinned to it
print('SKEL', skel is not None, flush=True)
for h in [int(x) for x in sys.argv[1:]]:
    item = inv.GetInventoryItem(Tiger.TigerHash(System.UInt32(h)))
    name = inv.GetItemName(item)
    ents = list(inv.GetEntitiesFromHash(item) or [])
    print('ITEM', h, name, 'entities', len(ents), [str(e.Hash) for e in ents], flush=True)
    for i, e in enumerate(ents):
        lst = List[Entity](); lst.Add(e)
        try:
            Entity.Export(lst, f'{h}_{i}', OUT, skel, False); print('  exported', f'{h}_{i}', flush=True)
        except Exception as ex:
            print('  FAILED', i, str(ex).splitlines()[0], flush=True)
