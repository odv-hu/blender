# Send to Blender (Archicad add-on)

Sends the model of Archicad's 3D window to Blender with one click, for the [Archicad FBX Updater](../fbx_model_update/) of the odv tools.
It replaces *File › Save As › FBX*, the folder browser and picking the file in Blender: in Blender, the updater finds the model by the project's name, and you press *Update* when you want the change.

An Archicad add-on for **Archicad 30 on Windows**, written in C++ with Graphisoft's API Development Kit. It is not part of the Blender extension; it has to be built once (see [Build](#build)).

## Use

**In Archicad**

- *Window › Palettes › Send to Blender* opens the palette:
  - **Send to Blender** writes the model.
  - **Keep next to the project file**: write the model next to the `.pln`, as `<project>_blender.obj`, instead of the temp folder. Remembered between sessions. A project without a file of its own (untitled, Teamwork) always goes to the temp folder; the palette says so.
  - Below: the result of the last send (elements, surfaces, time taken) and the file written.
- *File › Interoperability › Send to Blender* sends without the palette. Give it a keyboard shortcut in *Options › Work Environment › Keyboard Shortcuts* to send with one key.

What is sent is what the 3D window shows (its filter, the layers shown, a marquee, cutting planes), as with *Save As › FBX*. If another window is in front, the 3D window comes forward while the model is written and the previous window comes back afterwards. A progress window shows the elements written, and *Cancel* stops the send without writing anything.

**In Blender**, in the updater's panel (*odv* tab):

1. *Source:* **Archicad**.
2. Choose the project from the list of projects sent so far (once per scene; it is saved in the `.blend`).
3. **Update model from Archicad**, whenever you want the change. *Check before update* and every other option work as with an FBX.

The line under the project says when it was last sent and what it holds. The scene follows the project by name, so switching *Keep next to the project file* on or off needs nothing in Blender.

## Files

| | |
| --- | --- |
| Model (default) | `%TEMP%\odv\archicad\<project>.obj` and `.mtl`, overwritten by each send |
| Model (*Keep*) | `<folder of the .pln>\<project>_blender.obj` and `.mtl` |
| Note for Blender | `%TEMP%\odv\archicad\<project>.json`, always: the project's name, the path of the model, when it was sent, how many elements, surfaces and faces |

Characters Windows does not allow in file names become `_` in `<project>`. Two projects of the same name share one note: the last one sent wins.

The model is a plain OBJ (Z up, metres, Archicad's own coordinates):

- one object per Archicad element, named by its GUID; the updater regroups the faces into one object per surface, as with an FBX;
- each face is one of Archicad's convex polygons (no extra triangles), with `usemtl` set to the surface's name, exactly as in Archicad;
- Archicad's texture coordinates where Archicad has them, in metres along the surface (a texture's real-world size is set in its Blender material, as with the updater's world box UVs), and Archicad's normals at every corner (smooth where Archicad shades smooth);
- the MTL gives each surface its colour and transparency, for surfaces new in Blender.

Invisible polygons are left out. A polygon or element Archicad cannot hand over is skipped and counted in the result line.

## Build

Once, on the Windows machine with Archicad 30 (or any Windows machine):

1. Install **Visual Studio 2022 or 2026 Community** (free) with the workload *Desktop development with C++*; in *Individual components*, make sure the **MSVC v143** build tools are ticked (Archicad 30 add-ons are built with the v143 toolset). This brings CMake. Install **Python** 3.10 or newer and **Git**.
2. In a command prompt, in this folder (`archicad\send_to_blender`), get Graphisoft's add-on build tools into `Tools` (git-ignored), at the version this add-on was written against:

   ```
   git clone https://github.com/GRAPHISOFT/archicad-addon-cmake-tools Tools
   git -C Tools checkout 542e0899f976237a594c7df9caf75041b6063e34
   ```
3. Register as an Archicad API developer (free) on Graphisoft's API site, create an add-on ID there, and put your developer ID and the add-on's local ID into `Src\MDIDLocal.hpp` (git-ignored):

   ```cpp
   #define ODV_MDID_DEVELOPER 123456789
   #define ODV_MDID_LOCAL     987654321
   ```
   A licensed Archicad loads only add-ons with a registered ID; without this file the build uses placeholder IDs, which only a demo Archicad accepts.
4. Build, in **Developer PowerShell for VS** (or the Developer Command Prompt) from the Start menu, not a plain terminal: the resources are compiled with Visual Studio's `cl`, and Visual Studio 2026 needs the CMake that comes with it, both of which only that window has on its path:

   ```
   python Tools\BuildAddOn.py --configFile config.json --acVersion 30
   ```
   The script downloads the Archicad 30 API Development Kit into `Build\DevKit` and builds `Build\SendToBlender\30\INT\RelWithDebInfo\SendToBlender.apx`.
   If the download fails (for example with `CERTIFICATE_VERIFY_FAILED`), download `API.Development.Kit.WIN.30.3000.zip` and `LP_XMLConverter.WIN.30.3000.zip` from the 30.3000 release of Graphisoft's `archicad-api-devkit` repository on GitHub, unpack the first into `Build\DevKit\APIDevKit-30` and the second into `Build\DevKit\APIDevKit-30\Support\LP_XMLConverter`, and add to the command, with full paths: `--buildNum 3000 --devKitPath <...>\Build\DevKit\APIDevKit-30 --lpXMLConverterPath <...>\Build\DevKit\APIDevKit-30\Support\LP_XMLConverter\LP_XMLConverter.WIN.30.3000`.
5. In Archicad: *Options › Add-On Manager*, *Add…* (under *Edit list of available Add-Ons*), choose `SendToBlender.apx`. Or copy it into Archicad's `Add-Ons` folder and restart Archicad.

To rebuild after a change, run step 4 again and restart Archicad.

## Limitations

- Windows only. The code is not specific to Windows apart from finding the temp folder, but a macOS build needs signing with an Apple Developer ID for a licensed Archicad, and Blender on another machine would not find the temp folder.
- Archicad 30 only, as built. Another version needs `--acVersion` and possibly changes to the code.
- Sun, cameras and lights are not sent (#14).
- Element GUIDs are written as object names, but the updater does not use them yet: it matches by surface, as with an FBX (#13).
- Textures are not sent; materials are set up in Blender, as with an FBX.
