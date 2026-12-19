"""Archicad FBX Updater: update an Archicad model in the scene from a new FBX export.

Groups the import by surface (material) and keeps the Blender-side materials,
pass indices, modifiers and custom properties of existing objects.
Objects are matched by the surface they stand for, stored on the object, not by
their name, which Blender suffixes when the name is taken elsewhere (#37).

An update runs in two steps (#7): `prepare()` imports the FBX into the temp
collection and works out what would change, without touching the target;
`apply()` makes the change, or `discard()` throws the import away. Invoked from
the panel, the operator shows the result of `prepare()` in a dialog between
the two. Each target collection can carry an offset added to the model's
coordinates on every update (#11). Objects whose surface left the FBX can be
kept in a hidden collection inside the target, and come back when it returns (#8).
A material mapping table in the scene gives surfaces a Blender material of
another name on every update (#6). A Geometry Nodes modifier can give the
objects world box-projected UVs that survive updates (#1, `box_uv.py`).
The model can also come from the Archicad add-on *Send to Blender* instead of
a file picked by hand (#15, `archicad_link.py`): an OBJ the updater finds by
the project's name.
"""

import os
import re
import traceback
from math import radians

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

from . import archicad_link, box_uv, progress


DUP_SUFFIX = re.compile(r"^(.*)\.(\d{3})$")

# Custom property on each object the updater manages: the Archicad surface it stands for.
SURFACE_KEY = "odv_surface"

# Custom property on the collection inside a target that holds the objects of
# surfaces no longer in the FBX (#8).
REMOVED_KEY = "odv_removed"
REMOVED_SUFFIX = " — removed"

# A new face whose centre lies this close (scene units, metres) to an old face
# facing the same way keeps that face's material slot (#38).
FACE_MATCH_DISTANCE = 0.001


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def canonical(name):
    """Felulet-feher.001 -> Felulet-feher"""
    m = DUP_SUFFIX.match(name)
    return m.group(1) if m else name


def surface_of(obj):
    """The surface an object stands for.

    The stored surface name if the updater has set it, else the object's name
    without a .001 suffix (objects from earlier versions).
    """
    value = obj.get(SURFACE_KEY)
    if isinstance(value, str) and value:
        return value
    return canonical(obj.name)


def get_or_create_collection(name, parent=None):
    col = bpy.data.collections.get(name)
    if col is None:
        col = bpy.data.collections.new(name)
    parent = parent or bpy.context.scene.collection
    if col.name not in {c.name for c in parent.children}:
        try:
            parent.children.link(col)
        except RuntimeError:
            pass
    return col


def purge_collection(col):
    for obj in list(col.objects):
        data = obj.data
        bpy.data.objects.remove(obj, do_unlink=True)
        if isinstance(data, bpy.types.Mesh) and data.users == 0:
            bpy.data.meshes.remove(data)


def relink(obj, source, target):
    """Move `obj` from `source` to `target`, leaving any other collection it is in."""
    if obj.name not in target.objects:
        target.objects.link(obj)
    if source is not None and obj.name in source.objects:
        source.objects.unlink(obj)


def collection_objects(target):
    """The objects directly in `target` and in its collection of removed objects (#8)."""
    objects = list(target.objects)
    removed = removed_collection(target)
    if removed is not None:
        objects += [o for o in removed.objects if o not in objects]
    return objects


def removed_collection(target, create=False):
    """The collection inside `target` that holds the objects of surfaces no longer
    in the FBX (#8), found by its tag so that renaming it does not matter.
    Created hidden (disabled in viewports and renders) when `create` is set."""
    if target is None:
        return None
    for col in target.children:
        if col.get(REMOVED_KEY):
            return col
    if not create:
        return None
    col = bpy.data.collections.new(target.name + REMOVED_SUFFIX)
    col[REMOVED_KEY] = True
    col.hide_viewport = True
    col.hide_render = True
    target.children.link(col)
    return col


def move_exclusively(obj, target):
    cols = obj.users_collection
    if len(cols) == 1 and cols[0] == target:
        return
    if target not in cols:
        target.objects.link(obj)
    for col in list(cols):
        if col != target:
            col.objects.unlink(obj)


def layer_collection_of(layer_collection, collection):
    """The view layer's entry for `collection`, searched below `layer_collection`."""
    if layer_collection.collection == collection:
        return layer_collection
    for child in layer_collection.children:
        found = layer_collection_of(child, collection)
        if found is not None:
            return found
    return None


def import_fbx(filepath, collection=None):
    """Returns the objects the import created. Handles both FBX importers, and
    the OBJ that the Archicad add-on Send to Blender writes (#15): Archicad's
    coordinates as they are, Z up, one object per element.

    With `collection`, the importer puts the objects straight into it (it is
    made the active collection for the import). Moving thousands of objects
    there one by one afterwards costs time that grows with the square of
    their number: 19 s of a 25 s update for 9905 elements."""
    view_layer = bpy.context.view_layer
    previous = view_layer.active_layer_collection if view_layer else None
    entry = layer_collection_of(view_layer.layer_collection, collection) if view_layer and collection else None
    if entry is not None:
        view_layer.active_layer_collection = entry
    try:
        return _import(filepath)
    finally:
        if entry is not None and previous is not None:
            try:
                view_layer.active_layer_collection = previous
            except (ReferenceError, TypeError, ValueError):
                pass


def _import(filepath):
    before = set(bpy.data.objects)
    if filepath.lower().endswith(".obj"):
        bpy.ops.wm.obj_import(filepath=filepath, forward_axis='Y', up_axis='Z',
                              use_split_objects=True, use_split_groups=False)
    elif hasattr(bpy.ops.wm, "fbx_import"):
        try:
            bpy.ops.wm.fbx_import(filepath=filepath)
        except (RuntimeError, TypeError):
            bpy.ops.import_scene.fbx(filepath=filepath)
    else:
        bpy.ops.import_scene.fbx(filepath=filepath)
    return [o for o in set(bpy.data.objects) - before]


def dedupe_materials(objects):
    """Point every slot at the canonical material, so Wood.001 -> Wood."""
    for obj in objects:
        if obj.type != 'MESH':
            continue
        for slot in obj.material_slots:
            if slot.material is None:
                continue
            base = canonical(slot.material.name)
            if base == slot.material.name:
                continue
            existing = bpy.data.materials.get(base)
            if existing is not None:
                slot.material = existing


def purge_orphan_dupe_materials():
    for mat in list(bpy.data.materials):
        if mat.users == 0 and DUP_SUFFIX.match(mat.name):
            bpy.data.materials.remove(mat)


# ---------------------------------------------------------------------------
# the transform: element-structured input -> surface-structured scene
# ---------------------------------------------------------------------------

# Attribute data types: (foreach property, components, numpy dtype).
ATTR_TYPES = {
    'FLOAT': ('value', 1, np.float32), 'INT': ('value', 1, np.int32),
    'FLOAT_VECTOR': ('vector', 3, np.float32), 'FLOAT_COLOR': ('color', 4, np.float32),
    'BYTE_COLOR': ('color', 4, np.float32), 'BOOLEAN': ('value', 1, bool),
    'FLOAT2': ('vector', 2, np.float32), 'INT32_2D': ('value', 2, np.int32),
    'INT16_2D': ('value', 2, np.int32), 'INT8': ('value', 1, np.int32),
    'QUATERNION': ('value', 4, np.float32), 'FLOAT4X4': ('value', 16, np.float32),
}
DOMAINS = ('POINT', 'EDGE', 'FACE', 'CORNER')
# Written from the topology arrays, not copied as attributes.
TOPOLOGY = {'position', 'material_index'}


def _get(collection, prop, n, comps, dtype):
    a = np.empty(n * comps, dtype)
    collection.foreach_get(prop, a)
    return a.reshape(n, comps) if comps > 1 else a


def _attributes(me):
    """{name: (domain, data_type)} of the mesh's attributes worth carrying over: UV
    maps, custom normals, sharp edges and faces, colours and any other generic layer.
    Internal ones (selection, '.' prefix) and the topology are left out."""
    return {a.name: (a.domain, a.data_type) for a in me.attributes
            if not a.name.startswith('.') and a.name not in TOPOLOGY
            and a.domain in DOMAINS and a.data_type in ATTR_TYPES}


