"""Headless test of the model offset per target collection in the Archicad FBX
Updater (#11), on synthetic FBX files.

Unpack the built extension into a folder named odv_tools, then run either

    blender --factory-startup -b --python-exit-code 1 --python tests/test_fbx_offset.py -- <parent of odv_tools> <output folder>
    python3 tests/test_fbx_offset.py -- <parent of odv_tools> <output folder>   (bpy module)

With a Blender application, set BLENDER_USER_RESOURCES to an empty folder of its
own (see #23). It exports an FBX of cube "elements" and updates two target
collections from it, as two versions of a far-from-origin project placed next
to each other: A with an offset of (-650000, -250000, -100) m, B with A's offset
copied plus 30 m in x. It checks: each collection's geometry sits at the FBX
coordinates plus its own offset; *Move model* moves only its own collection by
the change, with an empty in the collection moved by its transform and a camera
left in place; a change applied by the next update instead lands in the same
place with no jump, and faces in a second material slot, the pass index,
modifier and custom property survive it; repeated updates do not drift;
*Copy offset from* lists only collections with an offset.
Coordinates are compared within 1 mm: Blender stores them in single precision.
Not covered: the panel, a real Archicad FBX, undo.
It never opens or saves a .blend. Exit code 1 if a check fails.
"""
import os
import sys

import bpy
import bmesh  # noqa: E402  (after bpy: the bpy module provides it)
from mathutils import Vector  # noqa: E402

args = sys.argv[sys.argv.index("--") + 1:]
PKG_PARENT, OUT = args[0], args[1]
os.makedirs(OUT, exist_ok=True)
sys.path.insert(0, PKG_PARENT)

bpy.ops.wm.read_factory_settings(use_empty=True)
import odv_tools  # noqa: E402
from odv_tools.archicad import fbx_model_update as fu  # noqa: E402

odv_tools.register()

results = []
TOL = 0.001


def check(name, cond, detail=""):
    results.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))


def material(name):
    return bpy.data.materials.get(name) or bpy.data.materials.new(name)


def cube(name, loc, mat_name, coll):
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.translate(bm, verts=bm.verts, vec=(loc[0] + 0.5, loc[1] + 0.5, loc[2] + 0.5))
    bm.to_mesh(me)
    bm.free()
    me.materials.append(material(mat_name))
    obj = bpy.data.objects.new(name, me)
    coll.objects.link(obj)
    return obj


def export_fbx(tag, elements):
    src = bpy.data.scenes.new("FBXSRC")
    for name, loc, surface in elements:
        cube(f"{tag}_{name}", loc, surface, src.collection)
    path = os.path.join(OUT, f"{tag}.fbx")
    with bpy.context.temp_override(scene=src, view_layer=src.view_layers[0]):
        bpy.ops.export_scene.fbx(filepath=path, use_selection=False, object_types={'MESH'})
    for obj in list(src.collection.objects):
        me = obj.data
        bpy.data.objects.remove(obj, do_unlink=True)
        bpy.data.meshes.remove(me)
    bpy.data.scenes.remove(src)
    return path


V1 = [("wall1", (0, 0, 0), "Paint"), ("wall2", (3, 0, 0), "Paint"), ("brick", (6, 0, 0), "Brick")]
fbx = export_fbx("v1", V1)
scene = bpy.context.scene
scene.ac_fbx_path = fbx

# the reference: the FBX imported without any offset, into a collection of its own
scene.ac_target_collection = "REF"
with bpy.context.temp_override(scene=scene, view_layer=scene.view_layers[0]):
    bpy.ops.odv.ac_update_from_fbx()
ref = {o.get(fu.SURFACE_KEY): sorted(tuple(v.co) for v in o.data.vertices)
       for o in bpy.data.collections["REF"].objects}


def ctx():
    return bpy.context.temp_override(scene=scene, view_layer=scene.view_layers[0])


def update(target_name):
    scene.ac_target_collection = target_name
    with ctx():
        return bpy.ops.odv.ac_update_from_fbx()


def surface(col_name, name):
    return next(o for o in bpy.data.collections[col_name].objects if o.get(fu.SURFACE_KEY) == name)


def at_offset(col_name, offset):
    """Largest distance between the collection's geometry and the reference + offset."""
    worst = 0.0
    for name, verts in ref.items():
        got = sorted(tuple(v.co) for v in surface(col_name, name).data.vertices)
        if len(got) != len(verts):
            return float("inf")
        for g, r in zip(got, verts):
            worst = max(worst, (Vector(g) - (Vector(r) + Vector(offset))).length)
    return worst


def new_collection(name):
    col = bpy.data.collections.new(name)
    scene.collection.children.link(col)
    return col


OFF_A = Vector((-650000.0, -250000.0, -100.0))
# --- 1. two collections with their own offsets --------------------------------
a = new_collection("A")
a.odv_offset = OFF_A
check("offset pending before the first update", fu.offset_pending(a))
r = update("A")
check("update into A ran", r == {'FINISHED'})
d = at_offset("A", OFF_A)
check("A: geometry at the FBX coordinates plus A's offset", d < TOL, f"{d:.6f} m")
check("A: offset recorded as applied", not fu.offset_pending(a))

