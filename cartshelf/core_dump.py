"""Crash records on the handheld: a native crash (a segfault inside SDL / pygame / a driver) leaves a core dump and the kernel log,
so it can be read down to the C function.

Why (SP 1, 2026-12-21 02:28:49 and 09:31:22): CartShelf exited 139 inside pygame.event.peek() (SDL's event pump) the second the lid
opened / the power key woke it, after a suspend. fault.log (main.py _fault_log) has only the Python stacks; no core was written
(soft core limit 0, core_pattern /userdata/system/logs/core.%e) and the kernel log was gone after the hard reset. The same crash
did not happen on SP 6 in any repro, so the record has to come from the SP it happens on: on by default on every handheld
(owner 2026-12-21: "Why can't all SPs have a detailed crash log?").

- enable(): the soft core limit goes up to the cap (CAP_MB; never above the hard limit), only when the core folder has MIN_FREE_MB +
  the cap free (a core must never fill the card). A larger core is cut at the cap; its first part (every thread's registers)
  still names the crashing function. The file `core_dumps` in the data folder: "off" (or 0) turns it off, a number sets the cap
  in MB. Programs CartShelf starts itself inherit the limit (games handed over run from the start script, which keeps 0).
- use_helper(): where the kernel can't write a core itself (Knulli: /userdata is exFAT through FUSE: SP 6 12-21, core.python3 0 bytes
  even for a plain test crash), core_pattern becomes a pipe to device/knulli/core-save.sh, a normal program that writes the core
  (CartShelf's or a game's) as a plain ELF file <data>/cores/core.<program>, one at a time, cut at the cap and only with room (same
  rules). core_files() says where core files are either way (gamelog.py, crash_report.py). The old pattern is kept in core_pattern.orig and put back if core_dumps says off.
- tidy(): only the newest core is kept; older ones (core.<program>* in the core folder) are deleted at each start.
- after_crash(): CartShelf's start after a crash (fault.log's last run ended in "Fatal Python error") saves the kernel log's end
  to crash-dmesg.txt (the newest only), before a hard reset can lose it.
Nothing here ever raises.
"""
from __future__ import annotations

import os

FLAG = "core_dumps"
CAP_MB = 256
MIN_FREE_MB = 2048
PATTERN = "/proc/sys/kernel/core_pattern"
DMESG_FILE = "crash-dmesg.txt"
HELPER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "device", "knulli", "core-save.sh")
ORIG = "core_pattern.orig"
MOUNTS = "/proc/mounts"
CORENAME_MAX = 127      # the kernel's core_pattern length limit (128 with its end)
DMESG_LINES = 400


def _setting(data_dir) -> int | None:
    """The cap in MB, or None = off (the data folder's core_dumps file says "off" / "0")."""
    try:
        with open(os.path.join(str(data_dir), FLAG), encoding="utf-8", errors="replace") as f:
            text = f.read(64).strip().lower()
    except OSError:
        return CAP_MB
    if text in ("off", "no", "false", "0"):
        return None
    try:
        mb = int(text) if text else CAP_MB
    except ValueError:
        mb = CAP_MB
    return max(16, min(mb, 4096))