def _world_matrix(obj):
    """The object's world matrix from its own transform and its parents', so it is
    right even before the depsgraph has updated matrix_world (as after a script set
    the transform). Parents other than objects fall back to matrix_world."""
    if obj.parent is None:
        return obj.matrix_basis.copy()
    if obj.parent_type != 'OBJECT':
        return obj.matrix_world.copy()
    return _world_matrix(obj.parent) @ obj.matrix_parent_inverse @ obj.matrix_basis


def _mesh_arrays(obj):
    """One object's mesh as numpy arrays, positions in world space."""
    me = obj.data
    nv, ne, nl, nf = len(me.vertices), len(me.edges), len(me.loops), len(me.polygons)
    co = _get(me.vertices, 'co', nv, 3, np.float64)
    m = np.array(_world_matrix(obj), np.float64)
    co = co @ m[:3, :3].T + m[:3, 3]
    d = {'co': co, 'edges': _get(me.edges, 'vertices', ne, 2, np.int64),
         'corner_vert': _get(me.loops, 'vertex_index', nl, 1, np.int64),
         'corner_edge': _get(me.loops, 'edge_index', nl, 1, np.int64),
         'loop_start': _get(me.polygons, 'loop_start', nf, 1, np.int64),
         'loop_total': _get(me.polygons, 'loop_total', nf, 1, np.int64),
         'material_index': _get(me.polygons, 'material_index', nf, 1, np.int64),
         'size': {'POINT': nv, 'EDGE': ne, 'FACE': nf, 'CORNER': nl}, 'attrs': {}}
    for name, (domain, dtype) in _attributes(me).items():
        prop, comps, npt = ATTR_TYPES[dtype]
        a = _get(me.attributes[name].data, prop, d['size'][domain], comps, npt)
        if name == 'custom_normal' and dtype == 'FLOAT_VECTOR':
            # free (object-space) normals turn with the object; encoded ones (INT16_2D,
            # relative to each corner's fan) do not need to
            nm = np.linalg.inv(m[:3, :3]).T
            a = a @ nm.T
            a /= np.maximum(np.linalg.norm(a, axis=1, keepdims=True), 1e-12)
            a = a.astype(np.float32)
        d['attrs'][name] = a
    return d


def _concatenate(parts):
    """All objects as one set of arrays, as a join would make them."""
    out = {}
    offs = {k: np.cumsum([0] + [p['size'][k] for p in parts]) for k in DOMAINS}
    out['co'] = np.concatenate([p['co'] for p in parts])
    out['edges'] = np.concatenate([p['edges'] + offs['POINT'][i] for i, p in enumerate(parts)])
    out['corner_vert'] = np.concatenate([p['corner_vert'] + offs['POINT'][i] for i, p in enumerate(parts)])
    out['corner_edge'] = np.concatenate([p['corner_edge'] + offs['EDGE'][i] for i, p in enumerate(parts)])
    out['loop_start'] = np.concatenate([p['loop_start'] + offs['CORNER'][i] for i, p in enumerate(parts)])
    out['loop_total'] = np.concatenate([p['loop_total'] for p in parts])
    kinds = {}
    for p in parts:
        for name, a in p['attrs'].items():
            kinds.setdefault(name, (a.dtype, a.shape[1:]))
    out['attrs'] = {}
    for name, (dtype, tail) in kinds.items():
        domain = next(p['domains'][name] for p in parts if name in p['attrs'])
        out['attrs'][name] = (domain, np.concatenate([
            p['attrs'][name] if name in p['attrs'] else np.zeros((p['size'][domain],) + tail, dtype)
            for p in parts]))
    return out


def _build_mesh(name, mat, all_, faces):
    """A new mesh of the given faces (indices into the joined arrays), with every
    attribute carried over and `mat` in its only slot."""
    ls, lt = all_['loop_start'][faces], all_['loop_total'][faces]
    corners = np.repeat(ls, lt) + (np.arange(int(lt.sum())) - np.repeat(np.cumsum(lt) - lt, lt))
    verts, vmap = np.unique(all_['corner_vert'][corners], return_inverse=True)
    edges, emap = np.unique(all_['corner_edge'][corners], return_inverse=True)
    vindex = np.full(len(all_['co']), -1, np.int64)
    vindex[verts] = np.arange(len(verts))
    me = bpy.data.meshes.new(name)
    me.vertices.add(len(verts))
    me.edges.add(len(edges))
    me.loops.add(len(corners))
    me.polygons.add(len(faces))
    me.vertices.foreach_set('co', all_['co'][verts].astype(np.float32).ravel())
    me.edges.foreach_set('vertices', vindex[all_['edges'][edges]].astype(np.int32).ravel())
    me.loops.foreach_set('vertex_index', vmap.astype(np.int32))
    me.loops.foreach_set('edge_index', emap.astype(np.int32))
    me.polygons.foreach_set('loop_start', (np.cumsum(lt) - lt).astype(np.int32))
    pick = {'POINT': verts, 'EDGE': edges, 'FACE': faces, 'CORNER': corners}
    for aname, (domain, data) in all_['attrs'].items():
        dtype = all_['types'][aname]
        prop = ATTR_TYPES[dtype][0]
        attr = me.attributes.get(aname) or me.attributes.new(aname, dtype, domain)
        attr.data.foreach_set(prop, np.ascontiguousarray(data[pick[domain]]).ravel())
    for i, uv in enumerate(all_['uv_order']):
        if uv in me.uv_layers:
            if uv == all_['uv_active']:
                me.uv_layers.active = me.uv_layers[uv]
            if uv == all_['uv_render']:
                me.uv_layers[uv].active_render = True
    me.materials.append(mat)
    me.update()
    return me


def bucket_by_material(objects, temp_col):
    """One object per surface, from mesh data directly (#16).

    Returns {material_name: object}. The grouping key is the material on each
    polygon, which is what Archicad's surface assignment became on export. Works
    like joining the import, applying the transform and separating by material,
    but with numpy on the mesh data instead of operators: independent of the
    active window, view layer and selection, and faster on large models. Faces
    without a material are left out, as before; so are loose vertices and edges.
    """
    meshes = [o for o in objects if o.type == 'MESH' and o.data and len(o.data.polygons)]
    if not meshes:
        return {}
    parts, keys, mats = [], [], {}
    for o in meshes:
        part = _mesh_arrays(o)
        part['domains'] = {n: dom for n, (dom, _t) in _attributes(o.data).items()}
        parts.append(part)
        slots = [s.material for s in o.material_slots] or [None]
        codes = []                    # material per slot as an integer, -1 for none
        for m in slots:
            if m is None:
                codes.append(-1)
            else:
                codes.append(list(mats).index(m.name) if m.name in mats else len(mats))
                mats.setdefault(m.name, m)
        idx = np.clip(part['material_index'], 0, len(slots) - 1)
        keys.append(np.array(codes, np.int64)[idx])
    all_ = _concatenate(parts)
    types = {}
    for o in meshes:
        for n, (_dom, t) in _attributes(o.data).items():
            types.setdefault(n, t)
    all_['types'] = types
    first = meshes[0].data
    all_['uv_order'] = [uv.name for uv in first.uv_layers]
    all_['uv_active'] = first.uv_layers.active.name if first.uv_layers.active else None
    all_['uv_render'] = next((uv.name for uv in first.uv_layers if uv.active_render), None)
    face_key = np.concatenate(keys)
    order = np.argsort(face_key, kind='stable')          # faces grouped by material, in order
    bounds = np.searchsorted(face_key[order], np.arange(len(mats) + 1))
    names = list(mats)

    result = {}
    for code in sorted(range(len(names)), key=lambda c: names[c]):
        name = names[code]
        faces = order[bounds[code]:bounds[code + 1]]
        if not len(faces):
            continue
        me = _build_mesh(name, mats[name], all_, faces)
        obj = bpy.data.objects.new(name, me)
        temp_col.objects.link(obj)
        obj.name = name
        result[name] = obj

    # The imported pieces are used up, as with a join. One batch: removing objects one
    # by one updates the relations each time and is slow with thousands of them.
    data = {o.data for o in meshes}
    bpy.data.batch_remove(meshes)
    bpy.data.batch_remove([d for d in data if d.users == 0])
    # An import with one object per surface (Send to Blender's OBJ) has used the
    # surface names; now they are free for the new objects and meshes.
    for name, obj in result.items():
        if obj.name != name:
            obj.name = name
        if obj.data.name != name:
            obj.data.name = name
    return result


# ---------------------------------------------------------------------------
# optional geometry clean-up (#10)
# ---------------------------------------------------------------------------

