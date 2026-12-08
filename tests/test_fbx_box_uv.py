"""Headless test of world box-projected UVs in the Archicad FBX Updater (#1),
on synthetic FBX files.

Unpack the built extension into a folder named odv_tools, then run either

    blender --factory-startup -b --python-exit-code 1 --python tests/test_fbx_box_uv.py -- <parent of odv_tools> <output folder>
    python3 tests/test_fbx_box_uv.py -- <parent of odv_tools> <output folder>   (bpy module)

With a Blender application, set BLENDER_USER_RESOURCES to an empty folder of its
own (see #23). It exports FBX files of cube "elements" (one with a UV map of its
own) and updates a target collection from them. It checks: *Add world box UVs*
puts the modifier first in each object's stack with the node group tagged; the
evaluated UVs of every face corner equal the box projection of its coordinates
(axis of the face normal, one unit per metre, u to the right and v up seen from
outside), written into the mesh's own UV map or `UVMap`, which is the render UV
map; the UVs at the same places are unchanged after an update, also with an
element moved; an offset change (*Move model* or the next update) keeps the UVs
on the Archicad coordinates; new objects get the modifier only with *For new
objects* on; *Remove* takes the modifiers and the unused node group away.
Not covered: a render with a texture, the panel, a real Archicad FBX.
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


def cube(name, loc, mat_name, coll, uv=False):
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    if uv:
        bm.loops.layers.uv.new("UVMap")
    bmesh.ops.create_cube(bm, size=1.0, calc_uvs=uv)
    bmesh.ops.translate(bm, verts=bm.verts, vec=(loc[0] + 0.5, loc[1] + 0.5, loc[2] + 0.5))
    bm.to_mesh(me)
    bm.free()
    me.materials.append(material(mat_name))
    obj = bpy.data.objects.new(name, me)
    coll.objects.link(obj)
    return obj


def export_fbx(tag, elements):
    src = bpy.data.scenes.new("FBXSRC")
    for name, loc, surface, *uv in elements:
        cube(f"{tag}_{name}", loc, surface, src.collection, uv=bool(uv))
    path = os.path.join(OUT, f"{tag}.fbx")
    with bpy.context.temp_override(scene=src, view_layer=src.view_layers[0]):
        bpy.ops.export_scene.fbx(filepath=path, use_selection=False, object_types={'MESH'})
    for obj in list(src.collection.objects):
        me = obj.data
        bpy.data.objects.remove(obj, do_unlink=True)
        bpy.data.meshes.remove(me)
    bpy.data.scenes.remove(src)
    return path


V1 = export_fbx("v1", [("wall", (0, 0, 0), "Paint"), ("win", (3, 1, 2), "Glass")])
V2 = export_fbx("v2", [("wall", (0, 0, 0), "Paint"), ("wall2", (0, 4, 0), "Paint"), ("win", (3, 1, 2), "Glass"),
                       ("deck", (8, 0, 0), "Wood", True)])

scene = bpy.context.scene
scene.ac_target_collection = "MODEL"
from odv_tools.archicad.fbx_model_update import box_uv  # noqa: E402


def ctx():
    return bpy.context.temp_override(scene=scene, view_layer=scene.view_layers[0])


def update(path):
    scene.ac_fbx_path = path
    with ctx():
        return bpy.ops.odv.ac_update_from_fbx()


def obj(surface):
    return next(o for o in bpy.data.collections["MODEL"].objects if o.get(fu.SURFACE_KEY) == surface)


def expected(co, n, origin):
    x, y, z = (co[i] - origin[i] for i in range(3))
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    sgn = lambda v: (v > 0) - (v < 0)  # noqa: E731
    if az >= ax - 1e-6 and az >= ay - 1e-6:
        return (x, y * sgn(n.z))
    if ax >= ay - 1e-6:
        return (y * sgn(n.x), z)
    return (-x * sgn(n.y), z)


def evaluated_uvs(o, name="UVMap"):
    """{(corner position, face normal) rounded: uv} of the evaluated mesh, and the
    render UV map's name."""
    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    ev = o.evaluated_get(dg)
    me = ev.to_mesh()
    layer = me.uv_layers.get(name)
    render = next((u.name for u in me.uv_layers if u.active_render), None)
    out = {}
    if layer is not None:
        for poly in me.polygons:
            for li in poly.loop_indices:
                co = me.vertices[me.loops[li].vertex_index].co
                key = (tuple(round(c, 4) for c in co), tuple(round(c, 3) for c in poly.normal))
                out[key] = tuple(layer.data[li].uv)
    ev.to_mesh_clear()
    return out, render


def worst_box_error(o, origin, name="UVMap"):
    uvs, _render = evaluated_uvs(o, name)
    if not uvs:
        return float("inf")
    from mathutils import Vector as V
    return max(max(abs(a - b) for a, b in zip(uv, expected(V(k[0]), V(k[1]), origin))) for k, uv in uvs.items())


# --- 1. add to all ----------------------------------------------------------------
update(V1)
check("no box UV modifier by default", not any(box_uv.modifiers(o) for o in bpy.data.collections["MODEL"].objects))
obj("Paint").modifiers.new("Bevel", 'BEVEL').width = 0.0
with ctx():
    r = bpy.ops.odv.ac_box_uv_add()
mods = [m.name for m in obj("Paint").modifiers]
check("Add world box UVs ran, modifier first in the stack",
      r == {'FINISHED'} and mods[0] == box_uv.MODIFIER_NAME and "Bevel" in mods, str(mods))
