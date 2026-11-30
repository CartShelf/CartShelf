"""PC build only (PC/Lite split, 2026-11-22): store scanners and PC launching.

Never imported on the handheld (the PC profile imports it lazily) and left out of the
PortMaster zip. Everything here only READS the user's own launcher files; nothing is copied,
bundled or written. Covers found here are the user's own cache, shown at runtime only
(owner's rule D3: never bundled, never public).
"""
from __future__ import annotations

import re
from pathlib import Path


_DATA: list = [None]   # the data folder, set by setup(): the user's own shelves live there


def sources() -> list:
    """The game finders library.scan runs on the PC build, in shelf order: the stores, then the user's own
    shelves (pc/custom.py)."""
    from . import custom, epic, minecraft, riot, steam
    out = [steam.games, epic.games, minecraft.games, riot.games]
    if _DATA[0] is not None:
        data = _DATA[0]
        from . import epic_covers
        out[1] = epic_covers.with_covers(epic.games, data)   # Epic's own covers (off until the user turns them on)
        out.append(lambda: custom.games(data))
        out = [steam.games] + [_with_videos(f, data) for f in out[1:]]   # Steam streams its trailers instead
    if _CFG[0] is not None:                      # games in loosely named and further ROM folders (pc/rom_places.py)
        from . import rom_places
        cfg = _CFG[0]
        out.insert(0, lambda: rom_places.games(cfg))
    return out


_BAD = re.compile(r'[<>:"/\\|?*\x00-\x1f]')   # the same rule as scrapehelper/covers._BAD


def video_path(data_dir, game) -> Path:
    """Where the Scrape Helper puts a link game's preview (scrapehelper/covers.preview_rel, 2026-11-22):
    <data_dir>/videos/<system id>/<id>.mp4, <id> = the key after "<shelf>:" with <>:"/\\|?* and control
    characters as "_" (epic:Fortnite:Release -> videos/epic/Fortnite_Release.mp4)."""
    ident = game.key.split(":", 1)[1] if ":" in game.key else game.title
    return Path(data_dir) / "videos" / game.system.id / f"{_BAD.sub('_', ident).strip(' .') or 'game'}.mp4"


def _with_videos(finder, data_dir):
    """A finder whose link games (Epic, Minecraft, the user's programs) get the helper's video when it's there."""
    def run():
        found = finder()
        for games in found.values():
            for g in games:
                if g.video is None:
                    v = video_path(data_dir, g)
                    if v.is_file():
                        g.video = v
        return found
    return run


def installed_launchers() -> set:
    """Which store launchers are installed on this PC (owner, 2026-11-22): one that isn't never gets a
    shelf, not even with "Show empty systems"; one that is, with 0 games, is just an empty system."""
    from . import epic, minecraft, riot, steam
    out = set()
    checks = {"steam": lambda: steam.find_root() is not None, "epic": epic.launcher_installed,
              "minecraft": lambda: minecraft.find() is not None, "riot": riot.launcher_installed}
    for sid, check in checks.items():
        try:
            if check():
                out.add(sid)
        except Exception:   # an odd install: treat as not installed rather than fail the start
            pass
    return out


def visible_systems(systems, installed=None) -> tuple:
    """The PC build's system list without the store launchers that aren't installed."""
    from ..systems import PC_SYSTEMS
    stores = {s.id for s in PC_SYSTEMS}
    installed = installed_launchers() if installed is None else installed
    return tuple(s for s in systems if s.id not in stores or s.id in installed) + user_systems()


def user_systems() -> tuple:
    """The "+" bay. The user's own program storage shelves (pc/custom.py) are registered in systems.EXTRA (the
    library and the quick-start cache keep their programs) but never shown: folders show programs now (owner,
    2026-11-22; old shelves became folders once, custom.migrate)."""
    if _DATA[0] is None:
        return ()
    from .. import systems as systems_module
    from . import custom
    try:
        custom.migrate(_DATA[0])
    except (OSError, ValueError) as exc:   # never worth a failed start: tried again next time
        import logging
        logging.getLogger(__name__).warning("custom shelves not moved to folders yet: %s", exc)
    found = custom.systems(_DATA[0])
    for s in [k for k in systems_module.EXTRA if custom.is_user_shelf(k)]:
        systems_module.EXTRA.pop(s)
    systems_module.EXTRA.update({s.id: s for s in found})
    # the "+" bay, last (owner's pick A): its drawn picture in the data dir's launcher-icon folder
    from . import custom_menus
    from .icons import folder
    try:
        custom_menus.add_bay_picture(folder(_DATA[0]) / f"{custom_menus.ADD_ID}.png")
    except Exception as exc:   # no picture: the Deck-style fallback drawing shows instead
        import logging
        logging.getLogger(__name__).info("+ bay picture not made: %s", exc)
    return (custom_menus.add_system(),)


