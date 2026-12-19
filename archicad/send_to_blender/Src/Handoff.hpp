// The small JSON file that tells Blender where the last model of a project is.
//
// Standard C++ only, so that it can be tested without Archicad.

#ifndef ODV_HANDOFF_HPP
#define ODV_HANDOFF_HPP

#include <cstdint>
#include <ctime>
#include <string>
#include <vector>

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

// --- Blenders waiting for a send ---------------------------------------------------
//
// While a Blender scene follows a project with *Open the update when sent* on,
// the updater keeps a note <temp>/odv/archicad/blender/<pid>.json:
//     {"format": 1, "pid": 4321, "updated_unix": 1797704229, "projects": ["Családi ház"]}
// After a send, the add-on brings the window of the Blender that follows the
// project to the front; that Blender opens its update dialog by itself.

constexpr const char*	ListenerSubfolder = "blender";
constexpr int			ListenerMaxAgeSeconds = 120;	// Blender refreshes its note every few seconds

struct BlenderListener {
	long long		pid = 0;
	std::time_t		updated = 0;
	std::vector<std::string>	projects;
};

// Reads one note; false if it is not a note of this format.
bool		ParseListener (const std::string& json, BlenderListener* out);

// Of the notes' texts, the process id of the Blender to switch to: one that
// follows the project and refreshed its note at most maxAgeSeconds before now,
// the most recently refreshed. 0 if there is none.
long long	PickBlender (const std::vector<std::string>& jsons, const std::string& project,
						 std::time_t now, int maxAgeSeconds = ListenerMaxAgeSeconds);

}	// namespace odv

#endif