ng = box_uv.node_group(create=False)
check("node group tagged with its version", ng is not None and ng.get(box_uv.GROUP_TAG) == box_uv.GROUP_VERSION)
with ctx():
    bpy.ops.odv.ac_box_uv_add()
check("adding again adds no second modifier", len(box_uv.modifiers(obj("Paint"))) == 1)
for s in ("Paint", "Glass"):
    e = worst_box_error(obj(s), (0, 0, 0))
    check(f"{s}: evaluated UVs are the world box projection", e < 1e-5, f"max error {e:.2e}")
uvs_paint, render = evaluated_uvs(obj("Paint"))
check("written into UVMap, the render UV map (the FBX brought none)", render == "UVMap", str(render))
sample = {k: v for k, v in uvs_paint.items() if k[1] == (0.0, -1.0, 0.0)}
check("-Y face: u runs along +x, v along +z", sample and all(abs(v[0] - k[0][0]) < 1e-5 and abs(v[1] - k[0][2]) < 1e-5
                                                            for k, v in sample.items()), str(list(sample.items())[:2]))
uvs_glass_before, _ = evaluated_uvs(obj("Glass"))

# --- 2. over an update -------------------------------------------------------------
scene.ac_box_uv_new = False
update(V2)
check("modifier kept over the update", len(box_uv.modifiers(obj("Paint"))) == 1 and len(box_uv.modifiers(obj("Glass"))) == 1)
uvs_glass_after, _ = evaluated_uvs(obj("Glass"))
check("Glass: the same UVs at the same places after the update",
      uvs_glass_after.keys() == uvs_glass_before.keys()
      and max(max(abs(a - b) for a, b in zip(uvs_glass_after[k], uvs_glass_before[k])) for k in uvs_glass_before) < 1e-6)
e = worst_box_error(obj("Paint"), (0, 0, 0))
check("Paint with a second element: box projection there too", e < 1e-5, f"max error {e:.2e}")
check("new object without the modifier while For new objects is off", not box_uv.modifiers(obj("Wood")))

# --- 3. offset: Move model and the next update ------------------------------------
model = bpy.data.collections["MODEL"]
model.odv_offset = (100.0, -20.0, 5.0)
with ctx():
    bpy.ops.odv.ac_apply_offset()
m = box_uv.modifiers(obj("Glass"))[0]
check("Move model: the modifier's origin follows the offset",
      all(abs(a - b) < 1e-6 for a, b in zip(box_uv.origin_of(m), (100.0, -20.0, 5.0))), str(box_uv.origin_of(m)))
uvs_moved, _ = evaluated_uvs(obj("Glass"))
shifted = {(tuple(round(c - o, 4) for c, o in zip(k[0], (100.0, -20.0, 5.0))), k[1]): v for k, v in uvs_moved.items()}
check("Move model: the UVs stay on the Archicad coordinates",
      shifted.keys() == uvs_glass_before.keys()
      and max(max(abs(a - b) for a, b in zip(shifted[k], uvs_glass_before[k])) for k in uvs_glass_before) < 1e-4)
model.odv_offset = (50.0, 0.0, 0.0)
update(V2)
check("next update with a changed offset: origin follows",
      all(abs(a - b) < 1e-6 for a, b in zip(box_uv.origin_of(box_uv.modifiers(obj("Glass"))[0]), (50.0, 0.0, 0.0))))
e = worst_box_error(obj("Glass"), (50.0, 0.0, 0.0))
check("next update: box projection of the Archicad coordinates", e < 1e-4, f"max error {e:.2e}")

# --- 4. new objects with the option on; a mesh with a UV map of its own -----------
for o in list(model.objects):
    if o.get(fu.SURFACE_KEY) == "Wood":
        me = o.data
        bpy.data.objects.remove(o, do_unlink=True)
        bpy.data.meshes.remove(me)
scene.ac_box_uv_new = True
update(V2)
wood = obj("Wood")
m = box_uv.modifiers(wood)
check("new object gets the modifier with For new objects on, origin at the offset",
      len(m) == 1 and all(abs(a - b) < 1e-6 for a, b in zip(box_uv.origin_of(m[0]), (50.0, 0.0, 0.0))))
uv_names = [u.name for u in wood.data.uv_layers]
check("the FBX's own UV map is the one written", m and box_uv.uv_name_of(m[0]) == (uv_names[0] if uv_names else "UVMap"),
      f"{uv_names} -> {box_uv.uv_name_of(m[0]) if m else None}")
e = worst_box_error(wood, (50.0, 0.0, 0.0), box_uv.uv_name_of(m[0]))
check("its UVs replaced by the box projection", e < 1e-4, f"max error {e:.2e}")

# --- 5. remove ---------------------------------------------------------------------
with ctx():
    r = bpy.ops.odv.ac_box_uv_remove()
check("Remove: no modifier left, Bevel kept",
      r == {'FINISHED'} and not any(box_uv.modifiers(o) for o in model.objects)
      and [mm.name for mm in obj("Paint").modifiers] == ["Bevel"])
check("Remove: unused node group removed", box_uv.node_group(create=False) is None)

odv_tools.unregister()
failed = [n for n, ok in results if not ok]
print(f"\n{len(results) - len(failed)} of {len(results)} checks passed")
sys.exit(1 if failed else 0)
