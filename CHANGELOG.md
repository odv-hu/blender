# Changelog

User-visible changes to odv tools: the Blender extension and, from 0.1.0 on, the Archicad add-on *Send to Blender* released with it under the same version.
Versions follow semantic versioning; tags are `vX.Y.Z` on `main` (see `docs/RELEASING.md`).

## Unreleased

## 0.1.3 (2026-12-19)

### Changed

- The update no longer seems to hang on a large model: when a send arrives (or *Update* is clicked with *Check before update* on), a panel over the 3D view shows at once that the model is being read, with the project, the model's size and a bar through the stages; the dialog follows when the model is in. Clicks while it reads are ignored, Esc cancels.

## 0.1.2 (2026-12-19)

### Added

- *Send* in Archicad now switches to Blender: Send to Blender brings the window of the Blender whose scene follows the project to the front, and the updater opens its dialog there, so *Update* is the only click left. *Open the update when sent* in the updater's panel, on by default; nothing changes in the scene until *Update*.

## 0.1.1 (2026-12-19)

### Changed

- Archicad FBX Updater: large models update several times faster. The import goes straight into the *Temp* collection instead of moving every imported object there afterwards, which took time growing with the square of their number: on a model of 9905 elements, 690,000 faces, the update took 19 to 22 s, now 5 to 9 s with an FBX or an element-wise OBJ (headless measurement, 2 CPU cores).
- Send to Blender (Archicad add-on): the model is written with one object per surface instead of one per element, so Blender creates a few dozen objects instead of thousands; the same model then updates in about 2.5 s. Element GUIDs are no longer written as object names.

## 0.1.0 (2026-12-19)

From this version on, each release carries the Blender extension and the Archicad add-on *Send to Blender* together, with one version: the extension zip, and the add-on for Archicad 30 built for Windows and, where that build succeeds, macOS.

### Changed

