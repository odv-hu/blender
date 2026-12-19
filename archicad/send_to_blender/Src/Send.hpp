// Sends the model of the 3D window to Blender: writes it as OBJ + MTL and
// leaves a handoff file that the odv tools' Archicad updater in Blender reads.

#ifndef ODV_SEND_HPP
#define ODV_SEND_HPP

#include "UniString.hpp"

namespace odv {

struct SendResult {
	bool			ok = false;
	bool			canceled = false;
	bool			switchedToBlender = false;	// a Blender followed the project and came to the front
	GS::UniString	message;		// one line for the palette or the report
	GS::UniString	modelPath;		// the OBJ written
	Int32			elements = 0;
	Int32			surfaces = 0;
	Int32			skippedPolygons = 0;
	double			seconds = 0.0;
};

// keepNextToProject: write next to the .pln (as <project>_blender.obj)
// instead of the temp folder. Falls back to the temp folder for a project
// without a file of its own (untitled, Teamwork), and says so.
SendResult	SendToBlender (bool keepNextToProject);

// Where the next send of the open project would write its model; sets
// *fallsBackToTemp when Keep is asked for but the project has no file.
GS::UniString	NextModelPath (bool keepNextToProject, bool* fallsBackToTemp);
GS::UniString	TempFolderPath ();

// The add-on's files (.obj, .mtl, .json) in the temp folder, of every
// project: how many there are, and deleting them (returns how many were
// deleted, -1 if the folder is not there). Models kept next to a project
// file are not touched.
Int32			CountTempFiles ();
Int32			ClearTempFolder ();

}	// namespace odv

#endif
