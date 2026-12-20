"""Additional curated Windows per-app tips for Echo Live (Brief 12).

Entries only -- merge into ``freefall-src/src/freefall/live/app_tips.py``
(``APP_TIPS``) and ``freefall-src/src/freefall/live/skills.py`` (``BUILTINS``).

Every tip line:
- is strictly under 160 characters;
- passes ``freefall.live.skills.clean(tip) == tip`` without tripping ``UNSAFE``;
- uses only key names accepted by ``holo.py``, ``commands.py``, and
  ``clients/windows/src/keys.rs``;
- uses only shortcuts verified in official Adobe HelpX / Microsoft Windows docs.
"""

from __future__ import annotations

APP_TIPS_ADD: dict[str, list[str]] = {
    # Adobe Photoshop 2026 (Photoshop.exe, v27.10)
    "photoshop": [
        "Photoshop modal or Scratch Disk Low dialog: press enter or click OK to dismiss startup or warning prompts before opening or editing an image.",
        "Open an image directly with Echo open (file path in Photoshop); inside Photoshop's Open dialog, never call Echo open for a folder.",
        "Inside a Windows Open or Save dialog: press alt+n for File name or alt+d for the address bar, type the path, then press enter.",
        "Convert image to Grayscale: click Image > Mode > Grayscale (or press ctrl+f Discover and type Grayscale), then press enter on the color confirmation dialog.",
        "Resize width keeping proportions: press ctrl+alt+i (Image Size), ensure Constrain link and Resample are on, type width in Width box, press enter.",
        "Add a text layer: press t (Type tool), set white color and font size in top Options bar, click image, type text, press escape (or click checkmark) to commit.",
        "Center text on the image canvas: select the text layer, press ctrl+a (Select All), press v (Move tool), click Align Vertical and Horizontal Centers, ctrl+d.",
        "Save a PNG copy: click File > Save a Copy (not ctrl+alt+s, it asks the user), choose On your computer if shown, pick PNG format, type filename, enter, then OK on PNG Options.",
    ],
    # Adobe Premiere Pro 2026 (Adobe Premiere Pro.exe, v26.2.2)
    "adobe premiere pro": [
        "New project: click New Project on Home (or press ctrl+alt+n), fill Project Name, set Project Location before clicking Create, then wait for the workspace.",
        "Inside Premiere's Project Location or Import dialog, never call Echo open for a folder; press alt+d (address bar) or alt+n (File name), type path, enter.",
        "Import media into an open project: press ctrl+i (File > Import), pick the file in the Import dialog, press enter, and confirm the clip appears in Project.",
        "New sequence from clip: focus Project panel (shift+1), right-click the imported clip, click New Sequence From Clip. Confirm the clip appears on the Timeline.",
        "Save project with ctrl+s; if a Save or Import modal is open, finish or press escape first. Never click taskbar icons to switch apps; use Echo open.",
    ],
    # Windows File Explorer (explorer.exe) -- complements BUILTINS["explorer"]
    "explorer": [
        "Select a file by its exact visible filename (click the filename text, never a generic File list item), then press f2, type the full new name, press enter.",
        "Never use ctrl+f or the Explorer search box to locate a file you want to rename; open the exact folder path directly and act in the folder's file list.",
        "After renaming or undoing with ctrl+z, verify the updated filename directly in the folder's file list (press f5 to refresh if needed) before calling done.",
    ],
}
