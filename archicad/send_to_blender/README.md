# Send to Blender (Archicad add-on)

Sends the model of Archicad's 3D window to Blender with one click, for the [Archicad FBX Updater](../fbx_model_update/) of the odv tools.
It replaces *File › Save As › FBX*, the folder browser and picking the file in Blender: in Blender, the updater finds the model by the project's name, and you press *Update* when you want the change.

An Archicad add-on for **Archicad 30**, written in C++ with Graphisoft's API Development Kit. It is not part of the Blender extension. From odv tools 0.1.0 on, every release of the repository carries it, under the same version as the extension: `SendToBlender-X.Y.Z-Archicad30-Windows.zip` and, where the build succeeded, `-macOS.zip`. To change it, build it yourself (see [Build](#build)).

## Use

**In Archicad**

- *Window › Palettes › Send to Blender Palette* opens the palette, a row of three icon buttons. Like any add-on palette it docks only in the side docks (with the Info Box and the other palettes); for the buttons in a toolbar strip, see the menu commands below:
  - **Send** (box with an arrow) writes the model. If something goes wrong, a message says why; while it writes, a progress window offers *Cancel*.
  - **Settings** (sliders) opens a dialog with **Keep next to the project file** (write the model next to the `.pln`, as `<project>_blender.obj`, instead of the temp folder; remembered between sessions), where the next send goes, and the result of the last send in this session: elements, surfaces, time taken and the file written. A project without a file of its own (untitled, Teamwork) always goes to the temp folder; the dialog says so.
  - **Clear temp folder** (bin) deletes the models, materials and notes Send to Blender left in the temp folder, for every project, after asking. Blender scenes that follow those projects find nothing until the next send. Models kept next to project files are not touched.
- *File › Interoperability › Send to Blender* holds the same three actions as menu commands with the same icons: *Send to Blender*, *Send to Blender Settings…* and *Clear Send to Blender Temp Folder…*.
  To have them as buttons next to Quick Layers or anywhere among the toolbars: *Options › Work Environment › Toolbars*, make a new toolbar (or pick one), find the three commands under *File › Interoperability › Send to Blender* in the menu tree on the left, add them, and confirm; then show the toolbar (*Window › Toolbars*) and drag it where you want it. A keyboard shortcut works the same way, in *Keyboard Shortcuts*.

What is sent is what the 3D window shows (its filter, the layers shown, a marquee, cutting planes), as with *Save As › FBX*. If another window is in front, the 3D window comes forward while the model is written and the previous window comes back afterwards. A progress window shows the elements written, and *Cancel* stops the send without writing anything.

**In Blender**, in the updater's panel (*odv* tab):

1. *Source:* **Archicad**.
2. Choose the project from the list of projects sent so far (once per scene; it is saved in the `.blend`).
3. **Update model from Archicad**, whenever you want the change. *Check before update* and every other option work as with an FBX.

The line under the project says when it was last sent and what it holds. The scene follows the project by name, so switching *Keep next to the project file* on or off needs nothing in Blender.

