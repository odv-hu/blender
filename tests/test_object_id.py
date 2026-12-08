"""Headless test of the object ID extra pass of Post-production output (#28).

Unpack the built extension into a folder named odv_tools, then run, with
BLENDER_USER_RESOURCES set to an empty folder of its own (see #23):

    blender --factory-startup -b --python-exit-code 1 --python tests/test_object_id.py -- <parent of odv_tools> <output folder>
    python3 tests/test_object_id.py -- <parent of odv_tools> <output folder>   (bpy module)

The output folder is emptied first. It builds a scene with a wall, a second
object with the wall's material, a brick and a cut-out card (Mix Shader with a
Transparent BSDF, factor from a checker), assigns material IDs, sets up the
output and renders small Cycles images on the CPU with a fixed seed. It checks:
ticking *Object ID* and *Set up* gives every object a colour (stored on the
object, kept apart by at least the material ID's distance, kept over repeated
set-ups), the scene-linear copy the shader reads, the `odv_objid` AOV (Colour),
the tagged nodes in every material with the alpha comparison in the cut-out
only, and the `objid` item on the material ID's File Output node (Standard
view); the beauty is pixel-identical without the nodes, with them and after
removing them; the PSD gets a hidden Normal layer `objid` whose pixels are
the objects' exact colours (two objects with one material apart, the cut-out's
holes showing what is behind it); a copied object gets a colour of its own; a
new object and a hand-edited colour are named in the status line and fixed by
*Set up*; *Re-roll*; *Custom AOVs* does not deliver the object ID AOV a second
time; *Assign material IDs* and the edge mask leave the object ID nodes alone
and the other way round; unticking removes the AOV and the nodes (kept while
another scene has it ticked) and keeps the colours; on EEVEE the pass is set up
the same way and the render gives the colours.
Not covered: the interactive Blender, the PSD opened in an image editor, a real
project, instanced collections.
It never opens or saves a .blend. Exit code 1 if a check fails.
"""
import os
import shutil
import struct
import sys
import zlib

import bpy
import numpy as np

args = sys.argv[sys.argv.index("--") + 1:]
PKG_PARENT, OUT = args[0], os.path.abspath(args[1])
shutil.rmtree(OUT, ignore_errors=True)
os.makedirs(OUT, exist_ok=True)
sys.path.insert(0, PKG_PARENT)

bpy.ops.wm.read_factory_settings(use_empty=True)
import odv_tools  # noqa: E402
from odv_tools.blender import post_output as po  # noqa: E402
from odv_tools.blender.post_output import edge, objid  # noqa: E402
from odv_tools.blender import material_id as mid  # noqa: E402
from bpy_extras.object_utils import world_to_camera_view  # noqa: E402
from mathutils import Vector  # noqa: E402

FAILED = []


def check(ok, text):
    print(("PASS " if ok else "FAIL ") + text)
    if not ok:
        FAILED.append(text)


def read_psd(path):
    """Layer records [(name, visible, blend)] and pixels {name: (H, W, 4) uint16}."""
    with open(path, "rb") as f:
        _, _, nch, h, w, _, _ = struct.unpack(">4sH6xHIIHH", f.read(26))
        f.seek(struct.unpack(">I", f.read(4))[0], 1)
        f.seek(struct.unpack(">I", f.read(4))[0], 1)
        f.read(4)
        f.read(4)
        count = abs(struct.unpack(">h", f.read(2))[0])
        recs = []
        for _ in range(count):
            f.read(16)
            n = struct.unpack(">H", f.read(2))[0]
            chans = [struct.unpack(">hI", f.read(6)) for _ in range(n)]
            _sig, blend, _op, _clip, flags, _ = struct.unpack(">4s4sBBBB", f.read(12))
            extra = f.read(struct.unpack(">I", f.read(4))[0])
            pos = 4 + struct.unpack(">I", extra[:4])[0]
            pos += 4 + struct.unpack(">I", extra[pos:pos + 4])[0]
            name = extra[pos + 1:pos + 1 + extra[pos]].decode()
            recs.append((name, not (flags & 2), blend.decode(), chans))
        layers = {}
        for name, _vis, _blend, chans in recs:
            px = np.zeros((h, w, 4), np.uint16)
            for cid, length in chans:
                comp = struct.unpack(">H", f.read(2))[0]
                data = f.read(length - 2)
                if comp in (2, 3):
                    data = zlib.decompress(data)
                plane = np.frombuffer(data, ">u2").reshape(h, w).astype(np.uint16)
                if comp == 3:
                    plane = np.cumsum(plane, axis=1, dtype=np.uint16)
                px[..., 3 if cid == -1 else cid] = plane
            layers[name] = px
    return [(n, v, b) for n, v, b, _ in recs], layers


