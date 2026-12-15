"""Finding a CartShelf / Knulli SD card on a Windows PC.

Knulli's SHARE partition (the one Windows can read) holds roms/ and system/. Any drive
letter with both counts; the user can also pick a folder by hand (a copy of a card works too).

The other place (2026-11-22): this PC's own CartShelf (the PC build), data in
%APPDATA%\\CartShelf, ROMs in the folder its config.json names ("roms_dir"). Its shelves are
the handheld's systems (minus Ports) plus the PC emulator systems (PS2 ... Switch).
"""
from __future__ import annotations

import json
import os
import string
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Card:
    root: Path
    label: str = ""
    kind: str = "card"                  # "card" (SD card or a copy) | "pc" (this PC's CartShelf)
    roms_dir: Path | None = None        # PC place: from CartShelf's config.json
    data_dir: Path | None = None

    @property
    def roms(self) -> Path:
        if self.kind == "pc":
            return self.roms_dir or self.root / "no-rom-folder-set"
        return self.root / "roms"

    @property
    def data(self) -> Path:
        """CartShelf's data folder (labels/, cartphotos/, videos/, accounts.json)."""
        if self.data_dir is not None:
            return self.data_dir
        from cartshelf.profiles import card_data
        return card_data(self.root)          # system/cartshelf, or a card's system/retroshelf not moved yet

    def free_bytes(self) -> int:
        import shutil
        where = self.data if self.data.exists() else self.root
        try:
            return shutil.disk_usage(where).free
        except OSError:
            return 0

    def ports(self) -> list:
        """The PortMaster launcher scripts at the top of roms/ports, sorted by name."""
        try:
            return sorted((p for p in (self.roms / "ports").iterdir()
                           if p.is_file() and p.suffix.lower() == ".sh"),
                          key=lambda p: p.name.casefold())
        except OSError:
            return []

    def describe(self) -> str:
        if self.kind == "pc":
            return f"This PC's CartShelf ({self.data})"
        name = f"{self.label} " if self.label else ""
        return f"{name}({self.root})"


def pc_data() -> Path:
    env = os.environ.get("CARTSHELF_PC_DATA")          # tests
    if env:
        return Path(env)
    base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    new = base / "CartShelf"                       # CartShelf PC's folder (it moves it there itself at its first start: pc/data_move.py)
    return new if new.is_dir() or not (base / "RetroShelf").is_dir() else base / "RetroShelf"  # OLD-NAME: a CartShelf not started since


def pc_place() -> Card:
    """This PC's CartShelf, with its ROM folder found the way CartShelf PC finds it (pc.setup):
    config.json "roms_dir", else the PC profile's default folder if it exists, else the user's
    ES-DE / EmuDeck ROM folder (read-only, from es_settings.xml). roms_dir is None if none exists."""
    data = pc_data()
    roms = None
    try:
        raw = json.loads((data / "config.json").read_text(encoding="utf-8-sig"))
        if isinstance(raw.get("roms_dir"), str) and raw["roms_dir"].strip():
            roms = Path(raw["roms_dir"])
    except (OSError, ValueError, AttributeError):
        pass
    return Card(data, "This PC", kind="pc", roms_dir=roms or pc_default_roms(), data_dir=data)


def pc_default_roms() -> Path | None:
    """Where CartShelf PC looks when its settings name no ROM folder (the same order as pc.setup)."""
    try:
        default = _profile_default()
        if default.is_dir():
            return default
        roms = _esde_roms()
        return roms if roms is not None and roms.is_dir() else None
    except Exception:          # an odd ES-DE install: the user can still set the folder in CartShelf
        return None


def _profile_default() -> Path:
    from cartshelf.profiles import PROFILES
    return PROFILES["pc"].roms_dir


def _esde_install():
    """The user's ES-DE install (read-only), or None. CARTSHELF_NO_ESDE=1 (the tests) never looks."""
    if os.environ.get("CARTSHELF_NO_ESDE"):
        return None
    from cartshelf import pc
    return pc.esde_install()


def _esde_roms() -> Path | None:
    """The user's ES-DE / EmuDeck ROM folder, read-only (es_settings.xml's ROMDirectory)."""
    inst = _esde_install()
    if inst is None:
        return None
    from cartshelf.pc import esde
    return esde.folders(inst)[0]


def systems_for(card) -> tuple:
    """The ROM shelves the helper works on for a place: the handheld's list on a card; on the PC
    the PC build's ROM shelves (no Ports, plus PS2 ... Switch). Link shelves (Steam / Epic /
    Minecraft) aren't ROM shelves."""
    from cartshelf import systems
    use_esde_media(card)
    if getattr(card, "kind", "card") != "pc":
        return systems.SYSTEMS
    links = {s.id for s in systems.PC_SYSTEMS}
    return tuple(s for s in systems.for_build("pc") if s.id not in links)


def use_esde_media(card) -> None:
    """On the PC place, scans also see the user's ES-DE pictures, videos and gamelists, as
    CartShelf PC does (pc.setup; read-only), so the helper never downloads over art the user already
    has there. On a card they're switched off again (a card's games aren't ES-DE's)."""
    from cartshelf import library
    if getattr(card, "kind", "card") != "pc":
        library.EXTRA_MEDIA[:] = []
        library.EXTRA_GAMELISTS[:] = []
        return
    try:
        inst = _esde_install()
        if inst is None:
            library.EXTRA_MEDIA[:] = []
            library.EXTRA_GAMELISTS[:] = []
            return
        from cartshelf.pc import esde
        media = esde.folders(inst)[1]
        library.EXTRA_MEDIA[:] = [media] if media.is_dir() else []
        lists = inst.data / "gamelists"
        library.EXTRA_GAMELISTS[:] = [lists] if lists.is_dir() else []
    except Exception:          # an odd ES-DE install: scan without its media
        library.EXTRA_MEDIA[:] = []
        library.EXTRA_GAMELISTS[:] = []


def looks_like_card(root: Path) -> bool:
    try:
        return (root / "roms").is_dir() and (root / "system").is_dir()
    except OSError:
        return False


def _drive_label(root: str) -> str:
    if sys.platform != "win32":
        return ""
    import ctypes
    buf = ctypes.create_unicode_buffer(261)
    try:
        ok = ctypes.windll.kernel32.GetVolumeInformationW(root, buf, 261, None, None, None, None, 0)
    except Exception:
        return ""
    return buf.value if ok else ""


def drive_roots() -> list:
    """Drive letters that exist, skipping C: (never the card) and network / CD drives."""
    if sys.platform != "win32":
        return []
    import ctypes
    k32 = ctypes.windll.kernel32
    old = k32.SetErrorMode(1)           # no "insert a disk" pop-ups for empty card readers
    try:
        mask = k32.GetLogicalDrives()
        out = []
        for i, letter in enumerate(string.ascii_uppercase):
            if not mask >> i & 1 or letter in "AB":
                continue
            root = f"{letter}:\\"
            if os.path.normcase(root) == os.path.normcase(os.environ.get("SystemDrive", "C:") + "\\"):
                continue
            if k32.GetDriveTypeW(root) in (2, 3):     # removable or fixed (USB card readers vary)
                out.append(root)
        return out
    finally:
        k32.SetErrorMode(old)


def find_cards(roots=None) -> list:
    roots = drive_roots() if roots is None else roots
    return [Card(Path(r), _drive_label(str(r))) for r in roots if looks_like_card(Path(r))]
