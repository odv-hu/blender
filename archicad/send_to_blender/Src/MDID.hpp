// The add-on's identifier (MDID), compiled into the 'MDID' resource.
//
// A licensed Archicad loads an add-on only with an identifier registered to
// its developer: register for free as an Archicad API developer, create an
// add-on ID there, and put the two numbers into MDIDLocal.hpp next to this
// file (git-ignored), as
//
//     #define ODV_MDID_DEVELOPER 123456789
//     #define ODV_MDID_LOCAL     987654321
//
// Without it the placeholders below are used, which only a demo Archicad
// accepts.

#ifndef ODV_MDID_HPP
#define ODV_MDID_HPP

#if defined (__has_include)
	#if __has_include ("MDIDLocal.hpp")
		#include "MDIDLocal.hpp"
	#endif
#endif

#if !defined (ODV_MDID_DEVELOPER)
	#define ODV_MDID_DEVELOPER	1
#endif
#if !defined (ODV_MDID_LOCAL)
	#define ODV_MDID_LOCAL		1
#endif

#endif