Once that is set up, *Send* is all it takes: with *Open the update when sent* on in Blender (the default), Send to Blender brings the window of the Blender that follows the project to the front after writing the model, and Blender opens its update dialog; click **Update**. Blender says which projects it follows in a note in the temp folder (`odv\archicad\blender\<process id>.json`, see the [updater](../fbx_model_update/#from-archicad-without-a-file)). If no Blender follows the project, the send only writes the model, as before. The settings dialog's last result ends with *switched to Blender* when it did.

## Files

| | |
| --- | --- |
| Model (default) | `<temp>\odv\archicad\<project>.obj` and `.mtl`, overwritten by each send; `<temp>` is `%TEMP%` on Windows and the per-user temp folder on macOS (`$TMPDIR`, under `/var/folders/`), where Blender looks |
| Model (*Keep*) | `<folder of the .pln>\<project>_blender.obj` and `.mtl` |
| Note for Blender | `<temp>\odv\archicad\<project>.json`, always: the project's name, the path of the model, when it was sent, how many elements, surfaces and faces |

Characters Windows does not allow in file names become `_` in `<project>`. Two projects of the same name share one note: the last one sent wins.

The model is a plain OBJ (Z up, metres, Archicad's own coordinates):

- one object per surface, named after it, with the faces of every element that uses it: Blender then creates a few dozen objects instead of one per element (on a model of 9905 elements, the update takes about 2.5 s instead of 5 to 8 s);
- each face is one of Archicad's convex polygons (no extra triangles), with `usemtl` set to the surface's name, exactly as in Archicad;
- Archicad's texture coordinates where Archicad has them, in metres along the surface (a texture's real-world size is set in its Blender material, as with the updater's world box UVs), and Archicad's normals at every corner (smooth where Archicad shades smooth);
- the MTL gives each surface its colour and transparency, for surfaces new in Blender.

Invisible polygons are left out. A polygon or element Archicad cannot hand over is skipped and counted in the result line.

## Build

Archicad and Blender must run on the same computer, since Blender finds the model through the temp folder.

### Windows

Once, on the Windows machine with Archicad 30 (or any Windows machine):

1. Install **Visual Studio 2022 or 2026 Community** (free) with the workload *Desktop development with C++*; in *Individual components*, make sure the **MSVC v143** build tools are ticked (Archicad 30 add-ons are built with the v143 toolset). This brings CMake. Install **Python** 3.10 or newer and **Git**.
2. In a command prompt, in this folder (`archicad\send_to_blender`), get Graphisoft's add-on build tools into `Tools` (git-ignored), at the version this add-on was written against:

   ```
   git clone https://github.com/GRAPHISOFT/archicad-addon-cmake-tools Tools
   git -C Tools checkout 542e0899f976237a594c7df9caf75041b6063e34
   ```
3. Register as an Archicad API developer (free) on Graphisoft's API site, create an add-on ID there, and put your developer ID and the add-on's local ID into `Src\MDIDLocal.hpp` (git-ignored, so on every machine you build on):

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

To rebuild after a change, quit Archicad first (Windows keeps a loaded add-on's file locked), run step 4 again and start Archicad.

### macOS

1. Install **Xcode** from the App Store (the full Xcode, not only the Command Line Tools), open it once to accept its licence, and make it the active one: `sudo xcode-select -s /Applications/Xcode.app`. Install **CMake** (`brew install cmake`, or CMake.app with its command-line tools) and **Python** 3.10 or newer.
2. In Terminal, in this folder, get the build tools as on Windows (step 2 above, with `/` in the paths).
3. Create `Src/MDIDLocal.hpp` with your two IDs, as on Windows (step 3); it is git-ignored, so it has to be made on the Mac too.
4. Build:

   ```
   python3 Tools/BuildAddOn.py --configFile config.json --acVersion 30
   ```
   This downloads the macOS API Development Kit and builds `Build/SendToBlender/30/INT/RelWithDebInfo/SendToBlender.bundle`, for both Apple silicon and Intel.
5. In Archicad: *Options › Add-On Manager*, *Add…*, choose `SendToBlender.bundle`.

The bundle is signed only for this Mac (ad hoc), which is how Xcode builds by default. If Archicad refuses to load it, it wants a signature with an Apple Developer ID (a paid Apple Developer account): pass yours to the build with `--additionalCMakeParams codesignIdentity="Developer ID Application: …" developmentTeamId=<team ID>`.

## Limitations

- Built and used on Windows. The macOS build (from the release, or built yourself, see [macOS](#macos)) has not been tried in Archicad yet.
- Archicad and Blender on the same computer: Blender looks for the model in that computer's temp folder.
- Archicad 30 only, as built. Another version needs `--acVersion` and possibly changes to the code.
- Sun, cameras and lights are not sent (#14).
- Element GUIDs are not sent: the model is grouped by surface, and the updater matches by surface, as with an FBX. A per-element update (#13) would need them sent another way.
- Textures are not sent; materials are set up in Blender, as with an FBX.
