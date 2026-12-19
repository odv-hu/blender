// odv Send to Blender: the add-on's entry points.
//
// Window > Palettes > Send to Blender opens the palette; File >
// Interoperability > Send to Blender sends straight away (give it a keyboard
// shortcut in Options > Work Environment > Keyboard Shortcuts).

#include "APIEnvir.h"
#include "ACAPinc.h"

#include "ResourceIds.hpp"
#include "Palette.hpp"

namespace {

GSErrCode MenuCommandHandler (const API_MenuParams* menuParams)
{
	switch (menuParams->menuItemRef.menuResID) {
		case ID_MENU_PALETTE:
			odv::SendPalette::Toggle ();
			break;
		case ID_MENU_SEND:
			odv::SendPalette::SendFromMenu ();
			break;
		default:
			break;
	}
	return NoError;
}

}	// namespace


API_AddonType CheckEnvironment (API_EnvirParams* envir)
{
	RSGetIndString (&envir->addOnInfo.name, ID_ADDON_INFO, 1, ACAPI_GetOwnResModule ());
	RSGetIndString (&envir->addOnInfo.description, ID_ADDON_INFO, 2, ACAPI_GetOwnResModule ());
	return APIAddon_Preload;
}


GSErrCode RegisterInterface (void)
{
	GSErrCode err = ACAPI_MenuItem_RegisterMenu (ID_MENU_PALETTE, ID_PROMPT_PALETTE, MenuCode_Palettes, MenuFlag_Default);
	if (err == NoError)
		err = ACAPI_MenuItem_RegisterMenu (ID_MENU_SEND, ID_PROMPT_SEND, MenuCode_Interoperability, MenuFlag_Default);
	return err;
}


GSErrCode Initialize (void)
{
	GSErrCode err = ACAPI_MenuItem_InstallMenuHandler (ID_MENU_PALETTE, MenuCommandHandler);
	if (err == NoError)
		err = ACAPI_MenuItem_InstallMenuHandler (ID_MENU_SEND, MenuCommandHandler);
	if (err == NoError)
		err = odv::SendPalette::RegisterPaletteControlCallBack ();
	return err;
}


GSErrCode FreeData (void)
{
	return NoError;
}
