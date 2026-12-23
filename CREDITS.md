# Credits

## Licence (2026-11-25)

CartShelf (its code, the art it draws, the Shell Studio specs and every file in this repository unless a section below
says otherwise) is free software: you can redistribute it and/or modify it under the terms of the GNU General Public
License as published by the Free Software Foundation, either version 3 of the License, or (at your option)
any later version (GPL-3.0-or-later). The full text is in `LICENSE` (in the
Windows programs: `LICENSE.txt`). It comes with no warranty.

The pieces below are not CartShelf's own and keep their own licences.

## Artwork (updated 2026-11-21)

Every cart and disc picture (`assets/carts/`) is drawn in code by CartShelf (Shell Studio
specs in `assets/shells/`, `tools/draw_*.py`, and the Deck-style Ports shell); each one's
source is written in `assets/carts/carts.json`. None of them is AI art. A cart shows words only
where the real one has them (`assets/shells/*.logo.json`): set in our own type, no logo artwork.
Those names are trademarks of their owners; CartShelf is not affiliated with or endorsed by them.

No AI art is left in CartShelf (owner decision, 2026-11-21). The Adobe Firefly pictures used
from 2026-11-20 were deleted on 2026-11-21: the Systems-page badges and console pictures
(`assets/consoles/`), the Cart Editor's workbench and the start-up background (`assets/scenes/`),
and an unused logo. What replaced them is drawn in code: the Systems page's consoles (Shell Studio
specs in `assets/console_shells/`, exported to `assets/consoles_drawn/`, one set with "CartShelf"
wording for every build) and the desk wood behind the start-up screen and the Cart Editor
(`scene.backdrop`).

Everything else is drawn in code by CartShelf too: the bottom bar (cartridge bay), the desk
wood, the logo, the menus, icons and printed labels.

