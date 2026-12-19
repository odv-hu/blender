# Archicad FBX Updater

Updates the Archicad model in a Blender scene from a new FBX export with one click.
Materials, pass indices, modifiers and custom properties set up in Blender are kept.

Part of the odv tools extension; see the [main README](../../README.md#install) to install it. Requires Blender 5.0 or newer; used with Blender 5.1.

The panel is in the 3D Viewport sidebar (N), on the *odv* tab.

**Coming from the stand-alone add-on** (`ac_fbx_updater.py`, *AC* tab): uninstall it before installing odv tools, because both define the same scene settings.
The settings saved in `.blend` files (FBX path, collections, options) keep working.

## From Archicad without a file

With the Archicad add-on [Send to Blender](../send_to_blender/) (Archicad 30, Windows), the model does not need to be saved as an FBX and picked here: set **Source** to **Archicad**, choose the project from the list of projects sent so far, and press **Update model from Archicad** whenever you want the change.
Each update reads the project's last model; the add-on says where it is in a note in the temp folder, so the scene keeps working wherever the add-on wrote the model.

**Open the update when sent** (under the project, on by default): once the scene is set up, *Send* in Archicad is all it takes. Send to Blender brings this Blender's window to the front, a panel over the 3D view shows at once that the model is being read, with a bar, and then the update dialog opens there, listing what will change; **Update** applies it, **Cancel** leaves the scene as it was. Nothing changes without the click, and the dialog opens even with *Check before update* off.
It works for the scene shown in a Blender window that follows the project; with two Blenders following the same project, both open the dialog and one of them comes forward. While Blender renders or bakes, a send opens nothing: start the update by hand afterwards. A send from before Blender was started, or before the scene followed the project, opens nothing either.
On a large model reading takes seconds: the panel names the project and the model's size, and the bar moves from stage to stage (reading, grouping by surface, the clean-up if on, comparing with the scene). While the model is read itself Blender cannot draw, so the bar stands still during that stage rather than moving smoothly. Clicks meanwhile are ignored; **Esc** cancels and leaves the scene as it was. *Update model from Archicad* (or *from FBX*) in the panel reads with the same panel when *Check before update* is on.
For this, Blender keeps a small note in the temp folder, `odv/archicad/blender/<process id>.json`, naming the projects it waits for, while any scene waits; Send to Blender reads it after a send.
Everything below works the same with either source. The add-on writes an OBJ with one object per surface, which the updater imports with Archicad's coordinates unchanged.

## Export from Archicad

1. File / Save As / FBX File (*.fbx)
2. Create FBX meshes by: Surface (one mesh per surface)
3. Surface settings to export: Export colors and transparency only.
4. Texture handling: Embed textures in FBX setting is OFF (leave it unchecked)

The Archicad surfaces arrive as materials.
Their settings are not needed: materials are set up in Blender.

## Use

| Field | |
| --- | --- |
| **Source** | **File**: the FBX picked below. **Archicad**: the model an Archicad project sent with [Send to Blender](../send_to_blender/); choose the project once, the line below it says when it was last sent. |
| **FBX** | The exported file (with the source *File*). An OBJ from Send to Blender works too. |
| **Target** | The collection that holds the model in the scene, `ARCHICAD MODEL` by default. Created on the first update if it is missing; the panel warns while it is missing, because an update then adds every surface as new. |
| **Temp** | A working collection for the import, `__TEMP_FBX__` by default. It is emptied after each update; don't render it. |
| **Check before update** | Import first and show what the update will change in a dialog; the scene changes only on *Update*. On by default. |
| **Clear missing objects** | Empty the geometry of objects that are no longer in the FBX. The objects themselves are kept. When off, they are left as they are. |
| **Collect missing objects** | Move objects that are no longer in the FBX into a hidden collection inside the target, `<Target> — removed`, and back into the target when their surface returns. Off by default. |
| **Auto pass index for new** | Give each new object the lowest pass index not yet used in the target collection. |
| **Merge by distance** | Weld vertices closer than the distance (0.1 mm by default) and remove faces without area. Off by default. |
| **Smooth by angle** | Shade smooth, with edges sharp where faces meet at more than the angle (30° by default). Off by default. |

*Target* and *Temp* are in the *Collections* sub-panel, the target's offset in the *Offset* sub-panel, the material mapping table in the *Materials* sub-panel; all three are closed by default.
*Update model from FBX* stays greyed out until an FBX file is selected.
Every field and button explains itself in its tooltip.

**Update model from FBX** imports the file straight into the *Temp* collection and regroups it into one object per material, named after the material, which is the Archicad surface: the faces of every element with that material, in world coordinates, with their UV maps, normals and other mesh attributes. This works on the mesh data directly (#16), not through Blender's join and separate operators, so it does not depend on the active window, view layer or selection, and on a synthetic import of 6000 elements it takes 10 s instead of 55 s.
Then it compares these with the objects in the target collection by surface.
Each object stores its surface in the custom property `odv_surface`, so the match does not depend on the object's name: when the name is already taken elsewhere in the file, Blender names the object `Paint - Sand Beige.001`, and it is still updated in place.
Objects from earlier versions, without the property, are matched by their name without the `.001` suffix.

- **in the scene and in the FBX:** the geometry is replaced inside the existing object, so its materials, pass index, modifiers and custom properties stay. Faces assigned in Blender to another material slot of the object keep that slot as long as they don't move; new or moved faces get the first slot;
- **new in the FBX:** the object is added to the target collection;
- **no longer in the FBX:** the object is emptied, if *Clear missing objects* is on. It keeps its materials, and gets its geometry back when the surface returns.
  With *Collect missing objects* on, it is also moved out of the target into the collection `<Target> — removed` inside it (#8), created on first use and disabled in viewports and renders, so the outliner shows at a glance what disappeared. The object keeps its materials, pass index, modifiers and custom properties there; when its surface returns, the same object gets the new geometry and goes back into the target. Collections other than the target that the object is in are left alone. The collection is found by a tag, so it can be renamed; *Move model* moves its objects with the model. With *Clear missing objects* off, the objects keep their last geometry in it.

With **Check before update** on, the import and the comparison happen first and a dialog shows the result before anything in the target changes:
the FBX and the target collection (marked *new collection* if the update will create it), the number of updated, new and missing surfaces, the offset and any move still to make, the clean-up options that are on, and the warnings below.
A list names every surface: new ones first, then the missing ones (*emptied*, *left as it is* when *Clear missing objects* is off, *already empty*, *moved to removed* or *already removed*), then the updated ones (*back from removed* for those returning from the collection of removed objects); the filter at its bottom finds a surface by name.
**Update** applies exactly what the dialog lists, from the import already made; **Cancel** (or Esc) throws the import away and leaves the scene as it was, removing the materials the import created.
With the option off, the button updates straight away, as before.
Called from a script (`bpy.ops.odv.ac_update_from_fbx()`), the operator never asks.

If several objects in the target stand for the same surface (left over from earlier versions), the one with geometry is updated and the others are left as they are; the status bar counts them as *duplicates left*, and they can be deleted.
If new surfaces already have objects in another collection, the update warns: the *Target* is probably not the collection that holds the model.

The FBX arrives with every triangle on its own vertices.
The two *Clean-up* options work on each surface object after the split, before the matching, so they don't change which objects are matched:

- **Merge by distance** makes each surface one connected mesh. Modifiers that need connected geometry, such as Bevel, then work: on the separate triangles a Bevel modifier has no effect. UVs and the normals from the FBX are kept, so the shading does not change.
- **Smooth by angle** replaces the normals from the FBX with smooth shading and sharp edges, stored in the mesh rather than as a modifier. It only has an effect on welded geometry, so use it together with *Merge by distance*. On curved surfaces, check that the result looks better than the FBX normals.

Materials that arrive as duplicates (`Wood.001`) are pointed at the existing material (`Wood`), and unused duplicates are removed, as are materials and images the import created that no object uses after the update.
The result is shown in the status bar, and the matched, new and missing names are printed to the system console.
The update can be undone with Ctrl+Z.

### Materials

The **material mapping table** (*Materials* sub-panel, #6) gives Archicad surfaces a Blender material of their own: each row is a surface and the Blender material for it.
On every update, the mapped material goes into the first slot of the surface's object, the slot the surface's own faces use, for existing and new objects alike.
So a Blender material can have its own name, several surfaces can share one material, and renaming the Blender material does not break the link (the row points at the material itself, not its name).
Faces assigned to other slots in Blender keep their materials.
Surfaces without a row, or with a row without a material, keep the behaviour described above: an existing object keeps its materials, a new one gets the material named after the surface.

The surface field offers the surfaces of the last update. **Add surfaces of the last update** adds a row for every surface the table does not list yet, filled in with the material its object has now; change the ones you want to map and remove the others (**−**), since every row with a material is applied on each update, overriding a material set by hand on the object.
The dialog of *Check before update* names the material a mapped surface will get (`updated → White render`) and counts the mapped surfaces.
The table is stored in the scene.

### World box UVs

UV maps made by hand in Blender are lost on every update, because the geometry is replaced.
**World box UVs** (in the *Materials* sub-panel, #1) give the objects UVs that come out the same after every update instead: a Geometry Nodes modifier, *odv World Box UV*, projects each face along the axis its normal is closest to (a box projection), from the model's coordinates, one UV unit per metre.
Seen from outside, *u* runs to the right and *v* up on every side; on top faces *u* runs along x and *v* along y.
Because the updater keeps every object's transform at the identity with the geometry in world coordinates, the projection does not change when the model is updated, and a texture stays where it was on a wall that did not move.
Set a texture's real-world size once in its material, with a *Mapping* node (a scale of 0.5 for a texture that covers 2 m).

- **Add to all** adds the modifier, first in the stack, to every object of the target collection that has none; **Remove** takes them away again.
- **For new objects** adds it to the objects an update adds. Off by default.
- The modifier writes into the mesh's render UV map (the one the FBX brings, `UVMap` if none), so materials that use the default UV map pick it up without changes; the FBX's own UVs are replaced in the result. Its *UV Map* input can name another map instead.
- The projection uses the Archicad coordinates: the modifier's *Origin* input follows the target's offset (*Move model* and the next update keep it equal to the offset the geometry has), so moving the model by its offset leaves the textures in place.

### Offset

Each target collection has its own **Offset**, added to the FBX coordinates on every update into it.
Use it to bring a model whose Archicad origin is far from the building close to Blender's origin, or to place several collections from Archicad, such as versions of a design, next to each other.
The offset is stored on the collection, so switching *Target* to another collection shows that collection's offset.

**Copy from** sets the target's offset to another collection's, for the shift that versions of one project share; add the placement offset on top.
Changing the offset does not move the model at once: the panel shows the move still to make, and **Move model** makes it, or the next update does, before it compares the old geometry with the new.
Either way the model never jumps: the collection keeps the offset its geometry has, and moves it by the difference.
The move takes everything directly in the target collection with it except cameras and lights: the updater's objects by their geometry, other objects (an empty, a transformed object) by their transform.

**Assign pass indices** numbers every object in the target collection from 1 upwards, in name order, and gives the object's materials the same index.
This overwrites existing pass indices.
Pass indices are what the *Object Index* and *Material Index* passes use for masks in compositing.

## Limitations

- UV maps made by hand are lost on update, because the geometry is replaced. Use *World box UVs* (or another mapping from coordinates) for textures that must stay in place (#1). The box projection is one projection per face: a texture runs on across faces facing the same way, but meets at the edges between faces facing different ways, and curved surfaces show seams where the dominant axis changes.
- Faces kept in another material slot are found by position: a face whose centre lies within 1 mm of an old face facing the same way keeps that face's slot. Faces that move go back to the first slot, and stay there when they move back.
- An object split off a surface by hand (`Paint - Light Gray (parts)`) is not a surface of the FBX: it counts as missing and is emptied, while its faces come back in the surface object (#39).
- Object transforms are applied: the geometry sits in world coordinates and every object's transform is reset.
- The offset is applied after the import, and Blender stores coordinates in single precision: a model exported far from the origin is already rounded on import, to steps of about 0.06 mm at 1 km, 1 mm at 10 km and 6 cm at 650 km (Hungarian national grid coordinates). The offset avoids further trouble in Blender (jittering viewport, clean-up and modifiers at large coordinates) but cannot restore that precision; for a model kilometres away, export from Archicad relative to a project origin near the building.
- With *Check before update*, the import happens before the dialog opens: on a large model the dialog takes as long to appear as the import takes.
- Loose vertices and edges (not part of a face) in the FBX are dropped when the import is regrouped, as are faces without a material.
- *Merge by distance* also welds separate elements of the same surface where they touch. Where two elements share a face (a block standing on a block of the same surface), the hidden contact faces stay inside the mesh and the edges around them become non-manifold, which can trouble Bevel and smooth shading at that joint.
