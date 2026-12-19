"""Headless test of *Open the update when sent* in the updater's Archicad source:
Blender's note for the Archicad add-on, and the dialog for a new send.

Build the writer test program (see tests/send_to_blender_writer.cpp), unpack the
built extension into a folder named odv_tools, then run either

    blender --factory-startup -b --python-exit-code 1 --python tests/test_send_to_blender_open.py -- <parent of odv_tools> <output folder> <writer>
    python3 tests/test_send_to_blender_open.py -- <parent of odv_tools> <output folder> <writer>   (bpy module)

With a Blender application, set BLENDER_USER_RESOURCES to an empty folder of its
own (see #23). Notes and models are written by the test into a folder the
updater is pointed at, as the add-on writes them. Windows and the dialog are
stand-ins: a background Blender has no window. It checks: the option is on by
default and the timer is registered; only scenes shown in a window that follow
a project with the option on are waiting; Blender's note names its process and
the projects, is refreshed, is removed when nothing waits and on unregister,
and the add-on's own code (the writer's `pick`) picks this Blender from it, and
not for another project or once the note is stale; a project's first send seen
opens nothing, a new send opens the dialog once (one per project, also with two
windows), not for a model that is gone, not during a render; the operator shows
the dialog for a send even with *Check before update* off, and runs straight
away without it as before; a model sent again while the dialog was open makes
the prepared update stale, so the newer model is imported.
Not covered: the add-on in Archicad, Blender's real window coming to the front,
the dialog drawn in a real window.
It never opens or saves a .blend. Exit code 1 if a check fails.
"""
import json
import os
import shutil
import subprocess
import sys
import time
from types import SimpleNamespace

import bpy

args = sys.argv[sys.argv.index("--") + 1:]
PKG_PARENT, OUT, WRITER = args[0], os.path.abspath(args[1]), os.path.abspath(args[2])
shutil.rmtree(OUT, ignore_errors=True)
os.makedirs(OUT)
NOTES = os.path.join(OUT, "handoff")
os.makedirs(NOTES)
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


PROJECT, OTHER = "Családi ház", "Iroda"
CUBE = """mtllib {name}.mtl
o Paint
v 0 0 0
v 1 0 0
v 1 1 0
v 0 1 0
v 0 0 {h}
v 1 0 {h}
v 1 1 {h}
v 0 1 {h}
usemtl Paint
f 1 4 3 2
f 5 6 7 8
f 1 2 6 5
f 2 3 7 6
f 3 4 8 7
f 4 1 5 8
"""


def send(project, sent, height=1.0):
    """What Send to Blender leaves behind: the model and the note naming it."""
    base = project.replace(" ", "_")
    obj = os.path.join(OUT, base + ".obj")
    with open(obj, "w", encoding="utf-8") as f:
        f.write(CUBE.format(name=base, h=height))
    with open(os.path.join(OUT, base + ".mtl"), "w", encoding="utf-8") as f:
        f.write("newmtl Paint\nKd 0.8 0.7 0.5\n")
    note = {"format": 1, "project": project, "project_file": "", "model": obj, "sent": "", "sent_unix": sent,
            "elements": 1, "surfaces": 1, "faces": 6, "kept": False, "archicad": "30"}
    with open(os.path.join(NOTES, base + ".json"), "w", encoding="utf-8") as f:
        json.dump(note, f, ensure_ascii=False)
    link._cache["time"] = -1e9
    return obj


def pick(project, notes):
    r = subprocess.run([WRITER, "pick", project] + notes, capture_output=True, text=True)
    return int(r.stdout.strip() or -1)


scene = bpy.context.scene
scene.ac_target_collection = "MODEL"
other_scene = bpy.data.scenes.new("Other")

# --- 1. defaults --------------------------------------------------------------------
check("Open the update when sent: on by default", scene.ac_open_on_send is True)
check("timer registered", bpy.app.timers.is_registered(link._tick))

# --- 2. which scenes wait -----------------------------------------------------------
win = SimpleNamespace(scene=scene, name="main")
wm = SimpleNamespace(windows=[win, SimpleNamespace(scene=other_scene)])
check("nothing waits while the scene updates from a file", link.waiting_scenes(wm) == [])
scene.ac_source, scene.ac_project = 'ARCHICAD', PROJECT
check("a shown scene that follows a project waits", link.waiting_scenes(wm) == [(win, scene)])
scene.ac_open_on_send = False
check("not with the option off", link.waiting_scenes(wm) == [])
scene.ac_open_on_send = True
other_scene.ac_source, other_scene.ac_project = 'ARCHICAD', OTHER
check("a scene in no window does not wait", [s for _w, s in link.waiting_scenes(SimpleNamespace(windows=[win]))] == [scene])

# --- 3. Blender's note for the add-on --------------------------------------------------
note_path = os.path.join(NOTES, "blender", f"{os.getpid()}.json")
link.write_listener([PROJECT, PROJECT])
data = json.load(open(note_path, encoding="utf-8")) if os.path.exists(note_path) else {}
check("note written: format, process id, projects once",
      data.get("format") == 1 and data.get("pid") == os.getpid() and data.get("projects") == [PROJECT], str(data))
