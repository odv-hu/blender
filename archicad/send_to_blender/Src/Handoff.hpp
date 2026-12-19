// The small JSON file that tells Blender where the last model of a project is.
//
// Standard C++ only, so that it can be tested without Archicad.

#ifndef ODV_HANDOFF_HPP
#define ODV_HANDOFF_HPP

#include <cstdint>
#include <ctime>
#include <string>

namespace odv {

// Version of the handoff format; Blender ignores files of other versions.
constexpr int HandoffFormat = 1;

struct Handoff {
	std::string		project;		// project name, as Archicad shows it
	std::string		projectFile;	// full path of the .pln, or "" (untitled, Teamwork)
	std::string		model;			// full path of the OBJ written
	std::time_t		sent = 0;		// when, seconds since 1970 (UTC)
	std::int64_t	elements = 0;
	std::int64_t	surfaces = 0;
	std::int64_t	faces = 0;
	bool			kept = false;	// written next to the project file instead of the temp folder
	std::string		archicad;		// Archicad version, e.g. "30"
};

std::string	JsonString (const std::string& utf8);		// quoted and escaped
std::string	IsoTimeUTC (std::time_t t);					// 2026-12-19T13:42:10Z
std::string	HandoffJson (const Handoff& h);

// A file name made from a project name: characters Windows does not allow
// in file names become '_'; never empty.
std::string	SafeFileName (const std::string& utf8);

}	// namespace odv

#endif
