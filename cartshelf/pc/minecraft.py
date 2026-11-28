"""Minecraft: one shelf item that opens the Minecraft Launcher (PC/Lite split step 7, 2026-11-22).

Found in this order (checked on the owner's PC):
1. the Microsoft Store / Xbox app package Microsoft.4297127D64EC6 (Minecraft Launcher): its
   registered package folder name in HKCU\\Software\\Classes\\Local Settings\\Software\\Microsoft\\
   Windows\\CurrentVersion\\AppModel\\Repository\\Packages; opened as
   shell:AppsFolder\\Microsoft.4297127D64EC6_8wekyb3d8bbwe!Minecraft (app id "Minecraft", read
   from the package manifest, = what the Start menu uses);
2. the Xbox app's games folder: C:\\XboxGames\\Minecraft Launcher\\Content\\Minecraft.exe;
3. the old installer's MinecraftLauncher.exe in Program Files (x86).
Mac: /Applications/Minecraft.app. Linux: later (minecraft-launcher / Flatpak).
No picture: our own printed label on the Deck-style shell.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from ..library import LinkGame
from ..systems import PC_SYSTEMS

SYSTEM = next(s for s in PC_SYSTEMS if s.id == "minecraft")
PACKAGE = "Microsoft.4297127D64EC6"
FAMILY = PACKAGE + "_8wekyb3d8bbwe"
AUMID = f"shell:AppsFolder\\{FAMILY}!Minecraft"
REPO = r"Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel\Repository\Packages"


def _store_package() -> bool:
    try:
        import winreg
    except ImportError:
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REPO) as k:
            i = 0
            while True:
                try:
                    if winreg.EnumKey(k, i).startswith(PACKAGE + "_"):
                        return True
                except OSError:
                    return False
                i += 1
    except OSError:
        return False


def exe_candidates() -> list:
    pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    return [Path(r"C:\XboxGames\Minecraft Launcher\Content\Minecraft.exe"),
            Path(pf86) / "Minecraft Launcher" / "MinecraftLauncher.exe",
            Path(pf86) / "Minecraft" / "MinecraftLauncher.exe"]


def find(platform: str | None = None, store=None, exists=None) -> str | None:
    """What to open for Minecraft on this computer, or None."""
    platform = platform or sys.platform
    exists = exists or (lambda p: Path(p).is_file())
    if platform.startswith("win"):
        if (store or _store_package)():
            return AUMID
        for exe in exe_candidates():
            if exists(exe):
                return str(exe)
        return None
    if platform == "darwin":
        app = Path("/Applications/Minecraft.app")
        return str(app) if Path(app).is_dir() else None
    return None


def games(**kw) -> dict:
    """library.scan source: {"minecraft": [one LinkGame]} or {}."""
    target = find(**kw)
    if not target:
        return {}
    return {"minecraft": [LinkGame(SYSTEM, Path(target), "Minecraft", None, "minecraft:launcher",
                                   "label", (), uri=target)]}
