"""The handheld's name on Wi-Fi (owner's pick, Knulli settings survey item 4, 2026-12-16): Knulli's system.hostname, so File sharing
reads \\\\<NAME>\\share and two handhelds on one Wi-Fi tell themselves apart (every Knulli is called KNULLI out of the box).

Where: no new row (Controls & Wi-Fi has 7). The Network row (network and IP address) also shows the name, "SP-1 on Home (192.168.1.60)",
and A on it types a new name on the on-screen keyboard. The File sharing question says the name too (samba_switch.lines).

Knulli (knulli-cfw/distribution, read 2026-12-16): S20connman and S26system set the hostname from system.hostname at every start
(empty = Knulli's own name; S26system also writes /etc/hosts' 127.0.1.1 line); S65values4boot copies the key to the boot partition.
Samba's nmbd and wsdd take the name when they start (smb.conf has no netbios name). So a new name is: the key in knulli.conf, the
hostname and /etc/hosts at once (as S26system does), and File sharing restarted when it is on (Knulli's stop / start, then the drop
share again, as samba_switch.turn).

A name: 1 to 15 letters, numbers and - (15 = Windows' network-name limit), not starting or ending with -, not only numbers.
Spaces become -. Empty = Knulli's own name again (after a restart).
"""
from __future__ import annotations

import logging
import re
from pathlib import Path

log = logging.getLogger(__name__)
KEY = "system.hostname"
MAX = 15
HOSTNAME = Path("/proc/sys/kernel/hostname")
HOSTS = Path("/etc/hosts")
DEFAULT = "KNULLI"
TITLE = "Device name (letters, numbers, -)"
RULE = f"Use letters, numbers and - (up to {MAX}), not only numbers"
_OK = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?")


def clean(typed: str) -> tuple:
    """(name, problem): the name to save ("" = Knulli's own) and "" when it is fine, else what is wrong with it."""
    name = re.sub(r"\s+", "-", (typed or "").strip())
    if not name:
        return "", ""
    if len(name) > MAX:
        return name, f"Too long: up to {MAX} letters"
    if not _OK.fullmatch(name) or name.isdigit():
        return name, RULE
    return name, ""


def current(app) -> str:
    """The name now: the device's own hostname on the handheld, else the saved one (a PC run), else Knulli's."""
    if app.device.live:
        try:
            now = HOSTNAME.read_text(encoding="utf-8").strip()
            if now:
                return now
        except OSError:
            pass
    return app.device.conf.get(KEY) or DEFAULT


def address(app, share: str = "share") -> str:
    return f"\\\\{current(app)}\\{share}"


def _hosts(name: str) -> None:
    """/etc/hosts as S26system writes it at start-up (localhost + 127.0.1.1 <name>); other lines kept."""
    try:
        lines = HOSTS.read_text(encoding="utf-8").splitlines()
    except OSError:
        lines = ["127.0.0.1\tlocalhost"]
    lines = [ln for ln in lines if not ln.startswith("127.0.1.1")] + [f"127.0.1.1\t{name}"]
    try:
        HOSTS.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except OSError as exc:
        log.warning("/etc/hosts: %s", exc)


def apply(app, name: str) -> bool:
    """On a thread. Save the name (or remove it), use it at once, restart File sharing if it is on. True = saved."""
    from . import samba_switch as sw
    dev = app.device
    if not dev.conf.set(KEY, name):
        return False
    if not name or not dev.live:
        return True                                   # Knulli's own name: back at the next start
    dev.run("hostname", name)
    _hosts(name)
    if sw.here(app) and sw.running(app):              # nmbd / wsdd say the name they started with: start them again
        before = sw.services(app)
        try:
            dev.run(sw.COMMAND, "stop", sw.NAME, timeout=sw.WAIT)
            dev.run(sw.COMMAND, "start", sw.NAME, timeout=sw.WAIT)
            if sw.running(app):
                from . import drop_sort, samba_drop
                samba_drop.apply(app.cfg.data_dir, drop_sort.folder_for(app.cfg))
        finally:
            sw._keep(app, before)
    return True


def rename(app, typed: str) -> None:
    """The keyboard's OK: check it, then save and use it on a thread."""
    name, problem = clean(typed)
    if problem:
        if app.menu is not None:
            app.menu.load()                           # the row shows the name it still has
        app.notify(f"{problem}. The name stays {current(app)}.", 6)
        return
    if name == app.device.conf.get(KEY) and (not name or name == current(app)):
        return

    def done(ok):
        if app.menu is not None:
            app.menu.load()
        if not ok:
            app.notify("The name couldn't be saved", 6)
        elif not name:
            app.notify("Knulli's own name again after a restart", 6)
        else:
            app.notify(f"This device is {name} on Wi-Fi: {address(app)}", 6)
    app.background("Renaming...", lambda: apply(app, name), done)


FOLLOW = 2.0                    # s between looks at the connection while the Network row is on the screen


def row(app, network_line):
    """The Network row: "<name> on <network> (<IP>)", or "<name>: Not connected"; A types a new name. While its page is open it follows the
    connection (`follow`)."""
    from .menus import NOT_CONNECTED, Item

    class NameRow(Item):
        net = ""
        state = None
        looked = 0.0

        def load(self):
            super().load()
            self.state = app.device.network_state() if app.device.live else None
            self.net = network_line()

        def shown(self):
            return f"{self.value}: {self.net}" if self.net == NOT_CONNECTED else f"{self.value} on {self.net}"

        def follow(self, now) -> bool:
            """True: the connection came or went, and the row says so now. Every FOLLOW s; a few small files, the rest only on a change."""
            if not app.device.live or now - self.looked < FOLLOW:
                return False
            self.looked = now
            # (no address yet although there is a way out, or the other way round: asked again too)
            if app.device.network_state() == self.state and (self.state[0] == (self.net != NOT_CONNECTED)):
                return False
            was = self.shown()
            self.load()
            return self.shown() != was

    item = NameRow("Network", "text", get=lambda: current(app), set=lambda v: rename(app, v),
                   help="A: rename this device (how it shows on Wi-Fi and in File sharing).")
    item.title = TITLE
    return item
