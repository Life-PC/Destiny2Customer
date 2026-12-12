#!/usr/bin/env python3
"""Headless Destiny 2 entity export through Charm's own library (Tiger.dll), no GUI.

    python tools/charm_export.py --name "Barrier Hobgoblin" [--name ...] [--hash 80E2EF6E] [--out art/charm]
    python tools/charm_export.py --list Hobgoblin        # search entity names (DESTINY2_LATEST)

Needs: Charm (D:/Tools/Charm, matching the installed game build), .NET 8 Desktop Runtime, pip pythonnet.
Does exactly what Charm's "Export" button does (Tiger.Schema.Entity.Export): FBX with skeleton, materials, textures.
Offline only — reads the game's package files; nothing is written to the game folder.
Exports are Bungie assets: keep them out of git (art/charm/ is ignored).
"""
import argparse
import json
import os
import re
import sys

CHARM = os.environ.get('CHARM_DIR', r'D:\Tools\Charm')
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))


def names_db():
    d = json.load(open(os.path.join(CHARM, 'EntityNames.json'), encoding='utf-8'))['EntityNames']['DESTINY2_LATEST']
    return {n: h for h, ns in d.items() for n in ns}


def boot():
    from pythonnet import load
    load('coreclr', runtime_config=os.path.join(CHARM, 'Charm.runtimeconfig.json'))
    os.chdir(CHARM)                       # Charm uses relative paths (config.json, caches, shaders)
    sys.path.insert(0, CHARM)
    import clr  # noqa
    clr.AddReference('Tiger')
    import System
    from System import AppDomain
    from System.Reflection import BindingFlags
    import Tiger

    def parent_of(t, generic_def):
        """walk base types until one is a constructed generic of generic_def (like Charm's GetNonGenericParent)"""
        while t is not None:
            if t.IsGenericType and t.GetGenericTypeDefinition() == generic_def:
                return t
            t = t.BaseType
        return None

    asm_types = []
    for a in AppDomain.CurrentDomain.GetAssemblies():
        try:
            asm_types += list(a.GetTypes())
        except Exception:
            pass
    strat = System.Type.GetType('Tiger.Strategy, Tiger')
    nested = {t.Name.split('`')[0]: t for t in strat.GetNestedTypes(BindingFlags.Public | BindingFlags.NonPublic)}
    single, lazy = nested['StrategistSingleton'], nested['LazyStrategistSingleton']
    lazies = {str(p.FullName) for t in asm_types for p in [parent_of(t, lazy)] if p is not None and not p.ContainsGenericParameters}
    alls = {}
    for t in asm_types:
        p = parent_of(t, single)
        if p is not None and not p.ContainsGenericParameters:
            alls[str(p.FullName)] = p
    for k in list(alls):
        # a lazy singleton's StrategistSingleton parent is excluded (Charm: allStrategistSingletons.ExceptWith(lazy...))
        if any(k in l or l in k for l in lazies) and k not in [str(parent_of(x, single).FullName) for x in [] ]:
            pass
    lazy_parents = set()
    for t in asm_types:
        lp = parent_of(t, lazy)
        if lp is not None and not lp.ContainsGenericParameters:
            sp = parent_of(lp, single)
            if sp is not None: lazy_parents.add(str(sp.FullName))
    types = [v for k, v in alls.items() if k not in lazy_parents]
    # order by InitializeAfterAttribute (topological)
    attr_t = System.Type.GetType('Tiger.Schema.InitializeAfterAttribute, Tiger')
    deps = {str(t.FullName): set() for t in types}
    for t in types:
        for at in t.GenericTypeArguments[0].GetCustomAttributes(attr_t, True):
            dp = parent_of(at.TypeToInitializeAfter, single)
            if dp is not None: deps[str(t.FullName)].add(str(dp.FullName))
    order, done = [], set()

    def visit(k, stack=()):
        if k in done or k in stack: return
        for dk in deps.get(k, ()): visit(dk, stack + (k,))
        done.add(k); order.append(k)
    for k in deps: visit(k)
    byname = {str(t.FullName): t for t in types}
    for k in order:
        if k in byname:
            byname[k].GetMethod('RegisterEvents', BindingFlags.Static | BindingFlags.NonPublic).Invoke(None, None)
    # native helpers are looked up relative to the host's base directory (python.exe here, Charm.exe normally):
    # load them from Charm's folder with absolute paths before anything asks for them
    clr.AddReference('DirectXTexNet')
    tex = System.Type.GetType('DirectXTexNet.TexHelper, DirectXTexNet')
    tex.GetMethod('LoadInstanceFrom').Invoke(None, [os.path.join(CHARM, 'runtimes', 'win-x64', 'native', 'DirectXTexNetImpl.dll')])
    Tiger.TigerInstance.Args = Tiger.TigerArgs(System.Array[System.String]([]))
    Tiger.TigerInstance.InitialiseSubsystems()      # loads config.json → sets DESTINY2_LATEST → initialises singletons
    return Tiger


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--name', action='append', default=[])
    ap.add_argument('--hash', action='append', default=[])
    # the FBX SDK cannot write to non-ASCII paths (this repo lives under D:/作業用), so export to an ASCII folder
    ap.add_argument('--out', default=r'D:\Tools\CharmExport')
    ap.add_argument('--list')
    a = ap.parse_args()
    db = names_db()
    if a.list:
        for n, h in sorted(db.items()):
            if re.search(a.list, n, re.I): print(h, n)
        return
    jobs = [(n, db[n]) for n in a.name] + [(h, h) for h in a.hash]
    Tiger = boot()
    import System
    from System.Collections.Generic import List
    from Tiger.Schema.Entity import Entity
    fr = Tiger.FileResourcer.Get()
    os.makedirs(a.out, exist_ok=True)
    for name, h in jobs:
        ent = fr.GetFile[Entity](h)
        lst = List[Entity](); lst.Add(ent)
        print(f'exporting {name} ({h}) ...', flush=True)
        # useAnimationSelection=False: every animation of the entity (like Charm's bulk export)
        Entity.Export(lst, re.sub(r'[^A-Za-z0-9_-]+', '_', name), a.out, None, False)
        print('  done', flush=True)


if __name__ == '__main__':
    main()
