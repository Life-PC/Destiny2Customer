"""Blender: guardian rig + armour pieces (Charm, skinned to the rig) + dyed textures → one glb; optional pose render.
blender -b -P assemble.py -- <out.glb> [preview.png]"""
import bpy, sys, os, glob, math, mathutils, json
a = sys.argv[sys.argv.index('--') + 1:]; OUT = a[0]; PNG = a[1] if len(a) > 1 else None
G = os.environ.get('G', 'D:/Tools/CharmExportGuardianSk'); TEX = os.environ.get('TEX', 'D:/作業用/D2Mobius/_work/guardian/tex')
RIG = 'D:/D2Mobius_extract/guardian/rig/guardian_rig.fbx'
bpy.ops.wm.read_factory_settings(use_empty=True); sc = bpy.context.scene
def imp(path):
    before = set(sc.objects)
    bpy.ops.import_scene.fbx(filepath=path, automatic_bone_orientation=False)
    new = [o for o in sc.objects if o not in before]
    for o in new:   # Charm FBX: metres / z-up but declared cm / y-up
        if o.parent is None: o.rotation_euler = (0, 0, 0); o.scale = (1, 1, 1)
        # (mesh data is already in metres / z-up bone space; only the object transforms are off)
        if o.type == 'MESH':   # Charm's per-vertex dye-slot colours would be exported as COLOR_0 and tint the mesh in three.js
            for n in [n for n in o.data.color_attributes.keys() if n != 'slots']: o.data.color_attributes.remove(o.data.color_attributes[n])
    return new
rig_objs = imp(RIG)
arm = next(o for o in rig_objs if o.type == 'ARMATURE'); arm.name = 'GuardianRig'
ROTZ = float(os.environ.get('ROTZ', '0'))
HANDS = os.environ.get('HANDS', 'Group1_Index9_')   # the body entity's hands (gauntlets are only sleeves + cuffs); Group1 = masculine
glove = bpy.data.materials.new('glove'); glove.use_nodes = True
gb = glove.node_tree.nodes['Principled BSDF']; gb.inputs['Base Color'].default_value = (0.03, 0.032, 0.038, 1); gb.inputs['Roughness'].default_value = 0.55
for o in rig_objs:
    if o.type != 'MESH': continue
    if HANDS and HANDS in o.name:
        o.matrix_parent_inverse.identity(); o.matrix_basis.identity()
        o.data.materials.clear(); o.data.materials.append(glove); print('HANDS', o.name, [round(x, 3) for x in o.dimensions])
    else: bpy.data.objects.remove(o, do_unlink=True)
mats = {}
for d in sorted(glob.glob(f'{G}/*_1')):
    new = imp(f'{d}/{os.path.basename(d)}.fbx')
    for o in new:
        if o.type != 'MESH': continue
        o.parent = arm; o.matrix_parent_inverse.identity(); o.matrix_basis.identity()   # raw vertices are in rig space
        for m in o.modifiers:
            if m.type == 'ARMATURE': m.object = arm
        part = o.name.split('_')[0]
        # parts without a dyemap (newer sets, exotics): dye slot per vertex in 'slots' (R 85/170/255 = armour / armour
        # accent / cloth, G 85/170/255 = cloth accent / suit / suit accent) → vertex colour x grey detail texture
        nodye = os.path.exists(f'{TEX}/{part}.nodye') and 'slots' in o.data.color_attributes
        if nodye:
            pal = json.load(open(f'{TEX}/palette.json'))
            order = ['armor', 'armor2', 'cloth', 'cloth2', 'suit', 'suit2']
            src = o.data.color_attributes['slots']; dst = o.data.color_attributes.new('dcol', 'BYTE_COLOR', 'CORNER')
            for i, d in enumerate(src.data):
                r, g = round(d.color_srgb[0] * 3), round(d.color_srgb[1] * 3)
                k = order[r - 1] if r else order[2 + g] if g else 'armor'
                dst.data[i].color_srgb = tuple(pal[k]) + (1,)
            part_m = part + '_slots'
            if part_m not in mats:
                mt = bpy.data.materials.new(part_m); mt.use_nodes = True; nt = mt.node_tree; bs = nt.nodes['Principled BSDF']
                tn = nt.nodes.new('ShaderNodeTexImage'); tn.image = bpy.data.images.load(f'{TEX}/{part}.png')
                ca = nt.nodes.new('ShaderNodeVertexColor'); ca.layer_name = 'dcol'
                mx = nt.nodes.new('ShaderNodeMix'); mx.data_type = 'RGBA'; mx.blend_type = 'MULTIPLY'; mx.inputs['Factor'].default_value = 1
                nt.links.new(tn.outputs['Color'], mx.inputs['A']); nt.links.new(ca.outputs['Color'], mx.inputs['B'])
                nt.links.new(mx.outputs['Result'], bs.inputs['Base Color']); bs.inputs['Roughness'].default_value = 0.45; mats[part_m] = mt
        if 'slots' in o.data.color_attributes: o.data.color_attributes.remove(o.data.color_attributes['slots'])
        if nodye: o.data.materials.clear(); o.data.materials.append(mats[part + '_slots']); continue
        if part not in mats and os.path.exists(f'{TEX}/{part}.png'):
            mt = bpy.data.materials.new(f'{part}_dyed'); mt.use_nodes = True
            bs = mt.node_tree.nodes['Principled BSDF']; tn = mt.node_tree.nodes.new('ShaderNodeTexImage')
            tn.image = bpy.data.images.load(f'{TEX}/{part}.png'); mt.node_tree.links.new(tn.outputs['Color'], bs.inputs['Base Color'])
            bs.inputs['Roughness'].default_value = 0.45; mats[part] = mt
        if part in mats: o.data.materials.clear(); o.data.materials.append(mats[part])
    for o in new:
        if o.type == 'ARMATURE': bpy.data.objects.remove(o, do_unlink=True)
