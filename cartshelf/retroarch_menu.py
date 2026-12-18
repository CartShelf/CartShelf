"""START > System > RetroArch menu (owner 2026-12-18: "open retroarch to mess with settings"; mock-up B picked: the System page,
no scrolling). RetroArch starts on its own menu with no game and no core, with Knulli's config file, and CartShelf comes back when it
quits. Handheld (Knulli) only.

What sticks (Batocera / Knulli, wiki.batocera.org/advanced_retroarch_settings): emulatorlauncher writes most RetroArch settings
(picture, shaders, hotkeys, inputs) into retroarchcustom.cfg again at every game start, so a change to those made here is undone by
the next game: CartShelf's Game Settings rows are the way to set them. Settings Knulli doesn't write keep. Knulli's Function-key
shortcuts come from its own helper, started with each game, not here: RetroArch is left through its Main Menu > Quit RetroArch."""
from __future__ import annotations

import shutil
from pathlib import Path

LABEL = "RetroArch menu"
CONFIG = Path("/userdata/system/configs/retroarch/retroarchcustom.cfg")   # the file emulatorlauncher starts RetroArch with
HELP = ("Opens RetroArch's own settings, no game. Leave with its Main Menu > Quit RetroArch. "
        "Knulli resets picture, shader and hotkey settings at every game: set those in Game Settings.")


def program() -> str | None:
    """RetroArch's path on this device, or None (a PC, or a Knulli without it)."""
    return shutil.which("retroarch") or next((p for p in ("/usr/bin/retroarch",) if Path(p).is_file()), None)


def command(exe: str = "retroarch", config: Path = CONFIG) -> list:
    """RetroArch on its menu (--menu: no content, no core), with Knulli's config when there is one."""
    cmd = [exe]
    if config.is_file():
        cmd += ["--config", str(config)]
    return cmd + ["--menu"]