def merge_by_distance(mesh, distance):
    """Weld vertices closer than `distance`, then remove what that degenerates.

    The FBX arrives with every triangle on its own vertices; welding makes the
    surfaces connected. Corner data (UVs, imported normals) is kept per corner.
    """
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=distance)
    # collapses edges shorter than `distance` and faces without area
    bmesh.ops.dissolve_degenerate(bm, dist=distance, edges=bm.edges)
    loose = [v for v in bm.verts if not v.link_faces]
    if loose:
        bmesh.ops.delete(bm, geom=loose, context='VERTS')
    bm.to_mesh(mesh)
    bm.free()


def smooth_by_angle(mesh, angle):
    """Shade smooth, sharp where neighbouring faces meet at more than `angle`.

    The FBX importer stores the exported normals as custom normals, which
    override smooth and sharp shading, so they are removed first. Stored in the
    mesh, not as a modifier, so it does not stack with modifiers on the object.
    """
    if mesh.has_custom_normals:
        attr = mesh.attributes.get("custom_normal")
        if attr is not None:
            mesh.attributes.remove(attr)
    mesh.shade_smooth()
    mesh.set_sharp_from_angle(angle=angle)


def clean_up(objects, scene):
    if not (scene.ac_merge_by_distance or scene.ac_smooth_by_angle):
        return
    for obj in objects:
        if scene.ac_merge_by_distance:
            merge_by_distance(obj.data, scene.ac_merge_distance)
        if scene.ac_smooth_by_angle:
            smooth_by_angle(obj.data, scene.ac_smooth_angle)


# ---------------------------------------------------------------------------
# update steps
# ---------------------------------------------------------------------------

def face_slots_from(old_mesh, old_matrix, new_mesh, n_slots):
    """Material slot for each face of `new_mesh`, taken from the old face it lies on.

    Keeps faces assigned to another slot in Blender (#38). A new face whose
    centre lies on an old face (within FACE_MATCH_DISTANCE, facing the same way)
    gets that face's slot; new or moved faces get slot 0. Returns None when there
    is nothing to carry over (one slot, or every old face in slot 0).
    """
    if n_slots < 2 or old_mesh is None or not len(old_mesh.polygons):
        return None
    old_slots = [0] * len(old_mesh.polygons)
    old_mesh.polygons.foreach_get("material_index", old_slots)
    if not any(old_slots):
        return None

    verts = [old_matrix @ v.co for v in old_mesh.vertices]
    tree = BVHTree.FromPolygons(verts, [tuple(p.vertices) for p in old_mesh.polygons])
    slots = []
    for poly in new_mesh.polygons:
        best, best_dist = 0, None
        for _loc, normal, index, dist in tree.find_nearest_range(poly.center, FACE_MATCH_DISTANCE):
            if index is None or normal.dot(poly.normal) < 0.99:
                continue
            if best_dist is None or dist < best_dist:
                best, best_dist = old_slots[index], dist
        slots.append(best if best < n_slots else 0)
    return slots


def swap_geometry(existing, incoming, material=None):
    """Keep the object shell -- pass_index, modifiers, custom props all survive.

    `material`, if given, goes into the first slot, the surface's own (#6).
    Returns the number of faces carried over to a slot other than the first.
    """
    old_mesh = existing.data
    kept = [s.material for s in existing.material_slots]
    if not kept:
        # an object emptied by an earlier version lost its slots: take the FBX's
        kept = list(incoming.data.materials)
    if material is not None:
        kept = [material] + kept[1:]
    slots = face_slots_from(old_mesh, existing.matrix_world.copy(), incoming.data, len(kept))

    existing.data = incoming.data
    existing.matrix_world = Matrix.Identity(4)

    existing.data.materials.clear()
    for mat in kept:
        existing.data.materials.append(mat)
    if slots is not None:
        existing.data.polygons.foreach_set("material_index", slots)
        existing.data.update()

    bpy.data.objects.remove(incoming, do_unlink=True)
    if old_mesh and old_mesh.users == 0:
        bpy.data.meshes.remove(old_mesh)
    return sum(1 for i in slots if i) if slots else 0


def clear_geometry(obj):
    """Empty the object, keeping its material slots for when the surface returns (#38)."""
    old = obj.data
    if old is not None and not len(old.polygons):
        return  # already empty
    empty = bpy.data.meshes.new(f"{obj.name}_EMPTY")
    for mat in (old.materials if old is not None else []):
        empty.materials.append(mat)
    obj.data = empty
    if old and old.users == 0:
        bpy.data.meshes.remove(old)


def rank_for_surface(obj, surface):
    """Sort key: which of several objects standing for one surface gets updated."""
    return (
        obj.get(SURFACE_KEY) != surface,     # set by the updater
        not (obj.data and len(obj.data.polygons)),  # has geometry
        obj.name != surface,                 # carries the plain name
        -(len(obj.data.polygons) if obj.data else 0),
        obj.name,
    )


def objects_by_surface(objects):
    """{surface: object to update}, plus the other objects standing for the same surface."""
    groups = {}
    for obj in objects:
        if obj.type == 'MESH':
            groups.setdefault(surface_of(obj), []).append(obj)
    primary, duplicates = {}, []
    for surface, objs in groups.items():
        objs.sort(key=lambda o: rank_for_surface(o, surface))
        primary[surface] = objs[0]
        duplicates.extend(objs[1:])
    return primary, duplicates


def next_free_pass_index(collection):
    used = {o.pass_index for o in collection.objects}
    i = 1
    while i in used:
        i += 1
    return i


def surfaces_outside(surfaces, target, temp):
    """{surface: collection name} for the given surfaces that have objects outside
    the target and temp collections (and the target's collection of removed
    objects), anywhere in the file (#37). `target` may be None (not created yet)."""
    skip = set(temp.objects) | (set(target.objects) if target is not None else set())
    removed = removed_collection(target)
    if removed is not None:
        skip |= set(removed.objects)
    found = {}
    for obj in bpy.data.objects:
        if obj.type != 'MESH' or obj in skip or not obj.users_collection:
            continue
        surface = surface_of(obj)
        if surface in surfaces:
            found.setdefault(surface, obj.users_collection[0].name)
    return found


# ---------------------------------------------------------------------------
# model offset per target collection (#11)
# ---------------------------------------------------------------------------
#
# `Collection.odv_offset` is added to the FBX coordinates on every update.
# `Collection.odv_offset_applied` is the offset the geometry in the collection
# currently has; when the two differ, the model is moved by the difference
# (by *Move model* or at the start of the next update), so it never jumps.

OFFSET_EPSILON = 1e-7


def offset_of(col):
    return Vector(col.odv_offset) if col is not None else Vector((0.0, 0.0, 0.0))


def offset_delta(col):
    """The move still to be made: offset minus the offset the geometry has."""
    if col is None:
        return Vector((0.0, 0.0, 0.0))
    return Vector(col.odv_offset) - Vector(col.odv_offset_applied)


def offset_pending(col):
    return offset_delta(col).length > OFFSET_EPSILON


def is_identity(matrix):
    ident = Matrix.Identity(4)
    return all(abs(matrix[i][j] - ident[i][j]) < 1e-9 for i in range(4) for j in range(4))


def move_collection(col, delta):
    """Move what is directly in `col` by `delta`, cameras and lights excepted.

    The updater's objects sit at the identity with the geometry in the mesh, so
    their meshes are moved; any other object (a mesh shared with other objects,
    a transformed object, an empty) is moved by its transform. Children of an
    object that is moved go with their parent.
    """
    shift = Matrix.Translation(delta)
    members = set(col.objects)
    moved_meshes = set()
    for obj in col.objects:
        if obj.type in {'CAMERA', 'LIGHT'}:
            continue
        if obj.parent is not None and obj.parent in members:
            continue
        data = obj.data
        if (obj.type == 'MESH' and data is not None and data.users == 1
                and obj.parent is None and is_identity(obj.matrix_world)):
            if data not in moved_meshes:
                data.transform(shift)
                data.update()
                moved_meshes.add(data)
        else:
            obj.matrix_world = shift @ obj.matrix_world


def sync_offset(col):
    """Move the model in `col` to its offset, the objects in its collection of
    removed objects (#8) too. Returns the move made (a Vector)."""
    delta = offset_delta(col)
    if delta.length <= OFFSET_EPSILON:
        return Vector((0.0, 0.0, 0.0))
    move_collection(col, delta)
    removed = removed_collection(col)
    if removed is not None:
        move_collection(removed, delta)
    col.odv_offset_applied = col.odv_offset
    # box-projected UVs stay on the Archicad coordinates (#1)
    box_uv.sync_origin(collection_objects(col), col.odv_offset_applied)
    return delta


