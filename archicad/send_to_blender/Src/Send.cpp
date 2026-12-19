#include "APIEnvir.h"
#include "ACAPinc.h"

#include "Send.hpp"
#include "ObjWriter.hpp"
#include "Handoff.hpp"

#include "File.hpp"
#include "FileSystem.hpp"
#include "Location.hpp"
#include "Name.hpp"
#include "Folder.hpp"

#include "Model.hpp"
#include "ModelElement.hpp"
#include "ModelMeshBody.hpp"
#include "ModelMaterial.hpp"
#include "ModelVector.hpp"
#include "Polygon.hpp"
#include "ConvexPolygon.hpp"
#include "TextureCoordinate.hpp"
#include "Vertex.hpp"
#include "AttributeIndex.hpp"

#include <chrono>
#if defined (macintosh)
	#include <unistd.h>			// confstr
	#include <objc/message.h>	// bringing Blender to the front: NSRunningApplication without Objective-C
	#include <objc/runtime.h>
#endif
#include <cmath>
#include <ctime>
#include <map>
#include <set>
#include <string>
#include <unordered_map>
#include <vector>

namespace odv {

namespace {

const char* const	TempSubfolder1 = "odv";
const char* const	TempSubfolder2 = "archicad";
const char* const	KeptSuffix = "_blender";


std::string Utf8 (const GS::UniString& s)
{
	return std::string (s.ToCStr (CC_UTF8).Get ());
}


GS::UniString Uni (const std::string& utf8)
{
	return GS::UniString (utf8.c_str (), CC_UTF8);
}


GSErrCode WriteWholeFile (const IO::Location& loc, const std::string& text)
{
	IO::File file (loc, IO::File::Create);
	GSErrCode err = file.GetStatus ();
	if (err == NoError)
		err = file.Open (IO::File::WriteEmptyMode);
	if (err == NoError && !text.empty ())
		err = file.WriteBin (text.data (), static_cast<USize> (text.size ()));
	GSErrCode closeErr = file.Close ();
	return err != NoError ? err : closeErr;
}


// The folder in the temp folder where models and handoff files go: the
// user's temp folder as the system names it, which is where Blender looks,
// rather than a temp folder of Archicad's own. Windows: %TEMP%. macOS: the
// per-user temp folder that $TMPDIR names (/var/folders/.../T/).
GSErrCode TempFolder (IO::Location* folder)
{
	GSErrCode err = Error;
#if defined (WINDOWS)
	WCHAR buffer[MAX_PATH + 2] = {};
	DWORD length = GetTempPathW (MAX_PATH + 1, buffer);
	if (length > 0 && length <= MAX_PATH + 1) {
		*folder = IO::Location (GS::UniString (reinterpret_cast<const GS::UniChar::Layout*> (buffer)));
		err = NoError;
	}
#elif defined (macintosh)
	char buffer[1024] = {};
	std::size_t length = confstr (_CS_DARWIN_USER_TEMP_DIR, buffer, sizeof (buffer));
	if (length > 0 && length <= sizeof (buffer)) {
		*folder = IO::Location (GS::UniString (buffer, CC_UTF8));
		err = NoError;
	}
#endif
	if (err != NoError)
		err = IO::fileSystem.GetSpecialLocation (IO::FileSystem::TemporaryFolder, folder);
	if (err != NoError)
		return err;
	folder->AppendToLocal (IO::Name (TempSubfolder1));
	folder->AppendToLocal (IO::Name (TempSubfolder2));
	return IO::fileSystem.CreateFolderTree (*folder);
}


struct ProjectNames {
	GS::UniString	name;			// as shown to the user
	GS::UniString	fileName;		// safe for file names
	GS::UniString	projectFile;	// full path, or empty
	bool			hasFolder = false;
	IO::Location	folder;			// folder of the .pln when hasFolder
};


ProjectNames GetProjectNames ()
{
	ProjectNames names;
	API_ProjectInfo info;
	GSErrCode err = ACAPI_ProjectOperation_Project (&info);
	if (err == NoError && !info.untitled) {
		if (info.projectName != nullptr)
			names.name = *info.projectName;
		if (!info.teamwork && info.location != nullptr) {
			IO::Name fileName;
			if (info.location->GetLastLocalName (&fileName) == NoError) {
				fileName.DeleteExtension ();
				names.name = fileName.ToString ();
			}
			info.location->ToPath (&names.projectFile);
			names.folder = *info.location;
			names.hasFolder = names.folder.DeleteLastLocalName () == NoError;
		}
	}
	if (names.name.IsEmpty ())
		names.name = "Untitled";
	names.fileName = Uni (SafeFileName (Utf8 (names.name)));
	return names;
}


// Brings the 3D window to the front, so that its model is the current one;
// remembers the window to go back to.
class ThreeDWindow {
public:
	ThreeDWindow ()
	{
		if (ACAPI_Window_GetCurrentWindow (&previous) == NoError && previous.typeID != APIWind_3DModelID) {
			API_WindowInfo w {};
			w.typeID = APIWind_3DModelID;
			switched = ACAPI_Window_ChangeWindow (&w) == NoError;
		}
	}
	~ThreeDWindow ()
	{
		if (switched)
			ACAPI_Window_ChangeWindow (&previous);
	}
	ThreeDWindow (const ThreeDWindow&) = delete;
	ThreeDWindow& operator= (const ThreeDWindow&) = delete;

private:
	API_WindowInfo	previous {};
	bool			switched = false;
};


class ProcessWindow {
public:
	ProcessWindow (const GS::UniString& title, Int32 max)
	{
		Int32 phases = 1;
		ACAPI_ProcessWindow_InitProcessWindow (&title, &phases);
		GS::UniString sub ("Writing the model");
		ACAPI_ProcessWindow_SetNextProcessPhase (&sub, &max);
	}
	~ProcessWindow ()
	{
		ACAPI_ProcessWindow_CloseProcessWindow ();
	}
	void Set (Int32 value)
	{
		ACAPI_ProcessWindow_SetProcessValue (&value);
	}
	bool Canceled ()
	{
		return ACAPI_ProcessWindow_IsProcessCanceled () != NoError;
	}
};


// Rounded normal, as a key to share equal normals within a body.
struct NormalKey {
	long long x, y, z;
	bool operator< (const NormalKey& o) const
	{
		if (x != o.x) return x < o.x;
		if (y != o.y) return y < o.y;
		return z < o.z;
	}
};


NormalKey KeyOf (const ModelerAPI::Vector& n)
{
	double len = std::sqrt (n.x * n.x + n.y * n.y + n.z * n.z);
	if (len < 1e-12)
		len = 1.0;
	return { std::llround (n.x / len * 1e6), std::llround (n.y / len * 1e6), std::llround (n.z / len * 1e6) };
}


class ModelExporter {
public:
	ModelExporter (const ModelerAPI::Model& modelIn, ObjWriter& writerIn) : model (modelIn), writer (writerIn) {}