# --- scene ------------------------------------------------------------------

scene = bpy.context.scene
scene.name = "objid"
r = scene.render
r.engine = 'CYCLES'
scene.cycles.device = 'CPU'
scene.cycles.samples = 16
scene.cycles.seed = 1
r.threads_mode = 'FIXED'
r.threads = 4
r.resolution_x, r.resolution_y, r.resolution_percentage = 320, 180, 100
r.film_transparent = True
world = bpy.data.worlds.new("w")
world.use_nodes = True
world.node_tree.nodes["Background"].inputs[1].default_value = 1.0
scene.world = world


def box(name, loc, size, colour):
    import bmesh
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=size, verts=bm.verts)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    ob.location = loc
    scene.collection.objects.link(ob)
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = colour
    me.materials.append(mat)
    return ob, mat


wall, wall_mat = box("Wall", (0, 0, 0), (3, 0.2, 2), (0.8, 0.8, 0.8, 1))
brick, brick_mat = box("Brick", (0.4, -0.8, -0.3), (0.8, 0.8, 0.8), (0.6, 0.2, 0.1, 1))
wall2, _ = box("Wall2", (0, -0.4, 0.8), (0.6, 0.2, 0.3), (0.8, 0.8, 0.8, 1))
wall2.data.materials[0] = wall_mat          # same material as Wall, another object
card, card_mat = box("Card", (-1.0, -1.2, 0.2), (0.6, 0.01, 0.6), (0.2, 0.6, 0.2, 1))
nt = card_mat.node_tree
mix = nt.nodes.new("ShaderNodeMixShader")
transparent = nt.nodes.new("ShaderNodeBsdfTransparent")
checker = nt.nodes.new("ShaderNodeTexChecker")
checker.inputs["Scale"].default_value = 3.0
out = nt.nodes["Material Output"]
nt.links.new(checker.outputs["Fac"], mix.inputs[0])
nt.links.new(transparent.outputs[0], mix.inputs[1])
nt.links.new(nt.nodes["Principled BSDF"].outputs[0], mix.inputs[2])
nt.links.new(mix.outputs[0], out.inputs["Surface"])

cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam"))
cam.location, cam.rotation_euler = (0, -6, 0.5), (1.5, 0, 0)
scene.collection.objects.link(cam)
scene.camera = cam

odv_tools.register()
check(bpy.ops.odv.matid_assign() == {'FINISHED'}, "Assign material IDs")
s = scene.odv_post
vl = scene.view_layers[0]


def render(name):
    r.filepath = os.path.join(OUT, "render", name)
    bpy.ops.render.render(write_still=True)
    return os.path.join(OUT, "render", name)


def beauty(stem):
    px, _ = po.read_image(stem + ".png")
    return px.astype(np.int64)


def tagged(mat):
    return len(objid.our_nodes(mat.node_tree))


def pixel(p):
    """(row, column) in the image of a world point; rows from the top."""
    c = world_to_camera_view(scene, cam, Vector(p))
    return int((1 - c.y) * r.resolution_y), int(c.x * r.resolution_x)


def c16(colour):
    return [round(x * 65535) for x in colour]


mats = (wall_mat, brick_mat, card_mat)
objs = (wall, wall2, brick, card)

# --- 1. without the object ID ----------------------------------------------------
r.filepath = os.path.join(OUT, "render", "shot")
check(bpy.ops.odv.post_setup() == {'FINISHED'}, "Set up output without the object ID")
plain = beauty(render("plain"))
check(not any(objid.PROP in o for o in objs), "no object colours before the pass is ticked")

# --- 2. tick it --------------------------------------------------------------------
s.pass_objid = True
check(bpy.ops.odv.post_setup() == {'FINISHED'}, "Set up output with the object ID")
cols = {o.name: objid.stored_colour(o) for o in objs}
check(all(c is not None for c in cols.values()), f"every object has a colour {cols}")
d = min(mid.colour_distance(cols[a], cols[b]) for a in cols for b in cols if a < b)
check(d >= mid.MIN_DISTANCE, f"colours kept apart (closest delta E {d:.1f})")
check(all(all(abs(a - b) < 1e-6 for a, b in zip(o[objid.LINEAR_PROP], objid.linear(cols[o.name]))) for o in objs),
      "scene-linear copy for the shader")