def format_vector(v):
    def num(x):
        text = f"{x:.3f}".rstrip("0").rstrip(".")
        return "0" if text in ("-0", "") else text
    return f"{num(v[0])}, {num(v[1])}, {num(v[2])} m"


# ---------------------------------------------------------------------------
# material mapping table (#6)
# ---------------------------------------------------------------------------
#
# `Scene.ac_material_map` lists Archicad surface -> Blender material. On every
# update the mapped material goes into the first slot (the surface's own) of
# the surface's object, existing or new. Unmapped surfaces keep today's
# behaviour: an existing object keeps its materials, a new one gets the
# material named after the surface. `Scene.ac_seen_surfaces` holds the surfaces
# of the last update, to pick from.

class ODV_PG_ac_name(bpy.types.PropertyGroup):
    """A name in a list (the surfaces of the last update)."""


class ODV_PG_ac_material_map(bpy.types.PropertyGroup):
    surface: bpy.props.StringProperty(
        name="Surface", description="Archicad surface, as it arrives in the FBX (the material name there)")
    material: bpy.props.PointerProperty(
        name="Material", type=bpy.types.Material,
        description="Blender material for this surface; kept when it is renamed")


def material_map(scene):
    """{surface: material} of the scene's table; rows without a material are skipped,
    and for a surface listed twice the first row counts."""
    result = {}
    for row in scene.ac_material_map:
        if row.surface and row.material is not None:
            result.setdefault(row.surface, row.material)
    return result


def surface_material(obj):
    """The material in the object's first slot, or None."""
    return obj.material_slots[0].material if obj and obj.material_slots else None


def remember_surfaces(scene, names):
    scene.ac_seen_surfaces.clear()
    for name in sorted(names):
        scene.ac_seen_surfaces.add().name = name


# ---------------------------------------------------------------------------
# prepare, apply, discard (#7)
# ---------------------------------------------------------------------------

class UpdatePlan:
    """What an update from one FBX would do. Made by prepare(); the import waits
    in the temp collection until apply() or discard()."""

    def __init__(self):
        self.key = None            # settings it was prepared with, see settings_key()
        self.path = ""
        self.target = None         # None: the target collection does not exist yet
        self.target_name = ""
        self.temp = None
        self.removed = None        # the target's collection of removed objects (#8), if any
        self.incoming = {}         # {surface: imported object in temp}
        self.existing = {}         # {surface: object in the target}
        self.duplicates = []
        self.matched = set()
        self.added = set()
        self.gone = set()
        self.elsewhere = {}        # {new surface: collection outside the target}
        self.offset = Vector((0.0, 0.0, 0.0))
        self.offset_move = Vector((0.0, 0.0, 0.0))
        self.data_before = {}      # {kind: names of datablocks before the import}


# in this order: a mesh holds its materials, a material its images
DATA_KINDS = ("meshes", "materials", "images")


def settings_key(scene):
    """The settings that shape the import; a prepared plan is only applied with these unchanged."""
    target = bpy.data.collections.get(scene.ac_target_collection)
    path = archicad_link.model_path(scene)[0]
    try:
        stamp = os.path.getmtime(path)      # a model sent again while the dialog was open
    except OSError:
        stamp = None
    return (
        path, stamp,
        scene.ac_target_collection,
        scene.ac_temp_collection,
        scene.ac_merge_by_distance, round(scene.ac_merge_distance, 9),
        scene.ac_smooth_by_angle, round(scene.ac_smooth_angle, 9),
        tuple(round(x, 9) for x in offset_of(target)),
    )


def prepare(scene, report=None):
    """Import the FBX into the temp collection and work out the update.

    Changes nothing in the target collection. Returns an UpdatePlan, or None
    (with an error reported) when there is nothing to import.
    """
    steps = prepare_steps(scene, report)
    try:
        while True:
            next(steps)
    except StopIteration as done:
        return done.value


def model_size_text(path):
    try:
        size = os.path.getsize(path)
    except OSError:
        return ""
    return f"{size / 1e6:.0f} MB" if size >= 1e6 else f"{max(size / 1e3, 1):.0f} kB"


def prepare_steps(scene, report=None, state=None):
    """prepare() in stages, so that a progress display can be drawn between them.

    Yields (fraction done, what comes next) before each stage; the plan (or None)
    is the generator's return value. `state["plan"]` holds the plan as soon as it
    exists, so a caller that stops early can discard() what was imported so far.
    Reading the model is the long stage: one call into Blender's importer, during
    which Blender cannot draw.
    """
    report = report or (lambda level, text: print(f"[AC Updater] {text}"))
    state = {} if state is None else state
    path, problem = archicad_link.model_path(scene, refresh=True)
    if problem:
        report({'ERROR'}, problem)
        return None
    if not os.path.isfile(path):
        report({'ERROR'}, f"Model file not found: {os.path.basename(path) or path}")
        return None
    size = model_size_text(path)
    yield 0.03, f"Reading the model{' (' + size + ')' if size else ''}"

    plan = UpdatePlan()
    state["plan"] = plan
    plan.key = settings_key(scene)
    plan.path = path
    plan.target_name = scene.ac_target_collection
    plan.target = bpy.data.collections.get(scene.ac_target_collection)
    plan.temp = temp = get_or_create_collection(scene.ac_temp_collection)
    purge_collection(temp)
    # by name: a freed datablock's address can be reused by a new one
    plan.data_before = {kind: {d.name_full for d in getattr(bpy.data, kind)} for kind in DATA_KINDS}

    imported = import_fbx(path, temp)
    # The importer has put them into temp; move only any it put elsewhere. Asking
    # each object for its collections (obj.users_collection) searches every
    # collection, which is slow for thousands of objects.
    in_temp = set(temp.objects)
    for obj in imported:
        if obj not in in_temp:
            move_exclusively(obj, temp)

    yield 0.75, "Grouping by surface"
    dedupe_materials(imported)
    incoming = bucket_by_material(imported, temp)
    plan.offset = offset_of(plan.target)
    plan.offset_move = offset_delta(plan.target)
    if plan.offset.length > OFFSET_EPSILON:
        shift = Matrix.Translation(plan.offset)
        for obj in incoming.values():
            obj.data.transform(shift)
    plan.incoming = incoming
    if scene.ac_merge_by_distance or scene.ac_smooth_by_angle:
        yield 0.85, "Cleaning up"
        clean_up(incoming.values(), scene)

    yield 0.93, "Comparing with the scene"
    if plan.target is not None:
        # objects of earlier removed surfaces are matched too, so that they come back (#8)
        plan.removed = removed_collection(plan.target)
        plan.existing, plan.duplicates = objects_by_surface(collection_objects(plan.target))
    plan.matched = set(plan.existing) & set(incoming)
    plan.added = set(incoming) - set(plan.existing)
    plan.gone = set(plan.existing) - set(incoming)
    # surfaces that already have objects outside the target: usually a wrong Target
    plan.elsewhere = surfaces_outside(plan.added, plan.target, temp)
    return plan


def plan_valid(plan, scene):
    """True if the plan's objects still exist (an undo removes them) and the
    settings are the ones it was prepared with."""
    if plan is None or plan.key != settings_key(scene):
        return False
    try:
        plan.temp.name
        if plan.target is not None:
            plan.target.name
        if plan.removed is not None:
            plan.removed.name
        for obj in plan.incoming.values():
            if obj.name not in plan.temp.objects:
                return False
        for obj in list(plan.existing.values()) + plan.duplicates:
            obj.name
    except ReferenceError:
        return False
    if plan.target is None and bpy.data.collections.get(plan.target_name) is not None:
        return False
    return True


def remove_new_orphans(plan):
    """Remove datablocks the import created that nothing uses any more. Meshes
    first: an unused mesh still counts as a user of its materials."""
    for kind in DATA_KINDS:
        before = plan.data_before.get(kind, set())
        data = getattr(bpy.data, kind)
        for block in list(data):
            if block.users == 0 and block.name_full not in before:
                data.remove(block)


def discard(plan):
    """Throw a prepared import away; the scene is left as it was before prepare()."""
    if plan is None:
        return
    try:
        purge_collection(plan.temp)
    except ReferenceError:
        pass
    remove_new_orphans(plan)
    purge_orphan_dupe_materials()


