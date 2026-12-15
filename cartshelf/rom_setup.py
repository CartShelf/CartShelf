"""First-start ROM folder setup for the PC build (owner-approved, 2026-11-22; needed for the friend build).

The handheld never shows it (its ROMs are always /userdata/roms).

On the PC build's first start (config.json has no "roms_dir" and the question was never answered,
config "rom_setup"), CartShelf looks for a ROM folder by itself (`search`, shallow, about a tenth of a second):
  ES-DE / EmuDeck's ROMDirectory (pc/esde.py), RetroArch's content folder (only that line of retroarch.cfg is
  read), C:\\Emulation\\roms, D:\\ROMs, E:\\ROMs, %USERPROFILE%\\ROMs, Documents\\ROMs and every drive root's
  ROMs / roms.
A folder counts when it has system folders CartShelf knows (nes, snes, gba ...) with games in them; only one
level deep is looked at (`count_games`). The number on the page is the one a scan gives (`games_in`).
Found: "Found your games in <folder> (N games). Use this?" with Use / Choose another folder / Skip.
Not found: "Choose your ROM folder" (Windows' own folder picker), "Type the folder" (on-screen keyboard, for a
controller) and Skip ("Steam, Epic and Minecraft still work").
Any answer is saved ("rom_setup": "done" / "skipped"), so it never shows again; Games & Library > ROM folder
changes the folder later. Choosing a folder saves "roms_dir" and rescans.
"""
from __future__ import annotations

import logging
import os
import string
import sys
import time
from pathlib import Path

log = logging.getLogger(__name__)

TITLE = "ROM folder"           # its row in Games & Library and its page (Emulators has a row of its own beside it: owner, 2026-11-25)
COUNT_S = 1.5           # games_in: a slow drive says "N or more"
MAX_FILES = 5000        # per system folder: enough to say "N games", never a long walk


def _known_folders() -> dict:
    """ROM folder name (lower case) -> extensions, for every system the PC build scans."""
    from .systems import PC_EMU_SYSTEMS, SYSTEMS
    out = {}
    for s in tuple(SYSTEMS) + tuple(PC_EMU_SYSTEMS):
        exts = {e.lower() for e in s.extensions}
        for name in (s.id,) + tuple(getattr(s, "folders", ()) or ()):
            out.setdefault(name.lower(), set()).update(exts)
    return out


def count_games(folder) -> int:
    """Games in `folder`'s system sub-folders, one level deep. 0 if it isn't a ROM folder."""
    known = _known_folders()
    total = 0
    try:
        subs = [p for p in Path(folder).iterdir() if p.is_dir()]
    except OSError:
        return 0
    for sub in subs:
        exts = known.get(sub.name.lower())
        if not exts:
            continue
        try:
            for n, f in enumerate(sub.iterdir()):
                if n >= MAX_FILES:
                    break
                if f.suffix.lower() in exts or (f.is_dir() and f.suffix.lower() in exts):
                    total += 1
        except OSError:
            continue
    return total


def games_in(folder, app=None, clock=time.monotonic) -> str:
    """How many games a scan of `folder` finds, counted the same way ("383"; "253 or more" when that takes too long).
    The folder in use is scanned already."""
    from . import library
    from .systems import for_build
    rom_systems = [s for s in for_build("pc") if s.extensions]
    same = lambda a, b: os.path.normcase(os.path.abspath(str(a))) == os.path.normcase(os.path.abspath(str(b)))
    if app is not None and getattr(app, "library", None) and same(folder, app.cfg.roms_dir):
        ids = {s.id for s in rom_systems}
        return str(sum(len(g) for sid, g in app.library.items() if sid in ids))
    n, end, listing = 0, clock() + COUNT_S, library.Listing()
    for s in rom_systems:
        if clock() > end:
            return f"{max(n, count_games(folder))} or more"
        try:
            n += len(library.scan_system(s, Path(folder), Path(folder) / "labels", listing))
        except OSError:
            continue
    return str(n)


def _retroarch_folders() -> list:
    """RetroArch's content folder ("rgui_browser_directory"), reading only that line of retroarch.cfg."""
    homes = [Path(os.environ.get("APPDATA", "")) / "RetroArch", Path("C:/RetroArch-Win64"), Path("C:/RetroArch"),
             Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "RetroArch"]
    out = []
    for home in homes:
        cfg = home / "retroarch.cfg"
        try:
            with open(cfg, encoding="utf-8", errors="replace") as f:
                for line in f:
                    if line.strip().startswith("rgui_browser_directory"):
                        value = line.split("=", 1)[1].strip().strip('"')
                        if value and value.lower() != "default":
                            out.append(Path(value.replace(":\\", ":/")) if ":" in value else home / value)
                        break
        except OSError:
            continue
    return out