def _pattern(pattern_file: str) -> str:
    try:
        with open(pattern_file, encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return "core"


def _core_dir(pattern: str) -> str | None:
    """The folder cores go to, or None when the kernel pipes them to a program (no folder to check)."""
    if pattern.startswith("|"):
        return None
    folder = os.path.dirname(pattern)
    return folder if folder else os.getcwd()


def enable(data_dir, pattern_file: str = PATTERN, resource_mod=None, statvfs=None) -> str:
    """Raise the soft core limit (unless turned off or the card is low). Returns one line for the log."""
    try:
        cap = _setting(data_dir)
        if cap is None:
            return "core dumps: off (core_dumps file)"
        if resource_mod is None:
            import resource as resource_mod
        folder = _core_dir(_pattern(pattern_file))
        if folder is not None:
            st = (statvfs or os.statvfs)(folder)
            free_mb = st.f_bavail * st.f_frsize // (1024 * 1024)
            if free_mb < MIN_FREE_MB + cap:
                return f"core dumps: not turned on, only {free_mb} MB free in {folder}"
        _soft, hard = resource_mod.getrlimit(resource_mod.RLIMIT_CORE)
        want = cap * 1024 * 1024
        if hard != resource_mod.RLIM_INFINITY:
            want = min(want, hard)
        resource_mod.setrlimit(resource_mod.RLIMIT_CORE, (want, hard))
        return f"core dumps: on, up to {want // (1024 * 1024)} MB in {folder or 'the core_pattern program'}"
    except Exception as exc:  # noqa: BLE001 - never stops a start
        return f"core dumps: not turned on ({exc})"


def _fstype(folder: str, mounts: str = MOUNTS) -> str:
    """The filesystem type of the mount `folder` is on ("" when unknown)."""
    best, kind = "", ""
    try:
        with open(mounts, encoding="utf-8", errors="replace") as f:
            for line in f:
                parts = line.split()
                if len(parts) < 3:
                    continue
                point = parts[1].replace("\\040", " ")
                inside = folder == point or folder.startswith(point.rstrip("/") + "/")
                if inside and len(point) >= len(best):
                    best, kind = point, parts[2]
    except OSError:
        return ""
    return kind


def helper_pattern(data_dir, helper: str = HELPER) -> str:
    return f"|/bin/sh {helper} %p %e {data_dir}"


def use_helper(data_dir, pattern_file: str = PATTERN, mounts: str = MOUNTS, helper: str = HELPER) -> str | None:
    """Point core_pattern at core-save.sh when the kernel can't write cores where it would (a FUSE folder), or put the old pattern
    back when core_dumps says off. Returns a line for the log, None when nothing was to do."""
    try:
        data_dir = str(data_dir)
        current = _pattern(pattern_file)
        ours = current.startswith("|/bin/sh ") and current.split()[1:2] == [helper] or "core-save.sh" in current
        if _setting(data_dir) is None:
            if not ours:
                return None
            try:
                with open(os.path.join(data_dir, ORIG), encoding="utf-8") as f:
                    old = f.read().strip()
            except OSError:
                old = "core"
            with open(pattern_file, "w", encoding="utf-8") as f:
                f.write(old + "\n")
            return f"core dumps: off, core_pattern put back to {old}"
        want = helper_pattern(data_dir, helper)
        if current == want:
            return None
        if not ours:
            if current.startswith("|"):
                return None                     # someone else's helper (systemd-coredump, apport): theirs to keep
            folder = _core_dir(current)
            if not _fstype(folder, mounts).startswith("fuse"):
                return None                     # the kernel writes there itself
        if not os.path.isfile(helper) or len(want) > CORENAME_MAX:
            return f"core dumps: the kernel can't write into {_core_dir(current)} and the helper can't be used"
        if not ours:
            with open(os.path.join(data_dir, ORIG), "w", encoding="utf-8") as f:
                f.write(current + "\n")
        with open(pattern_file, "w", encoding="utf-8") as f:
            f.write(want + "\n")
        return f"core dumps: through core-save.sh into {data_dir} (the kernel can't write onto {_core_dir(current)})"
    except Exception as exc:  # noqa: BLE001 - never stops a start (not root: /proc/sys is read-only)
        return f"core dumps: helper not set ({exc})"


def core_files(pattern_file: str = PATTERN):
    """(folder, name prefix) of the core files, or None when there is no file to find: a plain absolute pattern with a % and a
    "core."-style prefix, or core-save.sh's <data>/cores/core.<program>. Relative, loose or someone else's piped patterns: None."""
    pattern = _pattern(pattern_file)
    if pattern.startswith("|"):
        words = pattern[1:].split()
        if len(words) >= 5 and os.path.basename(words[1]) == "core-save.sh":
            return os.path.join(words[-1], "cores"), "core."
        return None
    folder = _core_dir(pattern)
    prefix = os.path.basename(pattern).split("%", 1)[0]
    if folder is None or not os.path.isabs(pattern) or "%" not in pattern or len(prefix) < 5 or not prefix.endswith("."):
        return None                                    # relative ("core" in whatever folder) or too loose: never guess
    return folder, prefix


def tidy(pattern_file: str = PATTERN) -> str | None:
    """Delete all but the newest core file. Returns a line for the log when something was kept or deleted, else None."""
    try:
        where = core_files(pattern_file)
        if where is None:
            return None
        folder, prefix = where
        if not os.path.isdir(folder):
            return None
        cores = []
        for name in os.listdir(folder):
            path = os.path.join(folder, name)
            if name.startswith(prefix) and not name.endswith(".part") and os.path.isfile(path) and not os.path.islink(path):
                cores.append((os.path.getmtime(path), path))
        if not cores:
            return None
        cores.sort()
        newest = cores[-1][1]
        gone = 0
        for _t, path in cores[:-1]:
            try:
                os.remove(path)
                gone += 1
            except OSError:
                pass
        size = os.path.getsize(newest) // (1024 * 1024)
        return f"core dumps: newest kept {newest} ({size} MB)" + (f", {gone} older deleted" if gone else "")
    except Exception as exc:  # noqa: BLE001
        return f"core dumps: not tidied ({exc})"


def last_run_crashed(fault_log) -> bool:
    """fault.log's last run (after its last "--- CartShelf started" line) ended in a fatal error."""
    try:
        with open(fault_log, "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - 64 * 1024))
            tail = f.read().decode("utf-8", "replace")
    except OSError:
        return False
    last = tail.rfind("--- CartShelf started")
    return "Fatal Python error" in (tail[last:] if last >= 0 else tail)


def after_crash(data_dir, run=None) -> str:
    """Save the kernel log's last DMESG_LINES lines to crash-dmesg.txt (the newest crash only). Returns a line for the log."""
    try:
        if run is None:
            import subprocess
            run = subprocess.run
        out = run(["dmesg", "-T"], capture_output=True, timeout=3).stdout
        if isinstance(out, bytes):
            out = out.decode("utf-8", "replace")
        lines = out.splitlines()[-DMESG_LINES:]
        path = os.path.join(str(data_dir), DMESG_FILE)
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        return f"after a crash: kernel log saved to {path} ({len(lines)} lines)"
    except Exception as exc:  # noqa: BLE001
        return f"after a crash: kernel log not saved ({exc})"
