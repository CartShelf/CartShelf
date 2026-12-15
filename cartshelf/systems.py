"""The systems CartShelf knows about.

`id` is both the Knulli ROM folder name (/userdata/roms/<id>) and the
system name Knulli's `emulatorlauncher` expects (`folders` lists other folder
names that are read too, e.g. "genesis"), so a game is launched with
`emulatorlauncher -system <id> -rom <path>` and Knulli picks the core,
controls and settings exactly as EmulationStation would.

`media` picks the shape drawn on the shelf (see art.py).

Every system accepts .zip and .7z archives (the owner's request), except Ports,
whose entries are launcher scripts. Whether an archive actually plays is up to
the emulator Knulli picks: RetroArch cores unpack archives themselves, some
standalone emulators may not.
"""
from __future__ import annotations

from .record import record   # (not dataclasses: no exec() at import, 4b)


@record(frozen=True)
class System:
    id: str
    name: str
    short: str
    media: str
    color: tuple
    extensions: tuple
    recursive: bool = True
    folders: tuple = ()  # other ROM folder names some setups use (EmuDeck, RetroBat...)


SYSTEMS = (
    System("nes", "Nintendo Entertainment System", "NES", "nes", (196, 58, 58),
           (".nes", ".unif", ".unf", ".fds", ".zip", ".7z"), folders=("famicom", "fds")),
    System("snes", "Super Nintendo", "SNES", "snes", (112, 92, 176),
           (".smc", ".sfc", ".swc", ".fig", ".bs", ".st", ".zip", ".7z"), folders=("sfc",)),
    System("megadrive", "Genesis / Mega Drive", "GEN", "md", (44, 96, 186),
           (".md", ".gen", ".smd", ".bin", ".zip", ".7z"), folders=("genesis",)),
    System("mastersystem", "Master System", "SMS", "sms", (40, 132, 196),
           (".sms", ".bin", ".zip", ".7z")),
    System("gb", "Game Boy", "GB", "gb", (104, 140, 76),
           (".gb", ".zip", ".7z")),
    System("gbc", "Game Boy Color", "GBC", "gbc", (156, 74, 160),
           (".gbc", ".zip", ".7z")),
    System("gba", "Game Boy Advance", "GBA", "gba", (82, 74, 178),
           (".gba", ".zip", ".7z")),
    System("nds", "Nintendo DS", "DS", "nds", (86, 96, 120),
           (".nds", ".zip", ".7z")),
    # .sh: PortMaster source ports kept on the N64 shelf (Ship of Harkinian 1 and 2, owner's
    # request 2026-11-21); launcher.build_command starts them as Ports.
    System("n64", "Nintendo 64", "N64", "n64", (44, 140, 84),
           (".z64", ".n64", ".v64", ".zip", ".7z", ".sh")),
    System("psx", "PlayStation", "PS1", "disc", (122, 124, 140),
           (".cue", ".chd", ".pbp", ".m3u", ".iso", ".ccd", ".toc", ".cbn", ".ecm", ".7z", ".zip")),
    # 2026-11-22 (owner: "I may not want all these systems but other users of cartshelf might"):
    # every system Knulli runs on the RG SP that CartShelf lacked. Systems without games stay
    # hidden (Interface > Show empty systems). Extensions are Knulli's es_systems.cfg (Scarab),
    # plus .zip / .7z. Shapes are stand-ins until each gets its own design (one at a time).
    # No PS2: Knulli has no PS2 emulator on the H700.
    System("pcengine", "PC Engine / TurboGrafx-16", "PCE", "hucard", (214, 214, 220),
           (".pce", ".bin", ".zip", ".7z"), folders=("tg16",)),
    System("pcenginecd", "PC Engine CD", "PCECD", "cd", (60, 60, 66),
           (".pce", ".cue", ".ccd", ".iso", ".img", ".chd", ".m3u", ".zip", ".7z"), folders=("tg16cd",)),
    System("dreamcast", "Dreamcast", "DC", "cd", (236, 236, 232),
           (".cdi", ".cue", ".gdi", ".chd", ".m3u", ".zip", ".7z")),
    System("psp", "PlayStation Portable", "PSP", "umd", (40, 40, 46),
           (".iso", ".cso", ".pbp", ".chd", ".zip", ".7z")),
    System("c64", "Commodore 64", "C64", "floppy", (178, 160, 128),
           (".d64", ".d71", ".d81", ".crt", ".prg", ".tap", ".t64", ".m3u", ".nib", ".g64", ".zip", ".7z")),
    System("pico8", "PICO-8", "P8", "pico8", (232, 66, 96),
           (".p8", ".png", ".zip", ".7z")),
    # Missing-systems group 1 (owner approved, 2026-11-22). Extensions = Knulli's es_systems.cfg (read on the SP by the
    # SP operator, 2026-11-22) plus .zip / .7z; ES-DE's Mega-CD folder name read too. Shapes are stand-ins (Master
    # System cart, CD) until the cart session draws their own.
    System("gamegear", "Game Gear", "GG", "sms", (52, 52, 58),
           (".gg", ".bin", ".zip", ".7z")),
    System("segacd", "Sega CD / Mega-CD", "SCD", "cd", (34, 34, 40),
           (".cue", ".iso", ".chd", ".m3u", ".zip", ".7z"), folders=("megacd",)),
    # Arcade (missing-systems group 2, owner approved 2026-11-22; plan of record "A"): Knulli's own two arcade systems, so
    # emulatorlauncher gets a system it knows. fbneo also reads FB Alpha's and ES-DE / EmuDeck's CPS folders, mame their
    # "arcade" folder (keys "<id>:<folder>/<file>", so one set in two folders stays two games). Files are sets named by
    # short codes (sf2.zip): library.py takes their titles from arcade_names and hides BIOS sets. .zip / .7z: Knulli's
    # es_systems.cfg (read on the SP by the SP operator, 2026-11-30), as ES-DE. Shape: the arcade game board (pcb, owner's pick A).
    System("fbneo", "FinalBurn Neo", "FBNEO", "pcb", (28, 96, 58), (".zip", ".7z"),
           folders=("fba", "cps1", "cps2", "cps3", "cps")),
    System("mame", "MAME", "MAME", "pcb", (40, 36, 60), (".zip", ".7z"), folders=("arcade",)),
    # Neo Geo (group 2, 2026-11-30): its sets are short codes too (mslug.zip), so the arcade titles apply; neogeo.zip itself
    # is the BIOS (hidden). .zip / .7z: Knulli's (SP operator, 2026-11-30; ES-DE also lists .neo). Shape: its own
    # cart, drawn in code (owner's pick A, 2026-11-30: home-style).
    System("neogeo", "Neo Geo", "NEOGEO", "neogeo", (30, 30, 34), (".zip", ".7z")),
    # Atari 2600 and 7800 (group 2, 2026-11-30): Knulli's ids and extensions (es_systems.cfg, read on the SP by the SP
    # operator, 2026-11-30). Shape: one Atari cart for both (owner's pick A, 2026-11-30: drawn in code, assets/shells/atari.json).
    System("atari2600", "Atari 2600", "2600", "atari", (110, 72, 40), (".a26", ".bin", ".zip", ".7z")),
    System("atari7800", "Atari 7800", "7800", "atari", (36, 36, 40), (".a78", ".bin", ".zip", ".7z")),
    # Sega Saturn (group 2, 2026-11-30): Knulli's extensions (SP operator, 2026-11-30) plus .7z. A disc: the CD shape. On
    # the RG SP it is best effort (YabaSanshiro: some 2D games are fine, many 3D ones slow).
    # Sega 32X (group 2, 2026-11-30): Knulli's extensions (SP operator, 2026-11-30; .chd = the 32X CD games). Shape: its
    # own cart, drawn in code (owner's pick A, 2026-12-01: the Genesis cart's layout, a yellow stripe, ridges along the foot).
    System("sega32x", "Sega 32X", "32X", "s32x", (40, 40, 44), (".32x", ".chd", ".smd", ".bin", ".md", ".zip", ".7z")),
    # Neo Geo Pocket / Color (group 2, 2026-11-30): one shelf, Knulli's ngpc (.ngc, SP operator 2026-11-30); ES-DE's ngp
    # folder and its .ngp files are read too (the same cores play both). Shape: its own cart, drawn in code
    # (owner's pick A, 2026-12-01: small, a domed top with ridges across it).
    System("ngpc", "Neo Geo Pocket Color", "NGPC", "ngpc", (40, 40, 46), (".ngc", ".ngp", ".zip", ".7z"), folders=("ngp",)),
    # ScummVM (group 4, owner approved; 2026-11-30): Knulli's layout (its _info.txt, read by the SP operator): one folder per
    # game holding "<ScummVM short name>.scummvm" beside the game's files, or a .squashfs image; ES-DE's .svm too. The
    # title is the game's folder (library.FOLDER_TITLES). Shape: the floppy stands in.
    System("scummvm", "ScummVM", "SCUMM", "floppy", (60, 120, 60), (".scummvm", ".svm", ".squashfs")),
    # DOS (group 4, 2026-11-30): Knulli's extensions and layout (SP operator, 2026-11-30): a game is a FOLDER named
    # "<game>.pc" or "<game>.dos" holding its files and a dosbox.bat (library.DIR_GAMES: one game, not walked into), or a
    # .zip / .dosz / .squashfs (DOSBox Pure) or a CD image; .7z as every system. Shape: the floppy stands in.
    System("dos", "DOS", "DOS", "floppy", (70, 70, 80),
           (".pc", ".dos", ".zip", ".squashfs", ".dosz", ".m3u", ".iso", ".cue", ".7z")),
    # Atari Lynx (group 4, 2026-11-30): Knulli's lynx and its extensions (SP operator, 2026-11-30); ES-DE's atarilynx folder
    # read too. Shape: the HuCard (a card about the Lynx card's size) stands in.
    # Shape: its own game card, drawn in code (owner's pick A, 2026-12-01: a flat card, a rounded lip along the top).
    System("lynx", "Atari Lynx", "LYNX", "lynx", (60, 60, 66), (".lnx", ".lyx", ".bll", ".o", ".zip", ".7z"),
           folders=("atarilynx",)),
    # WonderSwan / Color (group 4, 2026-11-30): one shelf, Knulli's wswanc (.wsc) with its wswan folder (.ws) and ES-DE's
    # wonderswan / wonderswancolor folders (SP operator, 2026-11-30; the same cores play both). Shape: its own cart,
    # drawn in code (owner's pick A, 2026-12-01: small and upright, a raised bar with a finger dip across the top).
    System("wswanc", "WonderSwan Color", "WSC", "wsc", (70, 70, 120), (".ws", ".wsc", ".pc2", ".zip", ".7z"),
           folders=("wswan", "wonderswan", "wonderswancolor")),
    # Virtual Boy (group 4, 2026-11-30): Knulli's extensions (SP operator, 2026-11-30) plus ES-DE's .vboy. Shape: its own
    # cart, drawn in code (owner's pick A, 2026-12-01: tall, a rounded top with a red band across it).
    System("virtualboy", "Virtual Boy", "VB", "vb", (150, 30, 36), (".vb", ".vboy", ".zip", ".7z")),
    System("saturn", "Sega Saturn", "SAT", "cd", (52, 52, 58),
           (".cue", ".ccd", ".m3u", ".chd", ".iso", ".mds", ".zip", ".7z")),
    # PortMaster installs one launcher script per port at the top of roms/ports.
    System("ports", "Ports", "PORT", "port", (206, 144, 46),
           (".sh",), recursive=False),
)

