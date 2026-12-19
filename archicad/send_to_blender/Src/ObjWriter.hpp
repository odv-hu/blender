// OBJ and MTL text for the model Archicad sends to Blender.
//
// Standard C++ only, so that it can be tested without Archicad. The text is
// handed to a sink in chunks, so a large model never sits in memory whole.
//
// Grouped by surface (the default), the faces are held per material and
// written at the end, one OBJ object per surface: Blender then creates a few
// dozen objects instead of one per element, which on a model of 9905
// elements makes the update in Blender about twice as fast. Vertices, UVs
// and normals are written as they come; their indices are global in OBJ.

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
	// groupBySurface: one object per material (faces held until Finish);
	// otherwise one object per BeginObject, in the order written.
	ObjWriter (Sink sink, const std::string& mtlFileName, const std::string& comment, bool groupBySurface = true);

	void			BeginObject (const std::string& name);		// ignored when grouping by surface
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

	struct SurfaceFaces {
		std::string		name;
		std::string		faces;
	};

	std::string&	FaceText ();	// where the next face line goes

	Sink			sink;
	bool			grouped = true;
	std::string		buffer;
	std::vector<SurfaceFaces>	surfaces;		// grouped: faces per material, in order of first use
	std::size_t		currentSurface = 0;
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
