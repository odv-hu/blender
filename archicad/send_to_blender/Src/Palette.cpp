#include "Palette.hpp"
#include "ResourceIds.hpp"

#include <ctime>

#if defined (WINDOWS)
	#include <dwmapi.h>
	#pragma comment (lib, "dwmapi.lib")
#endif

namespace odv {

static const GS::Guid	paletteGuid ("{6E3B2A91-4C7D-4F0B-9A55-2D8C1E7F3B60}");

GS::Ref<SendPalette>	SendPalette::instance;


// --- preferences and the last result ------------------------------------------

namespace {

const Int32 PrefsVersion = 1;

struct Prefs {
	Int32	keepNextToProject = 0;
};

// What the settings dialog shows about the last send of this session.
struct LastAction {
	bool			any = false;
	GS::UniString	when;			// "15:42"
	GS::UniString	message;
	GS::UniString	modelPath;
};

LastAction& Last ()
{
	static LastAction last;
	return last;
}


GS::UniString TimeNow ()
{
	std::time_t t = std::time (nullptr);
	std::tm local {};
#if defined (_WIN32)
	localtime_s (&local, &t);
#else
	localtime_r (&t, &local);
#endif
	char buf[16];
	std::strftime (buf, sizeof (buf), "%H:%M", &local);
	return GS::UniString (buf);
}


// Windows 11 rounds the corners of a floating palette's window unless told not
// to; Archicad's own palettes are square. Only for the palette's own window
// while it floats: docked, its root window is Archicad's main window.
void SquareCorners (DG::Palette& palette)
{
#if defined (WINDOWS)
	if (palette.IsDocked ())
		return;
	HWND hwnd = static_cast<HWND> (palette.GetWindow ());
	if (hwnd == nullptr)
		return;
	HWND root = GetAncestor (hwnd, GA_ROOT);
	if (root == nullptr)
		root = hwnd;
	const DWORD cornerPreference = 33;		// DWMWA_WINDOW_CORNER_PREFERENCE (Windows 11 SDK)
	const int doNotRound = 1;				// DWMWCP_DONOTROUND
	DwmSetWindowAttribute (root, cornerPreference, &doNotRound, sizeof (doNotRound));	// no effect before Windows 11
#else
	(void) palette;
#endif
}


GSErrCode NotificationHandler (API_NotifyEventID notifID, Int32 /*param*/)
{
	if (notifID == APINotify_Quit)
		SendPalette::DestroyInstance ();
	return NoError;
}


// --- the settings dialog -------------------------------------------------------

class SettingsDialog final :	public DG::ModalDialog,
								public DG::PanelObserver,
								public DG::ButtonItemObserver,
								public DG::CheckItemObserver
{
public:
	enum ItemIds {
		CloseButtonId	= 1,
		KeepCheckId		= 2,
		NextLabelId		= 3,
		NextPathId		= 4,
		LastLabelId		= 5,
		LastTextId		= 6,
		LastPathId		= 7,
		SeparatorId		= 8
	};

	SettingsDialog () :
		DG::ModalDialog (ACAPI_GetOwnResModule (), ID_SETTINGS_DLG, ACAPI_GetOwnResModule ()),
		closeButton (GetReference (), CloseButtonId),
		keepCheck (GetReference (), KeepCheckId),
		nextLabel (GetReference (), NextLabelId),
		nextPath (GetReference (), NextPathId),
		lastLabel (GetReference (), LastLabelId),
		lastText (GetReference (), LastTextId),
		lastPath (GetReference (), LastPathId),
		separator (GetReference (), SeparatorId)
	{
		Attach (*this);
		closeButton.Attach (*this);
		keepCheck.Attach (*this);
		keepCheck.SetState (LoadKeepOption ());
		ShowNext ();
		const LastAction& last = Last ();
		if (last.any) {
			lastText.SetText (last.when + "  " + last.message);
			lastPath.SetText (last.modelPath);
		} else {
			lastText.SetText ("Nothing sent yet in this session.");
			lastPath.SetText ("");
		}
	}

	~SettingsDialog ()
	{
		keepCheck.Detach (*this);
		closeButton.Detach (*this);
		Detach (*this);
	}

private:
	void ShowNext ()
	{
		bool fallsBack = false;
		GS::UniString path = NextModelPath (keepCheck.IsChecked (), &fallsBack);
		if (fallsBack)
			path += "   (the project has no file of its own, so the temp folder)";
		nextPath.SetText (path);
	}

	virtual void ButtonClicked (const DG::ButtonClickEvent& ev) override
	{
		if (ev.GetSource () == &closeButton)
			PostCloseRequest (DG::ModalDialog::Accept);
	}

	virtual void CheckItemChanged (const DG::CheckItemChangeEvent& ev) override
	{
		if (ev.GetSource () == &keepCheck) {
			SaveKeepOption (keepCheck.IsChecked ());
			ShowNext ();
		}
	}

	virtual void PanelCloseRequested (const DG::PanelCloseRequestEvent&, bool* accepted) override
	{
		*accepted = true;
	}

	DG::Button		closeButton;
	DG::CheckBox	keepCheck;
	DG::LeftText	nextLabel;
	DG::LeftText	nextPath;
	DG::LeftText	lastLabel;
	DG::LeftText	lastText;
	DG::LeftText	lastPath;
	DG::Separator	separator;
};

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


// --- the actions -----------------------------------------------------------------

void SendNow ()
{
	SendResult result = SendToBlender (LoadKeepOption ());
	LastAction& last = Last ();
	last.any = true;
	last.when = TimeNow ();
	last.message = result.message;
	last.modelPath = result.ok ? result.modelPath : GS::UniString ();
	if (!result.ok && !result.canceled)
		DGAlert (DG_ERROR, "Send to Blender", "The model was not sent.", result.message, "OK");
}


void ShowSettings ()
{
	SettingsDialog dialog;
	dialog.Invoke ();
}


void ClearTempFolderAsk ()
{
	Int32 count = CountTempFiles ();
	GS::UniString folder = TempFolderPath ();
	if (count == 0) {
		DGAlert (DG_INFORMATION, "Clear temp folder", "The temp folder holds nothing from Send to Blender.", folder, "OK");
		return;
	}
	GS::UniString question = GS::UniString::Printf ("Delete the %d files Send to Blender left in the temp folder?", count);
	GS::UniString details = folder + "\n\nModels, materials and notes of every project sent from this computer. "
		"Blender scenes that follow these projects find nothing until the next send. "
		"Models kept next to project files are not touched.";
	if (DGAlert (DG_WARNING, "Clear temp folder", question, details, "Delete", "Cancel") != 1)
		return;
	Int32 deleted = ClearTempFolder ();
	LastAction& last = Last ();
	last.any = true;
	last.when = TimeNow ();
	last.modelPath = GS::UniString ();
	if (deleted == count) {
		last.message = GS::UniString::Printf ("Cleared the temp folder: %d files deleted.", deleted);
	} else {
		last.message = GS::UniString::Printf ("Deleted %d of %d files; the others are in use or protected.", deleted < 0 ? 0 : deleted, count);
		DGAlert (DG_WARNING, "Clear temp folder", "Not every file could be deleted.", last.message, "OK");
	}
}


// --- the palette -------------------------------------------------------------

SendPalette::SendPalette () :
	DG::Palette (ACAPI_GetOwnResModule (), ID_PALETTE, ACAPI_GetOwnResModule (), paletteGuid),
	sendButton (GetReference (), SendButtonId),
	settingsButton (GetReference (), SettingsButtonId),
	clearButton (GetReference (), ClearButtonId)
{
	ACAPI_ProjectOperation_CatchProjectEvent (APINotify_Quit, NotificationHandler);
	Attach (*this);
	sendButton.Attach (*this);
	settingsButton.Attach (*this);
	clearButton.Attach (*this);
	BeginEventProcessing ();
}


SendPalette::~SendPalette ()
{
	EndEventProcessing ();
	clearButton.Detach (*this);
	settingsButton.Detach (*this);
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
	SquareCorners (*this);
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


void SendPalette::SendFromMenu ()
{
	SendNow ();
}


void SendPalette::ButtonClicked (const DG::ButtonClickEvent& ev)
{
	if (ev.GetSource () == &sendButton)
		SendNow ();
	else if (ev.GetSource () == &settingsButton)
		ShowSettings ();
	else if (ev.GetSource () == &clearButton)
		ClearTempFolderAsk ();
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
