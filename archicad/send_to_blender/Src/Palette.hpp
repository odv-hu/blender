// The Send to Blender palette: three icon buttons, Send, Settings and Clear
// temp folder. Dockable like Archicad's own palettes.

#ifndef ODV_PALETTE_HPP
#define ODV_PALETTE_HPP

#include "APIEnvir.h"
#include "ACAPinc.h"
#include "DGModule.hpp"

#include "Send.hpp"

namespace odv {

class SendPalette final :	public DG::Palette,
							public DG::PanelObserver,
							public DG::ButtonItemObserver
{
public:
	~SendPalette ();

	static bool				HasInstance ();
	static SendPalette&		GetInstance ();
	static void				DestroyInstance ();

	static void				Toggle ();					// Window > Palettes menu
	static void				SendFromMenu ();			// File > Interoperability menu
	static GSErrCode		RegisterPaletteControlCallBack ();

	void					Show ();
	void					Hide ();

private:
	enum ItemIds {
		SendButtonId		= 1,
		SettingsButtonId	= 2,
		ClearButtonId		= 3
	};

	SendPalette ();

	virtual void	ButtonClicked (const DG::ButtonClickEvent& ev) override;
	virtual void	PanelCloseRequested (const DG::PanelCloseRequestEvent& ev, bool* accepted) override;

	void			SetMenuItemCheckedState (bool checked);

	static GSErrCode	PaletteControlCallBack (Int32 paletteId, API_PaletteMessageID messageID, GS::IntPtr param);

	DG::IconButton	sendButton;
	DG::IconButton	settingsButton;
	DG::IconButton	clearButton;

	static GS::Ref<SendPalette>	instance;
};

// The Keep option, stored in Archicad's preferences.
bool	LoadKeepOption ();
void	SaveKeepOption (bool keep);

// The actions behind the buttons, also used by the menu command.
void	SendNow ();
void	ShowSettings ();
void	ClearTempFolderAsk ();

}	// namespace odv

#endif
