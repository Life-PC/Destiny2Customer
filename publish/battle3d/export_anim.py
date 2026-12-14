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
PRIO = ['melee', 'attack', 'fire', 'throw', 'grenade', 'taunt', 'brace', 'shoot', 'slam', 'charge']
picked, count = [], {}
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
    act = new[0]; count[k] = count.get(k, 0) + 1; seen.add(c['name'])
    name = f"{LABEL[k]}_{count[k]}" + (f"_{c['name']}" if c['name'] else '')
    act.name = name
    for arm in arms:
        if set(arm.data.bones.keys()) <= fb:
            ad = arm.animation_data or arm.animation_data_create()
            tr = ad.nla_tracks.new(); tr.name = name
            st = tr.strips.new(name, int(act.frame_range[0]), act)
            if len(act.slots): st.action_slot = act.slots[0]
    picked.append(name)
print('CLIPS', picked)
for arm in arms:
    if arm.animation_data: arm.animation_data.action = None
for o in sc.objects:   # FX parts stay out of the viewer
    if o.type == 'MESH' and o.get('d2_fx'): bpy.data.objects.remove(o, do_unlink=True)
bpy.ops.export_scene.gltf(filepath=out, export_format='GLB', export_animation_mode='NLA_TRACKS', export_extras=True,
                          export_image_format='WEBP' if 'WEBP' in [i.identifier for i in bpy.ops.export_scene.gltf.get_rna_type().properties['export_image_format'].enum_items] else 'AUTO')
