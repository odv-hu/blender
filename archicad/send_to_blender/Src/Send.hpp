// Sends the model of the 3D window to Blender: writes it as OBJ + MTL and
// leaves a handoff file that the odv tools' Archicad updater in Blender reads.

#ifndef ODV_SEND_HPP
#define ODV_SEND_HPP

#include "UniString.hpp"

namespace odv {

struct SendResult {
	bool			ok = false;
	bool			canceled = false;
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

}	// namespace odv

#endif