BY_ID = {s.id: s for s in SYSTEMS}

# PC build only (PC/Lite split, 2026-11-22): games found by the store scanners in cartshelf/pc/,
# not in ROM folders, so `extensions` is empty and library.scan never walks a folder for them.
# They use our Deck-style Ports shell (owner's choice D2). The handheld never sees these:
# SYSTEMS above stays exactly the handheld's list.
PC_SYSTEMS = (
    System("steam", "Steam", "STEAM", "port", (40, 64, 96), (), recursive=False),
    System("epic", "Epic Games", "EPIC", "port", (52, 52, 56), (), recursive=False),
    System("minecraft", "Minecraft", "MC", "port", (92, 146, 64), (), recursive=False),
    System("riot", "Riot Games", "RIOT", "port", (120, 40, 44), (), recursive=False),     # (pc/riot.py, owner 2026-11-25)
)


# PC build only (owner, 2026-11-22: "up to Switch"): the newer consoles, started through the emulator
# table (pc/emulators.py). `id` = the ES-DE / EmuDeck ROM folder. Owner's pick (2026-11-22): the disc systems
# show DISCS (dvd; the GameCube its smaller mini-disc, gcdisc) and the Switch a GAME CARD (switchcard), drawn by
# the cart session (e38bfe6). No game cases (owner, 2026-11-22: carts and discs only).
# Extensions = ES-DE's lists (checked against the owner's ES-DE, 2026-11-22) minus .zip / .7z / .json / .dff
# (ES-DE lists them; left out until it's verified the standalone emulators open them as games). .lnk = a
# Windows shortcut, opened by Windows itself (pc.rom_command).
PC_EMU_SYSTEMS = (
    System("ps2", "PlayStation 2", "PS2", "dvd", (40, 44, 120),
           (".iso", ".chd", ".cso", ".zso", ".gz", ".bin", ".elf", ".m3u", ".ciso", ".dump", ".img", ".isz",
            ".mdf", ".ngr", ".nrg", ".lnk")),
    System("gc", "GameCube", "GC", "gcdisc", (88, 76, 160),
           (".iso", ".rvz", ".gcz", ".ciso", ".gcm", ".wbfs", ".dol", ".elf", ".m3u", ".tgc", ".wia")),
    System("wii", "Wii", "WII", "dvd", (226, 228, 232),
           (".iso", ".rvz", ".wbfs", ".wia", ".gcz", ".ciso", ".dol", ".elf", ".wad", ".m3u", ".gcm", ".tgc")),
    System("wiiu", "Wii U", "WIIU", "dvd", (36, 150, 200),
           (".wua", ".wud", ".wux", ".rpx", ".tmd", ".wuhb", ".elf")),
    System("ps3", "PlayStation 3", "PS3", "dvd", (30, 30, 34), (".iso", ".ps3", ".lnk")),
    # Nintendo 3DS (owner, 2026-11-22; PC only: the H700 can't run it). Shape: its own 3DS game card (n3dscard, Shell
    # Studio). ES-DE's list minus .zip / .7z; no .cia (install packages: Azahar installs them, they don't boot
    # as a file; ES-DE leaves them out too). Top folder only: update / DLC sub-folders aren't games.
    System("n3ds", "Nintendo 3DS", "3DS", "n3dscard", (206, 32, 44),
           (".3ds", ".cci", ".cxi", ".3dsx", ".z3dsx", ".zcci", ".zcxi", ".lnk"), recursive=False),
    # top folder only: sub-folders hold updates, DLC and mods (the owner's: "Smash Ultimate Dlc", 100 .nsp)
    System("switch", "Nintendo Switch", "NSW", "switchcard", (226, 56, 50), (".nsp", ".xci", ".nca", ".nro", ".nso", ".lnk"),
           recursive=False),
    System("xbox", "Xbox", "XBOX", "dvd", (40, 120, 40), (".iso", ".xiso", ".xbe")),
)


