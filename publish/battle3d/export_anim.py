"""Blender: recoloured glb + a few extracted clips (idle / attacks / hit / death) → one animated glb for the web viewer.
blender -b -P export_anim.py -- <glb> <enemy dir> <out.glb> [max clips per kind]"""
import bpy, sys, os, json
a = sys.argv[sys.argv.index('--') + 1:]
glb, ent, out = a[:3]; PER = int(a[3]) if len(a) > 3 else 2
bpy.ops.wm.read_factory_settings(use_empty=True); sc = bpy.context.scene
bpy.ops.import_scene.gltf(filepath=glb, bone_heuristic='BLENDER')
# held weapon: its own one-bone armature (bone 4A0810C4), which the clips never move → skin it to the body bone at the
# same rest position (the right-hand finger / grip bone) so it follows the hand
body = max((o for o in sc.objects if o.type == 'ARMATURE' and len(o.data.bones) > 1), key=lambda o: len(o.data.bones), default=None)
for W in [o for o in sc.objects if o.type == 'ARMATURE' and len(o.data.bones) == 1 and body]:
    wb = W.data.bones[0]; wpos = W.matrix_world @ wb.head_local
    grip = min(body.data.bones, key=lambda b: ((body.matrix_world @ b.head_local) - wpos).length)
    for m in [o for o in sc.objects if o.type == 'MESH' and o.find_armature() == W]:
        vg = m.vertex_groups.get(wb.name)
        if vg: vg.name = grip.name
        mw = m.matrix_world.copy(); m.parent = body; m.matrix_world = mw
        for md in m.modifiers:
            if md.type == 'ARMATURE': md.object = body
    print('WEAPON', W.name, '->', grip.name, round(((body.matrix_world @ grip.head_local) - wpos).length, 4))
    bpy.data.objects.remove(W, do_unlink=True)
keep = set(sc.objects); arms = [o for o in sc.objects if o.type == 'ARMATURE' and len(o.data.bones) > 1]
cat = json.load(open(os.path.join(ent, 'animations_catalog', 'index.json'), encoding='utf-8'))['clips']
LABEL = {'idle': 'idle', 'attack_or_action': 'action', 'hit': 'hit', 'death': 'death'}
LIMIT = {'attack_or_action': 5}
PRIO = ['flinch', 'melee', 'attack', 'fire', 'throw', 'grenade', 'taunt', 'brace', 'shoot', 'slam', 'charge']
picked, count = [], {}
# idle / hit must keep the body standing: some 'idle' clips are perches (feet ~1 m up) and some 'hit' clips stretch the
# rig; sample the deformed mesh and reject clips whose lowest point leaves the floor or whose top grows far past rest
main = max(arms, key=lambda o: len(o.data.bones)) if arms else None
bodym = [o for o in sc.objects if o.type == 'MESH' and main and o.find_armature() == main]
# capes and robes can hang to the floor while the feet are up: also watch the pelvis
try: PELVIS = next(b['name'] for b in json.load(open(os.path.join(ent, 'bones.json'), encoding='utf-8'))['bones'] if b.get('guess') == 'pelvis')
except Exception: PELVIS = None
def pelvis_z():
    if not main or PELVIS not in main.pose.bones: return None
    return (main.matrix_world @ main.pose.bones[PELVIS].head).z
def extent():
    dg = bpy.context.evaluated_depsgraph_get(); lo, hi = 1e9, -1e9
    for o in bodym:
        e = o.evaluated_get(dg); m = e.to_mesh()
        for v in list(m.vertices)[::7]:
            z = (o.matrix_world @ v.co).z; lo = min(lo, z); hi = max(hi, z)
        e.to_mesh_clear()
    return lo, hi