def start_notices(cfg) -> list:
    """Messages to show once at start-up on the PC build (2026-11-22). A ROM folder the user set in
    config.json that isn't there any more (renamed, a drive not plugged in): say so, instead of ROM
    shelves that just come up empty."""
    from .. import safe_fs
    from ..profiles import PROFILES
    out = []
    if cfg.roms_dir != PROFILES["pc"].roms_dir and not safe_fs.is_dir(cfg.roms_dir):
        out.append(f"ROM folder not found: {cfg.roms_dir}")
    return out


_CFG: list = [None]   # the running app's settings (setup): for the game sources that need the ROM folder
_TABLES: dict = {}
_ESDE: list = []   # [Install or None], found once


def esde_install():
    """The user's ES-DE (pc/esde.py), looked for once; None if there isn't one."""
    if not _ESDE:
        from . import esde
        _ESDE.append(esde.find())
    return _ESDE[0]


def setup(cfg) -> None:
    """PC build start-up, for a user coming from ES-DE (read live, owner's choice D5): ES-DE's ROM folder
    when they have none of their own (config.json "roms_dir"), and ES-DE's downloaded art and gamelists
    as label and title sources."""
    _DATA[0] = cfg.data_dir
    _CFG[0] = cfg
    from .. import library, safe_fs
    from ..profiles import PROFILES
    from . import icons, steam_trailers
    steam_trailers.configure(cfg)   # "Stream Steam trailers" (default on; off on battery)
    from . import epic_covers
    epic_covers.configure(cfg)      # "Download Epic covers" (default off)
    from . import emulator_places
    emulator_places.warm()          # (RetroShelf.exe only) so the first game doesn't wait for it  # RENAME-STEP2
    try:
        icons.refresh(cfg.data_dir)   # the launchers' own icons for the Systems page (never shipped)
    except Exception as exc:          # an icon is never worth a failed start
        import logging
        logging.getLogger(__name__).warning("launcher icons not read: %s", exc)
    inst = esde_install()
    if inst is None:
        return
    from . import esde
    roms, media = esde.folders(inst)
    default = PROFILES["pc"].roms_dir
    if cfg.roms_dir == default and not safe_fs.is_dir(default) and safe_fs.is_dir(roms):
        cfg.roms_dir = roms
    # ES-DE's art and gamelists as extra label / title sources (read only; library.EXTRA_*)
    library.EXTRA_MEDIA[:] = [media] if safe_fs.is_dir(media) else []
    library.EXTRA_GAMELISTS[:] = [inst.data / "gamelists"] if (inst.data / "gamelists").is_dir() else []
    # arcade titles: ES-DE's own MAME names list, read live for the user's sets only, never copied (arcade_names.py)
    es_path = getattr(inst, "es_path", None)
    mame = Path(es_path) / "resources" / "MAME" if es_path is not None else None
    library.ARCADE_LISTS[:] = ([mame / "mamenames.xml", mame / "mamebioses.xml", mame / "mamedevices.xml"]
                               if mame is not None and safe_fs.is_file(mame / "mamenames.xml") else [])


def emulator_table(cfg, refresh: bool = False):
    """The emulator table for this data folder: CartShelf's defaults < the user's ES-DE < emulators.json.
    Kept until `refresh` (a rescan), so each launch doesn't re-read the files."""
    from . import emulators
    key = str(cfg.data_dir)
    if refresh or key not in _TABLES:
        table = emulators.Table.builtin()
        inst = esde_install()
        if inst is not None:
            from . import esde
            try:
                table.merge(esde.table(inst))
            except Exception as exc:   # an ES-DE file in a shape we don't know: our defaults still work
                import logging
                logging.getLogger(__name__).warning("ES-DE setup not read: %s", exc)
        table.merge(emulators.load_user(cfg.data_dir / "emulators.json"))
        from . import emulator_choices
        for name, program in emulator_choices.read(cfg, "chosen").items():       # chosen on the Emulators page: before all
            table.find[name] = [program] + [r for r in table.find.get(name, []) if r != program]
        _TABLES[key] = (table, emulators.Finder(table))
    return _TABLES[key]


def is_shortcut(game) -> bool:
    """A Windows shortcut in a ROM folder (ES-DE's PS3 / Switch / PS2 shortcut games)."""
    return game.path.suffix.lower() == ".lnk"