No art from slot (https://github.com/slot-cfw/slot) is used any more: slot's cart shells
and bottom bar (GPL-3.0, art by Markus) were removed on 2026-11-20. CartShelf's insert /
eject timing was modelled on slot's; thank you to the slot project for the inspiration.

<!-- not in the Android app -->
## Your own media

Game label scans, cart photos and box art downloaded by Skraper, ScreenScraper,
TheGamesDB or libretro's thumbnail server stay on your own card and are never part of
CartShelf. Their pictures belong to their owners.
<!-- /not in the Android app -->

## What each program is built from (checked 2026-11-25)

PC = CartShelf for Windows (zip and setup), Helper = the Scrape Helper, SP = the handheld zip (`cartshelf.zip`).
"Text" says where the licence text lies in that program.

| Part | In | Licence | Text |
|---|---|---|---|
| Python 3.11.9 (python311.dll, its standard library) and what its Windows build carries: OpenSSL 3.0.13 (Apache-2.0), bzip2, libffi, xz / lzma, expat, zlib, Tcl/Tk (Helper), Microsoft's C runtime (VCRUNTIME140.dll) | PC, Helper | PSF License 2.0, and each part's own (OpenSSL: Apache-2.0; BSD-style, MIT, Microsoft's terms for its runtime) | `licenses/Python-LICENSE.txt` (Python's own file, with each part's text); Tk also `_internal/_tk_data/license.terms` |
| PyInstaller's bootloader (the .exe that starts the program) | PC, Helper | GPL-2.0-or-later with the bootloader exception | `licenses/PyInstaller-COPYING.txt` |
| pygame-ce 2.5.8 | PC, Helper (SP: Knulli's own pygame, not shipped) | LGPL-2.1 | `licenses/pygame-ce/pygame-ce-LGPL-2.1.txt` |
| SDL2, SDL2_image, SDL2_mixer, SDL2_ttf | PC, Helper (with pygame-ce) | zlib | `licenses/pygame-ce/` (SDL2, SDL2_image, SDL2_mixer), `licenses/LICENSE.sdl2_ttf.txt` |
| Inside those: libjpeg (IJG), libpng, libtiff, libwebp, libogg, Opus / opusfile, WavPack, libxmp, FreeType, PortMidi | PC, Helper | IJG, libpng, libtiff, BSD-3-Clause, MIT, FreeType License (FTL), PortMidi's (MIT-style) | `licenses/pygame-ce/`; WavPack and libxmp: `licenses/LICENSE.wavpack.txt`, `licenses/LICENSE.libxmp.txt` |
| freesansbold.ttf (pygame's own fallback font, from GNU FreeFont, 2002) | PC, Helper | GPL (the font's own licence line: "granted subject to GNU General Public License") | GPL text: `LICENSE.txt` |
| FFmpeg, FFmpeg-Builds' (BtbN's) LGPL shared build, unchanged, as a separate program: **not in public downloads**. CartShelf PC and the Scrape Helper fetch it on first need from FFmpeg-Builds' own GitHub release (pinned, sha256-checked) into the data folder; only the owner's own PC build bundles it | PC, Helper | LGPL-3.0-or-later | fetched: `<data>/ffmpeg/LICENSE.txt`, source: `<data>/ffmpeg/SOURCE.txt`; bundled: `ffmpeg/LICENSE.txt`, `ffmpeg/GPL-3.0.txt`, `ffmpeg/SOURCE.txt` |
| `device/knulli/multimedia_keys.conf`: Knulli's own file with four lines changed | SP | GPL-2.0-or-later (Knulli's COPYING); used under GPL-3.0-or-later | `LICENSE` (GPL-3.0) |
| ES-DE's emulator data (below) | PC, Android | MIT | this file |
| Arcade titles from Wikidata (below) | all | CC0 1.0 | this file |

Not part of CartShelf: ROMs, BIOS, firmware, keys and emulators (never included, downloaded or linked), and the art
the Scrape Helper or CartShelf downloads for you (it stays on your own PC or card; see "Your own media").
On the handheld CartShelf uses Knulli's own Python, pygame, SDL and ffmpeg, which are not part of the zip.
The Android build (python-for-android, pyjnius, its own pygame-ce build) is not covered here yet.

### Texts not included yet

None for the Windows builds (2026-11-28). pygame-ce's own source archive (2.5.8, from PyPI) gives `licenses/pygame-ce/`;
SDL2_ttf 2.24.0, WavPack 5.6.0 and libxmp 4.6.3 (the versions in pygame-ce's wheel) give theirs from their own projects
(`tools/licence_texts.py`, EXTRA_TEXTS: the address and sha256 of each).

<!-- not in the Android app -->
## Services

Box art from libretro's thumbnails (https://thumbnails.libretro.com and its GitHub copies), label art from ScreenScraper
(https://www.screenscraper.fr), TheGamesDB (https://thegamesdb.net) and SteamGridDB (https://www.steamgriddb.com, the
Scrape Helper and posters, with your own key) when you download art. Their pictures belong to their owners and are never part of
CartShelf.
<!-- /not in the Android app -->

## ES-DE (launch data)

The PC build's list of emulators (`cartshelf/pc/emulator_list.py`: program names and command lines) follows ES-DE's
`resources/systems/windows/es_find_rules.xml` and `es_systems.xml` (read 2026-11-25), checked against each emulator's own
documentation or source, used under the MIT licence below.

The Android app's table of standalone emulators (`cartshelf/android/launch.py`: packages, activities, launch arguments)
was taken from ES-DE's `resources/systems/android/es_find_rules.xml` and `es_systems.xml`, commit
886945e19ed1b5ae74f5a8f894e6ffe081dc898b (https://gitlab.com/es-de/emulationstation-de), used under the MIT licence:

```
Copyright (c) 2024-2026 Northwestern Software AB
Copyright (c) 2020-2024 Leon Styhre
Copyright (c) 2014 Alec Lofquist

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in
all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
THE SOFTWARE.
```

## Steam trailers (Windows, can be switched off)

Trailers of your Steam games are streamed from Steam while you rest on a game. They belong to their publishers; none is in CartShelf or saved by it.
Steam is a trademark of Valve Corporation. CartShelf is not affiliated with or endorsed by Valve.

## Arcade titles (2026-11-22)

`cartshelf/arcade_table.py` (arcade short code -> title) is made by `tools/make_arcade_names.py` from Wikidata
(https://www.wikidata.org): the "MAME ROM name" property (P2451) and English labels, dedicated to the public domain
under CC0 1.0 (https://creativecommons.org/publicdomain/zero/1.0/). The query and the date are in the file. A few titles
in `cartshelf/arcade_names.py` were typed by hand. No MAME, FinalBurn Neo, libretro or ES-DE name list is included;
a names list already on the user's own machine is only read, never copied.