FLYERS = {'harpy', 'servitor', 'wizard', 'hydra'}   # hover by design: no floor check
PREST = None
REST = extent() if bodym and os.path.basename(ent.rstrip('\\/')) not in FLYERS else None
bpy.context.view_layer.update(); PREST = pelvis_z()
def standing(act, top=1.45):
    ad = main.animation_data or main.animation_data_create(); ad.action = act
    if len(act.slots): ad.action_slot = act.slots[0]
    f0, f1 = map(int, act.frame_range); ok = True; peak = 0
    for f in range(f0, f1 + 1, max(1, (f1 - f0) // 5)):
        sc.frame_set(f); lo, hi = extent(); peak = max(peak, hi)
        span = REST[1] - REST[0]; pz = pelvis_z()
        if os.environ.get('DBG'): print('  dbg', act.name, f, round(lo, 2), round(hi, 2), pz and round(pz, 2), PREST and round(PREST, 2))
        if PREST and pz is not None and pz > PREST * 1.08: ok = False; break
        if abs(lo - REST[0]) > 0.15 or not span * 0.7 < hi - REST[0] < span * top: ok = False; break
    ad.action = None; sc.frame_set(0)
    LAST[0] = peak
    return ok
PEAK, LAST = {}, [0]
def prio(c):
    n = (c['name'] or '').lower()
    return (c['name'] is None, next((i for i, p in enumerate(PRIO) if p in n), 99), -c.get('score', 0))
named = sorted(cat, key=prio)   # named attacks first, the readable ones (melee, fire, grenade, taunt) before the rest
seen = set()
for c in named:
    k = c['kind_guess']
    if k not in LABEL or count.get(k, 0) >= LIMIT.get(k, PER) or (c['name'] and c['name'] in seen): continue
    before = set(bpy.data.actions)
    bpy.ops.import_scene.fbx(filepath=os.path.join(ent, c['file']), automatic_bone_orientation=False)
    fa = [o for o in sc.objects if o not in keep and o.type == 'ARMATURE']
    fb = set(fa[0].data.bones.keys()) if fa else set()
    for o in list(sc.objects):
        if o not in keep: bpy.data.objects.remove(o, do_unlink=True)
    new = [x for x in bpy.data.actions if x not in before]
    if not new or new[0].name.endswith('Additive'): continue
    act = new[0]
    if k in ('idle', 'hit') and REST and not standing(act, 1.45 if k == 'idle' else 1.25):
        print('SKIP', k, c['file']); bpy.data.actions.remove(act); continue
    count[k] = count.get(k, 0) + 1; seen.add(c['name'])
    name = f"{LABEL[k]}_{count[k]}" + (f"_{c['name']}" if c['name'] else '')
    act.name = name
    if k == 'idle': PEAK[name] = LAST[0]
    print('PICK', name, c['file'])
    for arm in arms:
        if set(arm.data.bones.keys()) <= fb:
            ad = arm.animation_data or arm.animation_data_create()
            tr = ad.nla_tracks.new(); tr.name = name
            st = tr.strips.new(name, int(act.frame_range[0]), act)
            if len(act.slots): st.action_slot = act.slots[0]
    picked.append(name)
# the game plays idle_1 as the standing pose: make it the calmest idle (lowest peak, e.g. not a gun raised overhead)
idles = sorted([n for n in picked if n.startswith('idle_')], key=lambda n: PEAK.get(n, 0))
if len(idles) > 1:
    for arm in arms:
        for tr in (arm.animation_data.nla_tracks if arm.animation_data else []):
            if tr.name in idles: tr.name = tr.name + '~'
    ren = {old: f'idle_{i + 1}' + old[old.index('_', 5):] if old.count('_') > 1 else f'idle_{i + 1}' for i, old in enumerate(idles)}
    for arm in arms:
        for tr in (arm.animation_data.nla_tracks if arm.animation_data else []):
            if tr.name.endswith('~'): o = tr.name[:-1]; tr.name = ren[o]; tr.strips[0].name = ren[o]
    for o, n in ren.items():
        a2 = bpy.data.actions.get(o)
        if a2: a2.name = n + '~'
    for a2 in bpy.data.actions:
        if a2.name.endswith('~'): a2.name = a2.name[:-1]
    picked = [ren.get(n, n) for n in picked]
print('CLIPS', picked)
for arm in arms:
    if arm.animation_data: arm.animation_data.action = None
for o in sc.objects:   # FX parts stay out of the viewer
    if o.type == 'MESH' and o.get('d2_fx'): bpy.data.objects.remove(o, do_unlink=True)
bpy.ops.export_scene.gltf(filepath=out, export_format='GLB', export_animation_mode='NLA_TRACKS', export_extras=True,
                          export_image_format='WEBP' if 'WEBP' in [i.identifier for i in bpy.ops.export_scene.gltf.get_rna_type().properties['export_image_format'].enum_items] else 'AUTO')