check("project name kept as UTF-8 in the file", PROJECT.encode("utf-8") in open(note_path, "rb").read())
check("the add-on picks this Blender for the project", pick(PROJECT, [note_path]) == os.getpid())
check("but not for another project", pick(OTHER, [note_path]) == 0)
first = os.path.getmtime(note_path)
link.write_listener([PROJECT])
check("not rewritten within a few seconds", os.path.getmtime(note_path) == first)
link.write_listener([PROJECT], now=time.time() + link.LISTENER_REFRESH_SECONDS + 1)
check("refreshed after a few seconds", json.load(open(note_path, encoding="utf-8"))["updated_unix"] > data["updated_unix"])
stale = dict(data, updated_unix=int(time.time()) - 600)
stale_path = os.path.join(OUT, "stale.json")
json.dump(stale, open(stale_path, "w", encoding="utf-8"), ensure_ascii=False)
check("the add-on ignores a stale note", pick(PROJECT, [stale_path]) == 0)
link.write_listener([])
check("removed when nothing waits", not os.path.exists(note_path))
link.write_listener([PROJECT])
check("the scan of notes ignores Blender's own note", [e["project"] for e in link.exports(refresh=True)] == [])

# --- 4. new sends ------------------------------------------------------------------
link._seen.clear()
send(PROJECT, 1000)
found = {e["project"]: e for e in link.exports(refresh=True)}
check("first send seen: nothing opens", link.new_sends([(win, scene)], found) == [])
check("same send again: nothing opens", link.new_sends([(win, scene)], found) == [])
send(PROJECT, 1010, 2.0)
found = {e["project"]: e for e in link.exports(refresh=True)}
win2 = SimpleNamespace(scene=scene, name="second")
due = link.new_sends([(win, scene), (win2, scene)], found)
check("a new send opens the dialog once, in the first window", due == [(win, scene)], str(due))
check("and only once", link.new_sends([(win, scene)], found) == [])
obj = send(PROJECT, 1020)
os.remove(obj)
found = {e["project"]: e for e in link.exports(refresh=True)}
check("not for a model that is gone", link.new_sends([(win, scene)], found) == [])

# watch() with stand-ins for the window manager, the dialog and the render state
opened, real = [], (link.waiting_scenes, link.open_update, link.busy)
link.waiting_scenes = lambda _wm: [(win, scene)]
link.open_update = lambda w: opened.append(w.name) or True
link.busy = lambda: True
send(PROJECT, 1030)
check("during a render: nothing opens", link.watch() == [] and opened == [])
link.busy = lambda: False
send(PROJECT, 1040)
check("after it: the next send opens it", link.watch() == [PROJECT] and opened == ["main"], str(opened))
link.waiting_scenes, link.open_update, link.busy = real

# --- 5. the operator: dialog for a send even with Check before update off -----------------
class WM:
    """The real window manager, with the dialog recorded instead of shown."""
    def __init__(self):
        self.dialogs = []

    def __getattr__(self, name):
        return getattr(bpy.context.window_manager, name)

    def invoke_props_dialog(self, op, **kw):
        self.dialogs.append(kw.get("confirm_text"))
        return {'RUNNING_MODAL'}


def invoke(check_flag):
    wm = WM()
    ran = []
    op = SimpleNamespace(check=check_flag, report=lambda *a: None, execute=lambda ctx: ran.append(1) or {'FINISHED'})
    ctx = SimpleNamespace(scene=scene, window_manager=wm)
    result = fu.ODV_OT_ac_update_from_fbx.invoke(op, ctx, None)
    return result, wm.dialogs, ran


scene.ac_confirm_update = False
send(PROJECT, 1050, 1.0)
result, dialogs, ran = invoke(True)
check("a send opens the dialog with Check before update off", dialogs == ["Update"] and not ran
      and fu._pending is not None, str((result, dialogs, ran)))
plan = fu._pending
check("the prepared update is valid", fu.plan_valid(plan, scene))
time.sleep(1.1)
send(PROJECT, 1060, 3.0)                 # sent again while the dialog is open
check("a model sent again makes it stale", not fu.plan_valid(plan, scene))
fu.discard(plan)
fu._pending = None
result, dialogs, ran = invoke(False)
check("the button with Check before update off still runs straight away", ran == [1] and not dialogs)
scene.ac_confirm_update = True
result, dialogs, ran = invoke(False)
check("and with it on shows the dialog, as before", dialogs == ["Update"] and not ran)
fu.discard(fu._pending)
fu._pending = None

# --- 6. unregister ---------------------------------------------------------------------
link.write_listener([PROJECT], force=True)
check("note there before unregister", os.path.exists(note_path))
odv_tools.unregister()
check("unregister removes the note and the timer",
      not os.path.exists(note_path) and not bpy.app.timers.is_registered(link._tick))

failed = [n for n, ok in results if not ok]
print(f"\n{len(results) - len(failed)} of {len(results)} checks passed")
sys.exit(1 if failed else 0)
