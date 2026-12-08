"""World box-projected UVs for the Archicad FBX Updater (#1).

The updater replaces each object's mesh on every update, so UV maps made by
hand are lost. Its objects keep an identity transform with the geometry in
world coordinates, so UVs projected from the coordinates come out the same after
every update. A Geometry Nodes modifier does that: each face is projected along
the axis its normal is closest to (a box projection), with one UV unit per metre,
so a texture's real-world size is set once in its material (Mapping node).

The projection uses the Archicad coordinates: the target collection's offset
(#11) is subtracted, through the modifier's *Origin* input, which the updater
keeps equal to the offset the geometry has. A model moved by its offset keeps
its textures in place.
"""

import bpy

GROUP_TAG = "odv_box_uv"        # custom property on the node group: its version
GROUP_VERSION = 1
GROUP_NAME = "odv World Box UV"
MODIFIER_NAME = "odv World Box UV"
DEFAULT_UV = "UVMap"


def _socket(sockets, name):
    """The enabled socket of that name (nodes keep hidden sockets per data type)."""
    return next(s for s in sockets if s.name == name and s.enabled)


def _build(ng):
    nodes, links = ng.nodes, ng.links
    iface = ng.interface
    iface.new_socket("Geometry", in_out='INPUT', socket_type='NodeSocketGeometry')
    origin = iface.new_socket("Origin", in_out='INPUT', socket_type='NodeSocketVector')
    origin.description = "Subtracted from the coordinates before the projection: the target collection's offset"
    uv = iface.new_socket("UV Map", in_out='INPUT', socket_type='NodeSocketString')
    uv.default_value = DEFAULT_UV
    uv.description = "UV map written; the mesh's own UV map of that name is replaced"
    iface.new_socket("Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')

    gin = nodes.new('NodeGroupInput')
    gout = nodes.new('NodeGroupOutput')

    def node(kind, x, y, **props):
        n = nodes.new(kind)
        n.location = (x, y)
        for k, v in props.items():
            setattr(n, k, v)
        return n

    def math(op, a, b=None, x=0, y=0):
        n = node('ShaderNodeMath', x, y, operation=op)
        links.new(a, n.inputs[0])
        if b is not None:
            if isinstance(b, (int, float)):
                n.inputs[1].default_value = b
            else:
                links.new(b, n.inputs[1])
        return n.outputs[0]

    gin.location, gout.location = (-1400, 0), (900, 0)

    # position relative to the origin, flat face normal
    pos = node('GeometryNodeInputPosition', -1200, 200)
    rel = node('ShaderNodeVectorMath', -1000, 200, operation='SUBTRACT')
    links.new(pos.outputs[0], rel.inputs[0])
    links.new(gin.outputs["Origin"], rel.inputs[1])
    p = node('ShaderNodeSeparateXYZ', -800, 200)
    links.new(rel.outputs[0], p.inputs[0])

    nrm = node('GeometryNodeInputNormal', -1200, -200)
    face = node('GeometryNodeFieldOnDomain', -1000, -200, data_type='FLOAT_VECTOR', domain='FACE')
    links.new(nrm.outputs[0], _socket(face.inputs, "Value"))
    n = node('ShaderNodeSeparateXYZ', -800, -200)
    links.new(_socket(face.outputs, "Value"), n.inputs[0])

    ax, ay, az = (math('ABSOLUTE', n.outputs[i], x=-600, y=-150 - 60 * i) for i in range(3))
    sx, sy, sz = (math('SIGN', n.outputs[i], x=-600, y=-350 - 60 * i) for i in range(3))
    px, py, pz = p.outputs[0], p.outputs[1], p.outputs[2]

    def vec(u, v, x, y):
        c = node('ShaderNodeCombineXYZ', x, y)
        links.new(u, c.inputs[0])
        links.new(v, c.inputs[1])
        return c.outputs[0]

    # viewed from outside, u runs to the right and v up on every side
    uv_x = vec(math('MULTIPLY', py, sx, x=-400, y=400), pz, -200, 400)                       # +X: ( y, z)  -X: (-y, z)
    uv_y = vec(math('MULTIPLY', math('MULTIPLY', px, sy, x=-400, y=250), -1.0, x=-300, y=250), pz, -200, 250)  # +Y: (-x, z)
    uv_z = vec(px, math('MULTIPLY', py, sz, x=-400, y=100), -200, 100)                       # +Z: ( x, y)  -Z: (x, -y)

    x_over_y = math('GREATER_THAN', math('SUBTRACT', ax, ay, x=-400, y=-100), -1e-6, x=-250, y=-100)
    z_over_x = math('GREATER_THAN', math('SUBTRACT', az, ax, x=-400, y=-200), -1e-6, x=-250, y=-200)
    z_over_y = math('GREATER_THAN', math('SUBTRACT', az, ay, x=-400, y=-300), -1e-6, x=-250, y=-300)
    z_wins = math('MULTIPLY', z_over_x, z_over_y, x=-100, y=-250)

    side = node('GeometryNodeSwitch', 100, 300, input_type='VECTOR')
    links.new(x_over_y, side.inputs["Switch"])
    links.new(uv_y, side.inputs["False"])
    links.new(uv_x, side.inputs["True"])
    pick = node('GeometryNodeSwitch', 300, 200, input_type='VECTOR')
    links.new(z_wins, pick.inputs["Switch"])
    links.new(side.outputs[0], pick.inputs["False"])
    links.new(uv_z, pick.inputs["True"])

    store = node('GeometryNodeStoreNamedAttribute', 600, 0, data_type='FLOAT2', domain='CORNER')
    links.new(gin.outputs["Geometry"], _socket(store.inputs, "Geometry"))
    links.new(gin.outputs["UV Map"], _socket(store.inputs, "Name"))
    links.new(pick.outputs[0], _socket(store.inputs, "Value"))
    links.new(store.outputs[0], gout.inputs[0])
    ng[GROUP_TAG] = GROUP_VERSION


def node_group(create=True):
    """The projection's node group, found by its tag; built when missing."""
    for ng in bpy.data.node_groups:
        if ng.bl_idname == 'GeometryNodeTree' and ng.get(GROUP_TAG) == GROUP_VERSION:
            return ng
    if not create:
        return None
    ng = bpy.data.node_groups.new(GROUP_NAME, 'GeometryNodeTree')
    _build(ng)
    return ng


def is_box_uv(mod):
    return (mod.type == 'NODES' and mod.node_group is not None
            and mod.node_group.get(GROUP_TAG) is not None)


def modifiers(obj):
    return [m for m in obj.modifiers if is_box_uv(m)]


def _input_id(ng, name):
    return next(s.identifier for s in ng.interface.items_tree
                if getattr(s, "in_out", None) == 'INPUT' and s.name == name)


def _set_input(mod, name, value):
    """Set a modifier input: through `properties.inputs` where Blender has it
    (5.3), else as the ID property the older versions use."""
    ident = _input_id(mod.node_group, name)
    inputs = getattr(getattr(mod, "properties", None), "inputs", None)
    if inputs is not None and hasattr(inputs, ident):
        getattr(inputs, ident).value = value
    else:
        mod[ident] = value


def _get_input(mod, name):
    ident = _input_id(mod.node_group, name)
    inputs = getattr(getattr(mod, "properties", None), "inputs", None)
    if inputs is not None and hasattr(inputs, ident):
        return getattr(inputs, ident).value
    return mod[ident]


def set_origin(mod, origin):
    _set_input(mod, "Origin", tuple(origin))
    mod.id_data.update_tag()


def origin_of(mod):
    return tuple(_get_input(mod, "Origin"))


def uv_name_of(mod):
    return _get_input(mod, "UV Map")


def add(obj, origin):
    """Add the modifier, first in the stack, writing into the mesh's render UV map
    (or `UVMap`). Returns the modifier; an object that has one keeps it."""
    existing = modifiers(obj)
    if existing:
        return existing[0]
    ng = node_group()
    mod = obj.modifiers.new(MODIFIER_NAME, 'NODES')
    mod.node_group = ng
    me = obj.data
    render = next((uv.name for uv in me.uv_layers if uv.active_render), None) if me else None
    _set_input(mod, "UV Map", render or DEFAULT_UV)
    _set_input(mod, "Origin", tuple(origin))
    index = list(obj.modifiers).index(mod)
    if index:
        obj.modifiers.move(index, 0)
    return mod


def remove(obj):
    """Remove the object's box UV modifiers. Returns how many."""
    mods = modifiers(obj)
    for mod in mods:
        obj.modifiers.remove(mod)
    return len(mods)


def remove_unused_group():
    ng = node_group(create=False)
    if ng is not None and ng.users == 0:
        bpy.data.node_groups.remove(ng)


def sync_origin(objects, origin):
    """Keep the modifiers' origin at the offset the geometry has (#11)."""
    for obj in objects:
        for mod in modifiers(obj):
            if any(abs(a - b) > 1e-9 for a, b in zip(origin_of(mod), origin)):
                set_origin(mod, origin)