def _drives() -> list:
    if not sys.platform.startswith("win"):
        return []
    try:
        import ctypes
        mask = ctypes.windll.kernel32.GetLogicalDrives()
        return [f"{c}:/" for i, c in enumerate(string.ascii_uppercase) if mask & (1 << i)]
    except (AttributeError, OSError):
        return []


def candidates() -> list:
    """Folders worth a look, most likely first, each once."""
    out = []
    try:
        from .pc import esde_install
        inst = esde_install()
        if inst is not None:
            from .pc import esde
            out.append(esde.folders(inst)[0])
    except Exception as exc:  # noqa: BLE001 - one source that can't be read is skipped
        log.info("ES-DE not read: %s", exc)
    out += _retroarch_folders()
    home = Path.home()
    out += [Path("C:/Emulation/roms"), Path("D:/ROMs"), Path("E:/ROMs"), home / "ROMs", home / "Documents" / "ROMs"]
    for d in _drives():
        out += [Path(d) / "ROMs", Path(d) / "roms", Path(d) / "Emulation" / "roms"]
    seen, unique = set(), []
    for p in out:
        key = os.path.normcase(os.path.abspath(str(p)))
        if key not in seen:
            seen.add(key)
            unique.append(Path(p))
    return unique


def search(folders=None) -> list:
    """[(folder, games)] with games, most games first."""
    found = []
    for folder in (candidates() if folders is None else folders):
        try:
            if not Path(folder).is_dir():
                continue
        except OSError:
            continue
        n = count_games(folder)
        if n:
            found.append((Path(folder), n))
    found.sort(key=lambda t: -t[1])
    return found


