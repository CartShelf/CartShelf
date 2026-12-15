"""SSH and SD-card status for the bottom line (owner, 2026-11-22: "can we show a SSH status bar on the
SP when SSH is connected all the time? I want to know when I am safe to reboot on the sp without
hurting the SD card like yesterday").

A background thread looks once a second (a few small /proc reads, never on the drawing thread):

- `ssh`: how many SSH connections are open: ESTABLISHED TCP connections whose local port is an
  SSH port (/proc/net/tcp and tcp6; Knulli's ssh service listens on 22, the fallback on 2222).
- `busy`: the SD cards are being written, so powering off now could damage them. True while
  any card's written-sectors counter moved or writes are in flight (/proc/diskstats, every
  mmcblkN disk), while the kernel still holds unwritten data (/proc/meminfo Dirty + Writeback
  over DIRTY_KB), or while a session's /tmp/sp_busy flag exists; then for HOLD s after the last
  sign of writing.

Device only (App starts it when on_device()); the renderer reads `latest`.
"""
from __future__ import annotations

import re
import threading
import time
from pathlib import Path

SSH_PORTS = (22, 2222)
HOLD = 5.0          # still "busy" this long after the last write
DIRTY_KB = 256      # unwritten data the kernel may keep without it counting as busy
ESTABLISHED = "01"
_DISK = re.compile(r"^mmcblk\d+$")


def ssh_connections(paths=(Path("/proc/net/tcp"), Path("/proc/net/tcp6")), ports=SSH_PORTS) -> int:
    hex_ports = {f"{p:04X}" for p in ports}
    n = 0
    for path in paths:
        try:
            lines = path.read_text().splitlines()[1:]
        except OSError:
            continue
        for line in lines:
            parts = line.split()
            if len(parts) > 3 and parts[3] == ESTABLISHED and parts[1].rsplit(":", 1)[-1] in hex_ports:
                n += 1
    return n


def disk_writes(path=Path("/proc/diskstats")) -> tuple:
    """(sectors written, writes in flight) summed over the SD cards (whole mmcblkN disks)."""
    written = flight = 0
    try:
        lines = path.read_text().splitlines()
    except OSError:
        return (0, 0)
    for line in lines:
        f = line.split()
        if len(f) > 11 and _DISK.match(f[2]):
            try:
                written += int(f[9])
                flight += int(f[11])
            except ValueError:
                pass
    return (written, flight)


def unwritten_kb(path=Path("/proc/meminfo")) -> int:
    total = 0
    try:
        for line in path.read_text().splitlines():
            if line.startswith(("Dirty:", "Writeback:")):
                total += int(line.split()[1])
    except (OSError, ValueError, IndexError):
        return 0
    return total


class Status:
    """latest = {"ssh": int, "busy": bool, "why": str} (why: "writing", "unsaved", "flag" or "")."""

    def __init__(self, interval: float = 1.0, ssh=ssh_connections, disks=disk_writes,
                 unwritten=unwritten_kb, flag: Path = Path("/tmp/sp_busy"), clock=time.monotonic):
        self.interval = interval
        self.ssh, self.disks, self.unwritten, self.flag, self.clock = ssh, disks, unwritten, flag, clock
        self.latest = {"ssh": 0, "busy": False, "why": ""}
        self._last = None          # previous disk counters
        self._busy_until = 0.0
        self._why = ""
        self._stop = False
        self.thread = None

    def start(self) -> "Status":
        if self.thread is None:
            self.thread = threading.Thread(target=self._run, name="remote-status", daemon=True)
            self.thread.start()
        return self

    def stop(self) -> None:
        self._stop = True

    def check(self) -> dict:
        now = self.clock()
        written, flight = self.disks()
        why = ""
        if self._last is not None and (written != self._last or flight > 0):
            why = "writing"
        elif self.unwritten() > DIRTY_KB:
            why = "unsaved"
        elif self.flag.exists():
            why = "flag"
        self._last = written
        if why:
            self._busy_until = now + HOLD
            self._why = why
        busy = now < self._busy_until
        self.latest = {"ssh": self.ssh(), "busy": busy, "why": self._why if busy else ""}
        return self.latest

    def _run(self) -> None:
        while not self._stop:
            try:
                self.check()
            except Exception:   # never let a /proc oddity end the thread
                pass
            time.sleep(self.interval)
