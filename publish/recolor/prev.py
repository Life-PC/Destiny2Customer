import bpy, sys, math, mathutils
glb, png = sys.argv[sys.argv.index('--') + 1:][:2]
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=glb)
ms = [o for o in bpy.context.scene.objects if o.type == 'MESH']
for o in ms:
    if o.get('d2_fx'): o.hide_render = True
ms = [o for o in ms if not o.hide_render]
pts = [o.matrix_world @ mathutils.Vector(c) for o in ms for c in o.bound_box]
mn = mathutils.Vector([min(p[i] for p in pts) for i in range(3)]); mx = mathutils.Vector([max(p[i] for p in pts) for i in range(3)])
ctr = (mn + mx) / 2; hgt = mx.z - mn.z
sc = bpy.context.scene
cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam')); sc.collection.objects.link(cam); sc.camera = cam
cam.data.type = 'ORTHO'; cam.data.ortho_scale = hgt * 1.1
ang = math.radians(-35)   # model faces +x in Blender
d = mathutils.Vector((math.cos(ang), math.sin(ang), 0.15)) * 10
cam.location = ctr + d; cam.rotation_euler = (-d).to_track_quat('-Z', 'Y').to_euler()
sc.render.engine = 'BLENDER_WORKBENCH'; sh = sc.display.shading
sh.light = 'STUDIO'; sh.color_type = 'TEXTURE'; sh.show_cavity = True; sh.show_shadows = False
sc.render.film_transparent = True; sc.render.resolution_x = sc.render.resolution_y = 640
sc.render.filepath = png; bpy.ops.render.render(write_still=True)
