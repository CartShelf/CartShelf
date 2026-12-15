"""Knulli's own update, from System Information's Knulli row (owner, 2026-12-01, pick "Check + update").

Nothing of our own: the row runs exactly what EmulationStation's Updates & Downloads runs on Knulli Scarab (read from the SP, research
2026-12-01):
  /usr/bin/knulli-update-check   asks updates.knulli.org (board, version, channel); prints the new version and exits 0 when there is
                                 one, exits 2 for "No updates available" or an error; writes only under /userdata/system/upgrade
  /usr/bin/knulli-upgrade stable downloads (a patch or the whole system), md5-checks it, writes /boot/boot/knulli.update (and, when the
                                 server lists them, boot partitions), and restarts the handheld itself
Only when the user presses A: A checks; on "Download update X?" A is the yes: it checks the gates, then starts it (owner, 2026-12-15),
with its progress ("Downloading 45%", "Patching 80%", ...) on one page. The gates: the charger connected (a power cut while it writes
the system card can leave the handheld unable to start), battery >= 50%, Wi-Fi, >= 3 GB free on the games card and 2.1 GB on the
system card, nothing else running (CartShelf's own jobs, an SP session's busy flag). /tmp/restart.please first, so the boot script
doesn't start EmulationStation while Knulli restarts the handheld. Its output is read for progress only: never logged (it prints URLs).
"""
from __future__ import annotations

import logging
import re
import shutil
import subprocess
import threading
from pathlib import Path

log = logging.getLogger(__name__)

CHECK = ["/usr/bin/knulli-update-check"]
UPGRADE = ["/usr/bin/knulli-upgrade", "stable"]
FLAG = Path("/tmp/restart.please")
PAUSE = Path("/var/run/battery-saver/cartshelf-knulli-update.pause")   # Knulli's sleep hook waits while it exists (knulli_saver)
BUSY_FLAGS = (Path("/tmp/sp_busy"), Path("/var/run/battery-saver/sp-operator.pause"))
USERDATA, BOOT = Path("/userdata"), Path("/boot")
MIN_BATTERY = 50
USERDATA_FREE = 3 * 2**30
BOOT_FREE = int(2.1 * 2**30)
CHECK_TIMEOUT = 90

_running = threading.Event()        # knulli-upgrade is running: no game starts meanwhile (App.launch)


def upgrading() -> bool:
    return _running.is_set()


def battery_level(power=None):
    from .knulli_saver import POWER
    root = Path(power or POWER)
    try:
        for d in sorted(root.iterdir()):
            if (d / "capacity").is_file() and (d / "type").read_text().strip() == "Battery":
                return int((d / "capacity").read_text().strip())
    except (OSError, ValueError):
        pass
    return None


def gates(app, power=None, userdata: Path = USERDATA, boot: Path = BOOT, flags=BUSY_FLAGS) -> str | None:
    """Why Knulli can't be updated now (the row's words), or None."""
    from . import handoff
    from .knulli_saver import on_charger
    if not on_charger(power):
        return "Connect the charger"
    level = battery_level(power)
    if level is None or level < MIN_BATTERY:
        return f"Charge to {MIN_BATTERY}% first"
    try:
        if app.device.ip_address() in ("", "not connected"):
            return "Turn Wi-Fi on"
    except Exception:  # noqa: BLE001
        return "Turn Wi-Fi on"
    for place, need, words in ((userdata, USERDATA_FREE, "Free 3 GB on the games card"), (boot, BOOT_FREE, "Not enough room for it")):
        try:
            if shutil.disk_usage(place).free < need:
                return words
        except OSError:
            return words
    job = handoff.busy(app)
    if job:
        return f"Wait: {job}"
    if any(f.exists() for f in flags):
        return "Wait: the handheld is busy"
    return None


PROGRESS = re.compile(r"(Downloading|Patching):\s*([\d.]+)%")


