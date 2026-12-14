import bpy, sys, math, mathutils, os
a = sys.argv[sys.argv.index('--') + 1:]
glb, anim, ts, png = a[0], a[1], [float(x) for x in a[2].split(',')], a[3]
bh = a[4] if len(a) > 4 else 'BLENDER'
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
bpy.ops.import_scene.gltf(filepath=glb, bone_heuristic=bh)
keep = set(sc.objects)
arms = [o for o in sc.objects if o.type == 'ARMATURE']
pass #print('ARMS', [(o.name, len(o.data.bones), o.parent and o.parent.name, o.parent_bone) for o in arms])
arm = max(arms, key=lambda o: len(o.data.bones))
before = set(bpy.data.actions)
bpy.ops.import_scene.fbx(filepath=anim, automatic_bone_orientation=False)
fa = [o for o in sc.objects if o not in keep and o.type == 'ARMATURE']
pass #print('FBXARM', [(o.name, len(o.data.bones)) for o in fa])
pass #print('names match', [len(set(x.data.bones.keys()) & set(fa[0].data.bones.keys())) for x in arms])
fb = set(fa[0].data.bones.keys())
for o in list(sc.objects):
    if o not in keep: bpy.data.objects.remove(o, do_unlink=True)
act = [x for x in bpy.data.actions if x not in before][0]
for arm in arms:
    if len(arm.data.bones) > 1 and set(arm.data.bones.keys()) <= fb:
        arm.animation_data_create(); arm.animation_data.action = act
        if hasattr(act, 'slots') and len(act.slots): arm.animation_data.action_slot = act.slots[0]
f0, f1 = act.frame_range
for t in ts:
  sc.frame_set(int(f0 + (f1 - f0) * t))
  ms = [o for o in sc.objects if o.type == 'MESH']
  for o in ms:
      if o.get('d2_fx'): o.hide_render = True
  dg = bpy.context.evaluated_depsgraph_get(); lo = mathutils.Vector((1e9,)*3); hi = -lo
  for o in ms:
      if o.hide_render: continue
      m = o.evaluated_get(dg).to_mesh()
      for v in m.vertices:
          w = o.matrix_world @ v.co; lo = mathutils.Vector(map(min, lo, w)); hi = mathutils.Vector(map(max, hi, w))
  ctr = (lo + hi) / 2; E = max(hi - lo)
  cam = sc.camera or bpy.data.objects.new('cam', bpy.data.cameras.new('cam'))
  if not sc.camera: sc.collection.objects.link(cam); sc.camera = cam
  cam.data.type = 'ORTHO'; cam.data.ortho_scale = E * 1.08
  ang = math.radians(-35); d = mathutils.Vector((math.cos(ang), math.sin(ang), 0.15))
  cam.location = ctr + d * E * 4; cam.data.clip_end = E * 20; cam.rotation_euler = (-d).to_track_quat('-Z', 'Y').to_euler()
  sc.render.engine = 'BLENDER_WORKBENCH'; sh = sc.display.shading
  sh.light = 'STUDIO'; sh.color_type = 'TEXTURE'; sh.show_cavity = True
  sc.render.film_transparent = True; sc.render.resolution_x = sc.render.resolution_y = 768
  sc.render.filepath = png.replace('#', f'{int(t*100):03d}'); bpy.ops.render.render(write_still=True)
