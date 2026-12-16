"""What closing the lid does (owner, 2026-12-16, from the Knulli settings survey): Sleep / Power off. (Screen off, Knulli's dispoff, was
dropped the same night, owner: it only turns the backlight off and suspends nothing, so the battery runs down; a dispoff already in
knulli.conf shows as Sleep and is set back to suspend when this row is made.)

It is Knulli's own setting, `system.lid` in knulli.conf (device.conf). Knulli's /usr/bin/lid-control reads it again at every close and
open (triggerhappy runs it on the hall sensor's keys), so a change works at the next close with nothing restarted. Its values: suspend
(Knulli's default, and ours: the gift SPs keep it), dispoff (screen off, back the moment it opens; sound muted only with system.batterysaver.mute=1 on SP 4's Knulli; the handheld
and a running game keep running, so the battery keeps going down), shutdown (`knulli-shutdown -s`), none (nothing; not offered here:
a closed handheld that stays fully on only drains the battery, and the screensaver can't see a closed lid). With an HDMI cable in,
Knulli only turns the screen off, whatever is chosen. Opening the lid never wakes it from Sleep on the RG SP (sp-lid-wake research,
2026-12-14): the power button does, so the row's words say so.

The row shows only on a handheld with a lid: Knulli's board capability file lists "lid": /boot/boot/knulli.board.capability (what knulli-board-capability reads on
Knulli scarab), else the older batocera.board.capability."""
from __future__ import annotations

from pathlib import Path

KEY = "system.lid"
DEFAULT = "suspend"
CHOICES = (("suspend", "Sleep"), ("shutdown", "Power off"))
CAPABILITIES = Path("/boot/boot/knulli.board.capability")         # Knulli scarab (SP 4, 2026-12-16: knulli-board-capability reads it)
OLD_CAPABILITIES = Path("/boot/boot/batocera.board.capability")    # older / upstream name, read when the first is missing
HELP = {
    "suspend": "Sleep: the power button wakes it, and a game carries on where it was.",
    "shutdown": "The handheld turns off. In a game, anything not saved is lost.",
}
LABEL = "Closing the lid"


def has_lid(capabilities: Path | None = None) -> bool:
    """Knulli's board capability file names "lid" (the RG SP: "hud bluetooth rumble adb analogstick pwrled lid wifi hdmi")."""
    for path in ((capabilities,) if capabilities else (CAPABILITIES, OLD_CAPABILITIES)):
        try:
            return "lid" in path.read_text(errors="replace").split()
        except OSError:
            continue
    return False


def value(conf) -> str:
    """The chosen action; an empty, unknown, "dispoff" or "none" value reads as Sleep (lid-control itself treats empty / unknown as suspend)."""
    v = (conf.get(KEY) or "").strip()
    return v if v in dict(CHOICES) else DEFAULT


def items(app, capabilities: Path | None = None) -> list:
    """Display & Sound's row, under Sleep after; nothing on a handheld without a lid (or a PC)."""
    if not has_lid(capabilities):
        return []
    from .menus import Item
    conf = app.device.conf
    if (conf.get(KEY) or "").strip() == "dispoff":       # Screen off is gone (owner, 2026-12-16): it behaves as it reads, Sleep
        conf.set(KEY, DEFAULT)

    def put(v):
        conf.set(KEY, v)
        row.help = HELP[v]
    row = Item(LABEL, "choice", options=list(CHOICES), get=lambda: value(conf), set=put, help=HELP[value(conf)])
    return [row]
