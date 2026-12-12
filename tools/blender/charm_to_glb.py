"""Blender: Charm entity FBX → inspected + normalised glTF, with preview renders.

    blender -b -P tools/blender/charm_to_glb.py -- --fbx <entity.fbx> --out <dir> [--anims <anim dir>] [--anim-limit 0]
Writes <dir>/model.glb (+x forward, z up, metres — same convention as the guardian pipeline),
<dir>/preview_{front,side_r,front34}.png and <dir>/info.json (height, bones, meshes, materials).
"""
import json
import math
import os
import sys

import bpy
from mathutils import Vector

argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
opt = {}
k = None
for a in argv:
    if a.startswith('--'): k = a[2:]; opt[k] = True
    elif k: opt[k] = a; k = None
fbx, out = opt['fbx'], opt['out']
os.makedirs(out, exist_ok=True)

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
bpy.ops.import_scene.fbx(filepath=fbx, automatic_bone_orientation=False)
# child entities (variant head / armour / weapons) are exported next to the main FBX as <hash>.fbx
main_roots = [o for o in sc.objects if o.parent is None]
child_roots = []   # (root objects, info cfg) per child entity
if not opt.get('no-children'):
    for f in sorted(os.listdir(os.path.dirname(fbx))):
        if f.lower().endswith('.fbx') and os.path.join(os.path.dirname(fbx), f) != fbx:
            before = set(sc.objects)
            bpy.ops.import_scene.fbx(filepath=os.path.join(os.path.dirname(fbx), f), automatic_bone_orientation=False)
            cfgp = os.path.join(os.path.dirname(fbx), os.path.splitext(f)[0] + '_info.cfg')
            ccfg = json.load(open(cfgp, encoding='utf-8')) if os.path.exists(cfgp) else {}
            child_roots.append(([o for o in sc.objects if o not in before and o.parent is None], ccfg))
meshes = [o for o in sc.objects if o.type == 'MESH']
arms = [o for o in sc.objects if o.type == 'ARMATURE']
# Charm writes metres, z-up (Destiny model space) but the FBX header says cm / y-up, so the importer scales the root
# by 0.01 and rotates it 90° about x. Undo that on the root objects to get back the native Destiny space.
for o in sc.objects:
    if o.parent is None:
        o.rotation_euler = (0, 0, 0); o.scale = (1, 1, 1)
# children (weapons, heads) are exported at their own origin; Charm stores where they sit on the parent:
# Parts.<hash>.TranslationOffset / RotationOffset (quaternion x,y,z,w) and the AttachmentBone (bone name on the parent rig)
from mathutils import Quaternion, Matrix
main_arm = next((o for o in main_roots if o.type == 'ARMATURE'), None)


def objs_bounds(objs):
    dg = bpy.context.evaluated_depsgraph_get(); lo = Vector((1e9,) * 3); hi = -lo; n = 0
    for root in objs:
        for o in [root] + list(root.children_recursive):
            if o.type != 'MESH': continue
            m = o.evaluated_get(dg).to_mesh()
            for v in m.vertices:
                w = o.matrix_world @ v.co; lo = Vector(map(min, lo, w)); hi = Vector(map(max, hi, w)); n += 1
    return (hi - lo).length if n else 0


# several weapon candidates can share one attachment bone (all loadouts of that enemy); keep one per bone —
# the one whose size is closest to a ~1 m weapon — and drop the rest from the glb (their FBX stay on disk)
by_bone = {}
for roots, ccfg in child_roots:
    by_bone.setdefault(ccfg.get('AttachmentBone'), []).append((roots, ccfg))
kept, dropped = [], []
for bone, group in by_bone.items():
    if len(group) == 1 or bone is None: kept += group; continue
    best = min(group, key=lambda g: abs(objs_bounds(g[0]) - 1.0))
    for g in group:
        if g is best: kept.append(g); continue
        dropped.append(g[1].get('MeshName'))
        for root in g[0]:
            for o in list(root.children_recursive) + [root]: bpy.data.objects.remove(o, do_unlink=True)
