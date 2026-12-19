#include "Handoff.hpp"

#include <cstdio>
#include <cstdlib>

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

// --- Blenders waiting for a send ---------------------------------------------------

namespace {

void SkipSpace (const std::string& s, std::size_t* i)
{
	while (*i < s.size () && (s[*i] == ' ' || s[*i] == '\t' || s[*i] == '\n' || s[*i] == '\r'))
		++*i;
}


void AppendUtf8 (std::string* out, unsigned long cp)
{
	if (cp < 0x80) {
		*out += static_cast<char> (cp);
	} else if (cp < 0x800) {
		*out += static_cast<char> (0xC0 | (cp >> 6));
		*out += static_cast<char> (0x80 | (cp & 0x3F));
	} else if (cp < 0x10000) {
		*out += static_cast<char> (0xE0 | (cp >> 12));
		*out += static_cast<char> (0x80 | ((cp >> 6) & 0x3F));
		*out += static_cast<char> (0x80 | (cp & 0x3F));
	} else {
		*out += static_cast<char> (0xF0 | (cp >> 18));
		*out += static_cast<char> (0x80 | ((cp >> 12) & 0x3F));
		*out += static_cast<char> (0x80 | ((cp >> 6) & 0x3F));
		*out += static_cast<char> (0x80 | (cp & 0x3F));
	}
}


bool Hex4 (const std::string& s, std::size_t i, unsigned long* value)
{
	if (i + 4 > s.size ())
		return false;
	*value = 0;
	for (std::size_t k = i; k < i + 4; ++k) {
		char c = s[k];
		int d = (c >= '0' && c <= '9') ? c - '0' : (c >= 'a' && c <= 'f') ? c - 'a' + 10 : (c >= 'A' && c <= 'F') ? c - 'A' + 10 : -1;
		if (d < 0)
			return false;
		*value = *value * 16 + static_cast<unsigned long> (d);
	}
	return true;
}


// A JSON string starting at s[*i] (the opening quote), decoded to UTF-8.
bool ReadString (const std::string& s, std::size_t* i, std::string* out)
{
	if (*i >= s.size () || s[*i] != '"')
		return false;
	++*i;
	out->clear ();
	while (*i < s.size ()) {
		char c = s[(*i)++];
		if (c == '"')
			return true;
		if (c != '\\') {
			*out += c;
			continue;
		}
		if (*i >= s.size ())
			return false;
		char e = s[(*i)++];
		switch (e) {
			case '"':	*out += '"';	break;
			case '\\':	*out += '\\';	break;
			case '/':	*out += '/';	break;
			case 'b':	*out += '\b';	break;
			case 'f':	*out += '\f';	break;
			case 'n':	*out += '\n';	break;
			case 'r':	*out += '\r';	break;
			case 't':	*out += '\t';	break;
			case 'u': {
				unsigned long cp = 0;
				if (!Hex4 (s, *i, &cp))
					return false;
				*i += 4;
				if (cp >= 0xD800 && cp <= 0xDBFF && *i + 6 <= s.size () && s[*i] == '\\' && s[*i + 1] == 'u') {
					unsigned long low = 0;
					if (Hex4 (s, *i + 2, &low) && low >= 0xDC00 && low <= 0xDFFF) {
						cp = 0x10000 + ((cp - 0xD800) << 10) + (low - 0xDC00);
						*i += 6;
					}
				}
				AppendUtf8 (out, cp);
				break;
			}
			default:
				return false;
		}
	}
	return false;
}


// The position just after "key": in a flat JSON object, or npos.
std::size_t ValueOf (const std::string& s, const char* key)
{
	std::string quoted = JsonString (key);
	std::size_t at = 0;
	while ((at = s.find (quoted, at)) != std::string::npos) {
		std::size_t i = at + quoted.size ();
		SkipSpace (s, &i);
		if (i < s.size () && s[i] == ':') {
			++i;
			SkipSpace (s, &i);
			return i;
		}
		at = i;
	}
	return std::string::npos;
}


bool ReadInteger (const std::string& s, const char* key, long long* value)
{
	std::size_t i = ValueOf (s, key);
	if (i == std::string::npos || i >= s.size ())
		return false;
	char* end = nullptr;
	long long v = std::strtoll (s.c_str () + i, &end, 10);
	if (end == s.c_str () + i)
		return false;
	*value = v;
	return true;
}

}	// namespace


bool ParseListener (const std::string& json, BlenderListener* out)
{
	long long format = 0, pid = 0, updated = 0;
	if (!ReadInteger (json, "format", &format) || format != HandoffFormat)
		return false;
	if (!ReadInteger (json, "pid", &pid) || pid <= 0)
		return false;
	if (!ReadInteger (json, "updated_unix", &updated))
		return false;
	std::size_t i = ValueOf (json, "projects");
	if (i == std::string::npos || i >= json.size () || json[i] != '[')
		return false;
	++i;
	std::vector<std::string> projects;
	SkipSpace (json, &i);
	if (i < json.size () && json[i] == ']') {
		// empty list
	} else {
		while (true) {
			std::string name;
			SkipSpace (json, &i);
			if (!ReadString (json, &i, &name))
				return false;
			projects.push_back (name);
			SkipSpace (json, &i);
			if (i < json.size () && json[i] == ',') {
				++i;
				continue;
			}
			if (i < json.size () && json[i] == ']')
				break;
			return false;
		}
	}
	out->pid = pid;
	out->updated = static_cast<std::time_t> (updated);
	out->projects = projects;
	return true;
}


long long PickBlender (const std::vector<std::string>& jsons, const std::string& project,
					   std::time_t now, int maxAgeSeconds)
{
	long long best = 0;
	std::time_t bestUpdated = 0;
	for (const std::string& json : jsons) {
		BlenderListener l;
		if (!ParseListener (json, &l))
			continue;
		if (now - l.updated > maxAgeSeconds || l.updated - now > maxAgeSeconds)
			continue;
		bool follows = false;
		for (const std::string& p : l.projects)
			follows = follows || p == project;
		if (follows && (best == 0 || l.updated > bestUpdated)) {
			best = l.pid;
			bestUpdated = l.updated;
		}
	}
	return best;
}

}	// namespace odv