- Send to Blender (Archicad add-on): the palette is a dockable row of three icon buttons, *Send*, *Settings* (the *Keep next to the project file* option, where the next send goes, the last result) and *Clear temp folder* (deletes the add-on's files in the temp folder after asking). The same three actions are menu commands with icons under *File › Interoperability › Send to Blender*, so they can go on a toolbar, for example next to Quick Layers. Errors are shown in a message. The add-on is built for macOS as well (not yet tried in Archicad): there it uses the per-user temp folder that Blender reads.

## 0.0.9 (2026-12-19)

### Added

- Archicad FBX Updater: *Source* **Archicad**. The model comes from the new Archicad add-on *Send to Blender* instead of a file picked by hand: choose the project once, then *Update model from Archicad* reads the model the project last sent. The update stays manual. The updater also imports the add-on's OBJ (Archicad coordinates, Z up) when picked as a file (#15).
- Send to Blender (`archicad/send_to_blender/`, not part of the extension): an Archicad 30 add-on for Windows, built from source. A palette and a menu command send the model of the 3D window to Blender in one click, to the temp folder or, with *Keep next to the project file*, next to the `.pln` (#15).

## 0.0.8 (2026-12-08)

### Added

- Archicad FBX Updater: *Check before update* (on by default). *Update model from FBX* imports first and shows in a dialog what the update will change: the updated, new and missing surfaces (listed by name, missing ones marked *emptied*, *left as it is* or *already empty*), the offset, the clean-up options and the warnings. *Update* applies exactly that, from the same import; *Cancel* leaves the scene as it was (#7).
- Archicad FBX Updater: an *Offset* per target collection, added to the FBX coordinates on every update, to bring a model far from the origin close to it or to place versions next to each other. A changed offset moves the model by the difference (*Move model*, or at the next update), so it never jumps; *Copy from* takes another collection's offset (#11).
- Archicad FBX Updater: *Collect missing objects* (off by default). Objects whose surface is no longer in the FBX are moved into a hidden collection `<Target> — removed` inside the target, keeping their materials, pass index, modifiers and custom properties, and come back into the target when their surface returns (#8).
- Archicad FBX Updater: a material mapping table (*Materials* sub-panel): Archicad surface → Blender material, applied to existing and new objects on every update, so a Blender material can have its own name, be shared by several surfaces and be renamed without breaking the link. *Add surfaces of the last update* fills it with the materials the objects have now (#6).
- Archicad FBX Updater: *World box UVs* (*Materials* sub-panel): a Geometry Nodes modifier that box-projects UVs from the Archicad coordinates, one unit per metre, so textures stay in place over updates and a texture's real-world size is set once in its material. *Add to all* and *Remove* for the target collection, *For new objects* for objects an update adds (off by default); the projection follows the target's offset (#1).
- Post-production output: *Object ID* extra pass. *Set up output* gives every object a fixed flat colour from its name, stored on the object (kept over renders and files, editable, *Re-roll* for the active object), and adds a few nodes to every material without changing the beauty; the PSD gets a hidden Normal layer `objid` with the exact colours (#28).
- Post-production output: *Edge mask* extra pass. *Set up output* adds a Bevel-based AOV to every material (Cycles only) without changing the beauty; the PSD gets a hidden Multiply layer `edge`, white with darker edges, stretched per image (#27).

### Changed

- Post-production output: the layered PSD's merged composite is RLE-compressed instead of stored uncompressed, which makes the PSD smaller, most of all where the render has flat or transparent areas (#24).
- Post-production output: an F12 render saved with *Save F12 renders* replaces Photographer's `$camera` token in the output path with the active camera's name, so F12 and Photographer's render queue name a camera's files the same way, and an F12 render of one camera no longer overwrites another's (#31). The panel's *Saves to:* line shows the replaced name.
- Archicad FBX Updater: the import is regrouped into one object per surface from the mesh data instead of with Blender's join and separate operators (#16). The result is the same; it no longer depends on the active window, view layer or selection, and large models update much faster (6000 elements: 10 s instead of 55 s, synthetic test).

### Fixed

- Archicad FBX Updater: materials and images that an update's import created but no object ended up using (for example the material of a surface whose object keeps a Blender material of another name) were left in the file; they are now removed with the import (#6).
- Post-production output: *Extra passes › Full* (or *Reflection*) stopped *Set up output* with an error on an EEVEE scene, because the extra passes assumed Cycles' passes (#36). On EEVEE, reflection is now built from glossy direct × glossy colour, light groups and refraction are greyed out and skipped with a note, nothing is denoised, and a photo match gets no shadow layer, with a note that it needs Cycles. A pass whose output the Render Layers node does not offer is left out and named instead of stopping *Set up*.

## 0.0.7 (2026-11-15)

### Fixed

- Archicad FBX Updater: an update added a new copy of every surface whose name was taken elsewhere in the file (for example by an older copy of the model in another collection) and emptied the object holding the Blender materials; each further update added another copy (#37). Objects are now matched by the surface stored on them (`odv_surface`), not by their name. Objects left over from this, in the same target collection, are matched again and the empty copies left alone. The update warns when new surfaces already have objects outside the target collection, and the panel warns while the target collection is missing.
- Archicad FBX Updater: faces assigned to another material slot in Blender went back to the first slot on every update; they now keep their slot while they don't move. An object emptied because its surface was missing kept no materials, so the returning surface came back without any; it now keeps them (#38).

### Changed

- Post-production output: *Image › Save Layered PSD...* opens a file browser to choose where the PSD goes, offering the render's output name; the beauty and the separate pass files are saved next to it. Saving the same render again under another name copies the pass files instead of moving them away from the first PSD.

## 0.0.6 (2026-11-11)

### Added

- Post-production output: extra passes as post-production aids (#22), in the *Extra passes* sub-panel with the presets *Minimal*, *Photo match* and *Full*: mist and AO (greyscale, stretched to black–white per image), light groups, reflection, refraction, emission, environment and albedo (scene view transform; light groups, reflection and refraction denoised in the compositor), and the view layer's own AOVs (exact values). Each ticked pass is written as `<name>_<pass>.png` and becomes a hidden PSD layer with its blend mode (Screen, Multiply, Linear Dodge or Normal). A pass the PSD already has, such as the shadow in a photo match, is never added twice.

### Fixed

- Post-production output wrote no PSD in Blender 5.0 and 5.1: the File Output node there has no *use file extension* setting, and reading it failed when the render started. Found while preparing this release; 0.0.5 was affected.

## 0.0.5 (2026-11-11)

### Added

- Post-production output (#20, #21), on the *odv* tab: *Set up output* sets the scene to a 16-bit PNG beauty with alpha (view transform applied) and adds a File Output node that writes the Material ID with exact colours. After each render, a layered 16-bit PSD is written next to the beauty: `matid` (hidden) above `beauty` (alpha as transparency). Works with Photographer's render queue, command-line renders and F12 (*Save F12 renders*), and from the Image Editor (*Image › Save Layered PSD*). *Keep separate files* off leaves only the PSD. In a photo-match scene (render laid over a photo with *Alpha Over*), the PSD has the render, the Shadow Catcher pass (Multiply) and the photo as separate layers, and Blender's own result as a hidden `composite` layer; *Set up* switches the Shadow Catcher pass on and multiplies the photo by it in the compositor.

## 0.0.4 (2026-11-11)

### Added

- Material ID (#19), on the *odv* tab: gives every material a fixed flat colour, derived from its name and stored on the material, and writes it to the AOV `odv_matid`, enabled on the view layers of the active or all scenes. The beauty render does not change. *Re-roll* gives the active material a new colour; *Remove material IDs* takes the nodes and the AOV out again.

## 0.0.3 (2026-11-11)

Tagged but never published; these changes were first released in 0.0.4.

### Added

- Archicad FBX Updater (#10): optional *Clean-up* during an update, both off by default. *Merge by distance* welds the separate triangles of each surface and removes faces without area, so modifiers such as Bevel work; *Smooth by angle* shades smooth with sharp edges above an angle, replacing the normals from the FBX.

## 0.0.2 (2026-10-30)

### Changed

- Archicad FBX Updater (#5): tooltips for the update button and every field; *Update model from FBX* is greyed out until an FBX file is selected; the two options sit in an *Options* box, and *Target* and *Temp* in a *Collections* sub-panel, closed by default.

## 0.0.1 (2026-10-30)

### Added

- The Blender tools are packaged as one extension, `odv_tools` (#3). Every tool draws its panel on the *odv* tab of the 3D Viewport sidebar.
- Archicad FBX Updater, from the stand-alone add-on v2.0.0: updates the Archicad model from a new FBX export, grouped by surface, keeping materials, pass indices, modifiers and custom properties; assigns pass indices.

### Changed

- Archicad FBX Updater: the panel moved from the *AC* tab to *odv*, and the operators are now `odv.ac_update_from_fbx` and `odv.ac_reindex`. The scene settings (FBX path, collections, options) keep their names, so `.blend` files used with the old add-on keep them.
