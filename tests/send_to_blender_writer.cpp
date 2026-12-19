// Test of the Archicad add-on's writer (archicad/send_to_blender/Src/ObjWriter
// and Handoff), without Archicad: unit checks, then a small model written the
// way the add-on writes it, for tests/test_send_to_blender_import.py.
//
// Build and run (any C++20 compiler):
//
//     cd archicad/send_to_blender/Src
//     g++ -std=c++20 -Wall -Wextra -I . ../../../tests/send_to_blender_writer.cpp ObjWriter.cpp Handoff.cpp -o <out>/writer
//     <out>/writer <output folder> v1|v2|check
//
// v1 and v2 write <output folder>/<project>.obj and .mtl, two states of one
// model, and the note <output folder>/handoff/<project>.json naming the OBJ.
// check runs the unit checks only. Exit code 1 if a check fails.
// pick <project> <note>... prints the process id the add-on would bring to the
// front for the project, from the given Blender notes (0 if none).

#include "ObjWriter.hpp"
#include "Handoff.hpp"

#include <cstdio>
#include <ctime>
#include <iterator>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <string>
#include <vector>

using namespace odv;

static int failures = 0;

static void Check (const std::string& name, bool ok, const std::string& detail = "")
{
	std::cout << (ok ? "PASS " : "FAIL ") << name << (detail.empty () ? "" : "  [" + detail + "]") << "\n";
	if (!ok)
		++failures;
}