	// false if canceled
	bool Run (ProcessWindow& progress)
	{
		Int32 nElements = model.GetElementCount ();
		for (Int32 i = 1; i <= nElements; ++i) {
			ModelerAPI::Element element;
			model.GetElement (i, &element);
			if (element.IsInvalid ())
				continue;
			try {
				ExportElement (element);
			} catch (const GS::Exception&) {
				++skippedElements;		// left out rather than stopping the whole send
			}
			if (i % 100 == 0) {
				progress.Set (i);
				if (progress.Canceled ())
					return false;
			}
		}
		progress.Set (nElements);
		return true;
	}

	std::vector<MaterialDef>	Materials () const
	{
		std::vector<MaterialDef> defs;
		for (const auto& entry : materialDefs)
			defs.push_back (entry.second);
		return defs;
	}

	Int32	ElementsWritten () const	{ return elementsWritten; }
	Int32	SurfaceCount () const		{ return static_cast<Int32> (materialDefs.size ()); }
	Int32	SkippedPolygons () const	{ return skipped; }
	Int32	SkippedElements () const	{ return skippedElements; }

private:
	const std::string& MaterialName (const ModelerAPI::AttributeIndex& iMat)
	{
		Int32 index = iMat.GetIndex ();
		auto found = names.find (index);
		if (found != names.end ())
			return found->second;

		ModelerAPI::Material material;
		model.GetMaterial (iMat, &material);
		std::string name = ObjWriter::CleanName (Utf8 (material.GetName ()));
		if (name.empty ())
			name = "Surface " + std::to_string (index);
		if (materialDefs.find (name) == materialDefs.end ()) {
			MaterialDef def;
			def.name = name;
			ModelerAPI::Color c = material.GetSurfaceColor ();
			def.r = c.red;
			def.g = c.green;
			def.b = c.blue;
			def.alpha = 1.0 - material.GetTransparency ();
			materialDefs.emplace (name, def);
		}
		return names.emplace (index, name).first->second;
	}

