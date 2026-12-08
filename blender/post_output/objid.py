"""Object ID (#28): one fixed flat colour per object, written to an AOV.

Like the material ID (#19), but per object: each object gets a colour derived
from its name, kept apart from the colours already given, and stored on the
object, so it stays the same across cameras, scenes, renders and files. A few
tagged nodes in every material read the object's colour (an Attribute node of
type Object) and write it to the AOV `odv_objid`, masked by alpha the same way
as the material ID, so a cut-out does not write its colour over what is behind
it. The surface shader is not touched, so the beauty does not change.

The shader reads the colour in scene linear from a second, hidden property
that Set up keeps in step with the display colour the user sees and may edit.
"""

import bpy
from mathutils import Color

from ..material_id import (EPS, active_output, alpha_of, editable, first_distinct, derive_colour,
                           same_colour, socket)

AOV_NAME = "odv_objid"
PROP = "odv_objid"                 # on the object: the ID colour, sRGB display values
LINEAR_PROP = "odv_objid_linear"   # on the object: the same in scene linear, read by the shader
TAG = "odv_objid"                  # on our nodes in the materials
GEOMETRY = {'MESH', 'CURVE', 'SURFACE', 'META', 'FONT', 'CURVES', 'POINTCLOUD', 'VOLUME'}


# ---------------------------------------------------------------------------
# colours on the objects
# ---------------------------------------------------------------------------

def stored_colour(obj):
    value = obj.get(PROP)
    try:
        c = tuple(float(x) for x in value)
    except TypeError:
        return None
    if len(c) != 3:
        return None
    return tuple(min(max(x, 0.0), 1.0) for x in c)


def linear(colour):
    return tuple(Color(colour).from_srgb_to_scene_linear())


def store_colour(obj, colour):
    obj[PROP] = list(colour)
    obj.id_properties_ui(PROP).update(
        subtype='COLOR_GAMMA', min=0.0, max=1.0, soft_min=0.0, soft_max=1.0,
        description="Object ID colour (odv tools), as it appears in a file written with the Standard view. "
                    "Takes effect with Set up output")
    sync_linear(obj)


def sync_linear(obj):
    """The shader's copy of the colour, in scene linear. Returns True if it changed."""
    c = stored_colour(obj)
    if c is None:
        return False
    lin = [round(x, 7) for x in linear(c)]
    old = obj.get(LINEAR_PROP)
    try:
        if old is not None and [round(float(x), 7) for x in old] == lin:
            return False
    except TypeError:
        pass
    obj[LINEAR_PROP] = lin
    return True


def objects(scene):
    """The scene's objects that can be rendered with materials, linked ones left out."""
    return [o for o in scene.objects if o.type in GEOMETRY and o.library is None]


def resolve_colours(objs, taken_elsewhere=()):
    """{object: colour} for every object, keeping stored colours where possible, and the
    set of objects that got a new colour. The same rules as the material ID: a new
    object gets the colour of its name or the first further candidate far enough
    from the colours given; objects sharing a stored colour (a copy carries its
    original's property) keep it only on the one it belongs to."""
    colours, by_colour, new = {}, {}, []
    for obj in sorted(objs, key=lambda o: o.name):
        c = stored_colour(obj)
        if c is None:
            new.append(obj)
        else:
            by_colour.setdefault(tuple(round(x * 255) for x in c), []).append((obj, c))
    for group in by_colour.values():
        owner = next((o for o, c in group if same_colour(c, derive_colour(o.name))), group[0][0])
        for obj, c in group:
            if obj is owner:
                colours[obj] = c
            else:
                new.append(obj)
    taken = list(colours.values()) + list(taken_elsewhere)
    fresh = set()
    for obj in sorted(new, key=lambda o: o.name):
        c = first_distinct(obj.name, taken)
        colours[obj] = c
        taken.append(c)
        fresh.add(obj)
    return colours, fresh


def assign(scene):
    """Colours for every object of the scene; stored ones kept. Returns the number of new ones.
    Colours of objects in other scenes count as taken, so objects shared later stay apart."""
    objs = objects(scene)
    mine = set(objs)
    elsewhere = [c for o in bpy.data.objects if o not in mine for c in [stored_colour(o)] if c is not None]
    colours, fresh = resolve_colours(objs, elsewhere)
    for obj, c in colours.items():
        if obj in fresh or not same_colour(c, stored_colour(obj) or (-1, -1, -1)):
            store_colour(obj, c)
        else:
            sync_linear(obj)
    return len(fresh)


def without_colour(scene):
    return [o for o in objects(scene) if stored_colour(o) is None]


