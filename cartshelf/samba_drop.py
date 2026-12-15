"""The drop folder as a share of its own (owner, 2026-12-15, option A): \\\\<IP>\\Drop games here beside Knulli's "share", so a
friend opens it straight from the network list. Arrives with a normal CartShelf update; nothing to set up on the device.

How: Knulli's smb.conf is left as it is (/etc is a tmpfs overlay on the SP: an edit there would be gone at the next start). CartShelf writes <data>/smb.conf = "include" of Knulli's file (every setting and
share as before) + a [Drop games here] section with the same log-in settings as Knulli's [share] and the folder's path.
When Samba runs with Knulli's file (File sharing just turned on, or the device started with it on), smbd is restarted with
ours (`smbd -D -s <data>/smb.conf`); Knulli's own stop (knulli-services stop samba) still ends it. Done again at every
CartShelf start, so it survives restarts and Knulli updates. If ours doesn't start, Knulli's is started again, so File
sharing never breaks; the drop folder then is \\\\<IP>\\share\\Drop games here (samba_switch.drop_address says which).
"""
from __future__ import annotations

import logging
import os
import re
import shutil
import signal
import subprocess
import time
from pathlib import Path

from . import safe_fs

log = logging.getLogger(__name__)

SHARE = "Drop games here"
KNULLI_CONF = "/etc/samba/smb.conf"
OURS = "smb.conf"
SKIP_KEYS = {"path", "comment"}
_state = {"ready": None, "conf": ""}


def conf_path(data_dir) -> Path:
    return Path(data_dir) / OURS


def section(text: str, name: str) -> list:
    """(key, value) lines of one [name] section of an smb.conf."""
    out, inside = [], False
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line[0] in "#;":
            continue
        m = re.match(r"^\[(.+)\]$", line)
        if m:
            inside = m.group(1).strip().lower() == name.lower()
            continue
        if inside and "=" in line:
            k, v = line.split("=", 1)
            out.append((k.strip(), v.strip()))
    return out


def build(knulli_text: str, knulli_path: str, folder) -> str:
    keys = [(k, v) for k, v in section(knulli_text, "share") if k.lower() not in SKIP_KEYS]
    if not keys:
        keys = [("writeable", "yes"), ("browseable", "yes"), ("guest ok", "no")]
    lines = ["# Written by CartShelf (samba_drop.py) at every start: Knulli's own settings, then the drop folder.",
             f"include = {knulli_path}", "", f"[{SHARE}]", f"   comment = Drop games here: CartShelf sorts them",
             f"   path = {folder}"] + [f"   {k} = {v}" for k, v in keys]
    return "\n".join(lines) + "\n"


def smbd_pids() -> list:
    out = []
    for pid in os.listdir("/proc") if os.path.isdir("/proc") else ():
        if not pid.isdigit():
            continue
        try:
            with open(f"/proc/{pid}/comm") as f:
                if f.read().strip() == "smbd":
                    out.append(int(pid))
        except OSError:
            pass
    return out


def cmdline(pid: int) -> list:
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            return [a.decode("utf-8", "replace") for a in f.read().split(b"\0") if a]
    except OSError:
        return []


def config_of(args: list) -> str:
    """The --configfile=FILE / -s FILE an smbd was started with ("" = none)."""
    for i, a in enumerate(args):
        if a.startswith("--configfile="):
            return a.split("=", 1)[1]
        if a in ("-s", "--configfile") and i + 1 < len(args):
            return args[i + 1]
        if a.startswith("-s") and len(a) > 2:
            return a[2:]
    return ""


def running_with(conf: str) -> bool:
    """Any smbd started with our file (-s FILE / --configfile=FILE)."""
    return any(config_of(cmdline(pid)) == conf for pid in smbd_pids())


def worked_before(data_dir) -> bool:
    """It came up last time (a mark beside our file): the address to tell before File sharing is on."""
    return (conf_path(data_dir).with_name(OURS + ".ok")).exists()


