"""START > Game Settings > RetroArch menu (owner 2026-12-18: "open retroarch to mess with settings"; first on the System page,
moved to Game Settings 2026-12-19 at the owner's request, its 9th row). RetroArch starts on its own menu with no game and no
core, with Knulli's config file, and CartShelf comes back when it quits. Handheld (Knulli) only.

What sticks (Batocera / Knulli, wiki.batocera.org/advanced_retroarch_settings): emulatorlauncher writes most RetroArch settings
(picture, shaders, hotkeys, inputs) into retroarchcustom.cfg again at every game start, so a change to those made here is undone by
the next game: CartShelf's Game Settings rows are the way to set them. Settings Knulli doesn't write keep. Knulli's Function-key
shortcuts come from its own helper, started with each game, not here: RetroArch is left through its Main Menu > Quit RetroArch.

Knulli's file says config_save_on_exit = "false" (SP 4, 2026-12-18: RetroArch said "Configuration save on exit is disabled"), so a
change made here was lost. This launch adds an --appendconfig that turns it on, so quitting saves into retroarchcustom.cfg; afterwards
that one line is put back as it was (`restore`), so games keep Knulli's behaviour."""
from __future__ import annotations

import logging
import re
import shutil
from pathlib import Path

log = logging.getLogger(__name__)

LABEL = "RetroArch menu"
SAVE_KEY = "config_save_on_exit"
APPEND = Path("/tmp/cartshelf-retroarch-menu.cfg")   # this launch only: save on exit
CONFIG = Path("/userdata/system/configs/retroarch/retroarchcustom.cfg")   # the file emulatorlauncher starts RetroArch with
HELP = ("Opens RetroArch's own settings, no game. Quitting RetroArch saves them. "
        "Knulli resets picture, shader and hotkey settings at every game: set those with the rows above.")


def program() -> str | None:
    """RetroArch's path on this device, or None (a PC, or a Knulli without it)."""
    return shutil.which("retroarch") or next((p for p in ("/usr/bin/retroarch",) if Path(p).is_file()), None)


def command(exe: str = "retroarch", config: Path = CONFIG, append: Path | None = APPEND) -> list:
    """RetroArch on its menu (--menu: no content, no core), with Knulli's config when there is one, saving it on quit."""
    cmd = [exe]
    if config.is_file():
        cmd += ["--config", str(config)]
    if config.is_file() and append is not None:
        try:
            append.write_text(f'{SAVE_KEY} = "true"\n', encoding="utf-8")
            cmd += ["--appendconfig", str(append)]
        except OSError as exc:
            log.warning("RetroArch menu: no save-on-quit file (%s)", exc)
    return cmd + ["--menu"]


_LINE = re.compile(r"^\s*" + SAVE_KEY + r"\s*=.*$", re.M)


def saved_line(config: Path = CONFIG) -> str | None:
    """The config_save_on_exit line as it is before RetroArch starts (None: the file has none, or no file)."""
    try:
        m = _LINE.search(config.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return None
    return m.group(0) if m else None


def restore(line: str | None, config: Path = CONFIG) -> None:
    """After RetroArch quit (and saved with config_save_on_exit = "true"): that one line back as it was, the rest of the file as
    RetroArch saved it. No line before = the line taken out again."""
    try:
        text = config.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return
    if line is None:
        new = "\n".join(x for x in text.split("\n") if not _LINE.match(x))
    elif _LINE.search(text):
        new = _LINE.sub(lambda _m: line, text, count=1)
    else:
        new = text + ("" if text.endswith("\n") or not text else "\n") + line + "\n"
    if new == text:
        return
    from .safe_fs import replace
    tmp = config.with_name(config.name + ".cartshelf-tmp")
    try:
        tmp.write_text(new, encoding="utf-8")
        replace(tmp, config)
    except OSError as exc:
        log.warning("RetroArch menu: %s not put back (%s)", SAVE_KEY, exc)
