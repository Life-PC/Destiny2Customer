"""Blender: pose a (recoloured) enemy glb with one of its extracted clips and render a right-facing battle image.
blender -b -P battle_render.py -- <glb> <enemy dir> <out.png> [clip hash] [t 0..1]"""
import bpy, sys, os, json, math, mathutils
a = sys.argv[sys.argv.index('--') + 1:]
glb, ent, png = a[:3]; want = a[3] if len(a) > 3 and a[3] != '-' else None; T = float(a[4]) if len(a) > 4 else 0.3
bpy.ops.wm.read_factory_settings(use_empty=True); sc = bpy.context.scene
bpy.ops.import_scene.gltf(filepath=glb, bone_heuristic='BLENDER')
keep = set(sc.objects); arms = [o for o in sc.objects if o.type == 'ARMATURE']
cat = json.load(open(os.path.join(ent, 'animations_catalog', 'index.json'), encoding='utf-8'))['clips']
order = {'idle': 0, 'pose': 2, 'attack': 1}
cands = [c for c in cat if want and c['hash'] == want] or sorted(cat, key=lambda c: (order.get(c['kind_guess'], 9), -c.get('score', 0)))
used = None
for c in cands[:40]:
    before = set(bpy.data.actions)
    bpy.ops.import_scene.fbx(filepath=os.path.join(ent, c['file']), automatic_bone_orientation=False)
    fa = [o for o in sc.objects if o not in keep and o.type == 'ARMATURE']
    fb = set(fa[0].data.bones.keys()) if fa else set()
    for o in list(sc.objects):
        if o not in keep: bpy.data.objects.remove(o, do_unlink=True)
    new = [x for x in bpy.data.actions if x not in before]
    if not new or new[0].name.endswith('Additive'): continue
    act = new[0]; used = c; break
if used:
    for arm in arms:
        if len(arm.data.bones) > 1 and set(arm.data.bones.keys()) <= fb:
            arm.animation_data_create(); arm.animation_data.action = act
            if len(act.slots): arm.animation_data.action_slot = act.slots[0]
    f0, f1 = act.frame_range; sc.frame_set(int(f0 + (f1 - f0) * T))
print('CLIP', used and used['hash'], used and used['name'], used and used['kind_guess'])
ms = [o for o in sc.objects if o.type == 'MESH']
for o in ms:
    if o.get('d2_fx'): o.hide_render = True
dg = bpy.context.evaluated_depsgraph_get(); lo = mathutils.Vector((1e9,) * 3); hi = -lo
for o in ms:
    if o.hide_render: continue
    m = o.evaluated_get(dg).to_mesh()
    for v in m.vertices:
        w = o.matrix_world @ v.co; lo = mathutils.Vector(map(min, lo, w)); hi = mathutils.Vector(map(max, hi, w))
ctr = (lo + hi) / 2; E = max(hi - lo)
# camera: model faces +x; camera on -y slightly toward +x so the enemy faces screen-right (3/4 view)
d = mathutils.Vector((0.42, -0.9, 0.12)).normalized()
cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam')); sc.collection.objects.link(cam); sc.camera = cam
cam.data.type = 'ORTHO'; cam.data.ortho_scale = E * 1.05; cam.data.clip_end = E * 20
cam.location = ctr + d * E * 4; cam.rotation_euler = (-d).to_track_quat('-Z', 'Y').to_euler()
def light(name, kind, energy, direc, color=(1, 1, 1), size=None):
    L = bpy.data.lights.new(name, kind); L.energy = energy; L.color = color
    if size is not None: L.angle = size
    o = bpy.data.objects.new(name, L); sc.collection.objects.link(o)
    o.rotation_euler = mathutils.Vector(direc).normalized().to_track_quat('-Z', 'Y').to_euler()
light('key', 'SUN', 4.0, (-0.3, 0.8, -0.6), size=0.3)        # from camera side, upper right
light('rim', 'SUN', 6.0, (-0.2, -0.9, -0.3), (0.85, 0.92, 1.0), size=0.1)  # from behind: bright edge
light('fill', 'SUN', 1.2, (-0.9, 0.1, 0.2))
sc.world = bpy.data.worlds.new('w'); sc.world.use_nodes = True
sc.world.node_tree.nodes['Background'].inputs[0].default_value = (0.35, 0.36, 0.42, 1); sc.world.node_tree.nodes['Background'].inputs[1].default_value = 0.6
for m in bpy.data.materials:
    if m.node_tree and (p := m.node_tree.nodes.get('Principled BSDF')):
        p.inputs['Roughness'].default_value = 0.45
        if 'Specular IOR Level' in p.inputs: p.inputs['Specular IOR Level'].default_value = 0.6
sc.render.engine = 'BLENDER_EEVEE' if 'BLENDER_EEVEE' in [e.identifier for e in bpy.types.RenderSettings.bl_rna.properties['engine'].enum_items] else 'BLENDER_EEVEE_NEXT'
sc.render.film_transparent = True; sc.render.resolution_x = sc.render.resolution_y = 1024
sc.view_settings.view_transform = 'Standard'; sc.view_settings.look = 'None'
sc.render.filepath = png; bpy.ops.render.render(write_still=True)
