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
away without it as before; the model is read first in stages for the progress
panel (reading with its size, grouping, a clean-up if on, comparing; the bar
only moves forward), then the dialog opens; Esc while reading leaves the scene
as it was; a model sent again while the dialog was open makes the prepared
update stale, and it is refused rather than read again in a loop.
Not covered: the add-on in Archicad, Blender's real window coming to the front,
the modal operator, the panel and the dialog drawn in a real window.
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


loads = []
fu.start_loading = lambda: loads.append(1) or {'RUNNING_MODAL'}


def invoke(check_flag, prepared=False):
    wm = WM()
    ran = []
    loads.clear()
    op = SimpleNamespace(check=check_flag, prepared=prepared, report=lambda *a: None,
                         execute=lambda ctx: ran.append(1) or {'FINISHED'})
    ctx = SimpleNamespace(scene=scene, window_manager=wm)
    result = fu.ODV_OT_ac_update_from_fbx.invoke(op, ctx, None)
    return result, wm.dialogs, ran, list(loads)


scene.ac_confirm_update = False
send(PROJECT, 1050, 1.0)
result, dialogs, ran, started = invoke(True)
check("a send starts reading the model with the progress panel, no dialog yet",
      started == [1] and not dialogs and not ran and result == {'CANCELLED'}, str((result, dialogs, ran, started)))
fu._pending = fu.prepare(scene)
result, dialogs, ran, started = invoke(True, prepared=True)
check("once read, the dialog opens with Check before update off", dialogs == ["Update"] and not ran and not started)
plan = fu._pending
check("the prepared update is valid", fu.plan_valid(plan, scene))
time.sleep(1.1)
send(PROJECT, 1060, 3.0)                 # sent again while the dialog is open
check("a model sent again makes it stale", not fu.plan_valid(plan, scene))
result, dialogs, ran, started = invoke(True, prepared=True)
check("a stale read model is refused, not read again in a loop",
      result == {'CANCELLED'} and not dialogs and not started and fu._pending is None)
result, dialogs, ran, started = invoke(False)
check("the button with Check before update off still runs straight away", ran == [1] and not dialogs and not started)
scene.ac_confirm_update = True
result, dialogs, ran, started = invoke(False)
check("with it on, the button reads the model with the panel first", started == [1] and not dialogs)

# --- 5b. reading in stages, for the progress panel -----------------------------------------
fu.apply(fu.prepare(scene), scene)       # the model in the scene, as after a first update
loading = fu.Loading(scene)
seen = []
while loading.step():
    seen.append((round(loading.fraction, 2), loading.label))
labels = [label for _f, label in seen]
check("stages: reading (with the size), grouping, comparing",
      len(labels) == 3 and labels[0].startswith("Reading the model (") and labels[0].endswith("B)")
      and labels[1:] == ["Grouping by surface", "Comparing with the scene"], str(seen))
check("the bar only moves forward", [f for f, _l in seen] == sorted(f for f, _l in seen) and loading.fraction == 1.0)
check("the result is a plan like prepare()'s", loading.done and fu.plan_valid(loading.plan, scene)
      and loading.plan.matched == {"Paint"}, str(loading.plan.matched if loading.plan else None))
check("title and detail for the panel", loading.title == "Update from Archicad" and loading.detail == PROJECT)
fu.discard(loading.plan)
scene.ac_merge_by_distance = True
loading = fu.Loading(scene)
labels = []
while loading.step():
    labels.append(loading.label)
check("with a clean-up on, its stage is shown too", "Cleaning up" in labels, str(labels))
fu.discard(loading.plan)
scene.ac_merge_by_distance = False


def datablocks():
    return {k: sorted(d.name_full for d in getattr(bpy.data, k)) for k in ("objects", "meshes", "materials", "collections")}


before = datablocks()
loading = fu.Loading(scene)
loading.step()                           # before reading
loading.step()                           # read: the import is in the temp collection
temp = bpy.data.collections.get(scene.ac_temp_collection)
check("after the reading stage the import is there", temp is not None and len(temp.objects) > 0)
loading.cancel()
after = datablocks()
check("Esc after reading leaves the scene as it was", after["objects"] == before["objects"]
      and after["meshes"] == before["meshes"] and after["materials"] == before["materials"]
      and len(bpy.data.collections[scene.ac_temp_collection].objects) == 0, str((before, after)))
loading = fu.Loading(scene)
loading.cancel()
check("Esc before anything was read: nothing to undo", datablocks()["objects"] == before["objects"])
errors = []
other_scene.ac_project = "Nothing sent"
loading = fu.Loading(other_scene, lambda level, text: errors.append(text))
check("nothing sent: no stage, no plan, a message", not loading.step() and loading.plan is None and errors, str(errors))
from odv_tools.archicad.fbx_model_update import progress  # noqa: E402


def draw_offscreen(fraction, w=600, h=300):
    """The panel drawn into an offscreen buffer: (H, W, 4) uint8, or None without a GPU."""
    import gpu
    import numpy as np
    from mathutils import Matrix
    try:
        gpu.init()
    except Exception:
        pass
    try:
        off = gpu.types.GPUOffScreen(w, h)
    except Exception as error:
        print(f"no GPU for drawing: {error}")
        return None
    with off.bind():
        fb = gpu.state.active_framebuffer_get()
        fb.clear(color=(0.0, 0.0, 0.0, 1.0))
        with gpu.matrix.push_pop(), gpu.matrix.push_pop_projection():
            gpu.matrix.load_identity()
            gpu.matrix.load_projection_matrix(Matrix(((2 / w, 0, 0, -1), (0, 2 / h, 0, -1), (0, 0, 1, 0), (0, 0, 0, 1))))
            progress.draw_panel(SimpleNamespace(width=w, height=h), "Update from Archicad", PROJECT,
                                "Reading the model (129 MB)…", fraction)
        px = np.array(fb.read_color(0, 0, w, h, 4, 0, 'UBYTE').to_list(), dtype=np.uint8).reshape(h, w, 4)
    off.free()
    return px


px = draw_offscreen(0.4)
if px is None:
    check("the panel's drawing code is there (no GPU here to draw it)", callable(progress.draw_panel))
else:
    import numpy as np
    fill = np.all(np.abs(px[..., :3].astype(int) - [round(c * 255) for c in progress.FILL[:3]]) < 6, -1)
    xs = np.nonzero(fill)[1]
    panel = np.all(np.abs(px[..., :3].astype(int) - [round(c * 255) for c in progress.BACKGROUND[:3]]) < 4, -1)
    check("panel drawn: background, a bar filled to 40 %, text",
          panel.sum() > 20000 and len(xs) and abs((xs.max() - xs.min() + 1) / 348 - 0.4) < 0.02
          and (px[..., :3].max(-1) > 200).sum() > 100,
          f"panel {panel.sum()} px, fill {xs.min() if len(xs) else '-'}-{xs.max() if len(xs) else '-'}")

# --- 6. unregister ---------------------------------------------------------------------
link.write_listener([PROJECT], force=True)
check("note there before unregister", os.path.exists(note_path))
odv_tools.unregister()
check("unregister removes the note and the timer",
      not os.path.exists(note_path) and not bpy.app.timers.is_registered(link._tick))

failed = [n for n, ok in results if not ok]
print(f"\n{len(results) - len(failed)} of {len(results)} checks passed")
sys.exit(1 if failed else 0)