def in_removed(plan, obj):
    """True if `obj` sits in the target's collection of removed objects (#8)."""
    return plan.removed is not None and obj.name in plan.removed.objects


def apply(plan, scene):
    """Make the update worked out by prepare().

    Returns {'carried', 'moved', 'target_created', 'returned', 'collected'}."""
    target_created = plan.target is None
    target = plan.target or get_or_create_collection(plan.target_name)
    if target_created:
        target.odv_offset_applied = target.odv_offset
        moved = Vector((0.0, 0.0, 0.0))
    else:
        moved = sync_offset(target)   # existing geometry to the offset the import has

    mapping = material_map(scene)
    carried = {}
    returned = []
    for name in plan.matched:
        obj = plan.existing[name]
        back = in_removed(plan, obj)
        n = swap_geometry(obj, plan.incoming[name], mapping.get(name))
        obj[SURFACE_KEY] = name
        if back:
            relink(obj, plan.removed, target)
            returned.append(name)
        if n:
            carried[obj.name] = n

    for name in plan.added:
        obj = plan.incoming[name]
        obj[SURFACE_KEY] = name
        if name in mapping:
            obj.data.materials[0] = mapping[name]
        move_exclusively(obj, target)
        if scene.ac_box_uv_new:
            box_uv.add(obj, target.odv_offset_applied)
        if scene.ac_autoindex:
            obj.pass_index = next_free_pass_index(target)

    collected = []
    for name in sorted(plan.gone):
        obj = plan.existing[name]
        if scene.ac_clear_missing:
            clear_geometry(obj)
        if scene.ac_collect_missing and not in_removed(plan, obj):
            plan.removed = removed_collection(target, create=True)
            relink(obj, target, plan.removed)
            collected.append(name)

    purge_collection(plan.temp)
    purge_orphan_dupe_materials()
    # materials the import created that no object uses (a mapped surface's own, #6)
    remove_new_orphans(plan)
    remember_surfaces(scene, plan.incoming)
    return {"carried": carried, "moved": moved, "target_created": target_created,
            "returned": returned, "collected": collected}


def report_result(report, plan, result):
    summary = f"updated {len(plan.matched)} | new {len(plan.added)} | missing {len(plan.gone)}"
    if plan.duplicates:
        summary += f" | duplicates left {len(plan.duplicates)}"
    if result["collected"]:
        summary += f" | moved to removed {len(result['collected'])}"
    if result["returned"]:
        summary += f" | back from removed {len(result['returned'])}"
    if result["moved"].length > OFFSET_EPSILON:
        summary += f" | model moved by {format_vector(result['moved'])}"
    report({'INFO'}, summary)
    if plan.elsewhere:
        where = sorted(set(plan.elsewhere.values()))
        report(
            {'WARNING'},
            f"{len(plan.elsewhere)} new surfaces already have objects in {', '.join(where[:3])}"
            f"{' …' if len(where) > 3 else ''}: is Target '{plan.target_name}' the model's collection?")
    elif result["target_created"] and plan.incoming:
        report({'INFO'}, f"created collection '{plan.target_name}'")
    print(f"[AC Updater] matched: {sorted(plan.matched)}")
    print(f"[AC Updater] new:     {sorted(plan.added)}")
    print(f"[AC Updater] missing: {sorted(plan.gone)}")
    if result["carried"]:
        print(f"[AC Updater] faces kept in another slot: {dict(sorted(result['carried'].items()))}")
    if plan.duplicates:
        print(f"[AC Updater] duplicates left as they are: {sorted(o.name for o in plan.duplicates)}")
    if result["collected"]:
        print(f"[AC Updater] moved to removed: {result['collected']}")
    if result["returned"]:
        print(f"[AC Updater] back from removed: {sorted(result['returned'])}")
    if plan.elsewhere:
        print(f"[AC Updater] new surfaces with objects outside the target: {dict(sorted(plan.elsewhere.items()))}")


# ---------------------------------------------------------------------------
# check dialog: the list of surfaces (#7)
# ---------------------------------------------------------------------------

# The plan between the operator's invoke() (import, dialog) and execute() or cancel().
_pending = None

STATE_ICONS = {'NEW': 'ADD', 'MISSING': 'REMOVE', 'MATCHED': 'CHECKMARK'}


class ODV_PG_ac_check_item(bpy.types.PropertyGroup):
    state: bpy.props.EnumProperty(
        items=[('NEW', "New", ""), ('MISSING', "Missing", ""), ('MATCHED', "Updated", "")])
    note: bpy.props.StringProperty()


class ODV_UL_ac_check(bpy.types.UIList):
    """Surfaces of a checked update: new, then missing, then updated."""

    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index=0):
        row = layout.row()
        row.label(text=item.name, icon=STATE_ICONS.get(item.state, 'DOT'))
        sub = row.row()
        sub.alignment = 'RIGHT'
        sub.label(text=item.note)


def check_items(plan, scene):
    """[(surface, state, note)] in the order the dialog lists them."""
    items = [(name, 'NEW', "new") for name in sorted(plan.added)]
    for name in sorted(plan.gone):
        obj = plan.existing[name]
        empty = not (obj.data and len(obj.data.polygons))
        if in_removed(plan, obj):
            note = "already removed"
        elif scene.ac_collect_missing:
            note = "emptied, moved to removed" if scene.ac_clear_missing and not empty else "moved to removed"
        elif empty:
            note = "already empty"
        elif scene.ac_clear_missing:
            note = "emptied"
        else:
            note = "left as it is"
        items.append((name, 'MISSING', note))
    items += [(name, 'MATCHED', "back from removed" if in_removed(plan, plan.existing[name]) else "updated")
              for name in sorted(plan.matched)]
    mapping = material_map(scene)
    for i, (name, state, note) in enumerate(items):
        if state == 'MISSING' or name not in mapping:
            continue
        mat = mapping[name]
        current = surface_material(plan.existing.get(name)) if state == 'MATCHED' else None
        if mat != current:
            items[i] = (name, state, f"{note} → {mat.name}")
    return items


def fill_check_list(wm, plan, scene):
    wm.odv_ac_check.clear()
    for name, state, note in check_items(plan, scene):
        item = wm.odv_ac_check.add()
        item.name, item.state, item.note = name, state, note
    wm.odv_ac_check_index = 0


def clear_check_list(wm):
    if wm is not None:
        wm.odv_ac_check.clear()


def draw_check(layout, plan, scene, wm):
    col = layout.column(align=True)
    col.label(text=f"From  {os.path.basename(plan.path)}", icon='FILE')
    into = plan.target_name + ("  (new collection)" if plan.target is None else "")
    col.label(text=f"Into  {into}", icon='OUTLINER_COLLECTION')

    col = layout.column(align=True)
    col.label(text=f"{len(plan.matched)} updated  ·  {len(plan.added)} new  ·  {len(plan.gone)} missing")
    if plan.gone and scene.ac_collect_missing:
        col.label(text=f"Missing objects go to '{plan.target_name}{REMOVED_SUFFIX}' (hidden)"
                  if plan.removed is None else f"Missing objects go to '{plan.removed.name}' (hidden)",
                  icon='INFO')
    elif plan.gone and not scene.ac_clear_missing:
        col.label(text="Missing objects are left as they are (Clear missing objects is off)", icon='INFO')
    if plan.duplicates:
        col.label(text=f"{len(plan.duplicates)} duplicates in the target are left as they are", icon='INFO')
    if plan.offset.length > OFFSET_EPSILON or plan.offset_move.length > OFFSET_EPSILON:
        col.label(text=f"Offset  {format_vector(plan.offset)}", icon='ORIENTATION_GLOBAL')
        if plan.offset_move.length > OFFSET_EPSILON:
            col.label(text=f"The model is first moved by {format_vector(plan.offset_move)}", icon='INFO')
    mapping = material_map(scene)
    mapped = [n for n in plan.incoming if n in mapping]
    if mapped:
        col.label(text=f"{len(mapped)} surfaces get their material from the table", icon='MATERIAL')
    cleanup = [n for n, on in (("merge by distance", scene.ac_merge_by_distance),
                               ("smooth by angle", scene.ac_smooth_by_angle)) if on]
    if cleanup:
        col.label(text="Clean-up: " + ", ".join(cleanup), icon='BRUSH_DATA')

    if not plan.incoming:
        layout.label(text="The FBX has no meshes with materials: nothing to update", icon='ERROR')
    if plan.elsewhere:
        box = layout.box().column(align=True)
        where = sorted(set(plan.elsewhere.values()))
        box.label(text=f"{len(plan.elsewhere)} new surfaces already have objects in "
                       f"{', '.join(where[:3])}{' …' if len(where) > 3 else ''}", icon='ERROR')
        box.label(text=f"Is '{plan.target_name}' the collection that holds the model?")

    if len(wm.odv_ac_check):
        layout.template_list("ODV_UL_ac_check", "", wm, "odv_ac_check", wm, "odv_ac_check_index",
                             rows=min(10, max(3, len(wm.odv_ac_check))))


