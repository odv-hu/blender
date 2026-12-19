"""Headless test of the updater's *Archicad* source (#15): models written by
the Archicad add-on's writer (archicad/send_to_blender/Src/ObjWriter.cpp and
Handoff.cpp), found through the project's note and updated into a collection.

Build the writer test program (see tests/send_to_blender_writer.cpp), unpack the
built extension into a folder named odv_tools, then run either

    blender --factory-startup -b --python-exit-code 1 --python tests/test_send_to_blender_import.py -- <parent of odv_tools> <output folder> <writer>
    python3 tests/test_send_to_blender_import.py -- <parent of odv_tools> <output folder> <writer>   (bpy module)

With a Blender application, set BLENDER_USER_RESOURCES to an empty folder of its
own (see #23). The writer writes two states of a small model of the project
"Családi ház" (accents and a space in the name) with surface names that have
spaces and accents; the note goes into a folder the test points the updater at.
It checks: the project is listed; with no project chosen and before anything
is sent, the update is refused with a message; the update imports the OBJ with
Archicad's coordinates unchanged (Z up), one object per surface named after
it, with Archicad's UVs and the MTL colour; the second state updates in place
(moved element, surface gone, new surface), keeping a Blender material, a
modifier and the pass index; a model moved next to the project file (a new
note) is followed without changing the scene's settings; the File source
still works with the same OBJ.
Not covered: the add-on itself in Archicad, the panel, a real Archicad model.
It never opens or saves a .blend. Exit code 1 if a check fails.
"""
import os
import shutil
import subprocess
import sys

import bpy

args = sys.argv[sys.argv.index("--") + 1:]
PKG_PARENT, OUT, WRITER = args[0], os.path.abspath(args[1]), os.path.abspath(args[2])
shutil.rmtree(OUT, ignore_errors=True)
os.makedirs(OUT)
NOTES = os.path.join(OUT, "handoff")
os.environ["ODV_ARCHICAD_HANDOFF"] = NOTES
sys.path.insert(0, PKG_PARENT)

bpy.ops.wm.read_factory_settings(use_empty=True)
import odv_tools  # noqa: E402
from odv_tools.archicad import fbx_model_update as fu  # noqa: E402
from odv_tools.archicad.fbx_model_update import archicad_link as link  # noqa: E402

odv_tools.register()

results = []


def check(name, cond, detail=""):
    results.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))


def send(version, folder=OUT):
    """What the add-on does on Send to Blender."""
    os.makedirs(os.path.join(folder, "handoff"), exist_ok=True)
    r = subprocess.run([WRITER, folder, version], capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stdout, r.stderr)
    if folder != OUT:     # the note always goes to the one notes folder
        for name in os.listdir(os.path.join(folder, "handoff")):
            shutil.copy(os.path.join(folder, "handoff", name), os.path.join(NOTES, name))
    return r.returncode == 0


scene = bpy.context.scene
scene.ac_target_collection = "MODEL"
PROJECT = "Családi ház"


def update():
    reports = []
    with bpy.context.temp_override(scene=scene, view_layer=scene.view_layers[0]):
        plan = fu.prepare(scene, lambda level, text: reports.append((level, text)))
        if plan is None:
            return None, reports
        result = fu.apply(plan, scene)
    return (plan, result), reports


def by_surface():
    col = bpy.data.collections.get("MODEL")
    return {o.get(fu.SURFACE_KEY): o for o in col.objects} if col else {}


def bounds(obj):
    xs = [v.co for v in obj.data.vertices]
    return (tuple(round(min(c[i] for c in xs), 4) for i in range(3)),
            tuple(round(max(c[i] for c in xs), 4) for i in range(3)))


# --- 1. before anything is sent ---------------------------------------------------
os.makedirs(NOTES, exist_ok=True)
scene.ac_source = 'ARCHICAD'
check("nothing sent: no projects listed", link.exports(refresh=True) == [])
problem = link.model_path(scene, refresh=True)[1]
check("no project chosen: refused with a message", "Choose" in problem, problem)
scene.ac_project = PROJECT
plan, reports = update()
check("nothing sent: update refused with a message",
      plan is None and reports and "Nothing sent" in reports[0][1], str(reports))
with bpy.context.temp_override(scene=scene):
    check("nothing sent: the button is greyed out", not bpy.ops.odv.ac_update_from_fbx.poll())

# --- 2. first send --------------------------------------------------------------------
check("writer v1", send("v1"))
found = link.exports(refresh=True)
check("sent: project listed by its name", [e["project"] for e in found] == [PROJECT], str([e["project"] for e in found]))
check("sent: describe", "3 elements" in link.describe(found[0]) and "temp folder" in link.describe(found[0]),
      link.describe(found[0]))
