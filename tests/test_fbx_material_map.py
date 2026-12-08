"""Headless test of the material mapping table of the Archicad FBX Updater (#6),
on synthetic FBX files.

Unpack the built extension into a folder named odv_tools, then run either

    blender --factory-startup -b --python-exit-code 1 --python tests/test_fbx_material_map.py -- <parent of odv_tools> <output folder>
    python3 tests/test_fbx_material_map.py -- <parent of odv_tools> <output folder>   (bpy module)

With a Blender application, set BLENDER_USER_RESOURCES to an empty folder of its
own (see #23). It exports FBX files of cube "elements" (Paint, Glass, Brick;
then with Steel and Wood added) and updates a target collection from them. It
checks: the surfaces of the last update are remembered to pick from; *Add
surfaces of the last update* lists each once, with the material its object
has; a mapped surface's object gets the mapped material in its first slot on
update, while faces in a second slot keep theirs; a row without a material and
an unmapped surface keep today's behaviour; renaming the Blender material does
not break the mapping; two surfaces can share one material; a new surface gets
its mapped material, and the material the import made for it is not left in
the file; the check dialog names the material a surface will get; removing a
row; the table survives unregister and register (stored in the scene).
Not covered: the panel and its list, a real Archicad FBX, undo.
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
V2 = export_fbx("v2", [("wall", (0, 0, 0), "Paint"), ("win", (3, 0, 0), "Glass"), ("brick", (6, 0, 0), "Brick"),
                       ("beam", (9, 0, 0), "Steel"), ("deck", (12, 0, 0), "Wood")])

# the export's source materials go, as in a file that has never seen these surfaces
for m in list(bpy.data.materials):
    if m.users == 0:
        bpy.data.materials.remove(m)
scene = bpy.context.scene
scene.ac_target_collection = "MODEL"


def ctx():
    return bpy.context.temp_override(scene=scene, view_layer=scene.view_layers[0])


def update(path):
    scene.ac_fbx_path = path
    with ctx():
        return bpy.ops.odv.ac_update_from_fbx()


def obj(surface):
    return next(o for o in bpy.data.collections["MODEL"].objects if o.get(fu.SURFACE_KEY) == surface)


def slot0(surface):
    return obj(surface).material_slots[0].material.name


def row(surface):
    return next(r for r in scene.ac_material_map if r.surface == surface)


# --- 1. first update; surfaces remembered; fill ------------------------------------
check("table empty, nothing to pick before an update", len(scene.ac_material_map) == 0 and len(scene.ac_seen_surfaces) == 0)
update(V1)
seen = [i.name for i in scene.ac_seen_surfaces]
check("surfaces of the last update remembered", seen == ["Brick", "Glass", "Paint"], str(seen))
paint = obj("Paint")
paint.data.materials.append(material("Plaster"))
for p in paint.data.polygons:
    if p.normal.z > 0.99:
        p.material_index = 1
tops = sum(1 for p in paint.data.polygons if p.material_index == 1)
obj("Brick").material_slots[0].material = material("Brick old")   # set by hand in Blender
with ctx():
    r = bpy.ops.odv.ac_map_fill()
rows = [(r.surface, r.material.name if r.material else None) for r in scene.ac_material_map]
check("fill: one row per surface, with the material its object has",
      r == {'FINISHED'} and rows == [("Brick", "Brick old"), ("Glass", "Glass"), ("Paint", "Paint")], str(rows))
with ctx():
    bpy.ops.odv.ac_map_fill()
check("fill again adds nothing", len(scene.ac_material_map) == 3)

# --- 2. map Paint and Glass to Blender materials of their own ---------------------
white, clear = material("Wall white"), material("Clear glass")
row("Paint").material = white
row("Glass").material = clear
row("Brick").material = None          # a row without a material: today's behaviour
scene.ac_fbx_path = V1
plan = fu.prepare(scene)
notes = {n: note for n, _s, note in fu.check_items(plan, scene)}
fu.discard(plan)
check("dialog names the material a surface will get",
      notes.get("Paint") == "updated → Wall white" and notes.get("Glass") == "updated → Clear glass"
      and notes.get("Brick") == "updated", str(notes))
update(V1)
check("mapped surfaces get their material in the first slot",
      slot0("Paint") == "Wall white" and slot0("Glass") == "Clear glass", f"{slot0('Paint')}, {slot0('Glass')}")
check("faces in the second slot keep their material",
      obj("Paint").material_slots[1].material.name == "Plaster"
      and sum(1 for p in obj("Paint").data.polygons if p.material_index == 1) == tops > 0)
check("a row without a material leaves the object's material", slot0("Brick") == "Brick old", slot0("Brick"))
check("no new objects", len(bpy.data.collections["MODEL"].objects) == 3)

# --- 3. rename the Blender material; share one material ---------------------------
white.name = "White render"
row("Brick").material = white
update(V1)
check("renamed material still mapped", slot0("Paint") == "White render", slot0("Paint"))
check("two surfaces share one material", slot0("Brick") == "White render", slot0("Brick"))

# --- 4. new surfaces: mapped (Steel) and unmapped (Wood) --------------------------
check("no Steel material before", bpy.data.materials.get("Steel") is None)
r = scene.ac_material_map.add()
r.surface, r.material = "Steel", material("Metal")
update(V2)
check("new mapped surface gets its material", slot0("Steel") == "Metal", slot0("Steel"))
check("the material the import made for it is not left in the file", bpy.data.materials.get("Steel") is None,
      str([m.name for m in bpy.data.materials]))
check("new unmapped surface gets the material named after it", slot0("Wood") == "Wood", slot0("Wood"))
check("no .001 materials left", not [m.name for m in bpy.data.materials if fu.DUP_SUFFIX.match(m.name)],
      str([m.name for m in bpy.data.materials]))
seen = [i.name for i in scene.ac_seen_surfaces]
check("surfaces of the last update updated", seen == ["Brick", "Glass", "Paint", "Steel", "Wood"], str(seen))

# --- drawing code against a stand-in layout -------------------------------------
from types import SimpleNamespace  # noqa: E402


class Stub:
    """Stand-in for a UILayout: accepts any call and attribute, records the labels."""

    def __init__(self, log):
        self._log = log

    def __getattr__(self, name):
        def call(*a, **kw):
            if name in ("label", "operator", "prop_search", "prop", "template_list"):
                self._log.append((name, kw.get("text", a[0] if a else "")))
            return Stub(self._log)
        return call

    def __setattr__(self, name, value):
        if name == "_log":
            object.__setattr__(self, name, value)


log = []
fu.ODV_PT_ac_fbx_updater_materials.draw(SimpleNamespace(layout=Stub(log)), bpy.context)
check("panel draws the list and the buttons",
      ("template_list", "ODV_UL_ac_material_map") in log and ("operator", "odv.ac_map_fill") in log, str(log))
log = []
fu.ODV_UL_ac_material_map.draw_item(None, bpy.context, Stub(log), scene, scene.ac_material_map[0], 0, None, "")
check("list row draws the surface search and the material", [k for k, _t in log] == ["prop_search", "prop"], str(log))
ul = SimpleNamespace(filter_name="render", bitflag_filter_item=1 << 30, use_filter_sort_alpha=True)
flags, order = fu.ODV_UL_ac_material_map.filter_items(ul, bpy.context, scene, "ac_material_map")
shown = [r.surface for r, f in zip(scene.ac_material_map, flags) if f]
check("list filter finds rows by material name too", shown == ["Brick", "Paint"], str(shown))
scene.ac_fbx_path = V2
plan = fu.prepare(scene)
log = []
fu.draw_check(Stub(log), plan, scene, bpy.context.window_manager)
fu.discard(plan)
check("dialog counts the surfaces mapped by the table",
      ("label", "4 surfaces get their material from the table") in log, str([t for _k, t in log]))

# --- 5. remove a row; stored in the scene ------------------------------------------
scene.ac_material_map_index = next(i for i, r in enumerate(scene.ac_material_map) if r.surface == "Glass")
with ctx():
    r = bpy.ops.odv.ac_map_remove()
check("remove a row", r == {'FINISHED'} and "Glass" not in {r.surface for r in scene.ac_material_map})
obj("Glass").material_slots[0].material = material("Glass by hand")
update(V2)
check("a surface without a row keeps the material set by hand", slot0("Glass") == "Glass by hand", slot0("Glass"))
odv_tools.unregister()
odv_tools.register()
rows = sorted((r.surface, r.material.name if r.material else None) for r in scene.ac_material_map)
check("table kept in the scene over unregister and register",
      rows == [("Brick", "White render"), ("Paint", "White render"), ("Steel", "Metal")], str(rows))

odv_tools.unregister()
failed = [n for n, ok in results if not ok]
print(f"\n{len(results) - len(failed)} of {len(results)} checks passed")
sys.exit(1 if failed else 0)
