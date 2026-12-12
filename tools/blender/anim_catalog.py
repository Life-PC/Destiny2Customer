"""Blender: play every animation FBX of an extracted entity on its model, measure it and render a few frames.

    blender -b -P tools/blender/anim_catalog.py -- --ent <entity dir> --out <dir> [--frames 6] [--res 200] [--limit N]

<entity dir> = delivery folder (fbx/<key>.fbx, fbx/*_info.cfg, animations_fbx/*.fbx, bones.json, textures_index.json).
Writes <out>/anim_stats.json and <out>/frames/<anim>_<k>.png (k = 0..frames-1, evenly spread over the clip).
"""
import json
import math
import os
import sys

import bpy
from mathutils import Vector

argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
opt, k = {}, None
for a in argv:
    if a.startswith('--'): k = a[2:]; opt[k] = True
    elif k: opt[k] = a; k = None
ent, out = opt['ent'], opt['out']
NF, RES, LIM = int(opt.get('frames', 6)), int(opt.get('res', 200)), int(opt.get('limit', 0) or 0)
os.makedirs(os.path.join(out, 'frames'), exist_ok=True)


def find(d, name):
    for f in os.listdir(d):
        if f.lower() == name.lower(): return os.path.join(d, f)


fbxd = find(ent, 'fbx'); animd = find(ent, 'animations_fbx')
key = os.path.basename(os.path.normpath(ent))
main = os.path.join(fbxd, key + '.fbx')
if not os.path.exists(main):   # boss folders: the main FBX is the one that is not a child hash
    fs = [f for f in os.listdir(fbxd) if f.endswith('.fbx')]
    main = os.path.join(fbxd, max(fs, key=lambda f: (not f.startswith('80'), os.path.getsize(os.path.join(fbxd, f)))))

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
bpy.ops.import_scene.fbx(filepath=main, automatic_bone_orientation=False)
for o in sc.objects:
    if o.parent is None: o.rotation_euler = (0, 0, 0); o.scale = (1, 1, 1)
arm = max((o for o in sc.objects if o.type == 'ARMATURE'), key=lambda a: len(a.data.bones))
keep = set(sc.objects)
meshes = [o for o in sc.objects if o.type == 'MESH']

# hide FX parts (shields / energy) in the renders
part_mat = {}
for cf in os.listdir(fbxd):
    if cf.endswith('_info.cfg'):
        for p in json.load(open(os.path.join(fbxd, cf), encoding='utf-8'))['Parts'].values(): part_mat.update(p.get('PartMaterials') or {})
ti = os.path.join(ent, 'textures_index.json')
fx = {m for m, e in json.load(open(ti, encoding='utf-8')).items() if e['fx']} if os.path.exists(ti) else set()
for o in meshes:
    if part_mat.get(o.name.split('.')[0]) in fx: o.hide_render = True

# key bones from bones.json guesses
guess = {}
bj = os.path.join(ent, 'bones.json')
if os.path.exists(bj):
    for b in json.load(open(bj))['bones']:
        if b['guess'] and b['guess'] not in guess: guess[b['guess']] = b['name']
pb = arm.pose.bones
def bone(n):
    h = guess.get(n)
    return pb.get(h) if h else None
pelvis = bone('pelvis') or pb[0]
head = bone('head') or bone('chest') or pelvis
track = [b for b in pb]


def snapshot():
    bpy.context.view_layer.update()
    return [arm.matrix_world @ b.head for b in track]


# rest
arm.animation_data_create()
rest = snapshot()
rest_pelvis_z = (arm.matrix_world @ pelvis.head).z
lo = Vector((min(p.x for p in rest), min(p.y for p in rest), min(p.z for p in rest)))
hi = Vector((max(p.x for p in rest), max(p.y for p in rest), max(p.z for p in rest)))
H = max(hi.z - lo.z, 0.3)

cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam')); sc.collection.objects.link(cam); sc.camera = cam
sc.render.engine = 'BLENDER_WORKBENCH'
sh = sc.display.shading; sh.light = 'STUDIO'; sh.color_type = 'MATERIAL'; sh.show_cavity = True
sc.render.film_transparent = False; sc.render.resolution_x = sc.render.resolution_y = RES
sc.world = bpy.data.worlds.new('w')
d = Vector((0.75, -0.65, 0.06)).normalized()
cam.data.type = 'ORTHO'
if opt.get('frame') == 'mesh':
    # frame the whole visible model (bosses: wings, cloaks and giant bodies stay in view; the data is not rescaled)
    dg = bpy.context.evaluated_depsgraph_get(); mlo = Vector((1e9,) * 3); mhi = -mlo
    for o in meshes:
        if o.hide_render: continue
        m = o.evaluated_get(dg).to_mesh()
        for v in m.vertices:
            w = o.matrix_world @ v.co; mlo = Vector(map(min, mlo, w)); mhi = Vector(map(max, mhi, w))
    E = max(mhi - mlo); centre = (mlo + mhi) / 2
    cam.data.ortho_scale = E * 1.15
    cam.location = centre + d * E * 4; cam.data.clip_end = E * 10; cam.data.clip_start = E * 0.01
    bpy.ops.mesh.primitive_plane_add(size=E * 1.2, location=(centre.x, centre.y, min(mlo.z, 0)))
else:
    cam.data.ortho_scale = H * 1.55
    centre = Vector(((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, H * 0.48))
    cam.location = centre + d * H * 4
    bpy.ops.mesh.primitive_plane_add(size=H * 1.6, location=(centre.x, centre.y, 0))   # ground reference
cam.rotation_euler = (-d).to_track_quat('-Z', 'Y').to_euler()

files = sorted(f for f in os.listdir(animd) if f.lower().endswith('.fbx'))
if LIM: files = files[:LIM]
stats = {}
for f in files:
    name = os.path.splitext(f)[0]
    before = set(bpy.data.actions)
    try:
        bpy.ops.import_scene.fbx(filepath=os.path.join(animd, f), automatic_bone_orientation=False)
    except Exception as e:
        stats[name] = {'error': str(e)}; continue
    for o in list(sc.objects):
        if o not in keep and o.name != 'Plane' and o.type != 'CAMERA': bpy.data.objects.remove(o, do_unlink=True)
    new = [a for a in bpy.data.actions if a not in before]
    if not new: stats[name] = {'error': 'no action'}; continue
    act = new[0]
    arm.animation_data.action = act
    if hasattr(act, 'slots') and len(act.slots): arm.animation_data.action_slot = act.slots[0]
    f0, f1 = (int(math.floor(act.frame_range[0])), int(math.ceil(act.frame_range[1])))
    fps = sc.render.fps / sc.render.fps_base
    snaps, pel, hd = [], [], []
    for fr in range(f0, f1 + 1):
        sc.frame_set(fr)
        s = snapshot(); snaps.append(s)
        pel.append(arm.matrix_world @ pelvis.head); hd.append(arm.matrix_world @ head.head)
    def posediff(a, b): return sum((x - y).length for x, y in zip(a, b)) / len(a)
    # root-relative pose difference (ignores travelling)
    def rel(s, p): return [x - p for x in s]
    loop = posediff(rel(snaps[0], pel[0]), rel(snaps[-1], pel[-1])) / H
    motion = sum(posediff(snaps[i], snaps[i - 1]) for i in range(1, len(snaps))) / H
    from_rest_start = posediff(snaps[0], rest) / H
    stats[name] = {
        'frames': f1 - f0 + 1, 'seconds': round((f1 - f0) / fps, 2),
        'loop_error': round(loop, 3),                              # ~0 = first and last pose match
        'motion': round(motion, 3),                                # total joint travel / height
        'travel_m': round(((pel[-1] - pel[0]).to_2d()).length, 2),  # horizontal pelvis displacement
        'pelvis_end_ratio': round(pel[-1].z / rest_pelvis_z, 2) if rest_pelvis_z > 0.05 else None,
        'pelvis_min_ratio': round(min(p.z for p in pel) / rest_pelvis_z, 2) if rest_pelvis_z > 0.05 else None,
        'head_end_ratio': round(hd[-1].z / max(hd[0].z, 0.05), 2),
        'pelvis_max_up_m': round(max(p.z for p in pel) - pel[0].z, 2),
    }
    for kf in range(NF):
        fr = f0 + round((f1 - f0) * kf / max(NF - 1, 1))
        sc.frame_set(fr)
        sc.render.filepath = os.path.join(out, 'frames', f'{name}_{kf}.png')
        bpy.ops.render.render(write_still=True)
    arm.animation_data.action = None
    bpy.data.actions.remove(act)
    for a in new[1:]: bpy.data.actions.remove(a)
    print('ANIM', name, stats[name], flush=True)

json.dump({'rest_pelvis_z': round(rest_pelvis_z, 3), 'height_m': round(H, 3), 'pelvis_bone': pelvis.name, 'head_bone': head.name,
           'fps': sc.render.fps, 'anims': stats}, open(os.path.join(out, 'anim_stats.json'), 'w'), indent=1)