check(cam.get(objid.PROP) is None, "the camera gets no colour")
aov = vl.aovs.get(objid.AOV_NAME)
check(aov is not None and aov.type == 'COLOR', "odv_objid AOV on the view layer, Colour")
check(all(tagged(m) for m in mats), "object ID nodes in every material")
check(any(n.name == "odv_objid alpha >= threshold" for n in card_mat.node_tree.nodes)
      and not any(n.name == "odv_objid alpha >= threshold" for n in wall_mat.node_tree.nodes),
      "alpha comparison in the cut-out only")
attr = next(n for n in wall_mat.node_tree.nodes if n.name == "odv_objid colour")
check(attr.attribute_type == 'OBJECT' and attr.attribute_name == objid.LINEAR_PROP, "Attribute node reads the object")
g = scene.compositing_node_group
fo = g.nodes.get(po.NODE_NAME)
items = [i.name for i in fo.file_output_items]
check(items == ["matid", "objid"], f"material ID node carries the objid item {items}")
link = fo.inputs["objid"].links[0] if fo.inputs["objid"].is_linked else None
check(link is not None and link.from_socket.name == objid.AOV_NAME, "objid item fed by the odv_objid AOV")
check(fo.format.view_settings.view_transform == 'Standard', "written with the Standard view")
counts = [tagged(m) for m in mats]
bpy.ops.odv.post_setup()
check([tagged(m) for m in mats] == counts and {o.name: objid.stored_colour(o) for o in objs} == cols
      and len([a for a in vl.aovs if a.name == objid.AOV_NAME]) == 1,
      "Set up twice: same colours, no second set of nodes, one AOV")
check(po.status_lines(scene, vl)[-1] == (True, "Extra passes: 1"), str(po.status_lines(scene, vl)[-1]))

stem = render("withid")
with_nodes = beauty(stem)
diff = int(np.abs(with_nodes - plain).max())
check(diff == 0, f"beauty pixel-identical with the object ID nodes (max difference {diff})")
recs, layers = read_psd(stem + ".psd")
check(("objid", False, "norm") in recs, f"PSD: hidden Normal layer objid {recs}")
names = [n for n, _, _ in recs]
check(names.index("objid") < names.index("matid"), f"objid below matid {names}")
oid = layers["objid"][..., :3].astype(np.int64)
for name, p in (("Wall", (1.2, -0.1, -0.6)), ("Wall2", (0.0, -0.51, 0.8)), ("Brick", (0.4, -1.2, -0.3))):
    row, col = pixel(p)
    got = oid[row, col].tolist()
    check(got == c16(cols[name]), f"{name}: exact colour in the objid layer {got} vs {c16(cols[name])}")
check(c16(cols["Wall"]) != c16(cols["Wall2"]), "two objects with one material: two colours")
known = [c16(c) for c in cols.values()]
fg = layers["beauty"][..., 3] > 0
exact = np.zeros(fg.shape, bool)
for k in known:
    exact |= np.all(oid == np.array(k), -1)
share = float(exact[fg].mean())
check(share > 0.8, f"{share:.1%} of the covered pixels are exactly one object colour")
card_px = [tuple(oid[pixel((x, -1.21, z))].tolist()) for x in np.linspace(-1.25, -0.75, 9)
           for z in np.linspace(-0.05, 0.45, 9)]
check(tuple(c16(cols["Card"])) in card_px and tuple(c16(cols["Wall"])) in card_px,
      "through the cut-out card: its own colour and the wall's in the holes")
check(os.path.exists(stem + "_objid.png"), "separate file <beauty>_objid.png kept")

# --- 3. a copy, a new object, a hand-edited colour, re-roll -------------------------
copy = brick.copy()
copy.data = brick.data.copy()
copy.location.x += 1.5
scene.collection.objects.link(copy)
check(objid.stored_colour(copy) == cols["Brick"], "a copy carries its original's colour property")
new = bpy.data.objects.new("Later", bpy.data.meshes.new("Later"))
scene.collection.objects.link(new)
line = po.status_lines(scene, vl)[-1]
check(not line[0] and "without an object ID colour" in line[1] and "Later" in line[1], f"status names the new object: {line[1]}")
bpy.ops.odv.post_setup()
check(objid.stored_colour(brick) == cols["Brick"] and objid.stored_colour(copy) not in (None, cols["Brick"]),
      "Set up: the original keeps its colour, the copy gets its own")
