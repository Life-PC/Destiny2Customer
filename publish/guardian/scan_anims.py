"""Blender: measure every guardian rig animation (type, length, pelvis / head height, travel, hand motion) → json"""
import bpy, os, sys, json, mathutils
d = 'D:/D2Mobius_extract/guardian/rig/Animations/guardian_rig'; out = sys.argv[sys.argv.index('--') + 1]
bpy.ops.wm.read_factory_settings(use_empty=True); sc = bpy.context.scene
bpy.ops.import_scene.fbx(filepath='D:/D2Mobius_extract/guardian/rig/guardian_rig.fbx', automatic_bone_orientation=False)
arm = next(o for o in sc.objects if o.type == 'ARMATURE'); keep = set(sc.objects)
import math
arm.rotation_euler = (-math.pi / 2, 0, 0); arm.scale = (1, 1, 1)   # same as assemble.py: metres, z up, facing +x
bj = json.load(open('D:/D2Mobius_extract/guardian/rig/bones.json', encoding='utf-8'))['bones']
guess = {}
for b in bj:
    if b.get('guess') and b['guess'] not in guess: guess[b['guess']] = b['name']
print('GUESS', guess)
pb = arm.pose.bones
def B(*names):
    for n in names:
        if n in guess and guess[n] in pb: return pb[guess[n]]
pel = B('pelvis') or pb[0]; head = B('head') or pel; hl = B('hand_L'); hr = B('hand_R')
def W(b):
    v = arm.matrix_world @ b.head; return mathutils.Vector((v.x, v.z, v.y))   # height is +y in this frame
arm.animation_data_create(); sc.frame_set(0); bpy.context.view_layer.update()
rest = {'pel': W(pel).copy(), 'head': W(head).copy()}
res = {}
for f in sorted(os.listdir(d)):
    before = set(bpy.data.actions)
    try: bpy.ops.import_scene.fbx(filepath=os.path.join(d, f), automatic_bone_orientation=False)
    except Exception as e: res[f] = {'error': str(e)[:80]}; continue
    for o in list(sc.objects):
        if o not in keep: bpy.data.objects.remove(o, do_unlink=True)
    new = [x for x in bpy.data.actions if x not in before]
    if not new: continue
    act = new[0]; kind = act.name.split('|')[-1]; nm = act.name.split('|')[1] if act.name.count('|') >= 2 else act.name
    r = {'name': nm, 'kind': kind, 'frames': int(act.frame_range[1] - act.frame_range[0] + 1)}
    if kind != 'Additive':
        arm.animation_data.action = act
        if len(act.slots): arm.animation_data.action_slot = act.slots[0]
        f0, f1 = int(act.frame_range[0]), int(act.frame_range[1]); step = max(1, (f1 - f0) // 12)
        P, H, HL, HR = [], [], [], []
        for fr in range(f0, f1 + 1, step):
            sc.frame_set(fr); P.append(W(pel).copy()); H.append(W(head).copy())
            if hl: HL.append(W(hl).copy())
            if hr: HR.append(W(hr).copy())
        r.update(head_start=round(H[0].z, 2), head_end=round(H[-1].z, 2), head_min=round(min(h.z for h in H), 2),
                 travel=round((P[-1] - P[0]).length, 2), loop=round((H[-1] - H[0]).length + (P[-1] - P[0]).length, 3),
                 hand_motion=round(sum((HR[i] - HR[i - 1]).length for i in range(1, len(HR))), 2) if HR else None,
                 hand_up=round(max(h.z for h in HR) - H[0].z, 2) if HR else None)
        arm.animation_data.action = None
    bpy.data.actions.remove(act)
    res[f] = r
json.dump(res, open(out, 'w'), indent=0); print('DONE', len(res))