child_roots = kept
for roots, ccfg in child_roots:
    part = next(iter((ccfg.get('Parts') or {}).values()), {})
    t = part.get('TranslationOffset'); q = part.get('RotationOffset')
    for o in roots:
        if t and q:
            o.rotation_mode = 'QUATERNION'
            o.location = Vector(t); o.rotation_quaternion = Quaternion((q[3], q[0], q[1], q[2]))
    bpy.context.view_layer.update()
    bone = ccfg.get('AttachmentBone')
    if main_arm and bone and bone in main_arm.data.bones:   # follow the hand when the rig is posed / animated
        for o in roots:
            mw = o.matrix_world.copy()
            o.parent = main_arm; o.parent_type = 'BONE'; o.parent_bone = bone
            bpy.context.view_layer.update()
            o.matrix_world = mw
bpy.context.view_layer.update()


def bounds(objs):
    dg = bpy.context.evaluated_depsgraph_get()
    lo = Vector((1e9, 1e9, 1e9)); hi = -lo
    for o in objs:
        m = o.evaluated_get(dg).to_mesh()
        for v in m.vertices:
            w = o.matrix_world @ v.co
            lo = Vector(map(min, lo, w)); hi = Vector(map(max, hi, w))
    return lo, hi


meshes = [o for o in sc.objects if o.type == 'MESH']   # after dropped weapon candidates
arms = [o for o in sc.objects if o.type == 'ARMATURE']
# materials: Charm's <name>_info.cfg maps each part → material hash; Materials/<hash>.json lists the pixel-shader
# textures. The first 2D sRGB texture is the albedo in Destiny's standard shaders. Parts whose material blends
# (Blend state set) are FX / glass / energy — tagged so the renderer can treat them separately.
base = os.path.dirname(fbx)
cfgs = [f for f in os.listdir(base) if f.endswith('_info.cfg')]
part_mat, fx_parts, albedo_of = {}, [], {}
for cf in cfgs:   # main entity + children
    cfg = json.load(open(os.path.join(base, cf), encoding='utf-8'))
    for part in cfg['Parts'].values(): part_mat.update(part.get('PartMaterials', {}))
for mh in set(part_mat.values()):
    mp = os.path.join(base, 'Materials', mh + '.json')
    if not os.path.exists(mp): continue
    mj = json.load(open(mp, encoding='utf-8'))
    tex = (mj.get('Material', {}).get('Pixel', {}) or {}).get('Textures', {}) or {}
    baked = os.path.join(base, 'Baked', mh + '.png')     # real colour from tools/d2shader_bake.py, when available
    if os.path.exists(baked):
        albedo_of[mh] = baked
        if (mj.get('RenderStates') or {}).get('Blend') is not None: albedo_of.setdefault('_fx', set()).add(mh)
        continue
    for slot in sorted(tex, key=lambda x: int(x)):
        t = tex[slot]
        png = os.path.join(base, 'Textures', t['Hash'] + '.png')
        if t.get('Dimension') == '2D' and t.get('Colorspace') == 'sRGB' and os.path.exists(png):
            albedo_of[mh] = png; break
    if (mj.get('RenderStates') or {}).get('Blend') is not None: albedo_of.setdefault('_fx', set()).add(mh)
fx_mats = albedo_of.pop('_fx', set())
img_cache = {}
for o in meshes:
    mh = part_mat.get(o.name.split('.')[0])
    if mh: o['d2_material'] = mh
    o['d2_fx'] = mh in fx_mats
    if o['d2_fx']: fx_parts.append(o.name)
    png = albedo_of.get(mh)
    if not png: continue
    if png not in img_cache:
        img_cache[png] = bpy.data.images.load(png)
    mat = bpy.data.materials.new(f'{mh}_albedo'); mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get('Principled BSDF')
    tn = mat.node_tree.nodes.new('ShaderNodeTexImage'); tn.image = img_cache[png]
    mat.node_tree.links.new(tn.outputs['Color'], bsdf.inputs['Base Color'])
    o.data.materials.clear(); o.data.materials.append(mat)