check(objid.stored_colour(new) is not None and po.status_lines(scene, vl)[-1][0], "Set up gives the new object a colour")
wall[objid.PROP] = [1.0, 0.0, 0.0]
line = po.status_lines(scene, vl)[-1]
check(not line[0] and "colour changed" in line[1] and "Wall" in line[1], f"status after a hand-edited colour: {line[1]}")
bpy.ops.odv.post_setup()
check(objid.stored_colour(wall) == (1.0, 0.0, 0.0)
      and all(abs(a - b) < 1e-6 for a, b in zip(wall[objid.LINEAR_PROP], (1.0, 0.0, 0.0))),
      "Set up keeps the hand-set colour and updates the shader's copy")
with bpy.context.temp_override(object=brick, active_object=brick):
    rr = bpy.ops.odv.objid_reroll()
others = [objid.stored_colour(o) for o in scene.objects if o is not brick and objid.stored_colour(o)]
check(rr == {'FINISHED'} and objid.stored_colour(brick) != cols["Brick"]
      and min(mid.colour_distance(objid.stored_colour(brick), c) for c in others) >= mid.MIN_DISTANCE,
      "Re-roll gives the active object a new, distinct colour")

# --- 4. other features leave each other alone ---------------------------------------
s.pass_aovs = True
roles = po.pass_roles(vl, s)
check("aov_" + objid.AOV_NAME not in roles[po.NODE_NAME] and "objid" in roles[po.NODE_NAME],
      f"Custom AOVs leaves the object ID AOV to the object ID {roles}")
s.pass_aovs = False
before = [tagged(m) for m in mats]
bpy.ops.odv.matid_assign()
check([tagged(m) for m in mats] == before, "Assign material IDs keeps the object ID nodes")
s.pass_edge = True
bpy.ops.odv.post_setup()
check(all(tagged(m) for m in mats) and all(edge.our_nodes(m.node_tree) for m in mats),
      "edge mask and object ID nodes side by side")
s.pass_objid = False
other = bpy.data.scenes.new("other")
other.odv_post.pass_objid = True
bpy.ops.odv.post_setup()
check(vl.aovs.get(objid.AOV_NAME) is None and "objid" not in [i.name for i in fo.file_output_items],
      "unticked: AOV and item removed")
check(all(tagged(m) for m in mats), "nodes kept while another scene has the object ID ticked")
other.odv_post.pass_objid = False
bpy.ops.odv.post_setup()
check(not any(tagged(m) for m in bpy.data.materials) and all(edge.our_nodes(m.node_tree) for m in mats),
      "object ID nodes removed once no scene has it ticked; edge nodes kept")
check(all(objid.stored_colour(o) is not None for o in objs), "the colours stay on the objects")
s.pass_edge = False
bpy.ops.odv.post_setup()
for o in (copy, new):                       # back to the scene of the first render
    bpy.data.objects.remove(o, do_unlink=True)
after = beauty(render("removed"))
diff = int(np.abs(after - plain).max())
check(diff == 0, f"beauty pixel-identical after removing the nodes (max difference {diff})")

# --- 5. EEVEE --------------------------------------------------------------------------
s.pass_objid = True
r.engine = 'BLENDER_EEVEE'
check("objid" not in po.unsupported(scene) and "objid" in po.pass_roles(vl, s)[po.NODE_NAME],
      "EEVEE: object ID supported")
level, message = po.setup(scene, vl)
check(level == 'INFO' and all(tagged(m) for m in mats), f"EEVEE: set up with the nodes: {message}")
scene.eevee.taa_render_samples = 4
stem = render("eevee")
recs, layers = read_psd(stem + ".psd")
oid = layers["objid"][..., :3].astype(np.int64) if "objid" in layers else None
row, col = pixel((0.0, -0.51, 0.8))
got = oid[row, col].tolist() if oid is not None else None
want = c16(objid.stored_colour(wall2))
# EEVEE dithers its passes by a few 1/65535 (the material ID's probe found the same); 16 is
# far below one 8-bit step (257)
check(got is not None and max(abs(a - b) for a, b in zip(got, want)) <= 16,
      f"EEVEE: Wall2's colour in the objid layer within 16/65535: {got} vs {want}")
r.engine = 'CYCLES'

odv_tools.unregister()
print(f"\n{'all checks passed' if not FAILED else str(len(FAILED)) + ' failed'}")
sys.exit(1 if FAILED else 0)
