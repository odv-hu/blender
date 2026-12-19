# blender

```Built for our own projects, maintained as we need it. Issues are welcome, but don't expect us to implement them: we work on this at our own pace, as our projects demand.```

Tools that make it easier to move our work between Archicad, Rhino and Blender.
We model in Archicad and Rhino and render in Blender, so Blender is the hub.
The tools here bring models from the other two into a Blender scene and keep that scene up to date as the models change, so materials, UVs and lighting don't have to be redone after every change.

## Install

The Blender tools ship together as one extension, **odv tools**, for Blender 5.0 or newer.
The tools appear in the 3D Viewport sidebar (N), on the *odv* tab.

**From our extension repository** (Blender offers updates):

1. In Blender, open *Edit › Preferences › Get Extensions*, then *Repositories*, **+**, *Add Remote Repository*.
2. URL: `https://blender.odv.hu/index.json`. Tick *Check for Updates on Startup*.
3. Install *odv tools* from the list.

**From a file** (no updates): download `odv_tools-X.Y.Z.zip` from the [Releases](https://github.com/odv-hu/blender/releases) page, then in *Edit › Preferences › Add-ons* click the ˅ menu at the top right and choose *Install from Disk…*.

**The Archicad add-on** [Send to Blender](archicad/send_to_blender/) (Archicad 30): download `SendToBlender-X.Y.Z-Archicad30-Windows.zip` (or `-macOS.zip`) from the same release, unzip it, and add `SendToBlender.apx` (`SendToBlender.bundle` on macOS) in Archicad under *Options › Add-On Manager*. Use the add-on and the extension of the same version.

## Tools

| Tool | From | What it does |
| --- | --- | --- |
| [Archicad FBX Updater](archicad/fbx_model_update/) | Archicad | Updates the Archicad model in a Blender scene from a new FBX export, or from the model Send to Blender sent, and keeps the materials, pass indices and modifiers set up in Blender. |
| [Send to Blender](archicad/send_to_blender/) | Archicad | An Archicad 30 add-on (Windows, macOS): one click sends the 3D window's model to Blender, where the updater finds it without picking a file. Released with the extension, as a zip of its own on each release. |
| [Material ID](blender/material_id/) | Blender | Gives every material a fixed flat colour in its own render pass, for masks in post-production. |
| [Post-production output](blender/post_output/) | Blender | Per camera, a final-look 16-bit beauty, the material ID file and both as one layered PSD. Built around the third-party camera add-on [Photographer](https://sites.google.com/view/photographer-5-documentation/) and its render queue. |

## Layout

```
archicad/   Archicad → Blender
rhino/      Rhino → Blender
blender/    work inside Blender itself (UV mapping, scene clean-up, …)
```

Each Blender tool is a module of the extension, in its own folder under the app it starts from, with a README that says what it does and how to use it.
Tools that have to run inside Rhino or Archicad live under that app's folder too, but are not part of the Blender extension.
Headless tests are in `tests/`. Changes are listed in `CHANGELOG.md`; releases are described in `docs/RELEASING.md`.

## Licence

[MIT](LICENSE)