def rom_command(cfg, game) -> list:
    """launcher.plan for a ROM game on the PC build: the emulator's argument list (a launcher.Command,
    with .cwd), or [launcher.NO_EMULATOR, "Install X to play this"]."""
    from .. import launcher, safe_fs
    from . import emulators
    if not safe_fs.exists(game.path):
        # moved or deleted since the last scan (a renamed ROM folder, an unplugged drive)
        return [launcher.NO_EMULATOR, f"{game.title}: game file not found. Moved? START > Rescan games"]
    if is_shortcut(game):
        # a Windows shortcut (ES-DE's "%EMULATOR_OS-SHELL% /C %ROM%" = cmd.exe /C file.lnk): Windows opens
        # it the same way with os.startfile, without a console window; CartShelf stays open
        return [launcher.OPEN_URI, str(game.path)]
    if game.system.id == "ps3" and game.path.suffix.lower() == ".ps3" and not safe_fs.is_dir(game.path):
        # ES-DE's "game serial" files (a .ps3 file holding e.g. NPUB30133) start through its %INJECT% command,
        # which CartShelf doesn't do yet: say so rather than hand RPCS3 a file it can't boot
        return [launcher.NO_EMULATOR, "PS3 serial files aren't supported yet: use the game's .ps3 folder "
                                      "or an RPCS3 shortcut"]
    table, finder = emulator_table(cfg)
    try:
        found = emulators.resolve(table, game.system.id, game.path, finder, key=game.key, roms_dir=cfg.roms_dir)
    except emulators.Missing as exc:
        text = str(exc)
        return [launcher.NO_EMULATOR, text if text.startswith("Install") else f"No emulator set up for {game.system.name}"]
    cmd = launcher.Command(found.argv)
    cmd.cwd, cmd.found = found.cwd, found.found
    return cmd


# -- START on a game > Emulator, on the PC build (step 14) -----------------------------------------

def emulator_options(cfg, game) -> list:
    """[(label, shown text)] for this game's system: what the table can start it with; ones whose program
    isn't installed say so. The first entry is "" = the system's choice."""
    from . import emulators
    table, finder = emulator_table(cfg)
    cmds = table.systems.get(game.system.id, [])
    known = {label for label, _ in emulators.Table.builtin().systems.get(game.system.id, [])} \
        - {label for label, _ in emulators.DEFAULT_SYSTEMS.get(game.system.id, [])}
    chosen = game_emulator(cfg, game)
    try:
        default = emulators.resolve(table, game.system.id, game.path, finder, key=None, roms_dir=cfg.roms_dir,
                                    choice=table.defaults.get(game.system.id)).label
    except emulators.Missing:
        default = "none installed"
    out = [("", f"System default: {default}")]
    for label, command in cmds:
        names = emulators.emulators_in(command)
        installed = all(finder.exe(n) is not None for n in names)
        if not installed and label in known and label != chosen:        # (one of many that could play it and isn't here)
            continue
        out.append((label, label if installed else f"{label} (not installed)"))
    return out


def _user_file(cfg):
    return cfg.data_dir / "emulators.json"


def game_emulator(cfg, game) -> str:
    """This game's own choice from emulators.json ("" = none)."""
    from .. import safe_fs
    try:
        games = safe_fs.read_json(_user_file(cfg)).get("games")
    except (OSError, ValueError):
        return ""
    return str(games.get(game.key, "")) if isinstance(games, dict) else ""


def set_game_emulator(cfg, game, label: str) -> None:
    """Save (label) or clear ("") this game's choice in CartShelf's own emulators.json (never ES-DE's
    files), keeping everything else in it; the table is rebuilt so the next start uses it."""
    def change(data) -> bool:
        games = data.setdefault("games", {})
        if not isinstance(games, dict):      # (by hand)
            return False
        if label:
            games[game.key] = label
        else:
            games.pop(game.key, None)
        return True
    change_user_file(cfg, change)


def change_user_file(cfg, change, name: str = "emulators.json") -> bool:
    """That file with `change(its values)` made (False = not there to change), everything else kept. False: not saved, and the user is told."""
    import json
    path = cfg.data_dir / name
    from .. import safe_fs
    try:
        data = safe_fs.read_json(path)
    except FileNotFoundError:
        data = {}
    except (OSError, ValueError):
        safe_fs.save_failed(path)
        return False   # can't be read now, or a broken file the user is editing: leave it alone, and say so
    if not change(data):
        safe_fs.save_failed(path)
        return False
    saved = False
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
        safe_fs.replace(tmp, path)   # Windows may hold the file for a moment
        safe_fs.save_worked(path)
        saved = True
    except OSError:
        safe_fs.save_failed(path)
    emulator_table(cfg, refresh=True)
    return saved