# ---------------------------------------------------------------------------
# operators
# ---------------------------------------------------------------------------

class ODV_UL_ac_material_map(bpy.types.UIList):
    """Rows of the material mapping table: surface → Blender material."""

    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index=0):
        row = layout.row(align=True)
        row.prop_search(item, "surface", context.scene, "ac_seen_surfaces", text="", icon='NONE')
        row.prop(item, "material", text="")

    def filter_items(self, context, data, propname):
        rows = getattr(data, propname)
        flags = [self.bitflag_filter_item] * len(rows)
        if self.filter_name:
            needle = self.filter_name.lower()
            flags = [self.bitflag_filter_item if needle in row.surface.lower()
                     or (row.material and needle in row.material.name.lower()) else 0 for row in rows]
        order = sorted(range(len(rows)), key=lambda i: rows[i].surface.lower()) if self.use_filter_sort_alpha else []
        return flags, order


class ODV_OT_ac_map_add(bpy.types.Operator):
    bl_idname = "odv.ac_map_add"
    bl_label = "Add mapping"
    bl_description = "Add a row to the material mapping table"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        scene = context.scene
        scene.ac_material_map.add()
        scene.ac_material_map_index = len(scene.ac_material_map) - 1
        return {'FINISHED'}


class ODV_OT_ac_map_remove(bpy.types.Operator):
    bl_idname = "odv.ac_map_remove"
    bl_label = "Remove mapping"
    bl_description = ("Remove the selected row; the surface keeps the material it has now "
                      "and is no longer changed on update")
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        scene = context.scene
        return 0 <= scene.ac_material_map_index < len(scene.ac_material_map)

    def execute(self, context):
        scene = context.scene
        scene.ac_material_map.remove(scene.ac_material_map_index)
        scene.ac_material_map_index = min(scene.ac_material_map_index, len(scene.ac_material_map) - 1)
        return {'FINISHED'}


class ODV_OT_ac_map_fill(bpy.types.Operator):
    bl_idname = "odv.ac_map_fill"
    bl_label = "Add surfaces of the last update"
    bl_description = ("Add a row for every surface of the last update that the table does not list yet, "
                      "with the material its object has now")
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return len(context.scene.ac_seen_surfaces) > 0

    def execute(self, context):
        scene = context.scene
        listed = {row.surface for row in scene.ac_material_map}
        target = bpy.data.collections.get(scene.ac_target_collection)
        current = {}
        if target is not None:
            primary, _dups = objects_by_surface(collection_objects(target))
            current = {name: surface_material(obj) for name, obj in primary.items()}
        added = 0
        for item in scene.ac_seen_surfaces:
            if item.name in listed:
                continue
            row = scene.ac_material_map.add()
            row.surface = item.name
            row.material = current.get(item.name) or bpy.data.materials.get(item.name)
            added += 1
        self.report({'INFO'}, f"{added} surfaces added to the table")
        return {'FINISHED'}


class ODV_OT_ac_box_uv_add(bpy.types.Operator):
    bl_idname = "odv.ac_box_uv_add"
    bl_label = "Add world box UVs"
    bl_description = ("Give every object of the target collection world box-projected UVs (a Geometry Nodes "
                      "modifier, first in the stack), which stay in place over updates; replaces the UV map "
                      "the FBX brings")
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return bpy.data.collections.get(context.scene.ac_target_collection) is not None

    def execute(self, context):
        target = bpy.data.collections.get(context.scene.ac_target_collection)
        added = 0
        for obj in collection_objects(target):
            if obj.type == 'MESH' and not box_uv.modifiers(obj):
                box_uv.add(obj, target.odv_offset_applied)
                added += 1
        self.report({'INFO'}, f"world box UVs added to {added} objects")
        return {'FINISHED'}


class ODV_OT_ac_box_uv_remove(bpy.types.Operator):
    bl_idname = "odv.ac_box_uv_remove"
    bl_label = "Remove world box UVs"
    bl_description = "Remove the world box UV modifier from every object of the target collection"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return bpy.data.collections.get(context.scene.ac_target_collection) is not None

    def execute(self, context):
        target = bpy.data.collections.get(context.scene.ac_target_collection)
        removed = sum(box_uv.remove(obj) for obj in collection_objects(target))
        box_uv.remove_unused_group()
        self.report({'INFO'}, f"world box UVs removed from {removed} objects")
        return {'FINISHED'}


# ---------------------------------------------------------------------------
# reading the model with a progress display (#15)
# ---------------------------------------------------------------------------
#
# A large model takes seconds to read. Rather than a Blender that seems to do
# nothing, a panel over the 3D view says at once what is being read and how far
# it is; the dialog follows when the model is in. Reading the model itself is
# one call into the importer, during which Blender cannot draw, so the bar
# moves from stage to stage rather than smoothly. Clicks while it reads are
# swallowed; Esc cancels.

_loading = None   # the Loading under way, if any


class Loading:
    """prepare_steps() run one stage at a time, with what the panel shows."""

    def __init__(self, scene, report=None):
        self.state = {}
        self.steps = prepare_steps(scene, report, self.state)
        self.fraction, self.label = 0.0, "Starting"
        if scene.ac_source == 'ARCHICAD':
            self.title = "Update from Archicad"
            self.detail = scene.ac_project
        else:
            self.title = "Update model"
            self.detail = os.path.basename(archicad_link.model_path(scene)[0])
        self.plan = None
        self.done = False
        self.area = 0          # as_pointer() of the area to draw in; 0: every 3D view

    def step(self):
        """Run the next stage. True while more remain; then .plan is the result."""
        try:
            self.fraction, self.label = next(self.steps)
            return True
        except StopIteration as done:
            self.plan, self.fraction, self.done = done.value, 1.0, True
            return False

    def cancel(self):
        """Stop and throw away what was imported so far."""
        self.steps.close()
        discard(self.state.get("plan"))
        self.plan, self.done = None, True


def _draw_loading():
    loading = _loading
    context = bpy.context
    if loading is None or context.region is None:
        return
    if loading.area and context.area is not None and context.area.as_pointer() != loading.area:
        return
    progress.draw_panel(context.region, loading.title, loading.detail, loading.label + "…",
                        loading.fraction, context.preferences.system.ui_scale)


def _redraw(context):
    screen = context.window.screen if context.window else context.screen
    for area in (screen.areas if screen else []):
        area.tag_redraw()


def start_loading():
    """Read the model with the progress panel; the dialog comes when it is in."""
    return bpy.ops.odv.ac_load_update('INVOKE_DEFAULT')


