"""Headless test of the check before update in the Archicad FBX Updater (#7):
prepare(), discard() and apply(), on synthetic FBX files.

Unpack the built extension into a folder named odv_tools, then run either

    blender --factory-startup -b --python-exit-code 1 --python tests/test_fbx_update_check.py -- <parent of odv_tools> <output folder>
    python3 tests/test_fbx_update_check.py -- <parent of odv_tools> <output folder>   (bpy module)

With a Blender application, set BLENDER_USER_RESOURCES to an empty folder of its
own (see #23). It exports small FBX files of cube "elements" into the output
folder, updates a target collection from the first, then checks:
prepare() reports the matched, new and missing surfaces without changing the
scene; discard() leaves the scene as it was, removing the materials the import
created; the dialog's list (order and notes: emptied, left as it is, already
empty) and its drawing code against a stand-in layout; apply() of a prepared
plan gives the same result the plan listed; a plan whose settings changed or
whose import is gone (as after an undo) is not applied, and the operator
prepares again instead; a missing FBX is refused.
Not covered: the dialog itself (invoke() needs a window), Esc and Cancel in it.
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
    """elements: [(name, (x, y, z), surface)] -> path of the FBX.

    Materials that did not exist before are removed again, so the scene only
    knows the surfaces an update brings in."""
    mats_before = set(bpy.data.materials)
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
    for mat in set(bpy.data.materials) - mats_before:
        bpy.data.materials.remove(mat)
    return path


V1 = [("wall1", (0, 0, 0), "Paint"), ("wall2", (3, 0, 0), "Paint"),
      ("glass", (6, 0, 0), "Glass"), ("brick", (9, 0, 0), "Brick")]
V2 = [("wall1", (0, 0, 0), "Paint"), ("wall2", (3, 0, 1), "Paint"),   # wall2 moved up 1 m
      ("brick", (9, 0, 0), "Brick"),                                     # glass gone
      ("steel", (12, 0, 0), "Steel")]                                    # new surface
fbx_v1 = export_fbx("v1", V1)
fbx_v2 = export_fbx("v2", V2)

scene = bpy.context.scene
scene.ac_target_collection = "MODEL"


def ctx():
    return bpy.context.temp_override(scene=scene, view_layer=scene.view_layers[0])


def model():
    return bpy.data.collections["MODEL"]


def temp():
    return bpy.data.collections[scene.ac_temp_collection]


def snapshot():
    """Everything an update could change, as plain values."""
    objs = []
    for obj in sorted(bpy.data.objects, key=lambda o: o.name):
        me = obj.data
        verts = tuple(round(c, 5) for v in me.vertices for c in v.co) if me else ()
        objs.append((obj.name, [c.name for c in obj.users_collection], me.name if me else None,
                     verts, [m.name if m else None for m in me.materials] if me else [],
                     obj.pass_index, obj.get(fu.SURFACE_KEY), tuple(m.name for m in obj.modifiers)))
    return {
        "objects": objs,
        "materials": sorted(m.name for m in bpy.data.materials),
        "meshes": sorted(m.name for m in bpy.data.meshes),
        "images": sorted(i.name for i in bpy.data.images),
        "collections": sorted(c.name for c in bpy.data.collections),
    }


def diff(a, b):
    return [k for k in a if a[k] != b[k]]


def prepare(path, **settings):
    scene.ac_fbx_path = path
    for key, value in settings.items():
        setattr(scene, key, value)
    with ctx():
        return fu.prepare(scene, lambda level, text: print("report", level, text))


class Stub:
    """Stand-in for a UILayout: accepts any call and attribute, records the labels."""

    def __init__(self, log):
        self._log = log

    def __getattr__(self, name):
        def call(*a, **kw):
            if name == "label":
                self._log.append(kw.get("text", a[0] if a else ""))
            return Stub(self._log)
        return call

    def __setattr__(self, name, value):
        if name == "_log":
            object.__setattr__(self, name, value)


# --- 0. first update from v1, then Blender-side work on the model --------------
scene.ac_fbx_path = fbx_v1
with ctx():
    r = bpy.ops.odv.ac_update_from_fbx()
check("first update ran", r == {'FINISHED'})
paint = next(o for o in model().objects if o.get(fu.SURFACE_KEY) == "Paint")
glass = next(o for o in model().objects if o.get(fu.SURFACE_KEY) == "Glass")
paint.pass_index = 42
paint["note"] = "kept"
paint.modifiers.new("Bevel", 'BEVEL')
paint.data.materials[0] = material("Plywood")
glass.data.materials[0] = material("GlassBlender")
before = snapshot()

# --- 1. prepare: the plan, the scene unchanged ------------------------------------
plan = prepare(fbx_v2)
check("prepare returns a plan", plan is not None)
check("plan: matched, new, missing",
      (plan.matched, plan.added, plan.gone) == ({"Paint", "Brick"}, {"Steel"}, {"Glass"}),
      f"{sorted(plan.matched)} {sorted(plan.added)} {sorted(plan.gone)}")
check("plan: import waits in the temp collection",
      sorted(o.name for o in temp().objects) == sorted(o.name for o in plan.incoming.values())
      and len(temp().objects) == 3, str(sorted(o.name for o in temp().objects)))
during = snapshot()
during_target = [o for o in during["objects"] if "MODEL" in o[1]]
before_target = [o for o in before["objects"] if "MODEL" in o[1]]
check("prepare leaves the target collection unchanged", during_target == before_target)
check("plan valid while nothing changed", fu.plan_valid(plan, scene))

items = fu.check_items(plan, scene)
check("dialog list: new, then missing, then updated, with notes",
      items == [("Steel", 'NEW', "new"), ("Glass", 'MISSING', "emptied"),
                ("Brick", 'MATCHED', "updated"), ("Paint", 'MATCHED', "updated")], str(items))
wm = bpy.context.window_manager
fu.fill_check_list(wm, plan, scene)
check("dialog list filled on the window manager",
      [(i.name, i.state, i.note) for i in wm.odv_ac_check] == items)
log = []
fu.draw_check(Stub(log), plan, scene, wm)
check("dialog draws: source, target, counts",
      "From  v2.fbx" in log and "Into  MODEL" in log and "2 updated  ·  1 new  ·  1 missing" in log, str(log))
fu.clear_check_list(wm)

# --- 2. discard: back to where it was ---------------------------------------------
fu.discard(plan)
after = snapshot()
check("discard: the scene as before prepare", after == before, str(diff(before, after)))
check("discard: the new surface's material is gone", "Steel" not in after["materials"], str(after["materials"]))
check("discard: temp collection empty", len(temp().objects) == 0)

# --- 3. notes when missing objects are kept or already empty ----------------------
plan = prepare(fbx_v2, ac_clear_missing=False)
check("note: left as it is (Clear missing objects off)",
      ("Glass", 'MISSING', "left as it is") in fu.check_items(plan, scene))
log = []
fu.draw_check(Stub(log), plan, scene, wm)
check("dialog says missing objects are left",
      any("left as they are" in t for t in log), str(log))
fu.discard(plan)
scene.ac_clear_missing = True

# --- 4. a plan is not applied when its settings changed or its import is gone -----
plan = prepare(fbx_v2)
scene.ac_merge_by_distance = True
check("plan invalid after a setting changed", not fu.plan_valid(plan, scene))
scene.ac_merge_by_distance = False
check("plan valid again with the setting back", fu.plan_valid(plan, scene))
victim = next(iter(plan.incoming.values()))
bpy.data.objects.remove(victim, do_unlink=True)          # as an undo would
check("plan invalid when its import is gone", not fu.plan_valid(plan, scene))
fu._pending = plan
with ctx():
    r = bpy.ops.odv.ac_update_from_fbx()                  # execute: prepares again
check("operator with a stale plan prepares again and updates", r == {'FINISHED'} and fu._pending is None)
check("after it: Steel added, Glass emptied, temp empty",
      any(o.get(fu.SURFACE_KEY) == "Steel" for o in model().objects)
      and len(glass.data.polygons) == 0 and len(temp().objects) == 0)
check("after it: Paint kept its pass index, property, modifier and material",
      paint.pass_index == 42 and paint.get("note") == "kept"
      and [m.name for m in paint.modifiers] == ["Bevel"]
      and paint.data.materials[0].name == "Plywood")
glass_mesh = glass.data.name
plan = prepare(fbx_v2)
check("note: already empty", ("Glass", 'MISSING', "already empty") in fu.check_items(plan, scene))
fu.discard(plan)

# --- 5. apply a prepared plan: the result is what it listed -----------------------
plan = prepare(fbx_v1)
listed = fu.check_items(plan, scene)
incoming_verts = {name: sorted(tuple(round(c, 5) for c in v.co) for v in obj.data.vertices)
                  for name, obj in plan.incoming.items()}
check("v1 plan: Glass back, Steel missing",
      (plan.matched, plan.added, plan.gone) == ({"Paint", "Brick", "Glass"}, set(), {"Steel"}),
      f"{sorted(plan.matched)} {sorted(plan.added)} {sorted(plan.gone)}")
with ctx():
    result = fu.apply(plan, scene)
by_surface = {o.get(fu.SURFACE_KEY): o for o in model().objects}
ok = True
for name, state, note in listed:
    obj = by_surface.get(name)
    if note == "updated":
        got = sorted(tuple(round(c, 5) for c in v.co) for v in obj.data.vertices)
        ok &= got == incoming_verts[name]
    elif note == "emptied":
        ok &= len(obj.data.polygons) == 0
check("apply: updated objects have the listed geometry, emptied ones none", ok)
check("apply: Glass back in the same object with its material",
      by_surface["Glass"] is glass and len(glass.data.polygons) > 0
      and glass.data.materials[0].name == "GlassBlender")
check("apply: temp empty, no .001 materials",
      len(temp().objects) == 0 and not any(fu.DUP_SUFFIX.match(m.name) for m in bpy.data.materials))
check("apply: nothing moved without an offset", result["moved"].length == 0)

# --- 6. a missing FBX is refused --------------------------------------------------
reports = []
scene.ac_fbx_path = os.path.join(OUT, "does-not-exist.fbx")
with ctx():
    plan = fu.prepare(scene, lambda level, text: reports.append((level, text)))
check("missing FBX: no plan, an error", plan is None and reports and 'ERROR' in reports[0][0], str(reports))

odv_tools.unregister()
failed = [n for n, ok in results if not ok]
print(f"\n{len(results) - len(failed)} of {len(results)} checks passed")
sys.exit(1 if failed else 0)