	void ExportElement (const ModelerAPI::Element& element)
	{
		Int32 nBodies = element.GetTessellatedBodyCount ();
		bool begun = false;
		for (Int32 iBody = 1; iBody <= nBodies; ++iBody) {
			ModelerAPI::MeshBody body;
			element.GetTessellatedBody (iBody, &body);
			if (body.GetPolygonCount () <= 0 || body.GetVertexCount () <= 0)
				continue;
			if (!begun) {
				writer.BeginObject (Utf8 (element.GetElemGuid ().ToUniString ()));
				begun = true;
				++elementsWritten;
			}
			ExportBody (body);
		}
	}

	void ExportBody (const ModelerAPI::MeshBody& body)
	{
		// every vertex of the body, in world coordinates (metres)
		Int32 nVertices = body.GetVertexCount ();
		std::uint64_t first = 0;
		for (Int32 j = 1; j <= nVertices; ++j) {
			ModelerAPI::Vertex v;
			body.GetVertex (j, &v);
			std::uint64_t index = writer.AddVertex (v.x, v.y, v.z);
			if (j == 1)
				first = index;
		}

		std::map<NormalKey, std::uint64_t> normalIndex;
		Int32 nPolygons = body.GetPolygonCount ();
		for (Int32 iPgon = 1; iPgon <= nPolygons; ++iPgon) {
			try {
				ModelerAPI::Polygon polygon;
				body.GetPolygon (iPgon, &polygon);
				if (polygon.IsInvisible ())
					continue;
				ExportPolygon (body, polygon, first, normalIndex);
			} catch (const GS::Exception&) {
				++skipped;		// a broken (self-intersecting?) polygon, as Archicad's own exporters skip it
			}
		}
	}

	void ExportPolygon (const ModelerAPI::MeshBody& body, const ModelerAPI::Polygon& polygon, std::uint64_t first,
						std::map<NormalKey, std::uint64_t>& normalIndex)
	{
		ModelerAPI::AttributeIndex iMat (ModelerAPI::AttributeIndex::MaterialIndex);
		polygon.GetMaterialIndex (iMat);
		writer.UseMaterial (MaterialName (iMat));

		// texture coordinates of the polygon's vertices, Archicad's own mapping in metres;
		// none if Archicad has none for this polygon
		bool withUV = true;
		std::unordered_map<Int32, std::uint64_t> uvIndex;

		std::vector<Corner> corners;
		Int32 nConvex = polygon.GetConvexPolygonCount ();
		for (Int32 iConvex = 1; iConvex <= nConvex; ++iConvex) {
			ModelerAPI::ConvexPolygon convex;
			polygon.GetConvexPolygon (iConvex, &convex);
			Int32 nCorners = convex.GetVertexCount ();
			corners.clear ();
			for (Int32 k = 1; k <= nCorners; ++k) {
				Int32 vertexIndex = convex.GetVertexIndex (k);
				Corner corner;
				corner.v = first + static_cast<std::uint64_t> (vertexIndex - 1);

				if (withUV) {
					auto found = uvIndex.find (vertexIndex);
					if (found != uvIndex.end ()) {
						corner.vt = found->second;
					} else {
						try {
							ModelerAPI::Vertex position;
							body.GetVertex (vertexIndex, &position);
							ModelerAPI::TextureCoordinate uv;
							polygon.GetTextureCoordinate (&position, &uv);
							corner.vt = writer.AddUV (uv.u, uv.v);
							uvIndex.emplace (vertexIndex, corner.vt);
						} catch (...) {
							withUV = false;
						}
					}
				}

				ModelerAPI::Vector normal = convex.GetNormalVectorByVertex (k);
				NormalKey key = KeyOf (normal);
				auto foundNormal = normalIndex.find (key);
				if (foundNormal != normalIndex.end ()) {
					corner.vn = foundNormal->second;
				} else {
					corner.vn = writer.AddNormal (normal.x, normal.y, normal.z);
					normalIndex.emplace (key, corner.vn);
				}
				corners.push_back (corner);
			}
			if (!withUV) {
				for (Corner& c : corners)
					c.vt = 0;
			}
			writer.AddFace (corners);
		}
	}