# ---------------------------------------------------------------------------
# nodes in the materials
# ---------------------------------------------------------------------------

def materials():
    return [m for m in bpy.data.materials if not m.is_grease_pencil and editable(m)]


def our_nodes(nt):
    return [n for n in nt.nodes if n.get(TAG)]


def has_nodes(mat):
    return mat.node_tree is not None and bool(our_nodes(mat.node_tree))


def remove_nodes(mat):
    nt = mat.node_tree
    if nt is None:
        return False
    nodes = our_nodes(nt)
    for n in nodes:
        nt.nodes.remove(n)
    return bool(nodes)


def build_nodes(mat, threshold):
    """(Re)build: the object's colour (Attribute, Object) masked by alpha >= threshold -> AOV."""
    nt = mat.node_tree
    remove_nodes(mat)
    out = active_output(nt)
    x, y = (out.location.x, out.location.y - 800) if out else (0.0, -800.0)

    frame = nt.nodes.new("NodeFrame")
    frame.name = frame.label = "odv object ID"

    attr = nt.nodes.new("ShaderNodeAttribute")
    attr.name = attr.label = "odv_objid colour"
    attr.attribute_type = 'OBJECT'
    attr.attribute_name = LINEAR_PROP

    mix = nt.nodes.new("ShaderNodeMix")
    mix.name = mix.label = "odv_objid mask"
    mix.data_type = 'RGBA'
    mix.blend_type = 'MIX'
    mix.clamp_factor = True
    socket(mix.inputs, "A_Color").default_value = (0.0, 0.0, 0.0, 1.0)
    nt.links.new(attr.outputs["Color"], socket(mix.inputs, "B_Color"))

    aov = nt.nodes.new("ShaderNodeOutputAOV")
    aov.name = aov.label = "odv_objid AOV"
    aov.aov_name = AOV_NAME
    nt.links.new(socket(mix.outputs, "Result_Color"), aov.inputs["Color"])

    nodes = [attr, mix, aov]
    factor = socket(mix.inputs, "Factor_Float")
    src, constant, invert = alpha_of(nt)
    if src is not None:
        cmp = nt.nodes.new("ShaderNodeMath")
        cmp.name = cmp.label = "odv_objid alpha >= threshold"
        if invert:   # alpha = 1 - factor, so alpha >= t  <=>  factor <= 1 - t
            cmp.operation = 'LESS_THAN'
            cmp.inputs[1].default_value = 1.0 - threshold + EPS
        else:
            cmp.operation = 'GREATER_THAN'
            cmp.inputs[1].default_value = threshold - EPS
        nt.links.new(src, cmp.inputs[0])
        nt.links.new(cmp.outputs[0], factor)
        nodes.insert(1, cmp)
    else:
        factor.default_value = 1.0 if constant >= threshold - EPS else 0.0

    frame[TAG] = "frame"
    for i, n in enumerate(nodes):
        n[TAG] = "node"
        n.parent = frame
        n.location = (x - 200 * (len(nodes) - 1 - i), y)


def ensure_aov(view_layer):
    aov = view_layer.aovs.get(AOV_NAME)
    if aov is None:
        aov = view_layer.aovs.add()
        aov.name = AOV_NAME
    aov.type = 'COLOR'


def remove_aov(view_layer):
    aov = view_layer.aovs.get(AOV_NAME)
    if aov is not None:
        view_layer.aovs.remove(aov)
        return True
    return False


def install(scene, view_layer):
    """Colours on the scene's objects, the AOV on the view layer, the nodes in every
    material. Returns (materials, new colours)."""
    fresh = assign(scene)
    ensure_aov(view_layer)
    threshold = view_layer.pass_alpha_threshold
    mats = materials()
    for mat in mats:
        build_nodes(mat, threshold)
    return len(mats), fresh


def uninstall(view_layer, keep_nodes):
    """The AOV off the view layer; the nodes out of every material unless `keep_nodes`
    (another scene still has the object ID ticked). The colours stay on the objects."""
    remove_aov(view_layer)
    if keep_nodes:
        return 0
    return sum(1 for mat in bpy.data.materials if remove_nodes(mat))


def missing_nodes():
    return [m for m in materials() if not has_nodes(m)]


def stale_linear(scene):
    """Objects whose display colour was edited after the last Set up."""
    out = []
    for o in objects(scene):
        c = stored_colour(o)
        if c is None:
            continue
        old = o.get(LINEAR_PROP)
        try:
            if old is None or any(abs(float(a) - b) > 1e-6 for a, b in zip(old, linear(c))):
                out.append(o)
        except TypeError:
            out.append(o)
    return out