class ODV_OT_ac_load_update(bpy.types.Operator):
    bl_idname = "odv.ac_load_update"
    bl_label = "Read the model"
    bl_description = "Read the model with a progress display, then show what the update will change"
    bl_options = {'INTERNAL'}

    def invoke(self, context, event):
        global _loading, _pending
        if _loading is not None:
            return {'CANCELLED'}                # already reading
        discard(_pending)
        _pending = None
        clear_check_list(context.window_manager)
        _loading = Loading(context.scene, self.report)
        _loading.area = context.area.as_pointer() if context.area is not None else 0
        wm = context.window_manager
        self._handler = bpy.types.SpaceView3D.draw_handler_add(_draw_loading, (), 'WINDOW', 'POST_PIXEL')
        self._timer = wm.event_timer_add(0.01, window=context.window)
        wm.progress_begin(0, 100)
        self._status(context)
        wm.modal_handler_add(self)
        _redraw(context)
        return {'RUNNING_MODAL'}

    def modal(self, context, event):
        global _pending
        loading = _loading
        if event.type == 'ESC' and event.value == 'PRESS':
            self._finish(context)
            loading.cancel()
            self.report({'INFO'}, "Update canceled; the scene is as it was")
            return {'CANCELLED'}
        if event.type != 'TIMER':
            return {'RUNNING_MODAL'}            # no second click while the model is read
        try:
            more = loading.step()
        except Exception as error:
            self._finish(context)
            loading.cancel()
            self.report({'ERROR'}, f"Reading the model failed: {error}")
            traceback.print_exc()
            return {'CANCELLED'}
        if more:
            context.window_manager.progress_update(int(loading.fraction * 100))
            self._status(context)
            _redraw(context)
            return {'RUNNING_MODAL'}
        self._finish(context)
        if loading.plan is None:
            return {'CANCELLED'}
        _pending = loading.plan
        try:
            bpy.ops.odv.ac_update_from_fbx('INVOKE_DEFAULT', check=True, prepared=True)
        except RuntimeError as error:
            discard(_pending)
            _pending = None
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        return {'FINISHED'}

    def _status(self, context):
        if context.workspace is not None and _loading is not None:
            context.workspace.status_text_set(f"{_loading.title}: {_loading.label}…   Esc to cancel")

    def _finish(self, context):
        global _loading
        wm = context.window_manager
        wm.event_timer_remove(self._timer)
        bpy.types.SpaceView3D.draw_handler_remove(self._handler, 'WINDOW')
        wm.progress_end()
        if context.workspace is not None:
            context.workspace.status_text_set(None)
        _loading = None
        _redraw(context)


class ODV_OT_ac_update_from_fbx(bpy.types.Operator):
    bl_idname = "odv.ac_update_from_fbx"
    bl_label = "Update model from FBX"
    bl_description = ("Import the FBX and update the objects in the target collection, "
                      "keeping their materials, pass indices, modifiers and custom properties. "
                      "With Check before update on, shows what will change and asks first")
    bl_options = {'REGISTER', 'UNDO'}

    check: bpy.props.BoolProperty(
        name="Check", default=False, options={'HIDDEN', 'SKIP_SAVE'},
        description="Show the dialog even with Check before update off (a send from Archicad)")
    prepared: bpy.props.BoolProperty(
        name="Prepared", default=False, options={'HIDDEN', 'SKIP_SAVE'},
        description="The model has been read already (by Read the model): show the dialog")

    @classmethod
    def poll(cls, context):
        problem = archicad_link.model_path(context.scene)[1]
        if problem:
            cls.poll_message_set(problem)
            return False
        return True

    def invoke(self, context, event):
        global _pending
        scene = context.scene
        if not (scene.ac_confirm_update or self.check):
            return self.execute(context)
        if not self.prepared:
            # read the model with a progress display first; that comes back here, prepared
            start_loading()
            return {'CANCELLED'}
        if not plan_valid(_pending, scene):
            discard(_pending)
            _pending = None
            self.report({'ERROR'}, "The model read for the update is gone or out of date: update again")
            return {'CANCELLED'}
        fill_check_list(context.window_manager, _pending, scene)
        return context.window_manager.invoke_props_dialog(
            self, width=460, title="Update model from FBX", confirm_text="Update")

    def draw(self, context):
        if _pending is None:
            self.layout.label(text="Nothing prepared")
            return
        draw_check(self.layout, _pending, context.scene, context.window_manager)

    def cancel(self, context):
        global _pending
        discard(_pending)
        _pending = None
        clear_check_list(context.window_manager)

    def execute(self, context):
        global _pending
        scene = context.scene
        plan, _pending = _pending, None
        clear_check_list(context.window_manager)
        if not plan_valid(plan, scene):
            if plan is not None:
                discard(plan)
            plan = prepare(scene, self.report)
            if plan is None:
                return {'CANCELLED'}
        result = apply(plan, scene)
        report_result(self.report, plan, result)
        return {'FINISHED'}


class ODV_OT_ac_apply_offset(bpy.types.Operator):
    bl_idname = "odv.ac_apply_offset"
    bl_label = "Move model"
    bl_description = ("Move the model in the target collection to its offset now, "
                      "instead of at the next update")
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        target = bpy.data.collections.get(context.scene.ac_target_collection)
        return target is not None and offset_pending(target)

    def execute(self, context):
        target = bpy.data.collections.get(context.scene.ac_target_collection)
        moved = sync_offset(target)
        self.report({'INFO'}, f"model moved by {format_vector(moved)}")
        return {'FINISHED'}


_copy_offset_items = []   # kept alive: Blender does not copy the strings of dynamic enum items


def copy_offset_sources(self, context):
    target_name = context.scene.ac_target_collection if context else ""
    _copy_offset_items.clear()
    for col in sorted(bpy.data.collections, key=lambda c: c.name):
        if col.name == target_name or not col.is_property_set("odv_offset"):
            continue
        _copy_offset_items.append(
            (col.name, col.name, f"Offset {format_vector(col.odv_offset)}"))
    if not _copy_offset_items:
        _copy_offset_items.append(('NONE', "No other collection has an offset", ""))
    return _copy_offset_items


class ODV_OT_ac_copy_offset(bpy.types.Operator):
    bl_idname = "odv.ac_copy_offset"
    bl_label = "Copy offset from"
    bl_description = ("Set the target collection's offset to another collection's, "
                      "for example the shared shift of a far-from-origin project")
    bl_options = {'REGISTER', 'UNDO'}
    bl_property = "source"

    source: bpy.props.EnumProperty(name="Collection", items=copy_offset_sources)

    @classmethod
    def poll(cls, context):
        return bpy.data.collections.get(context.scene.ac_target_collection) is not None

    def execute(self, context):
        target = bpy.data.collections.get(context.scene.ac_target_collection)
        source = bpy.data.collections.get(self.source)
        if source is None:
            return {'CANCELLED'}
        target.odv_offset = source.odv_offset
        self.report({'INFO'}, f"offset {format_vector(target.odv_offset)} from '{source.name}'"
                              + ("; Move model or update to apply it" if offset_pending(target) else ""))
        return {'FINISHED'}


class ODV_OT_ac_reindex(bpy.types.Operator):
    bl_idname = "odv.ac_reindex"
    bl_label = "Assign pass indices"
    bl_description = "Give every object in the target collection a unique pass index"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        target = bpy.data.collections.get(context.scene.ac_target_collection)
        if target is None:
            self.report({'ERROR'}, "Target collection not found")
            return {'CANCELLED'}
        for i, obj in enumerate(sorted(target.objects, key=lambda o: o.name), start=1):
            obj.pass_index = i
            for mat in obj.data.materials:
                if mat:
                    mat.pass_index = i
        self.report({'INFO'}, f"indexed {len(target.objects)} objects")
        return {'FINISHED'}


class ODV_PT_ac_fbx_updater(bpy.types.Panel):
    bl_label = "Archicad FBX Updater"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "odv"

    def draw(self, context):
        s = context.scene
        layout = self.layout
        archicad_link.draw_source(layout, s)
        if s.ac_target_collection and bpy.data.collections.get(s.ac_target_collection) is None:
            col = layout.column(align=True)
            col.label(text=f"Target '{s.ac_target_collection}' not in this file:", icon='ERROR')
            col.label(text="it will be created, every surface added as new")

        box = layout.box()
        box.label(text="Options")
        box.prop(s, "ac_confirm_update")
        box.prop(s, "ac_clear_missing")
        box.prop(s, "ac_collect_missing")
        box.prop(s, "ac_autoindex")

        box = layout.box()
        box.label(text="Clean-up")
        row = box.row(heading="Merge by distance")
        row.prop(s, "ac_merge_by_distance", text="")
        sub = row.row()
        sub.active = s.ac_merge_by_distance
        sub.prop(s, "ac_merge_distance", text="")
        row = box.row(heading="Smooth by angle")
        row.prop(s, "ac_smooth_by_angle", text="")
        sub = row.row()
        sub.active = s.ac_smooth_by_angle
        sub.prop(s, "ac_smooth_angle", text="")

        target = bpy.data.collections.get(s.ac_target_collection)
        if target is not None and offset_pending(target):
            layout.label(text="Offset changed: the model moves at the next update", icon='INFO')

        col = layout.column()
        if s.ac_source == 'ARCHICAD':
            col.operator("odv.ac_update_from_fbx", icon='FILE_REFRESH', text="Update model from Archicad")
        else:
            col.operator("odv.ac_update_from_fbx", icon='FILE_REFRESH')
        col.operator("odv.ac_reindex", icon='MATERIAL')


