<h1 align="center">CartShelf</h1>

<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/banner-dark.png"><img src="docs/screenshots/banner-light.png" width="1280" alt="CartShelf on a TV, a laptop, a handheld and a phone"></picture></p>

<h3 align="center">Your games, back on the shelf.</h3>

<p align="center">CartShelf is a free, open source game launcher (a frontend) for Windows and Knulli handhelds like the Anbernic RG SP.<br>It turns your game library into a shelf: pick a cart, watch it slide into the slot, and play.</p>

<p align="center"><a href="https://cartshelf.app/"><b>cartshelf.app</b></a> · <a href="https://cartshelf.app/install.html">Install on a handheld</a></p>

<p align="center"><a href="https://github.com/CartShelf/CartShelf/releases"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/readme/button-windows-dark.svg"><img src="docs/readme/button-windows-light.svg" width="250" alt="Download for Windows"></picture></a></p>

<p align="center"><a href="#what-it-does">What it does</a> · <a href="#where-it-runs">Where it runs</a> · <a href="#questions">Questions</a> · <a href="#get-it">Get it</a></p>

<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/tour/landing-loop-dark.gif"><img src="docs/tour/landing-loop-light.gif" width="960" alt="A cart moves from the laptop to the TV, the phone and the handheld"></picture><br><sub>Screens show example shelves with made-up games.</sub></p>

## What it does

### Every system gets a shelf

Flick along carts, discs and cards. CartShelf draws them all, and the consoles too. Pick a game and watch it go into the slot before it starts.

<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/screen-tv-dark.png"><img src="docs/screenshots/screen-tv-light.png" width="400" alt="A shelf on a TV"></picture> <picture><source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/screen-laptop-dark.png"><img src="docs/screenshots/screen-laptop-light.png" width="400" alt="A shelf on a laptop"></picture></p>

### Make it yours

Themes, wood, desk stickers, and a Cart Editor with matte, glossy, clear and glitter finishes. Use your own label pictures, or download box art. Some art services need your own account or keys.

<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/readme/finishes-dark.svg"><img src="docs/readme/finishes-light.svg" width="400" alt="Four carts: matte, glossy, clear and glitter"></picture> <picture><source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/screen-handheld-dark.png"><img src="docs/screenshots/screen-handheld-light.png" width="176" alt="A shelf on a handheld"></picture></p>

### Find things fast

Favorites, recent games, your own folders, search, sorting, filters, stars and play status.

<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/readme/find-dark.svg"><img src="docs/readme/find-light.svg" width="400" alt="A search box above three carts"></picture> <picture><source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/screen-phone-dark.png"><img src="docs/screenshots/screen-phone-light.png" width="122" alt="A shelf on a phone"></picture></p>

**Also in it:** play time and most played games, kept in CartShelf's own files on your device. Kiosk mode for kids, gifts and shared machines. Backup and restore for your setup.

CartShelf is a frontend: it starts your games in the emulators you already have.

## Where it runs

| Platform | Status | Good to know |
|---|---|---|
| **Windows PC** | **Beta**, free | Also shows your installed Steam, Epic and Minecraft games |
| **Handheld** | **Beta**, free | Needs Knulli. Tested on the Anbernic RG SP; others untested |
| **Android** | For patrons | Android 11+, 64-bit. Tested on one phone, the Galaxy Z Flip8 |

> **Bring your own games.** CartShelf comes with no ROMs, BIOS files, firmware, keys, emulators or game art.

## Questions

<details>
<summary><b>Are games, BIOS files or emulators included?</b></summary>
<br>

No. You bring your own. Only use game files you have the right to use; we can't help find them.

</details>

<details>
<summary><b>What is free, and what is for patrons?</b></summary>
<br>

The Windows and handheld (Knulli) versions are free, for everyone. They are a beta: expect bugs. Android is for patrons: ready-made builds, updates while you are a member, and each build's complete source code under the GPL.

</details>

<details>
<summary><b>Windows warns me about it. Is it signed?</b></summary>
<br>