def needed(cfg) -> bool:
    """PC build, first start: no "roms_dir" in config.json and never answered."""
    from .profiles import PROFILES
    if getattr(PROFILES.get(getattr(cfg, "profile", "")), "build", "lite") != "pc":
        return False
    if getattr(cfg, "rom_setup", ""):
        return False
    import json
    try:
        saved = json.loads((Path(cfg.data_dir) / "config.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        saved = {}
    return "roms_dir" not in saved


def save_roms_dir(cfg, folder: Path) -> None:
    """config.json "roms_dir" (config.load_config reads it; save_setting only takes the other keys)."""
    from .config import update_json
    if not update_json(Path(cfg.data_dir) / "config.json", {"roms_dir": str(folder)}):
        raise OSError("config.json could not be written")
    cfg.roms_dir = Path(folder)


def use_folder(app, folder) -> None:
    from .config import save_setting
    folder = Path(folder)
    try:
        save_roms_dir(app.cfg, folder)
    except OSError as exc:
        app.notify(f"Couldn't save the ROM folder: {exc}", 5)
        return
    save_setting(app.cfg, "rom_setup", "done")
    app.menu = None
    app.notify(f"Games from {folder}", 3)
    app.rescan_now()


def skip(app) -> None:
    from .config import save_setting
    save_setting(app.cfg, "rom_setup", "skipped")
    app.menu = None


def pick_folder(title: str = "Choose your ROM folder", owner=None) -> str | None:
    """Windows' own folder picker: the PC/Lite session's pc.custom_menus.pick_folder (the modern "Select Folder"
    dialog, the classic one as its fallback); None if cancelled or not on Windows."""
    from .pc.custom_menus import pick_folder as windows_pick_folder
    return windows_pick_folder(title, owner)


def _owner():
    try:
        import pygame
        return pygame.display.get_wm_info().get("window")
    except Exception:  # noqa: BLE001
        return None


def choose(app, typed: str = "Type the folder works with a controller") -> None:
    """The folder picker; a folder without games still works (empty systems are hidden), but say so. `typed`: how this page types a folder."""
    picked = pick_folder(owner=_owner())
    if picked is None:
        app.notify(f"No folder chosen: {typed}", 4)
        return
    n = count_games(picked)
    use_folder(app, picked)
    if not n:
        app.notify(f"No games found in {picked} yet (one folder per system, e.g. snes, gba)", 5)


def type_folder(app) -> None:
    def done(text):
        text = (text or "").strip().strip('"')
        if not text:
            return
        from . import safe_fs
        if not safe_fs.is_dir(text):
            app.notify(f"Folder not found: {text}", 4)
            return
        use_folder(app, text)
    app.open_keyboard("ROM folder", str(getattr(app.cfg, "roms_dir", "") or ""), done)


REMOVE_HELP = "CartShelf won't look there. Nothing in the folder changes."


def first_places(app, found: list) -> list:
    """The first start's list: [{"folder", "whose", "n"}], every place found: the ROM folders search() found, then the game folders the
    emulators know (pc/rom_places.known; the built program only). Each counted as a scan counts it; what can't be told goes to
    rom_places.SEEN["unsure"] (page 2)."""
    from .pc import rom_places
    places = [{"folder": Path(f), "whose": "Your ROM folder" if k == 0 else "A ROM folder", "n": 0} for k, (f, _n) in enumerate(found)]
    was = app.cfg.roms_dir
    if places:
        app.cfg.roms_dir = places[0]["folder"]                # (only for this count: saved on Continue)
    try:
        for name, folder in rom_places.known(app.cfg, also=[p["folder"] for p in places]):
            places.append({"folder": folder, "whose": f"{name}'s games", "n": 0, "emulator": True})
    except Exception:                                         # noqa: BLE001 - nothing more offered is no harm
        log.exception("rom_setup: the emulators' folders not read")
    count(app, places)
    app.cfg.roms_dir = was
    return places


def count(app, places: list) -> None:
    """Each place's games: a ROM folder's system folders as a scan counts them, and everything rom_places finds below each place."""
    from .pc import rom_places
    if not places:
        rom_places.SEEN.update(unsure=[], not_games=0)
        return
    try:
        got = rom_places.games(app.cfg, roots=[p["folder"] for p in places])
    except Exception:                                         # noqa: BLE001
        log.exception("rom_setup: places not counted")
        got = {}
    paths = [rom_places._norm(g.path) for v in got.values() for g in v]
    for k, p in enumerate(places):
        top = rom_places._norm(p["folder"])
        n = sum(1 for q in paths if q == top or q.startswith(top + os.sep))
        if k == 0:                                            # (the ROM folder's own system folders: library.scan's, not rom_places')
            own = games_in(p["folder"])
            n += int(own.split()[0]) if own.split() and own.split()[0].isdigit() else 0
        p["n"] = n


def first_page(app, places: list, removed: list | None = None):
    """Page 1 of the first start: how many games and where. A row per place with Remove at its end (A takes it off the list at once); Add a
    folder; Continue; Skip. Everything stays unless removed (owner, 2026-11-28)."""
    from .menus import Item, Menu
    removed = [] if removed is None else removed

    def again(sel_label: str):
        menu = first_page(app, places, removed)
        menu.sel = next((i for i, it in enumerate(menu.items) if it.label == sel_label), 0)
        app.menu = menu.load()

    def remove(p):
        places.remove(p)
        removed.append(p)
        again("Continue" if not places else "Add a folder ...")

    def add(folder):
        from .pc import rom_places
        if any(rom_places._norm(p["folder"]) == rom_places._norm(folder) for p in places):
            app.notify("It is on the list already", 3)
            return
        p = {"folder": Path(folder), "whose": "Added by you", "n": 0}
        places.append(p)
        count(app, places)
        again("Continue")
    total = sum(p["n"] for p in places)
    rows = [Item(f"{p['folder']}   {p['n']} game{'' if p['n'] == 1 else 's'}", action=lambda p=p: remove(p), right="Remove", help=f"{p['whose']}. {REMOVE_HELP}")
            for p in places]
    rows += [Item("Add a folder ...", action=lambda: _pick(app, add), alt=lambda: _type(app, add), alt_words="Type it",
                  help="Windows' folder picker (Y: type it). Its games are counted and added to the list."),
             Item("Continue", action=lambda: go_on(app, places, removed),
                  help="Put them on the shelves." + (" Some files CartShelf can't tell are next." if _unsure(places) else "")),
             Item("Skip", action=lambda: skip(app), help="Steam, Epic and Minecraft still work. Games & Library > ROM folder later.")]
    menu = Menu("Your games", rows, sel=len(places) + 1)
    menu.paragraph = ((f"CartShelf found {total} games in {len(places)} place{'s' if len(places) != 1 else ''}. Select a place to take it off the list.",)
                      if places else ("No place left: add a folder, or skip.",))
    return menu


def _pick(app, add) -> None:
    """Add a folder: Windows' folder picker, straight away (no page between: fewest presses, owner 2026-11-28)."""
    folder = pick_folder("Add a folder with games", _owner())
    if folder is None:
        app.notify("No folder chosen: Y on Add a folder types it (works with a controller)", 4)
        return
    add(folder)


def _type(app, add) -> None:
    """Y on Add a folder: its path with the on-screen keyboard."""
    def typed(text):
        text = (text or "").strip().strip('"')
        if not text:
            return
        from . import safe_fs
        if not safe_fs.is_dir(text):
            app.notify(f"Folder not found: {text}", 4)
            return
        add(text)
    app.open_keyboard("Add a folder", "", typed)


def _unsure(places: list) -> list:
    """The Not sure files inside the places still on the list."""
    from .pc import rom_places
    tops = [rom_places._norm(p["folder"]) for p in places]
    return [e for e in rom_places.SEEN["unsure"] if any(rom_places._norm(e[0]).startswith(t + os.sep) for t in tops)]


def go_on(app, places: list, removed: list) -> None:
    """Continue: the first place is the ROM folder, the others further ROM folders (More folders); the emulators' folders taken off the list
    aren't offered again. Then the files CartShelf can't tell (page 2), if there are any."""
    from .config import save_setting
    from .pc import rom_places
    if not places:
        skip(app)
        return
    try:
        save_roms_dir(app.cfg, places[0]["folder"])
    except OSError as exc:
        app.notify(f"Couldn't save the ROM folder: {exc}", 5)
        return
    rom_places.set_folders(app.cfg, [p["folder"] for p in places[1:]])
    gone = [p["folder"] for p in removed if p.get("emulator")]
    if gone:
        rom_places.set_not_wanted(app.cfg, [*rom_places.not_wanted(app.cfg.data_dir), *gone])
    save_setting(app.cfg, "rom_setup", "done")
    rom_places.SEEN["unsure"] = _unsure(places)
    app.menu = rom_places.not_sure_page(app, first=True).load() if rom_places.SEEN["unsure"] else None
    app.notify(f"{sum(p['n'] for p in places)} games", 3)
    app.rescan_now()


def page(app, found=None, first: bool = True):
    """The setup page: what was found and the choices. First start (`first`) or Games & Library > ROM folder."""
    from .menus import Item, Menu, info
    found = search() if found is None else found
    if not first:
        return now_page(app, found)
    if getattr(app, "build", "") == "pc":
        places = first_places(app, found)
        if places:
            return first_page(app, places)                    # (nothing anywhere: the page below, as before)
    items = []
    if found:
        folder = found[0][0]
        n = games_in(folder, app)
        items += [info("Found your games in", lambda: str(folder)),
                  info("Games", lambda: n),
                  Item("Use this", action=lambda: use_folder(app, folder),
                       help=f"Use {folder} for your ROMs ({n} games found)."),
                  Item("Choose another folder", action=lambda: choose(app),
                       help="Windows' folder picker. Keep one folder per system inside it (snes, gba, psx ...).")]
    else:
        items += [Item("Choose your ROM folder", action=lambda: choose(app),
                       help="Windows' folder picker. Keep one folder per system inside it (snes, gba, psx ...).")]
    items.append(Item("Type the folder", action=lambda: type_folder(app),
                      help="Type its path with the on-screen keyboard (works with a controller)."))
    items.append(Item("Skip", action=lambda: skip(app),
                      help="Steam, Epic and Minecraft still work. Games & Library > ROM folder later."))
    return Menu("Your games", items, paragraph=() if found else ("No ROM folder was found: choose yours.",))


def now_page(app, found=()):
    """Games & Library > ROM folder (owner's pick A, 2026-11-30, inner-menus review item 6): the folder in use IS the row: A = Windows'
    picker, Y = type its path. How many games are in it is a sentence above (paragraph rule), and "Use the one found" is there only when
    a folder found is another one. It was "Now", "Found your games in" and "Games" as lines, then "Use this" (nothing new when the found
    folder was the one in use), "Choose another folder" and "Type the folder"."""
    from .menus import Item, Menu, submenu
    from .pc import rom_places
    now = getattr(app.cfg, "roms_dir", None)
    same = lambda a, b: os.path.normcase(os.path.abspath(str(a))) == os.path.normcase(os.path.abspath(str(b)))    # noqa: E731
    if now:
        n = games_in(now, app)
        said = f"CartShelf finds {'1 game' if n == '1' else f'{n} games'} in this folder."
    else:
        said = "No ROM folder is chosen yet: choose yours."
    items = [Item(str(now) if now else "Choose your ROM folder", action=lambda: choose(app, "Y on the folder types its path"),
                  alt=lambda: type_folder(app), alt_words="Type it", right="Change",
                  help="A: choose another folder in Windows' picker.  Y: type its path (works with a controller).")]
    other = next((f for f, _ in found if not now or not same(f, now)), None)
    if other is not None:
        m = games_in(other, app)
        items.append(Item(f"Use the one found: {other}", action=lambda: use_folder(app, other),
                          help=f"{'1 game' if m == '1' else f'{m} games'} there. Your games from this folder instead."))
    items.append(submenu(rom_places.TITLE, lambda: rom_places.page(app), "Games in other folders, and folders with names like GC and Wii."))
    return Menu(TITLE, items, paragraph=(said,))