arm.rotation_euler = (0, 0, math.radians(ROTZ))   # bones are z-up and face +x after the root reset
bpy.context.view_layer.update()
# weapon: WEAPON="<charm dir>|part,part,..." parented to the grip bone (19AB4BEF, child of hand_R); WEAPON_ROT="x,y,z" degrees
wspec = os.environ.get('WEAPON')
if wspec:
    wdir, wparts = wspec.split('|'); GRIP = '19AB4BEF'
    WCOL = {'main': (0.22, 0.45, 0.42), 'dark': (0.13, 0.13, 0.14), 'part': (0.36, 0.37, 0.39), 'trim': (0.75, 0.76, 0.78)}   # sRGB, from the API screenshot
    rot = [math.radians(float(x)) for x in os.environ.get('WEAPON_ROT', '0,0,0').split(',')]
    wscale = float(os.environ.get('WEAPON_SCALE', '1'))
    bpy.context.view_layer.update()
    gm = arm.matrix_world @ arm.pose.bones[GRIP].matrix
    off = mathutils.Euler(rot).to_matrix().to_4x4() @ mathutils.Matrix.Scale(wscale, 4)
    wmat = bpy.data.materials.new('weapon'); wmat.use_nodes = True
    for p in wparts.split(','):
        keep = set(sc.objects)
        bpy.ops.import_scene.fbx(filepath=f'{wdir}/{p}.fbx', automatic_bone_orientation=False)
        new = [o for o in sc.objects if o not in keep]
        for o in new:
            if o.parent is None: o.rotation_euler = (0, 0, 0); o.scale = (1, 1, 1)
        bpy.context.view_layer.update()
        for o in new:
            if o.type != 'MESH': continue
            mw = o.matrix_world.copy(); o.parent = None
            o.data.transform(mw); o.matrix_world = mathutils.Matrix()
            # dye slot per vertex ('slots' R: 103 main paint, 255 dark metal, 23 grey parts; G 23 trim) → colour attribute 'wcol'
            if 'slots' in o.data.color_attributes:
                src = o.data.color_attributes['slots']
                dst = o.data.color_attributes.new('wcol', 'BYTE_COLOR', 'CORNER')
                for i, d in enumerate(src.data):
                    r, g = d.color_srgb[0] * 255, d.color_srgb[1] * 255
                    dst.data[i].color_srgb = (WCOL['main'] if 60 < r < 160 else WCOL['dark'] if r >= 160 else WCOL['part'] if r > 8 else WCOL['trim'] if g > 8 else WCOL['dark']) + (1,)
                for n in [n for n in o.data.color_attributes.keys() if n != 'wcol']: o.data.color_attributes.remove(o.data.color_attributes[n])
            m = bpy.data.materials.get(f'w_{p}')
            if m is None:
                m = bpy.data.materials.new(f'w_{p}'); m.use_nodes = True; nt = m.node_tree; bs = nt.nodes['Principled BSDF']
                ca = nt.nodes.new('ShaderNodeVertexColor'); ca.layer_name = 'wcol'
                tex = f'{TEX}/w_{p}.png'
                if os.path.exists(tex):
                    tn = nt.nodes.new('ShaderNodeTexImage'); tn.image = bpy.data.images.load(tex)
                    mx = nt.nodes.new('ShaderNodeMix'); mx.data_type = 'RGBA'; mx.blend_type = 'MULTIPLY'; mx.inputs['Factor'].default_value = 1
                    nt.links.new(tn.outputs['Color'], mx.inputs['A']); nt.links.new(ca.outputs['Color'], mx.inputs['B'])
                    nt.links.new(mx.outputs['Result'], bs.inputs['Base Color'])
                else: nt.links.new(ca.outputs['Color'], bs.inputs['Base Color'])
                bs.inputs['Metallic'].default_value = 0.3; bs.inputs['Roughness'].default_value = 0.4
            o.data.materials.clear(); o.data.materials.append(m)
            o.parent = arm; o.parent_type = 'BONE'; o.parent_bone = GRIP
            bpy.context.view_layer.update()
            o.matrix_world = gm @ off
        for o in new:
            if o.type != 'MESH' and o.name in sc.objects: bpy.data.objects.remove(o, do_unlink=True)