# Game streaming from a PC (moonlight.py, 2026-11-22; owner: e.g. Queen's Domain, a UE4 game that can't be ported).
# NOT in SYSTEMS / for_build: moonlight.visible_systems adds it at the end only when the user has paired with a PC,
# and moonlight.setup registers it in EXTRA for the quick-start cache. Its games are the PC's Sunshine apps
# (library source moonlight.games), so `extensions` is empty and library.scan never walks a folder for it.
# Shape: the stream stick (owner's pick A, 2026-11-22).
MOONLIGHT_SYSTEM = System("moonlight", "Moonlight", "STREAM", "stream", (46, 140, 176), (), recursive=False)


# systems made at runtime (PC build: the user's own shelves, pc/custom.py), so the quick-start cache can
# read their games back. Always empty on the handheld.
EXTRA: dict = {}

HANDHELD_ONLY = {"ports"}   # PortMaster scripts run on the handheld only (owner, 2026-11-22: hidden on the PC)


def for_build(build: str) -> tuple:
    """The systems a build shows, in shelf order: the handheld's list; on the PC the store shelves
    first, the newer consoles last, and no Ports. Android (A4, Android session 2026-11-23): the PC's list without the
    store shelves (no Steam / Epic / Minecraft); shelves without an installed emulator are hidden by the Android side."""
    if build == "android":
        return tuple(s for s in SYSTEMS if s.id not in HANDHELD_ONLY) + PC_EMU_SYSTEMS
    if build != "pc":
        return SYSTEMS
    return PC_SYSTEMS + tuple(s for s in SYSTEMS if s.id not in HANDHELD_ONLY) + PC_EMU_SYSTEMS