static void UnitChecks ()
{
	Check ("number: integer", FormatNumber (3.0) == "3", FormatNumber (3.0));
	Check ("number: decimals trimmed", FormatNumber (0.25) == "0.25", FormatNumber (0.25));
	Check ("number: 6 decimals", FormatNumber (1.0 / 3.0) == "0.333333", FormatNumber (1.0 / 3.0));
	Check ("number: negative", FormatNumber (-12.5) == "-12.5", FormatNumber (-12.5));
	Check ("number: tiny is 0, no -0", FormatNumber (-1e-9) == "0", FormatNumber (-1e-9));
	Check ("number: large coordinates keep mm", FormatNumber (650123.4567) == "650123.4567", FormatNumber (650123.4567));
	Check ("name: one line, trimmed", ObjWriter::CleanName ("  a\nb\tc ") == "a b c", ObjWriter::CleanName ("  a\nb\tc "));
	Check ("json: escaped", JsonString ("C:\\x\\\"q\"\n") == "\"C:\\\\x\\\\\\\"q\\\"\\n\"", JsonString ("C:\\x\\\"q\"\n"));
	Check ("json: UTF-8 kept", JsonString ("Családi ház") == "\"Családi ház\"");
	Check ("time: ISO UTC", IsoTimeUTC (0) == "1970-01-01T00:00:00Z", IsoTimeUTC (0));
	Check ("file name: bad characters", SafeFileName ("a/b:c*?\"<>|. ") == "a_b_c______", SafeFileName ("a/b:c*?\"<>|. "));
	Check ("file name: never empty", SafeFileName ("") == "Untitled");

	{	// Blenders waiting for a send: notes as the updater writes them (json.dumps, ensure_ascii=False)
	const std::time_t now = 1797704229;
	const std::string a = "{\"format\": 1, \"pid\": 4321, \"updated_unix\": 1797704227, \"projects\": [\"Családi ház\", \"Other\"]}";
	const std::string b = "{\"format\": 1, \"pid\": 999, \"updated_unix\": 1797704228, \"projects\": [\"Családi ház\"]}";
	const std::string old = "{\"format\": 1, \"pid\": 777, \"updated_unix\": 1797700000, \"projects\": [\"Családi ház\"]}";
	const std::string escaped = "{\"format\": 1, \"pid\": 55, \"updated_unix\": 1797704229, \"projects\": [\"Csal\\u00e1di \\\"h\\u00e1z\\\" \\ud83c\\udfe0\"]}";
	BlenderListener l;
	Check ("listener: parsed", ParseListener (a, &l) && l.pid == 4321 && l.updated == 1797704227 && l.projects.size () == 2
		   && l.projects[0] == "Családi ház");
	Check ("listener: escapes and surrogate pairs decoded", ParseListener (escaped, &l) && l.projects.size () == 1
		   && l.projects[0] == "Családi \"ház\" \xF0\x9F\x8F\xA0", l.projects.empty () ? "" : l.projects[0]);
	Check ("listener: empty list", ParseListener ("{\"format\":1,\"pid\":3,\"updated_unix\":5,\"projects\":[]}", &l) && l.projects.empty ());
	Check ("listener: other format refused", !ParseListener ("{\"format\": 2, \"pid\": 1, \"updated_unix\": 1, \"projects\": []}", &l));
	Check ("listener: broken refused", !ParseListener ("{\"format\": 1, \"pid\": 1, \"updated_unix\": 1, \"projects\": [\"x\"", &l)
		   && !ParseListener ("not json", &l));
	Check ("pick: the most recently refreshed that follows the project", PickBlender ({a, b, old}, "Családi ház", now) == 999);
	Check ("pick: only those that follow it", PickBlender ({a, b}, "Other", now) == 4321);
	Check ("pick: none follows", PickBlender ({a, b}, "Nobody", now) == 0);
	Check ("pick: a stale note is ignored", PickBlender ({old}, "Családi ház", now) == 0);
	Check ("pick: broken notes are skipped", PickBlender ({"", "{", b}, "Családi ház", now) == 999);
	}

	std::string out;
	ObjWriter w ([&out] (const char* d, std::size_t n) { out.append (d, n); return true; }, "m.mtl", "test", false);
	w.BeginObject ("e1");
	w.UseMaterial ("Paint");
	std::uint64_t a = w.AddVertex (0, 0, 0), b = w.AddVertex (1, 0, 0), c = w.AddVertex (1, 1, 0);
	std::uint64_t n = w.AddNormal (0, 0, 2);
	w.AddFace ({ { a, 0, n }, { b, 0, n }, { c, 0, n } });
	w.UseMaterial ("Paint");		// unchanged: not written again
	std::uint64_t t = w.AddUV (0.5, 0.25);
	w.AddFace ({ { a, t, 0 }, { b, t, 0 }, { c, t, 0 } });
	w.AddFace ({ { a, t, n }, { b, 0, n }, { c, t, n } });	// a corner without UV: no UVs for the face
	Check ("writer: finished", w.Finish ());
	std::string expected =
		"# test\nmtllib m.mtl\no e1\nusemtl Paint\nv 0 0 0\nv 1 0 0\nv 1 1 0\nvn 0 0 1\n"
		"f 1//1 2//1 3//1\nvt 0.5 0.25\nf 1/1 2/1 3/1\nf 1//1 2//1 3//1\n";
	Check ("writer, one object per element: text", out == expected, out);
	Check ("writer: counts", w.VertexCount () == 3 && w.FaceCount () == 3);

	// grouped by surface: vertices as they come, then one object per material with its faces
	std::string g;
	ObjWriter gw ([&g] (const char* d, std::size_t n) { g.append (d, n); return true; }, "m.mtl", "test");
	gw.BeginObject ("e1");			// ignored
	gw.UseMaterial ("Paint");
	std::uint64_t p1 = gw.AddVertex (0, 0, 0), p2 = gw.AddVertex (1, 0, 0), p3 = gw.AddVertex (1, 1, 0);
	gw.AddFace ({ { p1, 0, 0 }, { p2, 0, 0 }, { p3, 0, 0 } });
	gw.UseMaterial ("Glass");
	gw.AddFace ({ { p3, 0, 0 }, { p2, 0, 0 }, { p1, 0, 0 } });
	gw.BeginObject ("e2");
	gw.UseMaterial ("Paint");
	std::uint64_t p4 = gw.AddVertex (2, 0, 0);
	gw.AddFace ({ { p2, 0, 0 }, { p4, 0, 0 }, { p3, 0, 0 } });
	Check ("writer, grouped: finished", gw.Finish ());
	std::string expectedGrouped =
		"# test\nmtllib m.mtl\nv 0 0 0\nv 1 0 0\nv 1 1 0\nv 2 0 0\n"
		"o Paint\nusemtl Paint\nf 1 2 3\nf 2 4 3\n"
		"o Glass\nusemtl Glass\nf 3 2 1\n";
	Check ("writer, grouped by surface: text", g == expectedGrouped, g);
	Check ("writer, grouped: counts", gw.VertexCount () == 4 && gw.FaceCount () == 3);

	bool failed = false;
	ObjWriter broken ([] (const char*, std::size_t) { return false; }, "m.mtl", "test");
	broken.AddVertex (0, 0, 0);
	failed = !broken.Finish ();
	Check ("writer: a failing sink is reported", failed);

	std::string mtl = ObjWriter::MtlText ({ { "Glass", 0.5, 0.75, 1.0, 0.2 } }, "test");
	Check ("mtl: text", mtl == "# test\n\nnewmtl Glass\nKd 0.5 0.75 1\nd 0.2\nillum 2\n", mtl);
}