meshes = [o for o in sc.objects if o.type == 'MESH']
arms = [o for o in sc.objects if o.type == 'ARMATURE']
lo, hi = bounds(meshes)
size = hi - lo
print('RAW bounds', tuple(round(x, 3) for x in lo), tuple(round(x, 3) for x in hi))
# Up axis: the tallest extent should be z after import (Blender FBX importer converts to z-up).
# Forward: Destiny characters face +x in model space; the importer keeps that for z-up FBX from Charm (checked visually).
info = {'source': os.path.basename(fbx), 'height_m': round(size.z, 3), 'size_m': [round(x, 3) for x in size],
        'meshes': len(meshes), 'armatures': len(arms), 'bones': sum(len(a.data.bones) for a in arms),
        'materials': sorted({m.name for o in meshes for m in o.data.materials if m}),
        'forward': '+x', 'up': '+z', 'units': 'metres',
        'textured_parts': sum(1 for o in meshes if part_mat.get(o.name.split('.')[0]) in albedo_of),
        'fx_parts': fx_parts, 'children_kept': [c.get('MeshName') for _, c in child_roots], 'children_dropped': dropped, 'albedo_textures': sorted({os.path.basename(v) for v in albedo_of.values()})}

# animations (optional): import each FBX's action onto the armature
anim_dir = opt.get('anims')
if anim_dir and arms:
    arm = arms[0]
    names = sorted(f for f in os.listdir(anim_dir) if f.lower().endswith('.fbx'))
    lim = int(opt.get('anim-limit', 0) or 0)
    for f in names[:lim] if lim else names:
        before = set(bpy.data.actions)
        bpy.ops.import_scene.fbx(filepath=os.path.join(anim_dir, f), automatic_bone_orientation=False)
        new = [a for a in bpy.data.actions if a not in before]
        for o in list(sc.objects):
            if o not in meshes and o not in arms: bpy.data.objects.remove(o, do_unlink=True)
        for a in new:
            a.name = os.path.splitext(f)[0]; a.use_fake_user = True
    info['animations'] = len(bpy.data.actions)

# previews (workbench, textured if images were embedded/linked, else solid)
cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam')); sc.collection.objects.link(cam); sc.camera = cam
cam.data.type = 'ORTHO'; c = (lo + hi) / 2; ext = max(size); cam.data.ortho_scale = ext * 1.1
sc.render.engine = 'BLENDER_WORKBENCH'
sh = sc.display.shading; sh.light = 'STUDIO'; sh.color_type = 'TEXTURE'; sh.show_cavity = True; sh.show_object_outline = True
sc.render.film_transparent = True; sc.render.resolution_x = sc.render.resolution_y = 768
if opt.get('hide-fx'):   # previews without shields / energy / glass parts (they stay in the glb, tagged d2_fx)
    for o in meshes:
        if o.get('d2_fx'): o.hide_render = True
for name, d in {'front': Vector((1, 0, 0)), 'side_r': Vector((0, -1, 0)), 'front34': Vector((0.7, -0.7, 0)).normalized()}.items():
    cam.location = c + d * (ext * 3); cam.rotation_euler = (-d).to_track_quat('-Z', 'Y').to_euler()
    sc.render.filepath = os.path.join(out, f'preview_{name}.png'); bpy.ops.render.render(write_still=True)

bpy.ops.object.select_all(action='DESELECT')
for o in meshes + arms: o.select_set(True)
bpy.ops.export_scene.gltf(filepath=os.path.join(out, 'model.glb'), use_selection=True, export_extras=True, export_animations=bool(anim_dir))
json.dump(info, open(os.path.join(out, 'info.json'), 'w', encoding='utf-8'), indent=1, ensure_ascii=False)
print('INFO', json.dumps(info, ensure_ascii=False))
