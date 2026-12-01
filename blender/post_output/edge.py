"""Edge mask (#27): an AOV written by a few tagged nodes in every material.

A Bevel node rounds the shading normal within a radius of every edge; where it
differs from the plain normal, the surface is near an edge or a corner. The
AOV `odv_edge` gets 1 - (bevel normal . normal): 0 on flat areas, larger at
edges. Like the material ID, it is written only where the surface is opaque
enough to stop the ray (alpha >= the view layer's Alpha Threshold), so a
cut-out does not add its edges to the surface behind it. The surface shader is
not touched.

The Bevel node only works in Cycles; in EEVEE the mask stays flat.
"""

import bpy

from ..material_id import EPS, active_output, alpha_of, editable, socket

AOV_NAME = "odv_edge"
TAG = "odv_edge"              # on our nodes in the materials
BEVEL_SAMPLES = 8


def materials():
    """Materials that can carry the nodes: editable, with a node tree, not Grease Pencil."""
    return [m for m in bpy.data.materials if not m.is_grease_pencil and editable(m)]


def our_nodes(nt):
    return [n for n in nt.nodes if n.get(TAG)]


def has_nodes(mat, radius=None):
    """True if the material has the edge nodes (with this radius, if given)."""
    if mat.node_tree is None:
        return False
    nodes = our_nodes(mat.node_tree)
    if not nodes:
        return False
    if radius is None:
        return True
    bevel = next((n for n in nodes if n.bl_idname == "ShaderNodeBevel"), None)
    return bevel is not None and abs(bevel.inputs["Radius"].default_value - radius) < 1e-7


def remove_nodes(mat):
    nt = mat.node_tree
    if nt is None:
        return False
    nodes = our_nodes(nt)
    for n in nodes:
        nt.nodes.remove(n)
    return bool(nodes)


def build_nodes(mat, radius, threshold):
    """(Re)build: Bevel and Geometry normals -> 1 - dot -> masked by alpha -> AOV Output."""
    nt = mat.node_tree
    remove_nodes(mat)
    out = active_output(nt)
    x, y = (out.location.x, out.location.y - 560) if out else (0.0, -560.0)

    frame = nt.nodes.new("NodeFrame")
    frame.name = frame.label = "odv edge mask"

    bevel = nt.nodes.new("ShaderNodeBevel")
    bevel.name = bevel.label = "odv_edge bevel"
    bevel.samples = BEVEL_SAMPLES
    bevel.inputs["Radius"].default_value = radius

    geo = nt.nodes.new("ShaderNodeNewGeometry")
    geo.name = geo.label = "odv_edge geometry"

    dot = nt.nodes.new("ShaderNodeVectorMath")
    dot.name = dot.label = "odv_edge dot"
    dot.operation = 'DOT_PRODUCT'
    nt.links.new(bevel.outputs["Normal"], dot.inputs[0])
    nt.links.new(geo.outputs["Normal"], dot.inputs[1])

    edge = nt.nodes.new("ShaderNodeMath")
    edge.name = edge.label = "odv_edge 1 - dot"
    edge.operation = 'SUBTRACT'
    edge.use_clamp = True
    edge.inputs[0].default_value = 1.0
    nt.links.new(socket(dot.outputs, "Value"), edge.inputs[1])

    mask = nt.nodes.new("ShaderNodeMath")
    mask.name = mask.label = "odv_edge mask"
    mask.operation = 'MULTIPLY'
    nt.links.new(edge.outputs[0], mask.inputs[0])

    aov = nt.nodes.new("ShaderNodeOutputAOV")
    aov.name = aov.label = "odv_edge AOV"
    aov.aov_name = AOV_NAME
    nt.links.new(mask.outputs[0], aov.inputs["Value"])

    nodes = [bevel, geo, dot, edge, mask, aov]
    src, constant, invert = alpha_of(nt)
    if src is not None:
        cmp = nt.nodes.new("ShaderNodeMath")
        cmp.name = cmp.label = "odv_edge alpha >= threshold"
        if invert:   # alpha = 1 - factor, so alpha >= t  <=>  factor <= 1 - t
            cmp.operation = 'LESS_THAN'
            cmp.inputs[1].default_value = 1.0 - threshold + EPS
        else:
            cmp.operation = 'GREATER_THAN'
            cmp.inputs[1].default_value = threshold - EPS
        nt.links.new(src, cmp.inputs[0])
        nt.links.new(cmp.outputs[0], mask.inputs[1])
        nodes.insert(4, cmp)
    else:
        mask.inputs[1].default_value = 1.0 if constant >= threshold - EPS else 0.0

    frame[TAG] = "frame"
    for i, n in enumerate(nodes):
        n[TAG] = "node"
        n.parent = frame
        n.location = (x - 190 * (len(nodes) - 1 - i), y - (160 if n is geo else 0))


def ensure_aov(view_layer):
    aov = view_layer.aovs.get(AOV_NAME)
    if aov is None:
        aov = view_layer.aovs.add()
        aov.name = AOV_NAME
    aov.type = 'VALUE'


def remove_aov(view_layer):
    aov = view_layer.aovs.get(AOV_NAME)
    if aov is not None:
        view_layer.aovs.remove(aov)
        return True
    return False


def install(view_layer, radius):
    """The AOV on the view layer, the nodes in every material. Returns the number of materials."""
    ensure_aov(view_layer)
    threshold = view_layer.pass_alpha_threshold
    mats = materials()
    for mat in mats:
        build_nodes(mat, radius, threshold)
    return len(mats)


def uninstall(view_layer, keep_nodes):
    """The AOV off the view layer; the nodes out of every material unless `keep_nodes`
    (another scene still has the edge mask ticked)."""
    remove_aov(view_layer)
    if keep_nodes:
        return 0
    return sum(1 for mat in bpy.data.materials if remove_nodes(mat))


def missing(radius):
    """Materials without the edge nodes, or with another radius."""
    return [m for m in materials() if not has_nodes(m, radius)]
