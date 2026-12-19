#include "Palette.hpp"
#include "ResourceIds.hpp"

namespace odv {

static const GS::Guid	paletteGuid ("{6E3B2A91-4C7D-4F0B-9A55-2D8C1E7F3B60}");

GS::Ref<SendPalette>	SendPalette::instance;


// --- preferences -------------------------------------------------------------

namespace {

const Int32 PrefsVersion = 1;

struct Prefs {
	Int32	keepNextToProject = 0;
};

GSErrCode NotificationHandler (API_NotifyEventID notifID, Int32 /*param*/)
{
	if (notifID == APINotify_Quit)
		SendPalette::DestroyInstance ();
	return NoError;
}

}	// namespace


bool LoadKeepOption ()
{
	Int32	version = 0;
	GSSize	size = 0;
	if (ACAPI_GetPreferences (&version, &size, nullptr) != NoError || version != PrefsVersion || size != sizeof (Prefs))
		return false;
	Prefs prefs;
	if (ACAPI_GetPreferences (&version, &size, &prefs) != NoError)
		return false;
	return prefs.keepNextToProject != 0;
}


void SaveKeepOption (bool keep)
{
	Prefs prefs;
	prefs.keepNextToProject = keep ? 1 : 0;
	ACAPI_SetPreferences (PrefsVersion, sizeof (Prefs), &prefs);
}


// --- the palette -------------------------------------------------------------

SendPalette::SendPalette () :
	DG::Palette (ACAPI_GetOwnResModule (), ID_PALETTE, ACAPI_GetOwnResModule (), paletteGuid),
	sendButton (GetReference (), SendButtonId),
	keepCheck (GetReference (), KeepCheckId),
	statusText (GetReference (), StatusTextId),
	pathText (GetReference (), PathTextId)
{
	ACAPI_ProjectOperation_CatchProjectEvent (APINotify_Quit, NotificationHandler);
	Attach (*this);
	sendButton.Attach (*this);
	keepCheck.Attach (*this);
	keepCheck.SetState (LoadKeepOption ());
	statusText.SetText ("The model of the 3D window goes to Blender.");
	pathText.SetText ("");
	BeginEventProcessing ();
}


SendPalette::~SendPalette ()
{
	EndEventProcessing ();
	keepCheck.Detach (*this);
	sendButton.Detach (*this);
	Detach (*this);
}


bool SendPalette::HasInstance ()
{
	return instance != nullptr;
}


SendPalette& SendPalette::GetInstance ()
{
	if (instance == nullptr) {
		instance = new SendPalette ();
		ACAPI_KeepInMemory (true);
	}
	return *instance;
}


void SendPalette::DestroyInstance ()
{
	instance = nullptr;
}


void SendPalette::Show ()
{
	DG::Palette::Show ();
	SetMenuItemCheckedState (true);
}


void SendPalette::Hide ()
{
	DG::Palette::Hide ();
	SetMenuItemCheckedState (false);
}


void SendPalette::Toggle ()
{
	if (HasInstance () && GetInstance ().IsVisible ())
		GetInstance ().Hide ();
	else
		GetInstance ().Show ();
}


void SendPalette::Send ()
{
	bool keep = LoadKeepOption ();
	SendResult result = SendToBlender (keep);
	if (HasInstance ())
		GetInstance ().ShowResult (result);
	if (!result.ok && !result.canceled && !(HasInstance () && GetInstance ().IsVisible ()))
		ACAPI_WriteReport (result.message, true);
}


void SendPalette::SendFromMenu ()
{
	Send ();
}


void SendPalette::ShowResult (const SendResult& result)
{
	statusText.SetText (result.message);
	pathText.SetText (result.ok ? result.modelPath : GS::UniString ());
}


void SendPalette::ButtonClicked (const DG::ButtonClickEvent& ev)
{
	if (ev.GetSource () == &sendButton) {
		statusText.SetText ("Sending...");
		Send ();
	}
}


void SendPalette::CheckItemChanged (const DG::CheckItemChangeEvent& ev)
{
	if (ev.GetSource () == &keepCheck)
		SaveKeepOption (keepCheck.IsChecked ());
}


void SendPalette::PanelCloseRequested (const DG::PanelCloseRequestEvent&, bool* accepted)
{
	Hide ();
	*accepted = true;
}


void SendPalette::SetMenuItemCheckedState (bool checked)
{
	API_MenuItemRef	itemRef {};
	GSFlags			itemFlags {};
	itemRef.menuResID = ID_MENU_PALETTE;
	itemRef.itemIndex = 1;
	ACAPI_MenuItem_GetMenuItemFlags (&itemRef, &itemFlags);
	if (checked)
		itemFlags |= API_MenuItemChecked;
	else
		itemFlags &= ~API_MenuItemChecked;
	ACAPI_MenuItem_SetMenuItemFlags (&itemRef, &itemFlags);
}


GSErrCode SendPalette::PaletteControlCallBack (Int32, API_PaletteMessageID messageID, GS::IntPtr param)
{
	switch (messageID) {
		case APIPalMsg_OpenPalette:
			GetInstance ().Show ();
			break;
		case APIPalMsg_ClosePalette:
			if (HasInstance ())
				GetInstance ().Hide ();
			break;
		case APIPalMsg_HidePalette_Begin:
			if (HasInstance () && GetInstance ().IsVisible ())
				GetInstance ().DG::Palette::Hide ();
			break;
		case APIPalMsg_HidePalette_End:
			if (HasInstance () && !GetInstance ().IsVisible ())
				GetInstance ().DG::Palette::Show ();
			break;
		case APIPalMsg_DisableItems_Begin:
			if (HasInstance () && GetInstance ().IsVisible ())
				GetInstance ().DisableItems ();
			break;
		case APIPalMsg_DisableItems_End:
			if (HasInstance () && GetInstance ().IsVisible ())
				GetInstance ().EnableItems ();
			break;
		case APIPalMsg_IsPaletteVisible:
			*(reinterpret_cast<bool*> (param)) = HasInstance () && GetInstance ().IsVisible ();
			break;
		default:
			break;
	}
	return NoError;
}


GSErrCode SendPalette::RegisterPaletteControlCallBack ()
{
	return ACAPI_RegisterModelessWindow (
		GS::CalculateHashValue (paletteGuid),
		PaletteControlCallBack,
		API_PalEnabled_FloorPlan + API_PalEnabled_Section + API_PalEnabled_Elevation +
		API_PalEnabled_InteriorElevation + API_PalEnabled_3D + API_PalEnabled_Detail +
		API_PalEnabled_Worksheet + API_PalEnabled_Layout + API_PalEnabled_DocumentFrom3D,
		GSGuid2APIGuid (paletteGuid));
}

}	// namespace odv