Not yet. The beta is unsigned, so Windows or a virus scanner may warn about it or block it. Download it only from this project's releases and compare its SHA-256 with the list there. Don't turn off your virus scanner for it; if it is blocked, leave it and tell us. See [code signing](docs/CODE_SIGNING.md).

</details>

<details>
<summary><b>What happens if I stop being a patron?</b></summary>
<br>

A version you installed keeps working. You stop getting new Android builds; Windows and handheld stay free.

</details>

<details>
<summary><b>Does it go online?</b></summary>
<br>

Only for features that need it, such as art downloads, RetroAchievements, streaming from your PC and, on Windows, Steam trailers and Epic covers. Each one is listed in [Privacy](docs/PRIVACY.md).

</details>

<details>
<summary><b>Is there an iPhone or Mac version?</b></summary>
<br>

There isn't one to download.

</details>

<details>
<summary><b>May I change it?</b></summary>
<br>

Yes, under the GPL. Please give your version a different name and icon.

</details>

<details>
<summary><b>Is it connected to other projects called CartShelf?</b></summary>
<br>

No. Other projects and products use the same or a similar name. This one isn't connected with any of them.

</details>

## Get it

The first public version is **0.9 beta**, for Windows and the Knulli handheld.

> **The Windows download isn't signed yet.** The first time you start it, Windows says "Windows protected your PC" and shows "Unknown publisher". Choose **More info**, then **Run anyway**. If you like, check the file against the release's SHA-256 list ([how](docs/CODE_SIGNING.md#check-a-download)). Signed builds are coming.

- **Windows:** the setup or the zip from [Releases](https://github.com/CartShelf/CartShelf/releases)
- **Handheld (Knulli):** `cartshelf.zip` from the same [Releases](https://github.com/CartShelf/CartShelf/releases) ([how to install](docs/HANDHELD.md))
- **Android, for patrons:** the Patreon page comes later
- **Questions and bug reports:** [GitHub Issues](https://github.com/CartShelf/CartShelf/issues)

## How CartShelf is made

Every line of CartShelf's code was written by Claude, Anthropic's AI. That includes the code that draws the carts, consoles and menus, the tests, and the build and release tools. A person guides it: they decide what CartShelf should do, how it should look and feel, and they test it on real devices. They did no programming and take no technical credit.

# Using CartShelf

## Try it on a PC

Needs Python 3.9+ and pygame (`pip install pygame-ce`).

```bash
python tools/make_dev_roms.py
```

```bash
python main.py
```

On a PC it reads `dev_roms/`, keeps settings in `dev_data/`, and only shows
the launch command instead of running a game.

| Keyboard | Button |
|---|---|
| Arrows | D-pad (on a shelf Up / Down: previous / next system) |
| Enter / Z | A (open, play) |
| Esc / Backspace / X | B (back to Systems) |
| C | X (size of the consoles / games) |
| Ctrl + "+" / Ctrl + "-" | PC: one size bigger / smaller (Smallest .. Largest, not round) |
| V | Y (Systems page: Console Editor; on a shelf: Cart Editor) |
| Q / Page Up | L (search) |
| W / Page Down | R (sort; on a shelf held: filter) |
| 1 / 2 | L2 / R2 (on a shelf: previous / next letter) |
| Space | SELECT (on a shelf: favorite; held: Random) |
| Tab / M | START (menu; held: quick switcher) |
| Shift + Left / Right | MENU + Left / Right (night light) |
| F11 / Alt+Enter | Full screen on / off |

**Full screen:** press **F11** (or **Alt+Enter**) to switch between full screen
and a window; CartShelf remembers your choice. Or start it with
`python main.py --fullscreen` (or `--windowed`).

**Sharp picture:** CartShelf draws at the RG SP's own 720 x 480. On a PC it is
enlarged in whole steps without smoothing (a 2x window, 3x full screen on a
1440p monitor), so it looks exactly like the device screen, only bigger. The
window gets smaller automatically if it wouldn't fit. Turn it off in START >
Interface > Sharp scaling for the old smooth look, or set `"window_scale"` in
`dev_data/config.json`.

To save screenshots without opening a window:

```bash
python tools/preview.py preview_out
```

To run the tests:

```bash
python -m unittest discover tests
```

## Install on the Anbernic RG SP (Knulli)

**Quick way:** put the card Knulli stores your games on into the PC (with two SD
cards that's usually the second one; check `sharedevice` in the OS card's
`knulli-boot.conf`), then run:

```bash
python tools/install_to_card.py D:/
```

with your card's drive letter. It copies the app, your pictures, theme and box
art, and the Ports launcher, then checks every file. Run it again to update.
Add `--boot` to also make the RG SP start straight into CartShelf: it installs
`system/custom.sh`, which Knulli runs at every boot. It is fail-safe: if
CartShelf can't start, or whenever it closes, Knulli's normal menu comes up.
Turn it off in START > System > Advanced > Start-up > Start at power-on, or create an empty file
`system/cartshelf/disable` on the card. Don't just delete `system/custom.sh`: Knulli would then
start to a black screen until `system.es.atstartup=0` is removed from `system/knulli.conf`.

**By hand:**

1. Copy this whole folder to the SD card as `/userdata/system/cartshelf/app/`
   (on the card's SHARE partition that is `system/cartshelf/app/`).
2. Copy `device/knulli/CartShelf.sh` to `/userdata/roms/ports/`.
3. In EmulationStation, update the game lists, then start **CartShelf** from Ports.
4. The first time, it asks you to press each button so it learns the RG SP layout.
   You can redo this from START > Set up buttons.
5. Optional: once it works, copy `device/knulli/custom.sh` to
   `/userdata/system/custom.sh` to boot straight into CartShelf. Read the
   comments in that file first.

To check everything on the handheld, run **CartShelf Diagnostics** from Ports.
It takes about 30 seconds and writes `system/cartshelf/diagnostics.txt` on the
games card: device details, Knulli checks, speed tests and a PASS / WARN / FAIL
summary. It changes nothing.

If nothing happens, look in `/userdata/system/cartshelf/` for `error.log`,
`console.log` and `cartshelf.log`.

## Animations

- **Carts:** pressing A lifts the cart, lines it up over the cartridge entry in
  the bottom bar and drops it in behind the bar's lip; the entry closes with a
  click, then the game starts. Coming back, it rises out again. If the bottom
  bar is normally hidden it slides up for this. Opening a system drops its carts
  onto the shelf; the selected cart bobs.
- **Discs (PS1):** discs roll along the shelf as you scroll, and the selected one
  spins. Pressing A spins it up and drops it into the same entry, like a
  slot-loading drive; coming back, it rises out spinning down.
- **Ports boxes:** zoom towards you when launched.
- Favoriting hops with sparkles; pushing past the end of a shelf wobbles.

Turn them off in START > System > Advanced > Animations. To check them without the
device, `python tools/animation_strips.py OUT_DIR` saves each one as a strip of frames.

## The START menu

Laid out like Knulli's menu. Up/down picks a line, left/right changes a
value, A opens or switches, B goes back, START closes, L/R jump a page. The
bottom line explains the selected option.

| Section | What's in it |
|---|---|
| Favorite | On/off for the game you're on (only inside a shelf) |
| Game Settings | Aspect ratio, integer scaling, smoothing, shader, rewind, auto save/load, show framerate, plus **Per-system settings** (emulator/core choice and overrides for one system) |
| Display & Sound | Brightness and volume sliders |
| Network | Wi-Fi on/off, choose a network and type its password, current network and IP |
| Controllers | Button setup, connected controllers |
| RetroAchievements | On/off, username, password, hardcore mode |
| Cart Art & Scraping | Download art, accounts, test sign-in, sign out |
| Interface | **Theme** (see below), start on (last system / Systems page), animations on/off, 24-hour clock, button hints, show empty systems |
| System Information | Knulli version, games, battery, storage, IP |
| Quit | Exit to EmulationStation, reboot, power off |

Game Settings, RetroAchievements and Wi-Fi are written to Knulli's own
`/userdata/system/batocera.conf`, the same file Knulli's menu uses, so games
pick them up exactly as if you'd changed them there. "Default" removes the
setting and lets Knulli decide. The emulator list comes from Knulli's
`es_systems.cfg`, so it only appears on the device. Interface options are
CartShelf's own and are saved in `config.json`.

## Handy things (new in 0.9.1)

Menu paths start from **START**. "PC" or "RG SP" says where a thing is only on one of them.

**Hide a system.** With a console in view on the Systems page: START > This system > Hide this system (or hold the
console and choose Hide). Its games stay findable in All Games, Favorites, your folders, search and Recently Played. To
bring it back: Games & Library > Shelves > Hidden games and systems.

**Smaller games or consoles.** Look > Games size or Systems size: Smallest (70 %), Small (85 %), Normal, Large,
Largest. X on a shelf or on the Systems page goes through them. The cartridge slot in the bottom bar follows the size.

**ROM hacks and several versions of one game.**
- See the file's name under the title: This game > About this game > File name, or for a whole shelf File names on
  <system>. "Only same names" shows it only where two games of a system have the same title.
- Give a game your own name: This game > About this game > Name. The file isn't renamed; the shelf sorts and searches by
  your name and the printed label shows it. Leave it empty for the game's own name again.

**Before anything that can't be undone** (Replace all art, Sign out, Delete folder, Reset to Classic, Remove a program
...) CartShelf asks on a page of its own. Cancel is chosen first; the red button does nothing for half a second, so a
double press can't do it by accident.

**Start-up settings in one place.** System > Start-up: what CartShelf opens on, Fast start-up, and (PC) Start when
Windows starts. RG SP: System > Advanced > Start-up, with Start at power-on.

**Desks.** Look > Theme > Desk & stickers > Desk: wood (as before), brushed metal, a drafting table, a cutting mat or a
slate board.

**Screensaver (PC).** Display & Sound > Screensaver: when it starts, the lamp (the light closes round the game or console
you're on) or a slideshow of your art, and when the screen then goes dark. Your PC still sleeps by its own Windows
settings; a controller counts as using it, a key, the mouse or a touch wakes a dark screen.

**Emulators (PC).** Games & Library > Emulators lists the emulators CartShelf found on this PC and the systems each one
plays. One it didn't find: Choose a program ... and pick its .exe. Games & Library > ROM folder is right beside it.

**Pictures for your carts: the Scrape Helper (PC).** Games & Library > Art & trailers > Open Scrape Helper starts it in its
own window. If it isn't there: run CartShelf's setup again and choose to add the Scrape Helper (CartShelf itself stays
as it is), or unzip ScrapeHelper next to the CartShelf folder. In the helper, after a run:
- **Choose covers** lists the games it found no cover for (or only a guess, as for a ROM hack) and shows every cover your
  sources have side by side: pick one, skip, search with another name, or say nothing fits. Your picks stay on later runs.
- **Send to your phone** makes a RetroShelf folder with just your art (and clips if you tick it) for CartShelf on <!-- RENAME-STEP2 -->
  Android: copy it to the phone by cable, or to a card or stick, which the helper reads back and checks. Games, log-ins
  and settings are never in it.

**Hold MENU (RG SP).** A small symbol shows after a moment, then a card of what each button does on that page and what
MENU does together with other keys (brightness, night light, power light). Press any combo and it goes.

## Stuck in kiosk mode?

Kiosk mode hides the settings. To get them back, on the shelf or the Systems page:

| With | Hold these together | Then press |
|---|---|---|
| A controller | **Y + L2 + R2** | **START** |
| A keyboard | **V + 1 + 2** (the 1 and 2 of the number row) | **Tab** or **M** |
| A phone's touch screen | the **top left and bottom right corners** for 5 seconds | nothing: the menu opens |

Hold exactly those: a fourth button held with them doesn't unlock. If you chose
your own unlock buttons, hold those (the keyboard's key for each button is in the
table under [Try it on a PC](#try-it-on-a-pc)). The phone's corners only work if
Kiosk mode was turned on with a finger.

The full menu opens. To leave kiosk mode, go to **System > Advanced > Kiosk mode**
(on the RG SP: **System > Advanced > Security > Kiosk mode**) and switch **Kiosk mode** off. Close the menu without doing that and it locks again.

**The last way out:** close CartShelf (**Alt+F4** on a PC), open `config.json` in a
text editor, change `"kiosk": true` to `"kiosk": false`, save it and start
CartShelf again. It is here:

| Where CartShelf runs | `config.json` |
|---|---|
| Windows | `%APPDATA%\CartShelf\config.json` |
| RG SP | `/userdata/system/cartshelf/config.json` (on the card: `system/cartshelf/`) |
| Android | `CartShelf/config.json` in the shared storage (`/storage/emulated/0`; a RetroShelf folder is copied over once) |
| From the source code | `dev_data/config.json` |

## Press-code lock (RG SP)

A security option, off until you turn it on: **System > Advanced > Security >
Lock with a press code**. Press 4 to 6 buttons (d-pad, A, B, X, Y, L1, R1, L2,
R2), START, then the same again and START. From then on the RG SP asks for the
code when it is switched on and when it wakes from sleep. The screen shows one
dot per press, never the buttons. Five wrong codes in a row mean a 30 second wait.
Restarting CartShelf without a sleep (for example after a game, when CartShelf
closes while playing) doesn't ask again.

**Forgot the code?** Either way switches the lock off and changes nothing else:

- Put an empty file called `cartshelf-unlock.txt` at the top of the games SD card
  (next to the `roms` folder) and switch the RG SP on. CartShelf deletes the file
  and says the lock is off.
- Over SSH: in `/userdata/system/cartshelf/config.json` change `"press_lock": true`
  to `"press_lock": false` and restart CartShelf.

The lock keeps people out of CartShelf. It doesn't encrypt anything: whoever puts
the SD card in a computer can still read it. A sleep during a game shows the lock
when the game ends.

## Cart colours

Like slot, carts can be any colour. START on a game > **Cart colour**:

- **Colour:** Original (the cart picture as it is), Match label (a colour
  that suits the game's art), a palette (grey, black, white, Atomic purple, red,
  orange, yellow, green, teal, blue, pink), or your own with Hue / Richness /
  Brightness.
- **Finish:** Solid, Clear (see-through plastic) or Glitter.
- **Use for all <system>:** makes it the default for every cart of that system.
- **Reset this cart:** follows the system default again.

System defaults are also under START > Look > Theme > Cart colours. The
editor shows your changes live on the cart beside it. Saved in `theme.json`.

Every cart is drawn by CartShelf itself, see [CREDITS.md](CREDITS.md).

## Where cart art comes from

Best first: a label image in `labels/<system>/` (from Download art, Skraper or
you), then a photo of the cart (`cartphotos/`, or saved by Knulli's own scraper),
cropped down to its label automatically, then box art (`boxart/`, then
`gamelist.xml`).

**Download art over Wi-Fi** (START > Cart Art & Scraping) works with no account:
it gets box art from libretro's free thumbnail server (the one RetroArch uses),
matched by the ROM's file name. With ScreenScraper developer credentials it gets
real label scans first. Downloads are filed by kind, so a label or cart photo
always beats box art.

**Scraping on the console:** in Knulli's EmulationStation menu, use the
Scraper with ScreenScraper and your normal login, and include cartridge
images if it offers them. Then start CartShelf (or Rescan games). To check it
worked, look for `<cartridge>` lines in `/userdata/roms/<system>/gamelist.xml`.
CartShelf's own Download art also works on the console once you have
ScreenScraper developer credentials.

## Theme

START > Look > Theme changes colours live: the panel sits on the right
and the shelf moves aside so you see every change as you make it.

- **Preset:** Classic wood, Desk, Midnight, Arcade, Pastel, Mono, Pocket green.
- **Scene:** Shelf (a wall with a wooden shelf) or Desk (the carts sit on a
  wooden desk). **Desk wood:** walnut, oak, maple, ebony, white, slate or a
  custom colour; Glow becomes a warm desk-lamp light.
- **Bottom bar:** a handheld-style strip with the battery on the left and the
  clock on the right: Off, Cart shelves (only while a cartridge game is
  selected) or Everywhere. **Bar colour:** Match console (each console gets its
  own bar: an N64 slot with dust flaps, a PS1 disc well with a lid, NES door,
  SNES sliders and so on), Bay dark / Bay light (a cartridge bay with its entry),
  charcoal, navy, plum, olive or custom. While the bar shows, the title moves up to stay clear of it.
  While it shows, the clock and battery move into it from the top corner.
- **Background:** each system's own colour, or one colour (wall colour and
  richness), plus brightness (50 is the classic look) and the soft glow.
- **Shelf:** oak, walnut, maple, ebony, white paint, slate, or a custom colour.
- **Highlight:** the colour of the selected menu line.
- **Reset to Classic** puts everything back.

Saved in `theme.json`. A wallpaper picture in `wallpapers/` still replaces the
background colour.

## Cart art from ScreenScraper and TheGamesDB

CartShelf can download real label art for the cart fronts:

- **ScreenScraper** is tried first. It matches each ROM by checksum and
  prefers flat label scans (`support-texture`), then front box art, then the
  physical cart picture. PS1 cases and Port boxes use box art first.
- **TheGamesDB** is the fallback, matched by title, and has front box art only.

**Accounts you need**
- ScreenScraper developer ID and password: its API requires them. Ask for
  them on the screenscraper.fr forum (free).
- ScreenScraper user name and password: optional but recommended. A free
  account at screenscraper.fr raises your daily limit.
- TheGamesDB API key: optional, requested from thegamesdb.net.

**On the device:** START > Accounts > ScreenScraper: your sign-in and the keys
on one page. Each line opens an on-screen keyboard (A type, B delete, Y shift,
X space, START done, SELECT cancel). Then use **Test sign-in** (it lights up
once the developer ID and password are in), and **Download art**. You can keep
browsing while it downloads; a counter shows at the top right.

**On a PC** (faster), with the SD card plugged in:

```bash
python tools/scrape.py --card E:\
```

Add `--system gba` to do one system, or `--force` to replace existing art. It
uses the same `accounts.json` as the device. You can also write that file
yourself at `system/cartshelf/accounts.json` on the card:

```json
{
  "ss_user": "", "ss_password": "",
  "ss_devid": "", "ss_devpassword": "",
  "tgdb_key": ""
}
```

Passwords are stored in plain text in that file on the SD card (the card's
format can't protect them), so don't share a copy of it. **Sign out (forget
all)** in the Accounts menu empties it.

## Customising

All of these live in `/userdata/system/cartshelf/` on the device (`dev_data/` on a PC):

| What | Where |
|---|---|
| Cart label art | `labels/<system>/<rom name>.png` or `.jpg`, e.g. `labels/gba/Anguna.png` (the scraper saves here) |
| Console pictures | `consoles/<system>.png`, also `favorites.png` and `recents.png` (or `app/assets/consoles/`, see below) |
| Wallpapers | `wallpapers/<system>.png`, `wallpapers/home.png`, or `wallpapers/default.png` |
| Font | put a `.ttf` at `app/assets/font.ttf` |
| Settings | `config.json` (see `cartshelf/config.py` for every key) |

### Your own console pictures

Put photos or drawings of consoles in a folder, named after the system
(`GB.jpg`, `GBC.png`, `GBASP.png`, `N64.png`, `NDS.png`, `PICO8.jpg`, `NES`,
`SNES`, `Genesis`, `SMS`, `PS1`, `Ports`...), then run:

```bash
python tools/import_consoles.py "C:\path\to\Console Images"
```

It saves them to `assets/consoles/` inside the app, so they go to the SD card
with it. It removes plain white or checkerboard backgrounds, keeps white
screens and buttons inside the console, paints see-through screens an LCD
colour (`--screen-colour R,G,B`), trims and shrinks them. PNGs that already
have transparency are only trimmed and shrunk. If two files are the same
system (e.g. `GBA` and `GBASP`), leave one out with `--skip GBA`. Unusual file
names: `--map MyPhoto=snes`. Systems without a picture keep the drawn console.

For photos on a white or plain background it also cleans the light rim the
background leaves, fills hairline cracks, removes a light floor shadow and
smooths the outline (`--no-clean NAME` skips that). If a console's screen looks
messy, `--screen NAME=x,y,w,h` (fractions of the saved picture) repaints it as
clean glass, e.g. `--screen GBC=0.225,0.0955,0.557,0.2985`.

Pictures with real transparency give the cleanest edges. `assets/consoles/`
is in `.gitignore`, because photos of other companies' products shouldn't be
published with the code.

### Your own cartridge pictures

Put one picture per system in a folder: a straight-on cart (PS1: a disc or
case, Ports: a game box), named like `GB_cartridge.png`, `NES.jpg`,
`PSX_Disc.png`, `Pico8.png`, `Ports.png`. Then run:

```bash
python tools/import_carts.py "C:\path\to\Cartridge Images"
```

It removes backgrounds, finds each label area (a blank label window, a
printed label, or a disc's light face), saves the carts to `assets/carts/`
with `carts.json`, and writes `assets/carts/check.png` with every label area
outlined in pink. Look at that picture. If an area is wrong, set it by hand
as fractions of the picture: `--label Ports=0.065,0.157,0.897,0.81`.
Each game's label art (or a generated title label) is printed into that area.
With a Game Boy cart but no GBC one, a darkened copy is used for GBC.
Shapes without a picture keep the drawn cart. `assets/carts/` is in
`.gitignore` too.

Scraped box art from EmulationStation (`gamelist.xml`) is used automatically
when there's no label PNG.

`config.json` example:

```json
{
  "show_empty_systems": true,
  "launch_overrides": { "ports": ["/bin/bash", "{rom}"] }
}
```

To use your own ROM folder in the PC demo, put `"roms_dir": "C:/path/to/roms"` in
`dev_data/config.json` (or pass `--roms` once). Besides Knulli's names, CartShelf also
reads `genesis`, `famicom`, `fds` and `sfc` folders.

System folder names follow Knulli: `nes snes megadrive mastersystem gb gbc gba
nds n64 psx pico8 ports` under `/userdata/roms/`.

## Licence and independence

CartShelf is under the **GNU GPL, version 3 or later** (GPL-3.0-or-later) ([LICENSE](LICENSE); [NOTICE.md](NOTICE.md): forks use another name and icon). Everyone who receives a build, on any platform, gets the complete source code for that exact version, at no extra charge. Third-party parts keep their own licences.

CartShelf is independent. It is not affiliated with or endorsed by any console maker, game publisher, store or emulator project, and not connected with any other project or product called CartShelf. Steam trailers belong to their publishers and are only streamed. Product names belong to their owners and only say what CartShelf works with.

## For developers

Needs Python 3.9 or newer and pygame (`pip install pygame-ce`).

```bash
python tools/make_dev_roms.py
python main.py
```

On a PC this is a dry run of the handheld version: it reads `dev_roms/` and only shows what it would start. The Windows version
starts from `tools/pc_main.py`. Tests: `python tools/dev/test_brief.py`. This repository holds the Windows and handheld versions;
the Android version's own files go to the people who receive that app.

[Contributing](CONTRIBUTING.md) · [Handheld guide](docs/HANDHELD.md) · [Credits](CREDITS.md) · [Privacy](docs/PRIVACY.md) (draft) · [Code signing policy](docs/CODE_SIGNING.md)