class Checker:
    """The Knulli row: the state and its words; the scripts run on threads."""

    def __init__(self, current: str, check=CHECK, upgrade=UPGRADE, flag: Path = FLAG, gate=gates, pause: Path = PAUSE):
        self.current = current
        self.check_cmd, self.upgrade_cmd, self.flag, self.gate = list(check), list(upgrade), Path(flag), gate
        self.pause = Path(pause)
        self.state, self.latest, self.why, self.error = "idle", "", "", ""
        self.phase, self.percent = "", 0.0
        self._thread = None

    @property
    def busy(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def press(self, app=None) -> None:
        log.info("Knulli row: A (%s)", self.state)
        if self.busy or self.state in ("updating", "restarting"):
            return
        if self.state in ("available", "blocked", "confirm"):     # "Download update X?" + A = yes (owner, 2026-12-15: no second ask)
            why = self.gate(app)
            if why:
                self.state, self.why = "blocked", why
                return
            self.state, self.phase, self.percent = "updating", "Starting", 0.0
            self._start(self._upgrade)
            if app is not None and hasattr(app, "open_submenu"):
                app.open_submenu(progress_page(self))
        else:
            self._start(self._check)

    def _start(self, work):
        self._thread = threading.Thread(target=work, name="knulli-update", daemon=True)
        self._thread.start()

    def _check(self):
        self.state = "checking"
        try:
            r = subprocess.run(self.check_cmd, capture_output=True, text=True, timeout=CHECK_TIMEOUT)
        except (OSError, subprocess.SubprocessError) as exc:
            log.info("Knulli update check didn't run (%s)", type(exc).__name__)
            self.state = "error"
            return
        lines = [ln.strip() for ln in (r.stdout or "").splitlines() if ln.strip()]
        if r.returncode == 0 and lines and not lines[-1].startswith("ERROR"):
            self.state, self.latest = "available", lines[-1][:40]
        elif r.returncode == 2 and any(ln.startswith("No updates available") for ln in lines):
            self.state = "up-to-date"
        else:
            self.state = "error"
        log.info("Knulli update check: %s%s", self.state, f" ({self.latest})" if self.state == "available" else "")

    def _pause(self, on: bool) -> None:
        """Knulli's sleep hook waits while a /var/run/battery-saver/*.pause exists: held only while knulli-upgrade runs."""
        try:
            if on:
                self.pause.parent.mkdir(parents=True, exist_ok=True)
                self.pause.write_text("Knulli is updating (CartShelf)\n")
            else:
                self.pause.unlink(missing_ok=True)
        except OSError as exc:
            log.warning("sleep pause %s: %s", "not made" if on else "not removed", exc)

    def _upgrade(self):
        _running.set()
        self._pause(True)          # a Knulli update mustn't sleep halfway (manager, 2026-12-01); nothing else keeps it awake
        last_error, rebooting = "", False
        try:
            self.flag.touch()
        except OSError as exc:
            log.warning("%s not written: %s", self.flag, exc)
        log.info("Knulli update: starting Knulli's own updater (%s)", self.latest)
        try:
            p = subprocess.Popen(self.upgrade_cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
            for line in p.stdout:
                line = line.strip()
                m = PROGRESS.search(line)
                if m:
                    self.phase, self.percent = m.group(1), min(100.0, float(m.group(2)))
                elif line.startswith(("Writing ", "Updating partition")):
                    self.phase, self.percent = "Writing", 0.0
                elif line.startswith("Updating firmware signature"):
                    self.phase, self.percent = "Finishing", 100.0
                elif line.startswith("Rebooting"):
                    rebooting = True
                elif line.startswith("ERROR"):
                    last_error = line.split(":", 1)[-1].split(" http")[0].strip()[:120]   # never a URL on screen or in the log
            code = p.wait()
        except (OSError, subprocess.SubprocessError) as exc:
            code, last_error = -1, type(exc).__name__
        finally:
            _running.clear()
            self._pause(False)
        if code == 0 and rebooting:
            self.state = "restarting"
            log.info("Knulli update: done, Knulli restarts the handheld")
            return
        try:
            self.flag.unlink(missing_ok=True)
        except OSError:
            pass
        self.state, self.error = "failed", last_error or f"exit {code}"
        log.warning("Knulli update failed: %s", self.error)

    def words(self) -> tuple:
        from . import update_words as uw
        v = self.latest
        if self.state == "checking":
            return uw.CHECKING, "Knulli's own check (knulli-update-check) is asking Knulli's update server."
        if self.state == "up-to-date":
            return uw.latest(self.current), "Knulli's update server has nothing newer for this handheld. A checks again."
        if self.state == "available":
            return uw.offer(v), ("Knulli's own update (some minutes). A checks the charger, battery and space, then starts it. "
                                 "Don't switch the handheld off: it restarts by itself at the end; games and CartShelf stay.")
        if self.state == "blocked":
            return self.why, f"Knulli {v} is ready to install once this is done; then A again."
        if self.state == "confirm":
            return "A again: update now", (f"Downloads and installs Knulli {v} (some minutes). Don't switch the handheld off: it "
                                           "restarts by itself when it is done.")
        if self.state == "updating":
            pct = f" {int(self.percent)}%" if self.phase in ("Downloading", "Patching") else ""
            return f"{self.phase}{pct}", "Don't switch the handheld off. It restarts by itself when Knulli is updated."
        if self.state == "restarting":
            return "Restarting...", "Knulli is updated: the handheld restarts now."
        if self.state == "failed":
            return "Update failed", f"{self.error}. Nothing changes until a restart; A checks again."
        if self.state == "error":
            return uw.CANT, "No answer from Knulli's update server. Wi-Fi on? A tries again."
        return uw.CHECK, "Asks Knulli's own update server, only when you press A. Nothing installs without asking."


def progress_page(checker: Checker):
    """One page while it runs: what is happening, and the progress on its one row (owner: "the progress on one screen")."""
    from .menus import LiveRow, Menu
    row = LiveRow(f"Knulli {checker.latest}", checker.words, lambda: None)
    return Menu("Updating Knulli", [row], paragraph=("Knulli is updating itself. Keep the charger connected and don't switch "
                                                     "the handheld off: it restarts by itself when the update is done.",))
