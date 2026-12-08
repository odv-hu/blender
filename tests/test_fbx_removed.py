"""Headless test of *Collect missing objects* in the Archicad FBX Updater (#8),
on synthetic FBX files.

Unpack the built extension into a folder named odv_tools, then run either

    blender --factory-startup -b --python-exit-code 1 --python tests/test_fbx_removed.py -- <parent of odv_tools> <output folder>
    python3 tests/test_fbx_removed.py -- <parent of odv_tools> <output folder>   (bpy module)

With a Blender application, set BLENDER_USER_RESOURCES to an empty folder of its
own (see #23). It exports FBX files of cube "elements" (Paint, Glass, Brick; then
without Glass; then with Glass back in another place) and updates a target
collection from them with the option on. It checks: a surface that leaves the
FBX moves its object into a hidden, tagged collection inside the target
(emptied, or with its geometry when *Clear missing objects* is off), keeping
its pass index, custom property, modifier and materials, and leaving any other
collection it is in; a repeated update leaves it there and makes no second
collection; the check dialog's notes (moved to removed, already removed, back
from removed); when the surface returns, the same object comes back into the
target with the new geometry and no new object is added; the collection is
found by its tag after a rename; *Move model* (#11) moves the removed objects
with the model; with the option off, the old behaviour (emptied in place).
Not covered: the panel, a real Archicad FBX, undo.
It never opens or saves a .blend. Exit code 1 if a check fails.
"""
import os
import sys

import bpy
import bmesh  # noqa: E402  (after bpy: the bpy module provides it)

args = sys.argv[sys.argv.index("--") + 1:]
PKG_PARENT, OUT = args[0], args[1]
os.makedirs(OUT, exist_ok=True)
sys.path.insert(0, PKG_PARENT)

bpy.ops.wm.read_factory_settings(use_empty=True)
import odv_tools  # noqa: E402
from odv_tools.archicad import fbx_model_update as fu  # noqa: E402

odv_tools.register()

results = []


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


V1 = export_fbx("v1", [("wall", (0, 0, 0), "Paint"), ("win", (3, 0, 0), "Glass"), ("brick", (6, 0, 0), "Brick")])
V2 = export_fbx("v2", [("wall", (0, 0, 0), "Paint"), ("brick", (6, 0, 0), "Brick")])
V3 = export_fbx("v3", [("wall", (0, 0, 0), "Paint"), ("win", (3, 5, 0), "Glass"), ("brick", (6, 0, 0), "Brick")])

scene = bpy.context.scene
scene.ac_target_collection = "MODEL"
scene.ac_collect_missing = True
reports = []


def ctx():
    return bpy.context.temp_override(scene=scene, view_layer=scene.view_layers[0])


def update(path):
    scene.ac_fbx_path = path
    with ctx():
        return bpy.ops.odv.ac_update_from_fbx()


def notes(path):
    """The check dialog's list for an update from `path`, without applying it."""
    scene.ac_fbx_path = path
    plan = fu.prepare(scene)
    items = {name: note for name, _state, note in fu.check_items(plan, scene)}
    fu.discard(plan)
    return items


def removed_cols():
    return [c for c in bpy.data.collections if c.get(fu.REMOVED_KEY)]


def y_min(obj):
    return min(v.co.y for v in obj.data.vertices)


# --- 1. the model, with Blender-side work on Glass ---------------------------------
check("option off by default", type(scene).bl_rna.properties["ac_collect_missing"].default is False)
check("first update ran", update(V1) == {'FINISHED'})
model = bpy.data.collections["MODEL"]
glass = next(o for o in model.objects if o.get(fu.SURFACE_KEY) == "Glass")
glass.pass_index = 7
glass["note"] = "kept"
glass.modifiers.new("Solidify", 'SOLIDIFY')
glass.data.materials[0] = material("GlassBlender")
extra = bpy.data.collections.new("EXTRA")
scene.collection.children.link(extra)
extra.objects.link(glass)
check("no removed collection before anything is missing", not removed_cols())