	const ModelerAPI::Model&				model;
	ObjWriter&								writer;
	std::unordered_map<Int32, std::string>	names;
	std::map<std::string, MaterialDef>		materialDefs;
	Int32									elementsWritten = 0;
	Int32									skipped = 0;
	Int32									skippedElements = 0;
};


// Where a send writes its files.
struct Targets {
	ProjectNames	project;
	IO::Location	tempFolder;
	IO::Location	objLoc;
	IO::Location	mtlLoc;
	GS::UniString	baseName;
	bool			keep = false;		// next to the project file
};


bool ComputeTargets (bool keepNextToProject, Targets* t)
{
	t->project = GetProjectNames ();
	if (TempFolder (&t->tempFolder) != NoError)
		return false;
	t->keep = keepNextToProject && t->project.hasFolder;
	t->objLoc = t->keep ? t->project.folder : t->tempFolder;
	t->baseName = t->project.fileName;
	if (t->keep)
		t->baseName += KeptSuffix;
	t->mtlLoc = t->objLoc;
	t->objLoc.AppendToLocal (IO::Name (t->baseName + ".obj"));
	t->mtlLoc.AppendToLocal (IO::Name (t->baseName + ".mtl"));
	return true;
}


GSErrCode ReadWholeFile (const IO::Location& loc, std::string* text)
{
	IO::File file (loc, IO::File::Fail);
	GSErrCode err = file.GetStatus ();
	if (err == NoError)
		err = file.Open (IO::File::ReadMode);
	if (err != NoError)
		return err;
	UInt64 length = 0;
	err = file.GetDataLength (&length);
	if (err == NoError && length > 0 && length < 1024 * 1024) {
		text->resize (static_cast<std::size_t> (length));
		err = file.ReadBin (text->data (), static_cast<USize> (length));
	}
	file.Close ();
	return err;
}


// --- bringing Blender to the front -------------------------------------------------
//
// The updater in a Blender that follows the project keeps a note in
// <temp>/odv/archicad/blender/ (Handoff.hpp). After a send, the window of that
// Blender comes to the front, and Blender opens its update dialog by itself.
// Archicad is the active application when its button is clicked, which is what
// lets it hand the front over to another one.

#if defined (WINDOWS)

struct WindowSearch {
	DWORD	pid = 0;
	HWND	found = nullptr;
};


BOOL CALLBACK FindBlenderWindow (HWND hwnd, LPARAM lParam)
{
	WindowSearch* search = reinterpret_cast<WindowSearch*> (lParam);
	DWORD pid = 0;
	GetWindowThreadProcessId (hwnd, &pid);
	if (pid != search->pid || !IsWindowVisible (hwnd) || GetWindow (hwnd, GW_OWNER) != nullptr || GetWindowTextLengthW (hwnd) == 0)
		return TRUE;
	WCHAR className[64] = {};
	GetClassNameW (hwnd, className, 64);
	if (lstrcmpW (className, L"ConsoleWindowClass") == 0)		// Blender's system console
		return TRUE;
	search->found = hwnd;		// windows come front to back: the first is the one last used
	return FALSE;
}


bool BringToFront (long long pid)
{
	WindowSearch search;
	search.pid = static_cast<DWORD> (pid);
	EnumWindows (FindBlenderWindow, reinterpret_cast<LPARAM> (&search));
	if (search.found == nullptr)
		return false;
	AllowSetForegroundWindow (search.pid);		// so that Blender may raise its own dialog too
	if (IsIconic (search.found))
		ShowWindow (search.found, SW_RESTORE);
	return SetForegroundWindow (search.found) != FALSE;
}

#elif defined (macintosh)

bool BringToFront (long long pid)
{
	Class appClass = objc_getClass ("NSRunningApplication");
	if (appClass == nullptr)
		return false;
	using ForPid = id (*) (Class, SEL, pid_t);
	id app = reinterpret_cast<ForPid> (objc_msgSend) (appClass, sel_registerName ("runningApplicationWithProcessIdentifier:"), static_cast<pid_t> (pid));
	if (app == nullptr)
		return false;
	using Activate = BOOL (*) (id, SEL, unsigned long);
	const unsigned long allWindows = 1UL << 0, ignoringOtherApps = 1UL << 1;	// NSApplicationActivationOptions
	return reinterpret_cast<Activate> (objc_msgSend) (app, sel_registerName ("activateWithOptions:"), allWindows | ignoringOtherApps);
}

#else

bool BringToFront (long long)
{
	return false;
}

#endif


// Brings the Blender that follows the project to the front; false if none does.
bool SwitchToBlender (const IO::Location& tempFolder, const std::string& project)
{
	IO::Location folderLoc = tempFolder;
	folderLoc.AppendToLocal (IO::Name (ListenerSubfolder));
	IO::Folder folder (folderLoc);
	if (folder.GetStatus () != NoError)
		return false;
	std::vector<std::string> notes;
	folder.Enumerate ([&] (const IO::Name& name, bool isFolder) {
		if (isFolder)
			return;
		GS::UniString ext = name.GetExtension ();
		ext.SetToLowerCase ();
		if (ext != "json")
			return;
		IO::Location loc = folderLoc;
		loc.AppendToLocal (name);
		std::string text;
		if (ReadWholeFile (loc, &text) == NoError)
			notes.push_back (text);
	});
	long long pid = PickBlender (notes, project, std::time (nullptr));
	return pid > 0 && BringToFront (pid);
}


// The add-on's own files in the temp folder: models, materials and notes.
GS::Array<IO::Location> TempFiles (const IO::Location& folderLoc)
{
	GS::Array<IO::Location> files;
	IO::Folder folder (folderLoc);
	if (folder.GetStatus () != NoError)
		return files;
	folder.Enumerate ([&] (const IO::Name& name, bool isFolder) {
		if (isFolder)
			return;
		GS::UniString ext = name.GetExtension ();
		ext.SetToLowerCase ();
		if (ext == "obj" || ext == "mtl" || ext == "json") {
			IO::Location loc = folderLoc;
			loc.AppendToLocal (name);
			files.Push (loc);
		}
	});
	return files;
}


SendResult Fail (const GS::UniString& message)
{
	SendResult r;
	r.ok = false;
	r.message = message;
	return r;
}

}	// namespace


SendResult SendToBlender (bool keepNextToProject)
{
	auto start = std::chrono::steady_clock::now ();
	Targets targets;
	if (!ComputeTargets (keepNextToProject, &targets))
		return Fail ("Could not create the folder odv\\archicad in the temp folder.");
	const ProjectNames&		project = targets.project;
	const IO::Location&		tempFolder = targets.tempFolder;
	const IO::Location&		objLoc = targets.objLoc;
	const IO::Location&		mtlLoc = targets.mtlLoc;
	const GS::UniString&	baseName = targets.baseName;
	const bool				keep = targets.keep;

	ThreeDWindow threeD;

	void* previousSight = nullptr;
	ACAPI_Sight_SelectSight (nullptr, &previousSight);		// the 3D window's sight
	ModelerAPI::Model model;
	GSErrCode err = ACAPI_Sight_GetSelectedSightModel (model);
	if (err != NoError || model.GetElementCount () == 0) {
		void* dummy = nullptr;
		ACAPI_Sight_SelectSight (previousSight, &dummy);
		return Fail ("Nothing to send from the 3D window: open it, check what it shows, and send again.");
	}

	IO::File objFile (objLoc, IO::File::Create);
	err = objFile.GetStatus ();
	if (err == NoError)
		err = objFile.Open (IO::File::WriteEmptyMode);
	if (err != NoError) {
		void* dummy = nullptr;
		ACAPI_Sight_SelectSight (previousSight, &dummy);
		return Fail ("Could not write " + objLoc.ToDisplayText () + ".");
	}

	ObjWriter writer ([&objFile] (const char* data, std::size_t size) {
		return objFile.WriteBin (data, static_cast<USize> (size)) == NoError;
	}, Utf8 (baseName) + ".mtl", "odv Send to Blender: " + Utf8 (project.name));

	ModelExporter exporter (model, writer);
	bool completed = false;
	{
		ProcessWindow progress ("Send to Blender", model.GetElementCount ());
		completed = exporter.Run (progress);
	}
	bool written = writer.Finish ();
	objFile.Close ();
	{
		void* dummy = nullptr;
		ACAPI_Sight_SelectSight (previousSight, &dummy);
	}

	if (!completed) {
		IO::fileSystem.Delete (objLoc);
		SendResult r = Fail ("Canceled; nothing was sent.");
		r.canceled = true;
		return r;
	}
	if (!written)
		return Fail ("Could not write all of " + objLoc.ToDisplayText () + " (disk full?).");
	if (WriteWholeFile (mtlLoc, ObjWriter::MtlText (exporter.Materials (), "odv Send to Blender: " + Utf8 (project.name))) != NoError)
		return Fail ("Could not write " + mtlLoc.ToDisplayText () + ".");

	SendResult result;
	objLoc.ToPath (&result.modelPath);

	Handoff handoff;
	handoff.project = Utf8 (project.name);
	handoff.projectFile = Utf8 (project.projectFile);
	handoff.model = Utf8 (result.modelPath);
	handoff.sent = std::time (nullptr);
	handoff.elements = exporter.ElementsWritten ();
	handoff.surfaces = exporter.SurfaceCount ();
	handoff.faces = static_cast<std::int64_t> (writer.FaceCount ());
	handoff.kept = keep;
	API_ServerApplicationInfo server;
	ACAPI_GetReleaseNumber (&server);
	handoff.archicad = std::to_string (server.mainVersion);
	IO::Location handoffLoc = tempFolder;
	handoffLoc.AppendToLocal (IO::Name (project.fileName + ".json"));
	if (WriteWholeFile (handoffLoc, HandoffJson (handoff)) != NoError)
		return Fail ("The model was written, but not the note for Blender in the temp folder.");

	result.ok = true;
	result.switchedToBlender = SwitchToBlender (tempFolder, handoff.project);
	result.elements = exporter.ElementsWritten ();
	result.surfaces = exporter.SurfaceCount ();
	result.skippedPolygons = exporter.SkippedPolygons ();
	result.seconds = std::chrono::duration<double> (std::chrono::steady_clock::now () - start).count ();
	result.message = GS::UniString::Printf ("Sent %d elements, %d surfaces in %.1f s", result.elements, result.surfaces, result.seconds);
	if (exporter.SkippedElements () > 0)
		result.message += GS::UniString::Printf (", %d elements left out (errors)", exporter.SkippedElements ());
	if (keepNextToProject && !keep)
		result.message += " (to the temp folder: the project has no file of its own)";
	if (result.switchedToBlender)
		result.message += "; switched to Blender";
	return result;
}

GS::UniString NextModelPath (bool keepNextToProject, bool* fallsBackToTemp)
{
	Targets targets;
	if (fallsBackToTemp != nullptr)
		*fallsBackToTemp = false;
	if (!ComputeTargets (keepNextToProject, &targets))
		return GS::UniString ();
	if (fallsBackToTemp != nullptr)
		*fallsBackToTemp = keepNextToProject && !targets.keep;
	GS::UniString path;
	targets.objLoc.ToPath (&path);
	return path;
}


GS::UniString TempFolderPath ()
{
	IO::Location folder;
	if (TempFolder (&folder) != NoError)
		return GS::UniString ();
	GS::UniString path;
	folder.ToPath (&path);
	return path;
}


Int32 CountTempFiles ()
{
	IO::Location folder;
	if (TempFolder (&folder) != NoError)
		return 0;
	return static_cast<Int32> (TempFiles (folder).GetSize ());
}


Int32 ClearTempFolder ()
{
	IO::Location folder;
	if (TempFolder (&folder) != NoError)
		return -1;
	Int32 deleted = 0;
	for (const IO::Location& loc : TempFiles (folder)) {
		if (IO::fileSystem.Delete (loc) == NoError)
			++deleted;
	}
	return deleted;
}

}	// namespace odv
