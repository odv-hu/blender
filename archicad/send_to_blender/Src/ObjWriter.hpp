// OBJ and MTL text for the model Archicad sends to Blender.
//
// Standard C++ only, so that it can be tested without Archicad. The text is
// handed to a sink in chunks, so a large model never sits in memory whole.

#ifndef ODV_OBJWRITER_HPP
#define ODV_OBJWRITER_HPP

#include <cstddef>
#include <cstdint>
#include <functional>
#include <string>
#include <vector>

namespace odv {

// One corner of a face: 1-based indices into the vertices, UVs and normals
// written so far; 0 for no UV or no normal.
struct Corner {
	std::uint64_t v = 0;
	std::uint64_t vt = 0;
	std::uint64_t vn = 0;
};

struct MaterialDef {
	std::string	name;
	double		r = 0.8, g = 0.8, b = 0.8;	// surface colour, 0..1
	double		alpha = 1.0;				// 1 - transparency
};

class ObjWriter {
public:
	using Sink = std::function<bool (const char* data, std::size_t size)>;

	// mtlFileName: written as `mtllib`, a name next to the OBJ.
	ObjWriter (Sink sink, const std::string& mtlFileName, const std::string& comment);

	void			BeginObject (const std::string& name);
	void			UseMaterial (const std::string& name);
	std::uint64_t	AddVertex (double x, double y, double z);
	std::uint64_t	AddUV (double u, double v);
	std::uint64_t	AddNormal (double x, double y, double z);
	void			AddFace (const std::vector<Corner>& corners);

	bool			Finish ();		// flushes the rest; false if the sink failed at any point

	std::uint64_t	VertexCount () const { return vertices; }
	std::uint64_t	FaceCount () const { return faces; }

	static std::string	MtlText (const std::vector<MaterialDef>& materials, const std::string& comment);
	static std::string	CleanName (const std::string& name);	// one line, no leading or trailing space

private:
	void	Number (double value);
	void	Flush ();

	Sink			sink;
	std::string		buffer;
	std::string		currentMaterial;
	bool			hasMaterial = false;
	bool			failed = false;
	std::uint64_t	vertices = 0;
	std::uint64_t	uvs = 0;
	std::uint64_t	normals = 0;
	std::uint64_t	faces = 0;
};

// Text of a number as OBJ wants it: fixed point, at most 6 decimals, no
// trailing zeros, '.' as the decimal separator whatever the locale.
std::string FormatNumber (double value);

}	// namespace odv

#endif
