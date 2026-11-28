# Contributing to CartShelf

Short notes for contributors (and coding assistants). The README covers what CartShelf is and how
to run it.

## Ground rules
- **No emulation, no game files.** Handheld games start through Knulli's `emulatorlauncher
  -system <id> -rom <path>`. The PC version starts emulators the user already has. Never ship,
  download or link to emulators, BIOS files, firmware, keys or ROMs.
- **Art is drawn in code.** Never add AI-generated images, photos, scraped art or logos. The only
  image folders are `assets/carts/`, `assets/consoles_drawn/`, `assets/demo_labels/` (made-up games, drawn in code), `docs/screenshots/` (a few
  small UI shots) and `docs/tour/` (tour GIFs, up to 2 MB each, recorded with the public wording), and
  `push_check --public` enforces that. Console names never appear on the art;
  the public wording prints "CartShelf".
- **User media stays the user's.** Scraped labels, box art, videos and launcher covers are read at
  run time from the user's own folders and are never committed.
- **Credentials:** never log request URLs (they hold credentials; `scraper._where()` strips the
  query). `accounts.json`, `screenscraper-dev.json`, `*.sgdb_key` and `.env` are gitignored.
  Public builds never contain ScreenScraper developer credentials: `tools/make_scrape_helper.py`
  bakes them in only with `--with-screenscraper-dev` (a private build of your own), and its scan refuses
  them otherwise.
- Keep code working on both `pygame` 2.x and `pygame-ce`: the handheld may ship classic pygame.
- Drawing code uses the canvas width (`Renderer.w`), never a fixed 720: the PC build is 852 x 480.

## Layout
- `main.py`: entry point and CLI flags. `cartshelf/profiles.py`: device profiles (RG SP, desktop
  dev run, PC build); `config.load_config` picks one.
- `cartshelf/systems.py`: the system list. **Add a system here first** (`id` = Knulli ROM folder =
  emulatorlauncher system name; `media` = case shape). `PC_SYSTEMS` / `PC_EMU_SYSTEMS` are PC-only.
- `cartshelf/library.py`: scans ROM folders and `gamelist.xml`; label sources in its docstring.
- `cartshelf/app.py`: state machine, menus, launching. `cartshelf/ui.py`: renders a frame.
  `cartshelf/menus.py`: the START menu. `cartshelf/inputs.py`: keys and gamepad mapping.
- `cartshelf/art.py`, `shells.py`, `label_fit.py`: cases, colours and label fitting.
  `anim.py` / `shelf_fx.py`: animations. `bars.py` / `scene.py`: cartridge bay, desk, backdrops.
- `cartshelf/device.py`: Knulli integration (`batocera.conf` / `knulli.conf`, helper scripts).
  On a PC it writes `dev_data/` and only logs commands.
- `cartshelf/pc/`: PC build only (Steam, Epic, Minecraft, the emulator table, the ES-DE reader).
  Never imported on the handheld.
- `scrapehelper/`, `romtools/`, `installer/`: Windows tools (art helper, ROM tools, Inno Setup).
- **Scope:** this repository is the Windows and the Knulli handheld version. The Android app's own files are not here
  (`tools/dev/public_exclude.txt`); shared code that mentions Android stays.
- **By contributing** you agree that your change is under the project's licence, GPL-3.0-or-later (see LICENSE). Say where anything not written by you comes from.

## Art
- Shell Studio (`tools/shellstudio`, README there): JSON specs in `assets/shells/` (cases) and
  `assets/console_shells/` (consoles) are the source of truth.
  `python tools/shellstudio export <media>` writes `assets/carts/<media>.png` and its `carts.json`
  entry; `python tools/shellstudio consoles` writes `assets/consoles_drawn/`.
- Other cases: `tools/draw_*.py`. Never re-run an old draw script over a spec-made case.

## Checks
- `python tools/dev/test_brief.py`: the full test suite, one line when everything passes.
- `python tools/make_dev_roms.py` then `python tools/preview.py OUT`: headless screenshots.
  `python tools/animation_strips.py OUT`: every animation as frame strips.
- `python tools/dev/push_check.py [RANGE] --public` before every push. It checks commit identity,
  secrets and token shapes, forbidden files, media and ROM files, files over 1 MB, personal paths,
  LAN IPs and e-mail addresses, images outside the public art folders, and that every `assets/` PNG
  is redrawn by its spec or script. Put words of your own that must never be published (name,
  e-mail name) in `tools/dev/private_words.txt` (gitignored). Example LAN addresses for UI hints and tests are
  allowed only if listed in `tools/dev/example_ips.txt` (committed, reviewed; generic 192.168.1.x only). `AUTHOR` in it is the project's address; set it to your own GitHub noreply address in a fork.
- `python tools/dev/privacy_gate.py [--rev HEAD] [--build dist/X.zip ...]`: the hard gate before ANY
  publish. Every committed file and every file of a built zip / folder (nested zips opened), text and
  binary, any case, UTF-16 too: your private words, this PC's user folder, LAN IPs, e-mail addresses.
  A missing word list fails.