def _mark(ok: bool) -> None:
    if not _state["conf"]:
        return
    mark = Path(_state["conf"] + ".ok")
    try:
        if ok:
            mark.write_text("ok\n", "utf-8")
        elif mark.exists():
            mark.unlink()                              # (our own mark file, nothing of the user's)
    except OSError:
        pass


def ready() -> bool:
    """The share of its own is up (checked at most every few seconds; the menus ask while they are drawn)."""
    got = _state["ready"]
    if got is not None and time.monotonic() - got[1] < 5:
        return got[0]
    ok = bool(_state["conf"]) and running_with(_state["conf"])
    _state["ready"] = (ok, time.monotonic())
    return ok


def _stop_all(wait: float = 6.0) -> bool:
    for pid in smbd_pids():
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
    end = time.monotonic() + wait
    while time.monotonic() < end:
        if not smbd_pids():
            return True
        time.sleep(0.2)
    return not smbd_pids()


def conf_ok(conf: str) -> bool:
    """testparm loads it. Its exit code alone isn't the answer: on Knulli (2026-12-15) it is 1 even for Knulli's own
    smb.conf (a warning about "unix password sync" and /usr/bin/passwd), so "Loaded services file OK." counts."""
    test = shutil.which("testparm")
    if not test:
        return True
    try:
        got = subprocess.run([test, "-s", conf], capture_output=True, timeout=20, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return True
    return got.returncode == 0 or b"Loaded services file OK" in got.stdout + got.stderr


def apply(data_dir, folder, knulli_conf: str = KNULLI_CONF) -> bool:
    """On a thread. Samba running with Knulli's file -> restarted with ours. True = the share of its own is up."""
    conf = str(conf_path(data_dir))
    _state["conf"], _state["ready"] = conf, None
    pids = smbd_pids()
    if not pids:
        return False                                   # File sharing is off: nothing to do (it asks us when it starts)
    if knulli_conf == KNULLI_CONF:                     # the file Knulli's service started it with (smb-secure.conf when
        used = config_of(cmdline(pids[0]))             # system.security.enabled=1; read 2026-12-15)
        if used and used != conf:
            knulli_conf = used
    try:
        text = build(Path(knulli_conf).read_text("utf-8", "replace"), knulli_conf, folder)
        Path(folder).mkdir(exist_ok=True)
        p = Path(conf)
        if not p.exists() or p.read_text("utf-8", "replace") != text:
            tmp = p.with_name(OURS + ".new")
            tmp.write_text(text, "utf-8")
            safe_fs.replace(tmp, p)
    except OSError as exc:
        log.warning("drop share: %s", exc)
        return False
    if running_with(conf):
        _mark(True)
        return True
    if not conf_ok(conf):
        log.warning("drop share: testparm refused %s", conf)
        return False
    exe = next((a for a in (cmdline(pids[0])[:1] or []) if a.startswith("/")), None) or shutil.which("smbd") or "/usr/sbin/smbd"
    log.info("drop share: restarting %s with %s", exe, conf)
    _stop_all()
    try:
        subprocess.run([exe, "-D", "-s", conf], timeout=20, stdin=subprocess.DEVNULL, capture_output=True)
    except (OSError, subprocess.TimeoutExpired) as exc:
        log.warning("drop share: %s", exc)
    for _ in range(25):
        if running_with(conf):
            _state["ready"] = (True, time.monotonic())
            _mark(True)
            return True
        time.sleep(0.2)
    _mark(False)
    log.warning("drop share: smbd didn't start with ours; Knulli's again")
    from .samba_switch import COMMAND, NAME            # File sharing must never break: Knulli's own start
    try:
        subprocess.run([COMMAND, "start", NAME], timeout=25, stdin=subprocess.DEVNULL, capture_output=True)
    except (OSError, subprocess.TimeoutExpired):
        pass
    return False
