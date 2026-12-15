"""Blender: one Charm armour export (skinned to the guardian rig) → small runtime glb for the game.
blender -b -P piece_convert.py -- <charm root> <out dir> <hash> [<hash> ...]
- base colour texture = grey detail from the albedo (512 WebP); the game's shader multiplies the dye colour
- dye slots: dyemap → emissive texture (256; the shader reads it as slot weights, not light), extras d2_dye='map'
             no dyemap (newer gear / exotics) → per-vertex 'slots' as COLOR_0, extras d2_dye='vertex'
Writes <out>/<hash>.glb; skips existing."""
import bpy, sys, os, glob
DRACO = dict(export_draco_mesh_compression_enable=True, export_draco_mesh_compression_level=7, export_draco_position_quantization=14, export_draco_normal_quantization=8, export_draco_texcoord_quantization=12, export_draco_generic_quantization=10) if os.environ.get('DRACO', '1') == '1' else {}
a = sys.argv[sys.argv.index('--') + 1:]; ROOT, OUT, hashes = a[0], a[1], a[2:]
os.makedirs(OUT, exist_ok=True); os.makedirs(f'{OUT}/_tex', exist_ok=True)
for h in hashes:
    out = f'{OUT}/{h}.glb'
    if os.path.exists(out): continue
    fbx = f'{ROOT}/{h}/{h}.fbx'
    if not os.path.exists(fbx): print('MISSING', h); continue
    bpy.ops.wm.read_factory_settings(use_empty=True); sc = bpy.context.scene
    bpy.ops.import_scene.fbx(filepath=fbx, automatic_bone_orientation=False)
    arm = next((o for o in sc.objects if o.type == 'ARMATURE'), None)
    if arm is None: print('NOARM', h); continue
    arm.rotation_euler = (0, 0, 0); arm.scale = (1, 1, 1); arm.location = (0, 0, 0)
    mats = {}; kinds = set()
    for o in [o for o in sc.objects if o.type == 'MESH']:
        o.parent = arm; o.matrix_parent_inverse.identity(); o.matrix_basis.identity()   # raw vertices are rig space
        for m in o.modifiers:
            if m.type == 'ARMATURE': m.object = arm
        part = o.name.split('_')[0]
        alb = f'{ROOT}/{h}/Textures/{part}_albedo.png'; dye = alb.replace('_albedo', '_dyemap')
        kind = 'map' if os.path.exists(f'{OUT}/_tex/{part}_dye.png') else 'vertex'
        for n in [n for n in o.data.color_attributes.keys() if not (kind == 'vertex' and n == 'slots')]:
            o.data.color_attributes.remove(o.data.color_attributes[n])
        if kind == 'vertex' and 'slots' in o.data.color_attributes: o.data.color_attributes.active_color_name = 'slots'
        kinds.add(kind)
        if part not in mats:
            mt = bpy.data.materials.new(f'{part}'); mt.use_nodes = True; nt = mt.node_tree; bs = nt.nodes['Principled BSDF']
            bs.inputs['Roughness'].default_value = 0.45; mt['d2_dye'] = kind
            if os.path.exists(f'{OUT}/_tex/{part}_detail.png'):
                dp = f'{OUT}/_tex/{part}_detail.png'   # made by tex_prep.py
                tn = nt.nodes.new('ShaderNodeTexImage'); tn.image = bpy.data.images.load(dp); nt.links.new(tn.outputs['Color'], bs.inputs['Base Color'])
            if kind == 'map':
                mp = f'{OUT}/_tex/{part}_dye.png'
                tm = nt.nodes.new('ShaderNodeTexImage'); tm.image = bpy.data.images.load(mp); tm.image.colorspace_settings.name = 'Non-Color'
                nt.links.new(tm.outputs['Color'], bs.inputs['Emission Color']); bs.inputs['Emission Strength'].default_value = 1.0
            mats[part] = mt
        o.data.materials.clear(); o.data.materials.append(mats[part])
    fmt = 'WEBP' if 'WEBP' in [i.identifier for i in bpy.ops.export_scene.gltf.get_rna_type().properties['export_image_format'].enum_items] else 'AUTO'
    bpy.ops.export_scene.gltf(filepath=out, export_format='GLB', export_animations=False, export_extras=True,
                              export_vertex_color='ACTIVE', export_image_format=fmt, **DRACO)
    print('OK', h, sorted(kinds), round(os.path.getsize(out) / 1e6, 2), 'MB')