with bpy.context.temp_override(scene=scene):
    check("sent: the button is enabled", bpy.ops.odv.ac_update_from_fbx.poll())
plan, reports = update()
objs = by_surface()
check("update: one object per surface, named after it",
      sorted(objs) == ["Brick", "Paint - Sand Beige", "Üveg - víztiszta"]
      and all(o.name == s for s, o in objs.items()), str(sorted(objs)))
check("update: Archicad coordinates unchanged, Z up",
      bounds(objs["Üveg - víztiszta"]) == ((3.0, 0.0, 0.0), (4.0, 1.0, 1.0)), str(bounds(objs["Üveg - víztiszta"])))
paint = objs["Paint - Sand Beige"]
check("update: faces of two elements in one surface (5 + 6)", len(paint.data.polygons) == 11, len(paint.data.polygons))
check("update: Brick is the top of element 3", bounds(objs["Brick"]) == ((6.0, 0.0, 1.0), (7.0, 1.0, 1.0)),
      str(bounds(objs["Brick"])))
uv = paint.data.uv_layers.active
ok, n = uv is not None, 0
if ok:
    for poly in paint.data.polygons:
        if poly.normal.z > 0.9:       # Archicad's UVs on a top face: x and y in metres
            for li in poly.loop_indices:
                co = paint.data.vertices[paint.data.loops[li].vertex_index].co
                ok &= (uv.data[li].uv - co.xy).length < 1e-5
                n += 1
check("update: Archicad's UVs (metres) arrive", ok and n == 4, f"{uv.name if uv else 'no UV map'}, {n} corners")
mat = paint.data.materials[0]
check("update: material named after the surface, with the MTL colour",
      mat.name == "Paint - Sand Beige" and abs(mat.diffuse_color[0] - 0.9) < 0.02,
      f"{mat.name} {tuple(round(c, 3) for c in mat.diffuse_color)}")
check("update: no .001 materials, temp empty",
      not any(fu.DUP_SUFFIX.match(m.name) for m in bpy.data.materials)
      and len(bpy.data.collections[scene.ac_temp_collection].objects) == 0)

# Blender-side work that must survive
plaster = bpy.data.materials.new("Plaster (Blender)")
paint.data.materials[0] = plaster
paint.modifiers.new("Bevel", 'BEVEL')
paint.pass_index = 42

# --- 3. second send: moved element, gone surface, new surface ----------------------------
check("writer v2", send("v2"))
plan, reports = update()
objs = by_surface()
check("update 2: matched, new and missing",
      sorted(plan[0].matched) == ["Brick", "Paint - Sand Beige"] and sorted(plan[0].added) == ["Steel"]
      and sorted(plan[0].gone) == ["Üveg - víztiszta"], f"{plan[0].matched} {plan[0].added} {plan[0].gone}")
check("update 2: the same object, moved element in it",
      objs["Paint - Sand Beige"] is paint and bounds(paint) == ((0.0, 0.0, 0.0), (7.0, 1.0, 2.0)), str(bounds(paint)))
check("update 2: Blender material, modifier and pass index kept",
      paint.data.materials[0] == plaster and "Bevel" in paint.modifiers and paint.pass_index == 42)
check("update 2: gone surface emptied", len(objs["Üveg - víztiszta"].data.polygons) == 0)

# --- 4. sent next to the project file instead ------------------------------------------
kept = os.path.join(OUT, "project folder")
check("writer v1 elsewhere", send("v1", kept))
check("kept: the note now names the other file",
      link.model_path(scene, refresh=True)[0].startswith(kept), link.model_path(scene)[0])
plan, reports = update()
objs = by_surface()
check("kept: followed without touching the settings, back to v1",
      plan is not None and sorted(plan[0].added) == [] and len(objs["Üveg - víztiszta"].data.polygons) == 6
      and bounds(paint) == ((0.0, 0.0, 0.0), (7.0, 1.0, 1.0)), str(reports))

# --- 5. the File source with the same OBJ ------------------------------------------------
scene.ac_source = 'FILE'
scene.ac_fbx_path = os.path.join(OUT, "Családi ház.obj")      # still v2
plan, reports = update()
check("file source: the OBJ picked by hand works", plan is not None and len(objs["Üveg - víztiszta"].data.polygons) == 0
      and "Steel" in by_surface(), str(reports))

odv_tools.unregister()
check("unregister: properties removed", not hasattr(bpy.types.Scene, "ac_source"))
failed = [n for n, ok in results if not ok]
print(f"\n{len(results) - len(failed)} of {len(results)} checks passed")
sys.exit(1 if failed else 0)