print('MESHES', len([o for o in sc.objects if o.type == 'MESH']), 'MATS', list(mats))
# clips: CLIPS="idle=80A8....fbx,shoot=...,..." (guardian rig animations) → NLA tracks named after the game motions
AD = 'D:/D2Mobius_extract/guardian/rig/Animations/guardian_rig'
clips = [c.split('=', 1) for c in os.environ.get('CLIPS', '').split(',') if '=' in c]
def bake_clip(label, f):
    """retarget by world pose: the clip's own armature (its rest can differ from the rig's) drives the rig bone by bone"""
    keep = set(sc.objects); before = set(bpy.data.actions)
    bpy.ops.import_scene.fbx(filepath=f'{AD}/{f}', automatic_bone_orientation=False)
    src = next(o for o in sc.objects if o not in keep and o.type == 'ARMATURE')
    src.rotation_euler = arm.rotation_euler.copy(); src.scale = (1, 1, 1); src.location = arm.location.copy()
    sact = src.animation_data.action
    f0, f1 = int(sact.frame_range[0]), int(sact.frame_range[1])
    cons = []
    for pbn in arm.pose.bones:
        if pbn.name in src.pose.bones:
            c = pbn.constraints.new('COPY_TRANSFORMS'); c.target = src; c.subtarget = pbn.name; cons.append((pbn, c))
    bpy.context.view_layer.objects.active = arm
    for o in sc.objects: o.select_set(o == arm)
    bpy.ops.object.mode_set(mode='POSE'); bpy.ops.pose.select_all(action='SELECT')
    bpy.ops.nla.bake(frame_start=f0, frame_end=f1, only_selected=True, visual_keying=True, clear_constraints=False,
                     use_current_action=False, bake_types={'POSE'})
    bpy.ops.object.mode_set(mode='OBJECT')
    act = arm.animation_data.action; act.name = label
    for pbn, c in cons: pbn.constraints.remove(c)
    arm.animation_data.action = None
    for o in list(sc.objects):
        if o not in keep: bpy.data.objects.remove(o, do_unlink=True)
    for x in [x for x in bpy.data.actions if x not in before and x is not act]: bpy.data.actions.remove(x)
    return act
for label, f in clips:
    act = bake_clip(label, f)
    ad = arm.animation_data or arm.animation_data_create()
    tr = ad.nla_tracks.new(); tr.name = label
    stp = tr.strips.new(label, int(act.frame_range[0]), act)
    if len(act.slots): stp.action_slot = act.slots[0]
print('CLIPS', [c[0] for c in clips])
bpy.ops.export_scene.gltf(filepath=OUT, export_format='GLB', export_animation_mode='NLA_TRACKS', export_animations=bool(clips))
if PNG:
    if clips and os.environ.get('POSE_T'):
        act = bpy.data.actions[clips[0][0]]; arm.animation_data.action = act
        if len(act.slots): arm.animation_data.action_slot = act.slots[0]
        f0, f1 = act.frame_range; sc.frame_set(int(f0 + (f1 - f0) * float(os.environ['POSE_T'])))
    ms = [o for o in sc.objects if o.type == 'MESH']
    dg = bpy.context.evaluated_depsgraph_get(); lo = mathutils.Vector((1e9,) * 3); hi = -lo
    for o in ms:
        m = o.evaluated_get(dg).to_mesh()
        for v in m.vertices:
            w = o.matrix_world @ v.co; lo = mathutils.Vector(map(min, lo, w)); hi = mathutils.Vector(map(max, hi, w))
    print('BOUNDS', [round(x, 2) for x in lo], [round(x, 2) for x in hi])
    ctr = (lo + hi) / 2; E = max(hi - lo)
    cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam')); sc.collection.objects.link(cam); sc.camera = cam
    d = mathutils.Vector((0.42, -0.9, 0.12)).normalized()
    cam.data.type = 'ORTHO'; cam.data.ortho_scale = E * 1.05; cam.location = ctr + d * E * 4; cam.data.clip_end = E * 20
    cam.rotation_euler = (-d).to_track_quat('-Z', 'Y').to_euler()
    sc.render.engine = 'BLENDER_WORKBENCH'; sh = sc.display.shading; sh.light = 'STUDIO'; sh.color_type = 'TEXTURE'; sh.show_cavity = True
    sc.render.film_transparent = True; sc.render.resolution_x = sc.render.resolution_y = 768
    sc.render.filepath = PNG; bpy.ops.render.render(write_still=True)
