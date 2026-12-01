"""Headless test of the edge mask extra pass of Post-production output (#27).

Unpack the built extension into a folder named odv_tools, then run, with
BLENDER_USER_RESOURCES set to an empty folder of its own (see #23):

    blender --factory-startup -b --python-exit-code 1 --python tests/test_edge_mask.py -- <parent of odv_tools> <output folder>
    python3 tests/test_edge_mask.py -- <parent of odv_tools> <output folder>   (bpy module)

The output folder is emptied first. It builds a scene with two boxes and a
cut-out card (Mix Shader with a Transparent BSDF, factor from a checker),
assigns material IDs, sets up the output and renders small Cycles images on the
CPU with a fixed seed. It checks: ticking *Edge mask* and *Set up* adds the
`odv_edge` AOV (Value) and the tagged nodes to every material, with the alpha
comparison in the cut-out, and links the AOV to the `odv_aids` File Output
node; *Set up* twice adds nothing; the beauty is pixel-identical without the
nodes, with them and after removing them; the PSD gets a hidden Multiply layer
`edge`, stretched and inverted (white on a flat face and the background, darker
along an edge); *Custom AOVs* does not deliver the edge AOV a second time;
the status line asks for *Set up* when a material lacks the nodes or the width
changed; *Assign material IDs* leaves the edge nodes alone; unticking removes
the AOV, the node and the nodes, but keeps the nodes while another scene has
the edge mask ticked; on EEVEE (whose materials ignore the Bevel node) a ticked
edge mask is skipped with a note and its nodes are removed (#36).
Not covered: the interactive Blender, the PSD opened in an image editor, a real
project.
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
from odv_tools.blender.post_output import edge  # noqa: E402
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
scene.name = "edge"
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
s.edge_radius = 0.1


def render(name):
    r.filepath = os.path.join(OUT, "render", name)
    bpy.ops.render.render(write_still=True)
    return os.path.join(OUT, "render", name)


def beauty(stem):
    px, _ = po.read_image(stem + ".png")
    return px.astype(np.int64)


def tagged(mat):
    return len(edge.our_nodes(mat.node_tree))


# --- 1. without the edge mask -------------------------------------------------
r.filepath = os.path.join(OUT, "render", "shot")
check(bpy.ops.odv.post_setup() == {'FINISHED'}, "Set up output without the edge mask")
plain = beauty(render("plain"))

# --- 2. tick it ---------------------------------------------------------------
s.pass_edge = True
check(bpy.ops.odv.post_setup() == {'FINISHED'}, "Set up output with the edge mask")
vl = scene.view_layers[0]
aov = vl.aovs.get(edge.AOV_NAME)
check(aov is not None and aov.type == 'VALUE', "odv_edge AOV on the view layer, Value")
mats = (wall_mat, brick_mat, card_mat)
check(all(tagged(m) for m in mats), "edge nodes in every material")
check(any(n.name == "odv_edge alpha >= threshold" for n in card_mat.node_tree.nodes)
      and not any(n.name == "odv_edge alpha >= threshold" for n in wall_mat.node_tree.nodes),
      "alpha comparison in the cut-out only")
g = scene.compositing_node_group
aids = g.nodes.get(po.AIDS_NODE)
items = [i.name for i in aids.file_output_items] if aids else []
check(items == ["edge"], f"odv_aids node with the edge item {items}")
link = aids.inputs["edge"].links[0] if aids and aids.inputs["edge"].is_linked else None
check(link is not None and link.from_socket.name == edge.AOV_NAME, "edge item fed by the odv_edge AOV")
check(aids is not None and aids.format.view_settings.view_transform == 'Raw', "odv_aids: Raw view")
counts = [tagged(m) for m in mats]
bpy.ops.odv.post_setup()
check([tagged(m) for m in mats] == counts and len([a for a in vl.aovs if a.name == edge.AOV_NAME]) == 1,
      "Set up twice: no second set of nodes, one AOV")
check(po.status_lines(scene, vl)[-1] == (True, "Extra passes: 1"), str(po.status_lines(scene, vl)[-1]))

stem = render("withedge")
with_nodes = beauty(stem)
d = int(np.abs(with_nodes - plain).max())
check(d == 0, f"beauty pixel-identical with the edge nodes (max difference {d})")
recs, layers = read_psd(stem + ".psd")
check(("edge", False, "mul ") in recs, f"PSD: hidden Multiply layer edge {recs}")
check([n for n, _, _ in recs][:3] == ["beauty", "edge", "matid"], f"layer order, bottom first {[n for n, _, _ in recs]}")
e = layers["edge"][..., 0]
check(int(e.min()) == 0 and int(e.max()) == 65535, f"edge stretched to the full range ({e.min()}-{e.max()})")


def pixel(p):
    """(row, column) in the image of a world point; rows from the top."""
    c = world_to_camera_view(scene, cam, Vector(p))
    return int((1 - c.y) * r.resolution_y), int(c.x * r.resolution_x)


face = pixel((-0.2, -0.1, 0.75))           # middle of the wall's front, away from edges
edge_px = pixel((0.4, -1.2, 0.08))         # just below the brick's top front edge
bg = pixel((1.75, -0.1, 0.75))             # beside the wall: background
fv = int(e[face])
ev = int(e[edge_px[0] - 1:edge_px[0] + 2, edge_px[1] - 1:edge_px[1] + 2].min())
check(fv > 60000, f"flat face white ({fv})")
check(int(e[bg]) == 65535, f"background white ({int(e[bg])})")
check(ev < fv - 15000, f"edge darker than the face ({ev} vs {fv})")
check(os.path.exists(stem + "_edge.png"), "separate file <beauty>_edge.png kept")

# --- 3. Custom AOVs does not deliver it twice ------------------------------------
s.pass_aovs = True
roles = po.pass_roles(vl, s)
check("aov_" + edge.AOV_NAME not in roles[po.NODE_NAME] and "edge" in roles[po.AIDS_NODE],
      f"Custom AOVs leaves the edge AOV to the edge mask {roles}")
s.pass_aovs = False

# --- 4. status: new material, other width ------------------------------------------
extra = bpy.data.materials.new("Later")
extra.use_nodes = True
line = po.status_lines(scene, vl)[-1]
check(not line[0] and "Later" in line[1], f"status asks for Set up for a new material: {line[1]}")
bpy.ops.odv.post_setup()
check(tagged(extra) > 0 and po.status_lines(scene, vl)[-1][0], "Set up gives it the nodes")
s.edge_radius = 0.05
line = po.status_lines(scene, vl)[-1]
check(not line[0] and "another width" in line[1], f"status asks for Set up after a width change: {line[1]}")
bpy.ops.odv.post_setup()
bevel = next(n for n in wall_mat.node_tree.nodes if n.name == "odv_edge bevel")
check(abs(bevel.inputs["Radius"].default_value - 0.05) < 1e-7 and po.status_lines(scene, vl)[-1][0],
      "Set up applies the new width")

# --- 5. Assign material IDs leaves the edge nodes -------------------------------------
before = [tagged(m) for m in mats]
bpy.ops.odv.matid_assign()
check([tagged(m) for m in mats] == before, "Assign material IDs keeps the edge nodes")

# --- 6. untick: kept while another scene has it, then removed ---------------------------
other = bpy.data.scenes.new("other")
other.odv_post.pass_edge = True
s.pass_edge = False
bpy.ops.odv.post_setup()
check(vl.aovs.get(edge.AOV_NAME) is None, "unticked: AOV removed from this view layer")
check(g.nodes.get(po.AIDS_NODE) is None, "unticked: odv_aids node removed (no other grey aid)")
check(all(tagged(m) for m in mats), "nodes kept while another scene has the edge mask ticked")
other.odv_post.pass_edge = False
bpy.ops.odv.post_setup()
check(not any(tagged(m) for m in bpy.data.materials), "nodes removed once no scene has it ticked")
check(not any(n.name.startswith("odv_edge") for m in bpy.data.materials for n in m.node_tree.nodes),
      "no edge node left behind")
after = beauty(render("removed"))
d = int(np.abs(after - plain).max())
check(d == 0, f"beauty pixel-identical after removing the nodes (max difference {d})")

# --- 7. EEVEE: skipped, nodes removed ---------------------------------------------
s.pass_edge = True
bpy.ops.odv.post_setup()
check(all(tagged(m) for m in mats), "Cycles again: nodes back")
r.engine = 'BLENDER_EEVEE'
check("edge" in po.unsupported(scene) and "edge" not in po.pass_roles(vl, s)[po.AIDS_NODE],
      "EEVEE: edge mask unsupported, no edge item")
level, message = po.setup(scene, vl)
check("Skipped on EEVEE: edge mask" in message, f"EEVEE: set-up says it skipped the edge mask: {message}")
check(not any(tagged(m) for m in bpy.data.materials) and vl.aovs.get(edge.AOV_NAME) is None,
      "EEVEE: nodes and AOV removed")
r.engine = 'CYCLES'

odv_tools.unregister()
print(f"\n{'all checks passed' if not FAILED else str(len(FAILED)) + ' failed'}")
sys.exit(1 if FAILED else 0)
