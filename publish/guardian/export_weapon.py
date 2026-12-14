"""Headless Charm export of a weapon item: its model entities and the guardian's animation entity for that weapon."""
import sys, os; sys.path.insert(0, 'D:/作業用/D2Mobius/tools')
import charm_export as C
Tiger = C.boot()
import System
from System.Collections.Generic import List
from System.Reflection import BindingFlags as BF
from Tiger.Schema.Entity import Entity
from Tiger.Schema.Investment import Investment
System.Type.GetType('Tiger.Schema.Investment.Investment, Tiger').BaseType.GetMethod('LazyInit', BF.Public | BF.NonPublic | BF.Static).Invoke(None, None)
inv = Investment.Get(); fr = Tiger.FileResourcer.Get()
skel = fr.GetFile[Entity]('80C304B9').Skeleton
OUT = r'D:\Tools\CharmExportWeapon'; os.makedirs(OUT, exist_ok=True)
def export(ents, name, sk=None):
    lst = List[Entity]()
    for e in ents: lst.Add(e)
    try: Entity.Export(lst, name, OUT, sk, False); print('  exported', name, flush=True)
    except Exception as ex: print('  FAILED', name, str(ex).splitlines()[0], flush=True)
for h in [int(x) for x in sys.argv[1:]]:
    item = inv.GetInventoryItem(Tiger.TigerHash(System.UInt32(h)))
    ents = list(inv.GetEntitiesFromHash(item) or [])
    print('ITEM', h, inv.GetItemName(item), 'entities', [str(e.Hash) for e in ents], flush=True)
    export(ents, f'{h}_model')                         # all parts together (frame, barrel, magazine, sight, ...)
    try:
        ae = inv.GetWeaponAnimationEntity(item)
        print('  anim entity', ae and str(ae.Hash), flush=True)
        if ae is not None: export([ae], f'{h}_anims', skel)
    except Exception as ex: print('  anim entity FAILED', str(ex).splitlines()[0], flush=True)
