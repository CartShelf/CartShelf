"""RetroArch's network commands, only from the handheld itself (owner 2026-12-01: "Build the firewall fix").

RetroArch 1.22.2 listens for them on every interface (0.0.0.0:55355, UDP, no password, no address setting), so the in-game
menu's knulli.conf line (global.retroarch.network_cmd_enable) is only written while device/knulli/ra-firewall.sh confirms its
rule: UDP to 55355 dropped unless it comes in on lo. No rule, no line (setting.apply). The rule isn't stored: custom.sh adds it
at boot, CartShelf again at its start and before every game. Never raises; False = no rule (or it couldn't be checked).
"""
from __future__ import annotations

import logging
import subprocess
from pathlib import Path

log = logging.getLogger(__name__)

SCRIPT = Path(__file__).resolve().parent.parent.parent / "device" / "knulli" / "ra-firewall.sh"
TIMEOUT = 5.0


def ensure(script: Path | None = None, run=subprocess.run) -> bool:
    """The rule is there (added when it wasn't)."""
    path = Path(script or SCRIPT)
    if not path.is_file():
        log.warning("firewall: %s missing", path.name)
        return False
    try:
        done = run(["/bin/sh", str(path), "ensure"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, timeout=TIMEOUT)
    except (OSError, subprocess.SubprocessError) as exc:
        log.warning("firewall: not checked (%s)", exc)
        return False
    if done.returncode != 0:
        log.warning("firewall: no rule for RetroArch's commands (exit %s): they stay off", done.returncode)
    return done.returncode == 0
