# Post-production output

Per camera, three files for post-production that open in the image editor looking as they do in Blender, with no colour-space set-up on the editing machine:

| File | What |
| --- | --- |
| `<name>.png` | The beauty: 16-bit PNG with alpha, the scene's view transform applied. |
| `<name>_matid.png` | The [Material ID](../material_id/) pass: 16-bit PNG, written with the *Standard* view so the ID colours are exact. |
| `<name>.psd` | Both as one layered 16-bit PSD: `matid` on top (hidden), `beauty` below (visible, alpha as layer transparency). In a photo-match scene the render, its shadows and the photo are separate layers instead; see [Photo match](#photo-match). |
| `<name>_<pass>.png` | Optional [extra passes](#extra-passes) as post-production aids (mist, AO, light groups, …), each also a hidden layer in the PSD. |

Part of the odv tools extension; see the [main README](../../README.md#install) to install it. Requires Blender 5.0 or newer; checked with Blender 5.3 on Windows.

The panel is in the 3D Viewport sidebar (N), on the *odv* tab.

## Cameras and batch rendering: Photographer

This workflow is built around [Photographer](https://sites.google.com/view/photographer-5-documentation/), a separate, third-party camera manager add-on (checked with 5.8.4).
Cameras, per-camera overrides (resolution, film transparency, world, collection snapshots) and batch rendering are Photographer's job.
This tool only sets up the scene's output and the ID File Output node, and writes the PSD after each render.

Settings in Photographer's render queue:
- frame mode *Still*;
- `$camera` in the output path when rendering several cameras with incremental names; otherwise Photographer stops and asks first;
- *Overwrite File Output nodes* is not needed: the ID file is moved next to the beauty either way. *Add File Output node name* has no effect in Blender 5.

The queue renders the renderable cameras of the active scene only, through that scene's compositor.

With one photo per scene (a scene per photo-match camera), use *Render Active* in each scene: the *renderable* flag is stored on the camera and shared by every scene that uses it, so *Render All Enabled* in one scene would lay every camera over that scene's photo.

Photographer 5.8.4 keeps references to the File Output items it renames in a list that lives as long as Blender runs, and renames them all again on its next run. If an item has been removed in the meantime, Blender crashes. *Set up output* therefore keeps its items when run again, and when it does remove one, it empties that list. Deleting a File Output node by hand and then running the queue in the same Blender session can still crash; restart Blender first.

## Use

| | |
| --- | --- |
| **Set up output** | Sets the scene's output to a 16-bit PNG with alpha (view transform applied), switches compositing on, adds the File Output node `odv_matid` to the scene's compositor (fed by the `odv_matid` AOV of the active view layer) and switches the layered PSD on. In a photo-match scene it also adds the File Output node `odv_layers` and the shadow multiply (see [Photo match](#photo-match)). Run *Assign material IDs* first; without the AOV, only the output format is set. Running it again does not add nodes twice. |
| **Layered PSD** | Write `<name>.psd` after each render. |
| **Keep separate files** | Keep the beauty and ID PNGs next to the PSD. When off, they are deleted once the PSD has been written and read back; if anything fails, they are kept. |
| **Save F12 renders** | After an F12 render, save the beauty to the output path and write the PSD. When off, an F12 render is not saved; *Image › Save Layered PSD...* in the Image Editor saves the last one. |
| **Extra passes** (sub-panel) | The [extra passes](#extra-passes), ticked one by one or with a preset. |

The box below the settings shows what is missing: output format, output path, the AOV, the ID node, compositing.
The result of each PSD is shown in the status bar and the system console.

## Photo match

When the scene's compositor lays the render over a photo with an *Alpha Over* node just before the output, *Set up output* keeps them apart in the PSD:

| Layer (top to bottom) | Blend | Visible | Content | Separate file |
| --- | --- | --- | --- | --- |
| `matid` | Normal | no | Material ID | `<name>_matid.png` |
| `composite` | Normal | no | Blender's own result, for reference | `<name>.png` |
| `render` | Normal | yes | The render, alpha as transparency, without the shadows | `<name>_render.png` |
| `shadow` | Multiply | yes | Cycles' *Shadow Catcher* pass | `<name>_shadow.png` |
| `photo` | Normal | yes | The photo as it enters the *Alpha Over* | `<name>_photo.png` |

With shadow catcher objects in the scene, *Set up* switches the view layer's *Shadow Catcher* pass on and adds a *Mix* node (Multiply, `odv_shadow_multiply`) that multiplies the photo by it before the *Alpha Over*.
That is needed: with the pass on, Cycles leaves the shadows out of the *Combined* pass, so without the multiply the shadows would disappear from Blender's own result.
It is also the more precise way: on a real project the result changed by 0.24 of 255 on average.
Run *Set up* again after removing the shadow catchers and the multiply is taken out again.

Why the shadows are a layer of their own: an image editor blends layers on display values, Blender's compositor in linear light.
For Normal blending that makes semi-transparent pixels darker in the editor; with the shadows in the render layer, they looked much stronger than in Blender (up to 70 of 255).
Multiply on display values is almost the same as multiplying in linear light, so the shadow layer matches Blender.

Measured on a real project (Blender 5.3, Standard view, synthetic black-and-white checker as the photo): over the whole image the stack differs from Blender's result by 0.23 of 255 on average (99 % of pixels within 1.8); in the shadows by 0.67 on average.

What does not match:
- **Object edges.** The anti-aliased edge pixels of the render (1–2 px) still blend on display values: on the checker, 16 of 255 on average, up to 70. The hidden `composite` layer is Blender's exact result.
- **Light on the shadow catcher.** Light that other objects bounce or reflect onto a shadow catcher is in the *Combined* pass as colour without alpha, which a layer with straight alpha cannot carry. It is missing from the stack (on the real project, 0.13 % of the transparent pixels, up to 36 of 255) but is in `composite`. (#30)
- **EEVEE.** The *Shadow Catcher* pass is Cycles-only: on EEVEE the PSD has `render` and `photo` but no `shadow` layer, *Set up* adds no multiply and says that the shadow layer needs Cycles.
- **View transforms other than Standard.** The shadow and photo layers match only with the *Standard* view and no look; *Set up* warns otherwise. Photo matches usually use Standard so that the photo stays as it is.

## Extra passes

Post-production aids for painting over and adjusting: masks, haze, light. The beauty is always delivered as rendered; these passes are not meant to rebuild it.
Each ticked pass is written as `<name>_<pass>.png` and becomes a hidden layer in the PSD, with the blend mode it is usually used with.

| Pass | Layer | Blend | From Cycles | Written as |
| --- | --- | --- | --- | --- |
| Mist | `mist` | Screen | Mist pass; *Start* and *Depth* (the world's mist settings) in the panel | greyscale, stretched to black–white per image |
| AO | `ao` | Multiply | Ambient Occlusion pass; *AO distance* in the panel | greyscale, stretched to black–white per image |
| Edge mask | `edge` | Multiply | the AOV `odv_edge`, from nodes *Set up* adds to every material; *Edge width* in the panel | greyscale, stretched per image and inverted: white where flat, darker along edges and corners |
| Light groups | `light_<group>` | Linear Dodge (Add) | one per light group of the view layer (*View Layer › Light Groups*) | colour, scene view transform, denoised |
| Reflection | `reflection` | Linear Dodge (Add) | (Glossy Direct + Indirect) × Glossy Color | colour, scene view transform, denoised |
| Refraction | `refraction` | Linear Dodge (Add) | (Transmission Direct + Indirect) × Transmission Color | colour, scene view transform, denoised |
| Emission | `emission` | Linear Dodge (Add) | Emission pass | colour, scene view transform |
| Environment | `environment` | Linear Dodge (Add) | Environment pass | colour, scene view transform |
| Albedo | `albedo` | Normal | Diffuse Color pass | colour, scene view transform |
| Object ID | `objid` | Normal | the AOV `odv_objid`, from nodes *Set up* adds to every material; one colour per object, stored on the object | exact values, Standard view |
| Custom AOVs | `aov_<name>` | Normal | every AOV of the view layer except the ones odv tools makes (`odv_matid`, `odv_edge`, `odv_objid`) | exact values, Standard view |

Layer order, top to bottom: `matid`, custom AOVs, `objid`, `mist`, `ao` and `edge`, the Add layers, `albedo`, then the beauty (or the photo-match layers). All extra layers are hidden.

**Render engines.** The table describes Cycles. EEVEE renders mist, AO, emission, environment, albedo, the object ID and custom AOVs the same way (the IDs within a few 1/65535, as it dithers its passes), and reflection as *Glossy Direct* × *Glossy Color* (it has no indirect glossy pass). It has no light groups and no transmission passes, and its materials ignore the *Bevel* node the edge mask is made from, so *Light groups*, *Refraction* and *Edge mask* are greyed out in the panel, *Full* leaves them unticked, and if they are ticked anyway *Set up* skips them (removing the edge mask's nodes) and says so. Nothing is denoised on EEVEE: its output is not noisy. Workbench renders none of the extra passes. A pass whose output the *Render Layers* node does not offer (pass names change between Blender versions) is left out and named in the set-up message instead of stopping *Set up*.

**Presets.** *Minimal*: no extra passes. *Photo match*: AO. *Full*: everything except environment, albedo, the edge mask and the object ID (the passes that change the materials). A preset ticks its passes and runs *Set up output*; ticking by hand takes effect with the next *Set up output*. The status box says when the ticks and the set-up differ.

**One layer per pass.** The checklist adds to what *Set up* already puts into the PSD: `render`, `shadow` and `photo` in a photo match, and `matid`. The shadow catcher is not in the checklist because a photo match delivers it as `shadow` already.

**Set up output** turns on the Cycles passes the ticked aids need and adds two File Output nodes: `odv_aids` (mist and AO, *Raw* view, so the values are linear before stretching) and `odv_light` (light groups and light passes, the scene's view transform). Custom AOVs go to the ID node (`odv_matid`, Standard view). Light groups, reflection and refraction get a compositor *Denoise* node each (*Denoise light passes*, on by default), because Cycles denoises only the Combined pass. Unticking a pass and running *Set up* again removes its nodes and items; the Cycles passes stay on.

**Edge mask.** Ticking *Edge mask* and running *Set up output* adds the AOV `odv_edge` (Value) to the view layer and a frame *odv edge mask* of tagged nodes to every material: a *Bevel* node with the *Edge width* as its radius, compared with the plain normal (1 − their dot product), written where the surface is opaque enough to stop the ray, as the material ID is, so a cut-out does not add its edges to the surface behind it. The surface shader is not touched, and the beauty does not change (checked pixel by pixel in the headless test).
Materials added after *Set up* (a new surface from an Archicad update) have no edge nodes: the status box then asks for *Set up output* again, as it does after a change of *Edge width*.
Unticking and running *Set up* removes the AOV and the nodes; the nodes stay while another scene of the file has the edge mask ticked, because the materials are shared. *Assign material IDs* leaves them alone.
The *Bevel* node only works in Cycles, so on EEVEE the edge mask is skipped (see *Render engines* above). It is noisy at low sample counts, and an edge seen against the background shows less than an edge between two faces, because only one of its faces is visible.

**Object ID** (#28). The second ID pass next to the material ID: one flat colour per object, for selections the material ID does not give, such as one piece of furniture among others of the same material.
Ticking *Object ID* and running *Set up output* gives every object of the scene that has geometry a colour, from its name in the same way as the material ID (kept apart by at least ΔE 15 from the colours already given, on the 8-bit grid so it is exact in the file), and stores it on the object as the custom property `odv_objid`. A stored colour is never changed, so an object keeps its colour across cameras, scenes, renders and files; a copied object, which carries its original's property, gets a colour of its own at the next *Set up*. The colour can be edited by hand (*Object Properties › Custom Properties*, or the field under *Object ID* in the panel for the active object) and re-rolled (↻) when two neighbours look too alike; either takes effect with *Set up output*.
*Set up* also adds the AOV `odv_objid` (Colour) to the view layer and a frame *odv object ID* of tagged nodes to every material: an *Attribute* node of type *Object* reading the object's colour (from a scene-linear copy, `odv_objid_linear`, that *Set up* keeps in step), written where the surface is opaque enough to stop the ray, as the material ID is. The surface shader is not touched, and the beauty does not change (checked pixel by pixel in the headless test). The layer is written through the material ID's File Output node, with the Standard view.
Objects added after *Set up* have no colour and write black, materials added after it write nothing, and an edited colour is not in the render yet: in each case the status box asks for *Set up output* again.
Unticking and running *Set up* removes the AOV and the nodes (they stay while another scene of the file has the object ID ticked); the colours stay on the objects, so ticking it again gives the same colours. *Assign material IDs* and the edge mask leave the nodes alone.

**Stretched per image.** Mist, AO and the edge mask are stretched from the darkest to the lightest value of each render, so the same grey means different distances in different cameras. They are meant to be adjusted in post.

**Add layers are brighter than Blender.** An image editor adds the layers' display values, Blender adds light in linear light. Measured (headless, Standard view, two light groups covering every light): in linear light the light groups add up to the beauty exactly (max difference 0.0 of 255), on display values the Add stack is brighter by 37 of 255 on average, up to 52. Switch them on one at a time, or lower their opacity.

## When the PSD is written

- When Blender writes the render: Photographer's render queue, a command-line render, *Render › Render Image* with an output written by a script.
- After F12, with *Save F12 renders* on and an output path with a file name. F12 saves to the output path as typed, with Photographer's `$camera` token replaced by the active camera's name (as its render queue names the files), so `<folder>/$camera` gives `<camera>.png`, `<camera>_matid.png` and `<camera>.psd`. Other tokens are left as they are, and the next F12 render of the same camera overwrites its files. The panel's *Saves to:* line shows the name with the token replaced.
- From the Image Editor: *Image › Save Layered PSD...* opens a file browser, offering the render's output name, and saves the last render there: `<name>.psd`, with the beauty `<name>.png` and, with *Keep separate files*, the pass files `<name>_<pass>.png` next to it. Saving the same render a second time, to another name, copies the pass files, so the first PSD keeps its own.

The beauty file name is the output path plus `.png` (Blender 5.3 writes a still without a frame number). The ID file is `<beauty name>_matid.png` and the PSD `<beauty name>.psd`, in the beauty's folder.
If a render has no ID file (Material ID not assigned, the node muted, compositing off), the PSD has the beauty layer only and a warning is shown.

The PSD is written on a separate thread after the render, so neither the interface nor a running queue waits for it. At 3120 × 2080 that takes a few seconds.

## The PSD

- 16-bit RGB, the canvas size of the render, with the beauty's colour profile (sRGB from Blender) embedded. Blender 5.0 and 5.1 write the PNG without a profile, so the PSD has none either; image editors then assume sRGB.
- Layers: `matid` (Normal, 100 %, hidden) above `beauty` (Normal, 100 %, visible; the render's alpha as layer transparency, straight, not premultiplied); the [extra passes](#extra-passes) between them, hidden.
- Layer channels ZIP-compressed with prediction; the merged composite RLE-compressed (PackBits, what Photoshop itself writes for it), not ZIP, because the PSD thumbnail handler on Windows draws noise for a ZIP composite. RLE shrinks the composite most where the image is flat (transparent or white areas): on a 1560 × 1040 Cycles render of an object on transparency, 13 → 1.7 MB; on a full-frame image with render grain only by about a quarter, because the low bytes of 16-bit samples are noise. `tests/psd_rle_probe.py` writes a pair of PSDs to check the previews.
- Written by a small writer in this module (`psd.py`, numpy and the Python standard library only); checked in the image editor on Windows (#21).

## Limitations

- Stills only; animations are not handled.
- Extra passes not yet available: line art (#29).
- Object ID: objects without a material write no colour (black). Objects that are in the scene only through an instanced collection are not among the scene's objects, so *Set up* gives them no colour; not tested, they probably write black.
- Light groups and light passes stacked as Add layers do not add up to the beauty in the image editor (see [Extra passes](#extra-passes)).
- Only the photo-match set-up described above is recognised: an *Alpha Over* fed by the *Render Layers* image, directly before the output. Other compositor set-ups give the scene's output as one `beauty` layer.
- Uses `Scene.compositing_node_group`, which Blender 5.3 marks as deprecated, to be removed in Blender 6.0. Photographer uses it too.
- If the output format is changed after *Set up* to one that stores premultiplied alpha (Blender's TIFF does), the colour is converted back to straight alpha, which loses precision where the beauty is nearly transparent.
- Checked on Windows only; macOS (Finder previews, the image editor) is not checked yet.

## Manual check

Blender 5.3, a scene with material IDs assigned and two cameras:
1. *Set up output*: the box shows five ticks.
2. F12: `<name>.png`, `<name>_matid.png` and `<name>.psd` appear in the output folder; the status bar reports the PSD.
3. Open the PSD in the image editor: 16-bit RGB, layers `matid` (hidden) and `beauty`, transparency where the render is transparent, the same look as Blender's Image Editor.
4. Photographer's render queue, renderable cameras, `$camera` in the output path: the files for each camera.
5. Photo-match scene: *Set up output* again; F12; the PSD has `render`, `shadow` (Multiply) and `photo` visible, and switching `composite` on shows nearly the same image.
6. *Keep separate files* off, F12: only the PSD is left.
7. A scene with two light groups, a glass and an emitting object: *Extra passes › Full*; the status box shows *Extra passes* ticked. F12: the PSD has the beauty visible and hidden layers `light_<group>`, `reflection`, `refraction`, `emission` (Linear Dodge), `ao` (Multiply), `mist` (Screen) under `matid`; mist and AO span black to white. *Minimal*: the extra nodes are gone from the compositor.
8. *Edge mask* ticked, *Set up output*: each material has an *odv edge mask* frame. F12 in Cycles: the beauty looks as before, the PSD has a hidden Multiply layer `edge`, white with darker edges and corners. Untick, *Set up output*: the frames are gone.
9. *Object ID* ticked, *Set up output*: each material has an *odv object ID* frame and the objects have an `odv_objid` custom property. F12: the beauty looks as before, the PSD has a hidden layer `objid` with one flat colour per object (two objects with the same material in two colours); a magic-wand selection in it picks one object. Untick, *Set up output*: the frames are gone, the properties stay.
10. The same scene on EEVEE: *Light groups* and *Refraction* are greyed out; *Full* runs without an error and the message says *Skipped on EEVEE: light groups, refraction*. F12: the PSD has `reflection`, `emission`, `ao`, `mist`. A photo match on EEVEE: *Set up* says the shadow layer needs Cycles.
