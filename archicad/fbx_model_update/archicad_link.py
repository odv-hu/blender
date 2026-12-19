"""Models sent from Archicad with the *Send to Blender* add-on (archicad/send_to_blender/).

The add-on writes the model of Archicad's 3D window as OBJ + MTL, by default to
`<temp>/odv/archicad/<project>.obj`, or next to the project file as
`<project>_blender.obj`, and leaves a small JSON note per project in
`<temp>/odv/archicad/` that names the OBJ, when it was sent and how much it
holds.

With the source *Archicad*, the updater follows a project by its name: every
update reads the project's note and imports the model it names, so nothing has
to be picked in a file browser, whether the model went to the temp folder or
next to the project file. The update itself stays manual.
"""

import json
import os
import tempfile
import time

import bpy

HANDOFF_FORMAT = 1
SUBFOLDER = ("odv", "archicad")
# Overrides the folders searched for notes (tests).
FOLDER_ENV = "ODV_ARCHICAD_HANDOFF"

CACHE_SECONDS = 1.0
_cache = {"time": -1e9, "exports": []}


def handoff_folders():
    """Existing folders that can hold notes: Archicad's temp folder and Blender's
    may be named by different environment variables, so look in each."""
    override = os.environ.get(FOLDER_ENV)
    if override:
        return [override] if os.path.isdir(override) else []
    roots = [tempfile.gettempdir()]
    for var in ("TMP", "TEMP"):
        if os.environ.get(var):
            roots.append(os.environ[var])
    if os.environ.get("LOCALAPPDATA"):
        roots.append(os.path.join(os.environ["LOCALAPPDATA"], "Temp"))
    folders, seen = [], set()
    for root in roots:
        folder = os.path.join(root, *SUBFOLDER)
        key = os.path.normcase(os.path.abspath(folder))
        if key not in seen and os.path.isdir(folder):
            seen.add(key)
            folders.append(folder)
    return folders


def read_note(path):
    """The note's contents, or None if it is not a note of this format."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("format") != HANDOFF_FORMAT:
        return None
    if not data.get("project") or not data.get("model"):
        return None
    data["note"] = path
    return data


def exports(refresh=False):
    """The last model sent for each project, newest first (a list of dicts)."""
    now = time.monotonic()
    if not refresh and now - _cache["time"] < CACHE_SECONDS:
        return _cache["exports"]
    found = {}
    for folder in handoff_folders():
        try:
            names = os.listdir(folder)
        except OSError:
            continue
        for name in names:
            if not name.lower().endswith(".json"):
                continue
            data = read_note(os.path.join(folder, name))
            if data is None:
                continue
            known = found.get(data["project"])
            if known is None or data.get("sent_unix", 0) > known.get("sent_unix", 0):
                found[data["project"]] = data
    result = sorted(found.values(), key=lambda d: d.get("sent_unix", 0), reverse=True)
    _cache["time"], _cache["exports"] = now, result
    return result


def export_for(project, refresh=False):
    return next((e for e in exports(refresh) if e["project"] == project), None)


def model_path(scene, refresh=False):
    """(path, problem): the file the scene updates from, or why there is none."""
    if scene.ac_source == 'ARCHICAD':
        if not scene.ac_project:
            return "", "Choose the Archicad project first"
        export = export_for(scene.ac_project, refresh)
        if export is None:
            return "", f"Nothing sent from Archicad for '{scene.ac_project}' yet: use Send to Blender in Archicad"
        return export["model"], ""
    if not scene.ac_fbx_path:
        return "", "No FBX file selected"
    return bpy.path.abspath(scene.ac_fbx_path), ""


def describe(export):
    """One line for the panel: when it was sent and what it holds."""
    sent = export.get("sent_unix")
    if sent:
        t = time.localtime(sent)
        today = time.localtime()
        when = time.strftime("%H:%M" if t[:3] == today[:3] else "%d %b %H:%M", t)
    else:
        when = "?"
    where = "next to the project" if export.get("kept") else "temp folder"
    return f"Sent {when} · {export.get('elements', '?')} elements · {export.get('surfaces', '?')} surfaces · {where}"


# ---------------------------------------------------------------------------
# UI
# ---------------------------------------------------------------------------

class ODV_OT_ac_pick_project(bpy.types.Operator):
    bl_idname = "odv.ac_pick_project"
    bl_label = "Use Archicad project"
    bl_description = "Update from the model this Archicad project sends to Blender"
    bl_options = {'REGISTER', 'UNDO'}

    project: bpy.props.StringProperty()

    def execute(self, context):
        context.scene.ac_source = 'ARCHICAD'
        context.scene.ac_project = self.project
        return {'FINISHED'}


class ODV_MT_ac_archicad_projects(bpy.types.Menu):
    bl_idname = "ODV_MT_ac_archicad_projects"
    bl_label = "Archicad projects"

    def draw(self, context):
        layout = self.layout
        found = exports(refresh=True)
        if not found:
            layout.label(text="Nothing sent from Archicad yet", icon='INFO')
            return
        for export in found:
            op = layout.operator("odv.ac_pick_project", text=export["project"], icon='FILE_3D')
            op.project = export["project"]


def draw_source(layout, scene):
    """The source rows at the top of the updater's panel."""
    layout.row(align=True).prop(scene, "ac_source", expand=True)
    if scene.ac_source == 'FILE':
        layout.prop(scene, "ac_fbx_path")
        return
    layout.menu("ODV_MT_ac_archicad_projects", text=scene.ac_project or "Choose project…", icon='FILE_3D')
    if not scene.ac_project:
        return
    export = export_for(scene.ac_project)
    if export is None:
        layout.label(text="Nothing sent for this project yet", icon='ERROR')
    elif not os.path.isfile(export["model"]):
        layout.label(text="Its last model is gone: send it again", icon='ERROR')
    else:
        layout.label(text=describe(export), icon='CHECKMARK')


classes = (ODV_OT_ac_pick_project, ODV_MT_ac_archicad_projects)


def register():
    bpy.types.Scene.ac_source = bpy.props.EnumProperty(
        name="Source",
        items=(
            ('FILE', "File", "Update from an FBX (or OBJ) file saved from Archicad"),
            ('ARCHICAD', "Archicad", "Update from the model an Archicad project sent with Send to Blender; "
                                     "no file to pick"),
        ),
        default='FILE')
    bpy.types.Scene.ac_project = bpy.props.StringProperty(
        name="Archicad project",
        description="The Archicad project whose model the update reads, as Send to Blender names it")
    for c in classes:
        bpy.utils.register_class(c)


def unregister():
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
    del bpy.types.Scene.ac_source
    del bpy.types.Scene.ac_project