class ODV_PT_ac_fbx_updater_offset(bpy.types.Panel):
    """The target collection's offset (#11); rarely changed, so closed by default."""
    bl_label = "Offset"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "odv"
    bl_parent_id = "ODV_PT_ac_fbx_updater"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        layout = self.layout
        target = bpy.data.collections.get(context.scene.ac_target_collection)
        if target is None:
            layout.label(text="Set after the first update creates the target", icon='INFO')
            return
        col = layout.column()
        col.prop(target, "odv_offset", text=f"{target.name}")
        row = layout.row(align=True)
        row.operator_menu_enum("odv.ac_copy_offset", "source", text="Copy from", icon='COPYDOWN')
        row.operator("odv.ac_apply_offset", icon='ORIENTATION_GLOBAL')
        if offset_pending(target):
            layout.label(text=f"To move: {format_vector(offset_delta(target))}", icon='INFO')


class ODV_PT_ac_fbx_updater_materials(bpy.types.Panel):
    """The material mapping table (#6); closed by default."""
    bl_label = "Materials"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "odv"
    bl_parent_id = "ODV_PT_ac_fbx_updater"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        s = context.scene
        layout = self.layout
        row = layout.row()
        row.template_list("ODV_UL_ac_material_map", "", s, "ac_material_map", s, "ac_material_map_index",
                          rows=4)
        col = row.column(align=True)
        col.operator("odv.ac_map_add", icon='ADD', text="")
        col.operator("odv.ac_map_remove", icon='REMOVE', text="")
        layout.operator("odv.ac_map_fill", icon='IMPORT')
        if not s.ac_seen_surfaces:
            layout.label(text="Surfaces to pick from appear after an update", icon='INFO')

        box = layout.box()
        box.label(text="World box UVs (1 unit = 1 m)", icon='UV')
        box.prop(s, "ac_box_uv_new")
        row = box.row(align=True)
        row.operator("odv.ac_box_uv_add", text="Add to all", icon='ADD')
        row.operator("odv.ac_box_uv_remove", text="Remove", icon='REMOVE')


class ODV_PT_ac_fbx_updater_collections(bpy.types.Panel):
    """The collections the updater works with; rarely changed, so closed by default."""
    bl_label = "Collections"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "odv"
    bl_parent_id = "ODV_PT_ac_fbx_updater"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        s = context.scene
        col = self.layout.column()
        col.prop(s, "ac_target_collection")
        col.prop(s, "ac_temp_collection")


# ---------------------------------------------------------------------------

classes = (
    ODV_PG_ac_check_item,
    ODV_UL_ac_check,
    ODV_PG_ac_name,
    ODV_PG_ac_material_map,
    ODV_UL_ac_material_map,
    ODV_OT_ac_map_add,
    ODV_OT_ac_map_remove,
    ODV_OT_ac_map_fill,
    ODV_OT_ac_box_uv_add,
    ODV_OT_ac_box_uv_remove,
    ODV_OT_ac_load_update,
    ODV_OT_ac_update_from_fbx,
    ODV_OT_ac_apply_offset,
    ODV_OT_ac_copy_offset,
    ODV_OT_ac_reindex,
    ODV_PT_ac_fbx_updater,
    ODV_PT_ac_fbx_updater_offset,
    ODV_PT_ac_fbx_updater_materials,
    ODV_PT_ac_fbx_updater_collections,
)


def register():
    bpy.types.Scene.ac_fbx_path = bpy.props.StringProperty(
        name="FBX", subtype='FILE_PATH',
        description="FBX file saved from Archicad (an OBJ from Send to Blender works too)")
    bpy.types.Scene.ac_target_collection = bpy.props.StringProperty(
        name="Target", default="ARCHICAD MODEL",
        description="Collection that holds the Archicad model in the scene; created on the first update if missing")
    bpy.types.Scene.ac_temp_collection = bpy.props.StringProperty(
        name="Temp", default="__TEMP_FBX__",
        description="Working collection for the import, emptied after each update; don't render it")
    bpy.types.Scene.ac_clear_missing = bpy.props.BoolProperty(
        name="Clear missing objects", default=True,
        description="Empty the mesh of objects no longer in the FBX instead of deleting them")
    bpy.types.Scene.ac_collect_missing = bpy.props.BoolProperty(
        name="Collect missing objects", default=False,
        description=("Move objects no longer in the FBX into a hidden collection inside the target "
                     "('<Target> — removed'), and back into the target when their surface returns"))
    bpy.types.Scene.ac_box_uv_new = bpy.props.BoolProperty(
        name="For new objects", default=False,
        description=("Give objects that an update adds world box-projected UVs (a Geometry Nodes modifier), "
                     "which stay in place over updates"))
    bpy.types.Scene.ac_autoindex = bpy.props.BoolProperty(
        name="Auto pass index for new", default=True,
        description="Give each new object the lowest pass index not yet used in the target collection")
    bpy.types.Scene.ac_merge_by_distance = bpy.props.BoolProperty(
        name="Merge by distance", default=False,
        description=("Weld vertices closer than the distance and remove faces without area, "
                     "so each surface is connected instead of separate triangles"))
    bpy.types.Scene.ac_merge_distance = bpy.props.FloatProperty(
        name="Distance", default=0.0001, min=0.0, soft_max=0.01, precision=5,
        subtype='DISTANCE', unit='LENGTH',
        description="Vertices closer than this are welded")
    bpy.types.Scene.ac_smooth_by_angle = bpy.props.BoolProperty(
        name="Smooth by angle", default=False,
        description=("Shade smooth, sharp where faces meet at more than the angle. "
                     "Replaces the normals from the FBX; works on welded surfaces, so use it with Merge by distance"))
    bpy.types.Scene.ac_smooth_angle = bpy.props.FloatProperty(
        name="Angle", default=radians(30.0), min=0.0, max=radians(180.0),
        subtype='ANGLE',
        description="Edges between faces meeting at more than this angle stay sharp")
    bpy.types.Scene.ac_confirm_update = bpy.props.BoolProperty(
        name="Check before update", default=True,
        description=("Import first and show what the update will change (updated, new and missing surfaces); "
                     "the scene changes only when you confirm"))
    bpy.types.Collection.odv_offset = bpy.props.FloatVectorProperty(
        name="Offset", size=3, subtype='TRANSLATION', unit='LENGTH',
        description=("Added to the FBX coordinates on every update into this collection: "
                     "to bring a model far from the origin close to it, or to place versions next to each other"))
    bpy.types.Collection.odv_offset_applied = bpy.props.FloatVectorProperty(
        name="Offset applied", size=3, subtype='TRANSLATION', unit='LENGTH', options={'HIDDEN'},
        description="The offset the model in this collection has now")
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.Scene.ac_material_map = bpy.props.CollectionProperty(
        type=ODV_PG_ac_material_map, name="Material mapping",
        description="Archicad surface → Blender material, applied on every update")
    bpy.types.Scene.ac_material_map_index = bpy.props.IntProperty()
    bpy.types.Scene.ac_seen_surfaces = bpy.props.CollectionProperty(
        type=ODV_PG_ac_name, options={'HIDDEN'}, description="The surfaces of the last update")
    bpy.types.WindowManager.odv_ac_check = bpy.props.CollectionProperty(type=ODV_PG_ac_check_item)
    bpy.types.WindowManager.odv_ac_check_index = bpy.props.IntProperty()
    archicad_link.register()


def unregister():
    global _pending
    archicad_link.unregister()
    discard(_pending)
    _pending = None
    del bpy.types.WindowManager.odv_ac_check
    del bpy.types.WindowManager.odv_ac_check_index
    del bpy.types.Scene.ac_material_map
    del bpy.types.Scene.ac_material_map_index
    del bpy.types.Scene.ac_seen_surfaces
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
    del bpy.types.Scene.ac_confirm_update
    del bpy.types.Collection.odv_offset
    del bpy.types.Collection.odv_offset_applied
    del bpy.types.Scene.ac_fbx_path
    del bpy.types.Scene.ac_target_collection
    del bpy.types.Scene.ac_temp_collection
    del bpy.types.Scene.ac_clear_missing
    del bpy.types.Scene.ac_collect_missing
    del bpy.types.Scene.ac_box_uv_new
    del bpy.types.Scene.ac_autoindex
    del bpy.types.Scene.ac_merge_by_distance
    del bpy.types.Scene.ac_merge_distance
    del bpy.types.Scene.ac_smooth_by_angle
    del bpy.types.Scene.ac_smooth_angle

