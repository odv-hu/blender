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

With *Open the update when sent* (on by default), a timer watches the notes:
when the project that a scene in one of Blender's windows follows is sent
again, the updater's dialog opens in that window, and *Update* applies it.
While such a scene is shown, Blender keeps a note of its own,
`<temp>/odv/archicad/blender/<pid>.json`, naming the projects it waits for;
the Archicad add-on reads it after a send and brings this Blender's window to
the front.
"""

import json
import os
import tempfile
import time
import traceback

import bpy

HANDOFF_FORMAT = 1
SUBFOLDER = ("odv", "archicad")
# Overrides the folders searched for notes (tests).
FOLDER_ENV = "ODV_ARCHICAD_HANDOFF"

CACHE_SECONDS = 1.0
_cache = {"time": -1e9, "exports": []}

# Blender's own note for the Archicad add-on: the projects it waits for.
LISTENER_SUBFOLDER = "blender"
LISTENER_REFRESH_SECONDS = 5.0      # the add-on ignores notes older than 120 s
WATCH_SECONDS = 0.5
_listener = {"projects": None, "written": -1e9, "paths": set()}
_seen = {}                           # {project: sent_unix of the last send seen}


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
# opening the update when a project is sent
# ---------------------------------------------------------------------------

def waiting_scenes(window_manager):
    """[(window, scene)] of Blender's windows whose scene follows a project with
    *Open the update when sent* on."""
    if window_manager is None:
        return []
    found = []
    for win in window_manager.windows:
        sc = win.scene
        if sc is not None and sc.ac_source == 'ARCHICAD' and sc.ac_project and sc.ac_open_on_send:
            found.append((win, sc))
    return found


def listener_paths():
    return [os.path.join(folder, LISTENER_SUBFOLDER, f"{os.getpid()}.json") for folder in handoff_folders()]


def write_listener(projects, now=None, force=False):
    """Keep Blender's note for the Archicad add-on up to date: written while any
    project is waited for (refreshed every few seconds), removed otherwise."""
    now = time.time() if now is None else now
    projects = sorted(set(projects))
    paths = set(listener_paths())
    if (not force and projects == _listener["projects"] and paths == _listener["paths"]
            and now - _listener["written"] < LISTENER_REFRESH_SECONDS):
        return
    stale = _listener["paths"] - paths
    _listener.update(projects=projects, written=now, paths=paths)
    for path in stale:
        _remove(path)
    if not projects:
        for path in paths:
            _remove(path)
        return
    data = {"format": HANDOFF_FORMAT, "pid": os.getpid(), "updated_unix": int(now), "projects": projects,
            "blender": bpy.app.version_string}
    text = json.dumps(data, ensure_ascii=False)
    for path in paths:
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(text)
            os.replace(tmp, path)
        except OSError:
            pass


def remove_listener():
    for path in set(_listener["paths"]) | set(listener_paths()):
        _remove(path)
    _listener.update(projects=None, written=-1e9, paths=set())


def _remove(path):
    try:
        os.remove(path)
    except OSError:
        pass


def new_sends(waiting, found):
    """The (window, scene) pairs whose project was sent since it was last seen. The
    first time a project is seen (Blender started, a scene starts following it),
    its last send is only remembered, so an old send opens nothing. One dialog
    per project, even if several windows show it."""
    opened, due = set(), []
    for win, sc in waiting:
        export = found.get(sc.ac_project)
        if export is None:
            continue
        sent = export.get("sent_unix", 0) or 0
        last = _seen.get(sc.ac_project)
        if last is None or sent > last:
            _seen[sc.ac_project] = sent
        if last is None or sent <= last or sc.ac_project in opened:
            continue
        if not os.path.isfile(export.get("model", "")):
            continue
        opened.add(sc.ac_project)
        due.append((win, sc))
    return due


def busy():
    """True while Blender should not be interrupted by a dialog: a render or a bake."""
    for job in ('RENDER', 'RENDER_PREVIEW', 'OBJECT_BAKE', 'COMPOSITE'):
        try:
            if bpy.app.is_job_running(job):
                return True
        except (TypeError, ValueError):
            pass
    return False


def open_update(win):
    """Start the update in the window, over its largest 3D view, else its largest
    area: the model is read with a progress panel there, then the dialog opens
    (as with Check before update)."""
    screen = win.screen
    areas = sorted(screen.areas, key=lambda a: (a.type != 'VIEW_3D', -a.width * a.height))
    if not areas:
        return False
    area = areas[0]
    region = next((r for r in area.regions if r.type == 'WINDOW'), None)
    with bpy.context.temp_override(window=win, screen=screen, area=area, region=region):
        bpy.ops.odv.ac_update_from_fbx('INVOKE_DEFAULT', check=True)
    return True


def watch():
    """One tick of the timer: keep Blender's note, open the dialog for a new send.
    Returns the projects a dialog was opened for. During a render or a bake the
    send is only noted; the update can be started by hand afterwards."""
    waiting = waiting_scenes(bpy.context.window_manager)
    write_listener([sc.ac_project for _win, sc in waiting])
    if not waiting:
        return []
    due = new_sends(waiting, {e["project"]: e for e in exports(refresh=True)})
    if not due or busy():
        return []
    opened = []
    for win, sc in due:
        if open_update(win):
            opened.append(sc.ac_project)
    return opened


def _tick():
    try:
        watch()
    except Exception:
        traceback.print_exc()
    return WATCH_SECONDS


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
    layout.prop(scene, "ac_open_on_send")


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
    bpy.types.Scene.ac_open_on_send = bpy.props.BoolProperty(
        name="Open the update when sent", default=True,
        description=("When Archicad sends this project, open the update dialog here (Send to Blender also "
                     "brings this window to the front). Nothing changes until you click Update"))
    for c in classes:
        bpy.utils.register_class(c)
    if not bpy.app.timers.is_registered(_tick):
        bpy.app.timers.register(_tick, first_interval=1.0, persistent=True)


def unregister():
    if bpy.app.timers.is_registered(_tick):
        bpy.app.timers.unregister(_tick)
    remove_listener()
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
    del bpy.types.Scene.ac_source
    del bpy.types.Scene.ac_project
    del bpy.types.Scene.ac_open_on_send
