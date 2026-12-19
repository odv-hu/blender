#include "ObjWriter.hpp"

#include <charconv>
#include <cmath>
#include <system_error>

namespace odv {

static const std::size_t FlushSize = 4 * 1024 * 1024;


static void AppendNumber (std::string& out, double value)
{
	if (!std::isfinite (value) || std::fabs (value) < 5e-7)
		value = 0.0;
	char buf[64];
	std::to_chars_result res = std::to_chars (buf, buf + sizeof (buf), value, std::chars_format::fixed, 6);
	if (res.ec != std::errc ()) {
		out += '0';
		return;
	}
	char* end = res.ptr;
	char* dot = nullptr;
	for (char* p = buf; p < end; ++p) {
		if (*p == '.')
			dot = p;
	}
	if (dot != nullptr) {
		while (end > dot + 1 && end[-1] == '0')
			--end;
		if (end == dot + 1)
			end = dot;
	}
	if (end - buf == 2 && buf[0] == '-' && buf[1] == '0')	// "-0"
		out += '0';
	else
		out.append (buf, static_cast<std::size_t> (end - buf));
}


std::string FormatNumber (double value)
{
	std::string s;
	AppendNumber (s, value);
	return s;
}


std::string ObjWriter::CleanName (const std::string& name)
{
	std::string s;
	s.reserve (name.size ());
	for (char c : name)
		s += (c == '\r' || c == '\n' || c == '\t') ? ' ' : c;
	std::size_t first = s.find_first_not_of (' ');
	if (first == std::string::npos)
		return std::string ();
	std::size_t last = s.find_last_not_of (' ');
	return s.substr (first, last - first + 1);
}


ObjWriter::ObjWriter (Sink sinkIn, const std::string& mtlFileName, const std::string& comment) :
	sink (std::move (sinkIn))
{
	buffer.reserve (FlushSize + 4096);
	buffer += "# " + CleanName (comment) + "\n";
	buffer += "mtllib " + CleanName (mtlFileName) + "\n";
}


void ObjWriter::Flush ()
{
	if (buffer.empty ())
		return;
	if (!failed && !sink (buffer.data (), buffer.size ()))
		failed = true;
	buffer.clear ();
}


void ObjWriter::Number (double value)
{
	AppendNumber (buffer, value);
}


void ObjWriter::BeginObject (const std::string& name)
{
	buffer += "o ";
	buffer += CleanName (name);
	buffer += '\n';
	hasMaterial = false;	// the importer starts each object without a material
}


void ObjWriter::UseMaterial (const std::string& name)
{
	if (hasMaterial && name == currentMaterial)
		return;
	currentMaterial = name;
	hasMaterial = true;
	buffer += "usemtl ";
	buffer += CleanName (name);
	buffer += '\n';
}


std::uint64_t ObjWriter::AddVertex (double x, double y, double z)
{
	buffer += "v ";
	Number (x);
	buffer += ' ';
	Number (y);
	buffer += ' ';
	Number (z);
	buffer += '\n';
	return ++vertices;
}


std::uint64_t ObjWriter::AddUV (double u, double v)
{
	buffer += "vt ";
	Number (u);
	buffer += ' ';
	Number (v);
	buffer += '\n';
	return ++uvs;
}


std::uint64_t ObjWriter::AddNormal (double x, double y, double z)
{
	double len = std::sqrt (x * x + y * y + z * z);
	if (len > 1e-12) {
		x /= len;
		y /= len;
		z /= len;
	}
	buffer += "vn ";
	Number (x);
	buffer += ' ';
	Number (y);
	buffer += ' ';
	Number (z);
	buffer += '\n';
	return ++normals;
}


void ObjWriter::AddFace (const std::vector<Corner>& corners)
{
	if (corners.size () < 3)
		return;
	bool withUV = true;
	bool withNormal = true;
	for (const Corner& c : corners) {
		withUV = withUV && c.vt != 0;
		withNormal = withNormal && c.vn != 0;
	}
	buffer += 'f';
	char buf[32];
	for (const Corner& c : corners) {
		buffer += ' ';
		std::to_chars_result res = std::to_chars (buf, buf + sizeof (buf), c.v);
		buffer.append (buf, static_cast<std::size_t> (res.ptr - buf));
		if (withUV || withNormal) {
			buffer += '/';
			if (withUV) {
				res = std::to_chars (buf, buf + sizeof (buf), c.vt);
				buffer.append (buf, static_cast<std::size_t> (res.ptr - buf));
			}
			if (withNormal) {
				buffer += '/';
				res = std::to_chars (buf, buf + sizeof (buf), c.vn);
				buffer.append (buf, static_cast<std::size_t> (res.ptr - buf));
			}
		}
	}
	buffer += '\n';
	++faces;
	if (buffer.size () >= FlushSize)
		Flush ();
}


bool ObjWriter::Finish ()
{
	Flush ();
	return !failed;
}


std::string ObjWriter::MtlText (const std::vector<MaterialDef>& materials, const std::string& comment)
{
	std::string s = "# " + CleanName (comment) + "\n";
	for (const MaterialDef& m : materials) {
		s += "\nnewmtl " + CleanName (m.name) + "\n";
		s += "Kd ";
		AppendNumber (s, m.r);
		s += ' ';
		AppendNumber (s, m.g);
		s += ' ';
		AppendNumber (s, m.b);
		s += "\nd ";
		AppendNumber (s, m.alpha);
		s += "\nillum 2\n";
	}
	return s;
}

}	// namespace odv
