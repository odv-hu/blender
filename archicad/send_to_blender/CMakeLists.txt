# odv Send to Blender: Archicad add-on (Windows, Archicad 30).
#
# Built with Graphisoft's add-on CMake tools in the folder Tools (see README.md):
#     python Tools/BuildAddOn.py --configFile config.json --acVersion 30
# BuildAddOn.py downloads the API Development Kit and passes AC_VERSION and
# AC_API_DEVKIT_DIR.

cmake_minimum_required (VERSION 3.19)

if (NOT EXISTS "${CMAKE_CURRENT_LIST_DIR}/Tools/CMakeCommon.cmake")
    message (FATAL_ERROR "Tools/CMakeCommon.cmake is missing: clone Graphisoft's archicad-addon-cmake-tools into Tools (see README.md).")
endif ()
include (Tools/CMakeCommon.cmake)

set_property (GLOBAL PROPERTY USE_FOLDERS ON)
set (AC_API_DEVKIT_DIR "$ENV{AC_API_DEVKIT_DIR}" CACHE PATH "API DevKit directory (its Support folder).")

if (NOT DEFINED AC_VERSION)
    message (FATAL_ERROR "AC_VERSION is not set!")
endif ()

message (STATUS "Archicad Version: ${AC_VERSION}")
SetGlobalCompilerDefinitions (${AC_VERSION})

ReadConfigJson ()
set (AC_ADDON_LANGUAGE "${addOnDefaultLanguage}" CACHE STRING "Add-On language code.")

project (${addOnName}-${AC_VERSION})

set (AC_ADDON_FOR_DISTRIBUTION OFF CACHE BOOL "")

set (AddOnSourcesFolder Src)
set (AddOnResourcesFolder .)

GenerateAddOnProject (CMakeTarget ${AC_VERSION} "${AC_API_DEVKIT_DIR}" ${AddOnSourcesFolder} ${AddOnResourcesFolder} ${AC_ADDON_LANGUAGE} ${addOnDefaultLanguage} "")

# Warnings stay on, but don't fail the build: the sources were type-checked
# against the DevKit headers, not compiled with MSVC before their first build.
if (MSVC)
    target_compile_options (CMakeTarget PRIVATE /WX-)
endif ()
