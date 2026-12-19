// Platform set-up included before the Archicad API headers.

#ifndef ODV_APIENVIR_H
#define ODV_APIENVIR_H

#if defined (_MSC_VER) || defined (_WIN32)
	#if !defined (WINDOWS)
		#define WINDOWS
	#endif
#endif

#if defined (WINDOWS)
	#include "Win32Interface.hpp"
#endif

#if defined (macintosh)
	#include <CoreServices/CoreServices.h>
#endif

#if !defined (ACExtension)
	#define ACExtension
#endif

#endif
