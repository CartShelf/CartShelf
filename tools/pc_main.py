"""Entry point of CartShelf for Windows (the PC build, CartShelf.exe), built by tools/make_pc.py
(PC/Lite split step 8, 2026-11-22).

The same app as main.py with the "pc" profile: Steam / Epic / Minecraft shelves from the games
installed on this PC, games really start (links open in their own launcher), settings and logs
in %APPDATA%\\CartShelf (moved there from %APPDATA%\\RetroShelf at the first start: pc/data_move.py). ROM shelves read the folder set as "roms_dir" in that folder's
config.json (none by default). Nothing from the user's launchers is copied anywhere.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("CARTSHELF_PROFILE", "pc")
os.environ.setdefault("SDL_WINDOWS_DPI_AWARENESS", "permonitorv2")
os.environ.setdefault("CARTSHELF_FIND_EMULATORS", "1")    # the real app may look where the emulators are (pc/emulator_places.py)
os.environ.setdefault("CARTSHELF_EPIC_COVERS_NET", "1")   # the real app may fetch Epic's covers (pc/epic_covers.py)
sys.path.insert(0, str(Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))))
# the bundled LGPL ffmpeg (Steam trailers on labels; make_pc.add_ffmpeg): the "ffmpeg" folder next to CartShelf.exe
_FF = Path(sys.executable).resolve().parent / "ffmpeg" / "ffmpeg.exe"
if getattr(sys, "frozen", False) and _FF.is_file():
    os.environ.setdefault("CARTSHELF_FFMPEG", str(_FF))

from cartshelf import app_icon  # noqa: E402

import main  # noqa: E402  (the project's main.py, bundled next to the cartshelf package)

if __name__ == "__main__":
    if not any(a == "--data" or a.startswith("--data=") for a in sys.argv[1:]):
        from cartshelf.pc import data_move
        use = data_move.run()                    # %APPDATA%\RetroShelf -> %APPDATA%\CartShelf, once; not moved (yet): the old folder this time
        if use != data_move.appdata() / "CartShelf":
            sys.argv += ["--data", str(use)]
    app_icon.use_app_id()
    app_icon.use_window_icon()     # not pygame's snake
    sys.exit(main.main())