// A box element, as the add-on writes an Archicad element: its own object,
// all vertices of the body, then the faces with a material each, Archicad's
// UVs (metres along the face) and one normal per face.
static void Box (ObjWriter& w, const std::string& guid, double x0, double y0, double z0, double size,
				 const std::string& sides, const std::string& top)
{
	w.BeginObject (guid);
	std::uint64_t v[8];
	for (int i = 0; i < 8; ++i)
		v[i] = w.AddVertex (x0 + ((i & 1) ? size : 0), y0 + ((i & 2) ? size : 0), z0 + ((i & 4) ? size : 0));
	struct Face { int c[4]; double nx, ny, nz; bool top; };
	const Face faces[] = {
		{ { 0, 2, 3, 1 },  0,  0, -1, false },	// bottom
		{ { 4, 5, 7, 6 },  0,  0,  1, true },		// top
		{ { 0, 1, 5, 4 },  0, -1,  0, false },
		{ { 1, 3, 7, 5 },  1,  0,  0, false },
		{ { 3, 2, 6, 7 },  0,  1,  0, false },
		{ { 2, 0, 4, 6 }, -1,  0,  0, false },
	};
	for (const Face& f : faces) {
		w.UseMaterial (f.top ? top : sides);
		std::uint64_t n = w.AddNormal (f.nx, f.ny, f.nz);
		std::vector<Corner> corners;
		for (int k = 0; k < 4; ++k) {
			int i = f.c[k];
			double px = x0 + ((i & 1) ? size : 0), py = y0 + ((i & 2) ? size : 0), pz = z0 + ((i & 4) ? size : 0);
			double u = f.nz != 0 ? px : (f.nx != 0 ? py : px);
			double vv = f.nz != 0 ? py : pz;
			corners.push_back ({ v[i], w.AddUV (u, vv), n });
		}
		w.AddFace (corners);
	}
}


static int WriteModel (const std::filesystem::path& folder, const std::string& version)
{
	const std::string project = "Családi ház";
	std::filesystem::create_directories (folder / "handoff");
	std::string base = SafeFileName (project);
	std::filesystem::path obj = folder / std::filesystem::path (base + ".obj");
	std::filesystem::path mtl = folder / std::filesystem::path (base + ".mtl");

	std::ofstream f (obj, std::ios::binary);
	ObjWriter w ([&f] (const char* d, std::size_t n) { f.write (d, static_cast<std::streamsize> (n)); return bool (f); },
				 base + ".mtl", "odv Send to Blender: " + project);
	std::vector<MaterialDef> materials = { { "Paint - Sand Beige", 0.9, 0.85, 0.7, 1.0 }, { "Brick", 0.6, 0.3, 0.2, 1.0 } };
	if (version == "v1") {
		Box (w, "{11111111-0000-0000-0000-000000000001}", 0, 0, 0, 1, "Paint - Sand Beige", "Paint - Sand Beige");
		Box (w, "{11111111-0000-0000-0000-000000000002}", 3, 0, 0, 1, "Üveg - víztiszta", "Üveg - víztiszta");
		Box (w, "{11111111-0000-0000-0000-000000000003}", 6, 0, 0, 1, "Paint - Sand Beige", "Brick");
		materials.push_back ({ "Üveg - víztiszta", 0.8, 0.9, 1.0, 0.3 });
	} else {
		Box (w, "{11111111-0000-0000-0000-000000000001}", 0, 0, 1, 1, "Paint - Sand Beige", "Paint - Sand Beige");	// up 1 m
		Box (w, "{11111111-0000-0000-0000-000000000003}", 6, 0, 0, 1, "Paint - Sand Beige", "Brick");
		Box (w, "{11111111-0000-0000-0000-000000000004}", 9, 0, 0, 1, "Steel", "Steel");
		materials.push_back ({ "Steel", 0.5, 0.5, 0.55, 1.0 });
	}
	bool ok = w.Finish ();
	f.close ();
	std::ofstream (mtl, std::ios::binary) << ObjWriter::MtlText (materials, "odv Send to Blender: " + project);

	Handoff h;
	h.project = project;
	h.projectFile = "C:\\Projects\\" + project + ".pln";
	h.model = std::filesystem::absolute (obj).string ();
	h.sent = version == "v1" ? 1797680000 : 1797683600;
	h.elements = 3;
	h.surfaces = static_cast<std::int64_t> (materials.size ());
	h.faces = static_cast<std::int64_t> (w.FaceCount ());
	h.archicad = "30";
	std::ofstream (folder / "handoff" / std::filesystem::path (base + ".json"), std::ios::binary) << HandoffJson (h);
	Check (std::string ("model ") + version + " written", ok);
	return failures ? 1 : 0;
}


int main (int argc, char** argv)
{
	if (argc >= 3 && std::string (argv[1]) == "pick") {
		// pick <project> <note>...: the process id the add-on would bring to the front,
		// from Blender's notes as the updater writes them (tests/test_send_to_blender_open.py)
		std::vector<std::string> notes;
		for (int i = 3; i < argc; ++i) {
			std::ifstream f (std::filesystem::path (argv[i]), std::ios::binary);
			notes.push_back (std::string (std::istreambuf_iterator<char> (f), std::istreambuf_iterator<char> ()));
		}
		std::cout << PickBlender (notes, argv[2], std::time (nullptr)) << "\n";
		return 0;
	}
	if (argc < 3) {
		std::cerr << "usage: writer <output folder> v1|v2|check\n       writer pick <project> <note>...\n";
		return 2;
	}
	UnitChecks ();
	std::string what = argv[2];
	if (what == "v1" || what == "v2")
		WriteModel (argv[1], what);
	std::cout << (failures ? "FAILED\n" : "all checks passed\n");
	return failures ? 1 : 0;
}
