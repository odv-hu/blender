#include "Handoff.hpp"

#include <cstdio>

namespace odv {

std::string JsonString (const std::string& utf8)
{
	std::string s = "\"";
	for (unsigned char c : utf8) {
		switch (c) {
			case '"':	s += "\\\"";	break;
			case '\\':	s += "\\\\";	break;
			case '\n':	s += "\\n";		break;
			case '\r':	s += "\\r";		break;
			case '\t':	s += "\\t";		break;
			default:
				if (c < 0x20) {
					char buf[8];
					std::snprintf (buf, sizeof (buf), "\\u%04x", static_cast<unsigned int> (c));
					s += buf;
				} else {
					s += static_cast<char> (c);
				}
		}
	}
	return s + "\"";
}


std::string IsoTimeUTC (std::time_t t)
{
	std::tm tmUtc {};
#if defined (_WIN32)
	gmtime_s (&tmUtc, &t);
#else
	gmtime_r (&t, &tmUtc);
#endif
	char buf[32];
	std::strftime (buf, sizeof (buf), "%Y-%m-%dT%H:%M:%SZ", &tmUtc);
	return buf;
}


std::string HandoffJson (const Handoff& h)
{
	std::string s = "{\n";
	s += "  \"format\": " + std::to_string (HandoffFormat) + ",\n";
	s += "  \"project\": " + JsonString (h.project) + ",\n";
	s += "  \"project_file\": " + JsonString (h.projectFile) + ",\n";
	s += "  \"model\": " + JsonString (h.model) + ",\n";
	s += "  \"sent\": " + JsonString (IsoTimeUTC (h.sent)) + ",\n";
	s += "  \"sent_unix\": " + std::to_string (static_cast<long long> (h.sent)) + ",\n";
	s += "  \"elements\": " + std::to_string (h.elements) + ",\n";
	s += "  \"surfaces\": " + std::to_string (h.surfaces) + ",\n";
	s += "  \"faces\": " + std::to_string (h.faces) + ",\n";
	s += std::string ("  \"kept\": ") + (h.kept ? "true" : "false") + ",\n";
	s += "  \"archicad\": " + JsonString (h.archicad) + "\n";
	s += "}\n";
	return s;
}


std::string SafeFileName (const std::string& utf8)
{
	std::string s;
	for (unsigned char c : utf8) {
		bool bad = c < 0x20 || c == '<' || c == '>' || c == ':' || c == '"' || c == '/' || c == '\\' || c == '|' || c == '?' || c == '*';
		s += bad ? '_' : static_cast<char> (c);
	}
	while (!s.empty () && (s.back () == ' ' || s.back () == '.'))
		s.pop_back ();
	while (!s.empty () && s.front () == ' ')
		s.erase (s.begin ());
	return s.empty () ? std::string ("Untitled") : s;
}

}	// namespace odv