b = new_collection("B")
scene.ac_target_collection = "B"
items = [i[0] for i in fu.copy_offset_sources(None, bpy.context)]
check("Copy offset from: only collections with an offset", items == ["A"], str(items))
with ctx():
    r = bpy.ops.odv.ac_copy_offset(source="A")
check("Copy offset from A", r == {'FINISHED'} and Vector(b.odv_offset) == Vector(a.odv_offset))
OFF_B = OFF_A + Vector((30.0, 0.0, 0.0))
b.odv_offset = OFF_B
update("B")
d = at_offset("B", OFF_B)
check("B: geometry at its own offset, 30 m beside A", d < TOL, f"{d:.6f} m")
check("A unchanged by B's update", at_offset("A", OFF_A) < TOL)

# Blender-side work on A
paint = surface("A", "Paint")
paint.pass_index = 42
paint["note"] = "kept"
paint.modifiers.new("Bevel", 'BEVEL')
paint.data.materials.append(material("Plaster"))
for p in paint.data.polygons:
    if p.normal.z > 0.99:
        p.material_index = 1
tops = sum(1 for p in paint.data.polygons if p.material_index == 1)
helper = bpy.data.objects.new("helper", None)
helper.location = OFF_A + Vector((1, 1, 1))
a.objects.link(helper)
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
cam.location = OFF_A + Vector((0, -10, 2))
a.objects.link(cam)

# --- 2. Move model: only A, by the change ----------------------------------------
scene.ac_target_collection = "A"
a.odv_offset = OFF_A + Vector((10, 0, 0))
check("A: change pending", fu.offset_pending(a)
      and (fu.offset_delta(a) - Vector((10, 0, 0))).length < 1e-6, str(tuple(fu.offset_delta(a))))
with ctx():
    r = bpy.ops.odv.ac_apply_offset()
check("Move model ran", r == {'FINISHED'})
d = at_offset("A", OFF_A + Vector((10, 0, 0)))
check("Move model: A's geometry moved by the change", d < TOL, f"{d:.6f} m")
check("Move model: B not moved", at_offset("B", OFF_B) < TOL)
check("Move model: an empty in A moved with it",
      (helper.location - (OFF_A + Vector((11, 1, 1)))).length < TOL, str(tuple(helper.location)))
check("Move model: a camera in A left in place",
      (cam.location - (OFF_A + Vector((0, -10, 2)))).length < TOL)
check("Move model: nothing pending, button disabled", not fu.offset_pending(a))

# --- 3. a change applied by the next update: no jump, Blender-side work kept -----
OFF_A2 = OFF_A + Vector((10, -5, 0))
a.odv_offset = OFF_A2
n_before = len(a.objects)
r = update("A")
check("update with a pending change ran", r == {'FINISHED'})
d = at_offset("A", OFF_A2)
check("update: geometry at the new offset", d < TOL, f"{d:.6f} m")
check("update: matched, no new objects", len(a.objects) == n_before, str([o.name for o in a.objects]))
check("update: tops kept in the second slot (old and new geometry compared at the same offset)",
      sum(1 for p in paint.data.polygons if p.material_index == 1) == tops > 0,
      f"{sum(1 for p in paint.data.polygons if p.material_index == 1)} of {tops}")
check("update: pass index, property and modifier kept",
      paint.pass_index == 42 and paint.get("note") == "kept" and [m.name for m in paint.modifiers] == ["Bevel"])
check("update: the empty moved by the change too",
      (helper.location - (OFF_A2 + Vector((1, 1, 1)))).length < TOL, str(tuple(helper.location)))

# --- 4. repeated updates do not drift ---------------------------------------------
# sorted: the vertex order can change between imports (the order the joined objects come in)
snap = {o.name: sorted(tuple(v.co) for v in o.data.vertices) for o in a.objects if o.type == 'MESH'}
for _ in range(3):
    update("A")
same = all(sorted(tuple(v.co) for v in bpy.data.objects[n].data.vertices) == vs for n, vs in snap.items())
check("three more updates: identical coordinates", same)

# --- 5. the dialog's plan shows the offset and the move ---------------------------
a.odv_offset = OFF_A2 + Vector((0, 0, 1))
scene.ac_target_collection = "A"
with ctx():
    plan = fu.prepare(scene)
check("plan: offset and the move still to make",
      (plan.offset - a.odv_offset).length < 1e-6
      and (plan.offset_move - Vector((0, 0, 1))).length < 1e-6)
check("plan: the import already at the new offset",
      all(abs(min(v.co.z for v in o.data.vertices) - (OFF_A2.z + 1)) < TOL for o in plan.incoming.values()))
with ctx():
    fu.apply(plan, scene)
check("apply: geometry at the new offset", at_offset("A", OFF_A2 + Vector((0, 0, 1))) < TOL)
check("format_vector", fu.format_vector((-650000, 0.5, -0.0)) == "-650000, 0.5, 0 m",
      fu.format_vector((-650000, 0.5, -0.0)))

odv_tools.unregister()
failed = [n for n, ok in results if not ok]
print(f"\n{len(results) - len(failed)} of {len(results)} checks passed")
sys.exit(1 if failed else 0)
