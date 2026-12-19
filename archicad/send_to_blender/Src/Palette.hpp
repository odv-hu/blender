// The Send to Blender palette: one button, the Keep option and the result of
// the last send.

#ifndef ODV_PALETTE_HPP
#define ODV_PALETTE_HPP

#include "APIEnvir.h"
#include "ACAPinc.h"
#include "DGModule.hpp"

#include "Send.hpp"

namespace odv {

class SendPalette final :	public DG::Palette,
							public DG::PanelObserver,
							public DG::ButtonItemObserver,
							public DG::CheckItemObserver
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
		SendButtonId	= 1,
		KeepCheckId		= 2,
		StatusTextId	= 3,
		PathTextId		= 4
	};

	SendPalette ();

	virtual void	ButtonClicked (const DG::ButtonClickEvent& ev) override;
	virtual void	CheckItemChanged (const DG::CheckItemChangeEvent& ev) override;
	virtual void	PanelCloseRequested (const DG::PanelCloseRequestEvent& ev, bool* accepted) override;

	void			ShowResult (const SendResult& result);
	void			SetMenuItemCheckedState (bool checked);

	static void		Send ();
	static GSErrCode	PaletteControlCallBack (Int32 paletteId, API_PaletteMessageID messageID, GS::IntPtr param);

	DG::Button		sendButton;
	DG::CheckBox	keepCheck;
	DG::LeftText	statusText;
	DG::LeftText	pathText;

	static GS::Ref<SendPalette>	instance;
};

// The Keep option, stored in Archicad's preferences.
bool	LoadKeepOption ();
void	SaveKeepOption (bool keep);

}	// namespace odv

#endif