# --- 2. Glass leaves the FBX -----------------------------------------------------
n = notes(V2)
check("dialog: Glass will be emptied and moved", n.get("Glass") == "emptied, moved to removed", str(n))
check("update without Glass ran", update(V2) == {'FINISHED'})
rem = fu.removed_collection(model)
check("removed collection created inside the target, tagged",
      rem is not None and rem.name == "MODEL — removed" and rem.name in model.children and len(removed_cols()) == 1,
      str([c.name for c in removed_cols()]))
check("removed collection hidden in viewports and renders", rem.hide_viewport and rem.hide_render)
check("Glass moved out of the target into the removed collection",
      glass.name in rem.objects and glass.name not in model.objects)
check("Glass left in the other collection it was in", glass.name in extra.objects)
check("Glass emptied (Clear missing objects on)", len(glass.data.polygons) == 0)
check("Glass kept its pass index, property, modifier and material",
      glass.pass_index == 7 and glass.get("note") == "kept" and [m.name for m in glass.modifiers] == ["Solidify"]
      and [m.name for m in glass.data.materials] == ["GlassBlender"])
check("Paint and Brick still in the target", {o.get(fu.SURFACE_KEY) for o in model.objects} == {"Paint", "Brick"})

# --- 3. the same FBX again --------------------------------------------------------
n = notes(V2)
check("dialog: Glass already removed", n.get("Glass") == "already removed", str(n))
update(V2)
check("repeat: Glass stays in the removed collection, no second collection",
      glass.name in rem.objects and glass.name not in model.objects and len(removed_cols()) == 1)

# --- 4. Glass returns in another place -------------------------------------------
n = notes(V3)
check("dialog: Glass back from removed", n.get("Glass") == "back from removed", str(n))
objects_before = len(bpy.data.objects)
check("update with Glass back ran", update(V3) == {'FINISHED'})
check("the same Glass object back in the target, out of the removed collection",
      glass.name in model.objects and glass.name not in rem.objects)
check("no new object for Glass", len(bpy.data.objects) == objects_before
      and sum(1 for o in bpy.data.objects if o.get(fu.SURFACE_KEY) == "Glass") == 1)
check("Glass has the new geometry", len(glass.data.polygons) > 0 and abs(y_min(glass) - 5.0) < 1e-4,
      f"{len(glass.data.polygons)} faces, y min {y_min(glass) if len(glass.data.vertices) else None}")
check("Glass kept its settings over the round trip",
      glass.pass_index == 7 and glass.get("note") == "kept" and [m.name for m in glass.modifiers] == ["Solidify"]
      and [m.name for m in glass.data.materials] == ["GlassBlender"])

# --- 5. Clear missing off: moved with its geometry; Move model moves it too; renamed --
scene.ac_clear_missing = False
rem.name = "gone stuff"
n = notes(V2)
check("dialog: moved to removed (not emptied)", n.get("Glass") == "moved to removed", str(n))
update(V2)
check("found by its tag after a rename: no second collection",
      len(removed_cols()) == 1 and glass.name in rem.objects, str([c.name for c in removed_cols()]))
check("Glass kept its geometry (Clear missing objects off)", len(glass.data.polygons) > 0)
model.odv_offset = (0.0, 10.0, 0.0)
with ctx():
    bpy.ops.odv.ac_apply_offset()
check("Move model moved the object in the removed collection too",
      abs(y_min(glass) - 15.0) < 1e-4, f"y min {y_min(glass):.4f}")
update(V3)
check("back again at the offset", glass.name in model.objects and abs(y_min(glass) - 15.0) < 1e-4,
      f"y min {y_min(glass):.4f}")
scene.ac_clear_missing = True

# --- 6. option off: emptied in place, as before -----------------------------------
scene.ac_collect_missing = False
n = notes(V2)
check("dialog with the option off: emptied", n.get("Glass") == "emptied", str(n))
update(V2)
check("option off: Glass emptied in the target", glass.name in model.objects and glass.name not in rem.objects
      and len(glass.data.polygons) == 0)
update(V3)
check("option off: Glass back in place", glass.name in model.objects and len(glass.data.polygons) > 0)

odv_tools.unregister()
failed = [n for n, ok in results if not ok]
print(f"\n{len(results) - len(failed)} of {len(results)} checks passed")
sys.exit(1 if failed else 0)
