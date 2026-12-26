"""Mixed WPA2/WPA3 Wi-Fi on the handheld: join it as plain WPA2 (owner, 2026-12-25).

Knulli says it can't join WPA2+WPA3 networks on Anbernic devices (knulli.org/configure/networking). From the sources (connman 1.42,
wpa_supplicant 2.9): when a network announces both, connman asks for "SAE WPA-PSK" and protected management frames, and has no
setting for either. The RG SP's Wi-Fi driver can do neither (iw phy: no SAE, no CMAC). Such a network also takes a
plain WPA2 device, which is all Knulli's own experimental service (wireless_hybrid_fix) asks for, but that one switches connman off.

Here connman stays. It learns that a network speaks WPA3 from one word, "sae", in the list wpa_supplicant gives it. A copy of connmand
that looks for another word sees only the WPA2 half, and joins as on any WPA2 network. The copy is made in memory from the device's own
connmand and laid over it (mount --bind): nothing on the system card changes, and a restart takes it away. device/knulli/wifi-wake.sh asks
for it again at power-on (`python3 -m cartshelf.wifi_wpa2 boot CONF`) when the chosen network needs it.

It is only used for networks that were seen to announce both, noted in knulli.conf as
  cartshelf.wifi.wpa2             the names (hex, spaces between) of the networks joined this way
"""
from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

log = logging.getLogger(__name__)

KEY = "cartshelf.wifi.wpa2"
CONNMAND = Path("/usr/sbin/connmand")
COPY = Path("/var/run/cartshelf-connmand")
MOUNTS = Path("/proc/mounts")
WORD, OTHER = b"\0sae\0", b"\0x-e\0"               # the same length: nothing in the program moves


# -- which networks ------------------------------------------------------------------------------------------------------------
def names(conf) -> list:
    return conf.get(KEY).split()


def hex_name(ssid: str) -> str:
    return ssid.encode("utf-8").hex()


def noted(conf, ssid: str) -> bool:
    return bool(ssid) and hex_name(ssid) in names(conf)


def note(conf, ssid: str, on: bool) -> None:
    was = names(conf)
    now = [n for n in was if n != hex_name(ssid)] + ([hex_name(ssid)] if on else [])
    if set(now) != set(was):
        conf.set(KEY, " ".join(now))


# -- the copy ------------------------------------------------------------------------------------------------------------------
def changed(program: bytes) -> bytes | None:
    """connmand without the word, or None when it isn't there exactly once (another connman: hands off)."""
    return program.replace(WORD, OTHER) if program.count(WORD) == 1 else None


def active() -> bool:
    try:
        return any(line.split()[1:2] == [CONNMAND.as_posix()] for line in MOUNTS.read_text(encoding="utf-8", errors="replace").splitlines())
    except OSError:
        return False


def _run(*cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError) as exc:
        log.warning("Wi-Fi: %s failed: %s", Path(cmd[0]).name, exc)
        return None


def on() -> bool:
    """Lay the copy over connmand; connman takes it at its next start. False: not possible here, nothing changed."""
    if active():
        return True
    try:
        new = changed(CONNMAND.read_bytes())
        if new is None:
            log.info("Wi-Fi: this connman can't be told to use WPA2")
            return False
        COPY.unlink(missing_ok=True)                # (an earlier copy may still be running: a new file, never written over)
        COPY.write_bytes(new)
        os.chmod(COPY, 0o755)
    except OSError as exc:
        log.warning("Wi-Fi: no WPA2 copy of connman: %s", exc)
        return False
    was, now = _run(str(CONNMAND), "--version"), _run(str(COPY), "--version")     # it must run and be the same program
    if not (was and now and now.returncode == 0 and now.stdout.strip() and now.stdout == was.stdout):
        log.warning("Wi-Fi: the WPA2 copy of connman doesn't run")
        return False
    done = _run("mount", "--bind", str(COPY), str(CONNMAND))
    return bool(done and done.returncode == 0 and active())


def off() -> None:
    """The device's own connmand again, from its next start."""
    if active():
        _run("umount", "-l", str(CONNMAND))


# -- what the networks in range say about themselves ---------------------------------------------------------------------------
def _plain(name: str) -> str:
    """iw's SSID (bytes it doesn't print as \\xNN) as text."""
    raw = re.sub(rb"\\x([0-9a-fA-F]{2})", lambda m: bytes([int(m.group(1), 16)]), name.encode("utf-8", "surrogateescape"))
    return raw.decode("utf-8", "replace")


def read_scan(text: str) -> dict:
    """{ssid: {"auth": {"PSK", "SAE", ...}, "signal": best dBm or None}} from `iw dev X scan`; one name can have many senders."""
    out, ssid, auth, signal = {}, None, set(), None

    def keep():
        if ssid:
            net = out.setdefault(ssid, {"auth": set(), "signal": None})
            net["auth"] |= auth
            if signal is not None and (net["signal"] is None or signal > net["signal"]):
                net["signal"] = signal
    for line in (text or "").splitlines():
        if line.startswith("BSS "):
            keep()
            ssid, auth, signal = None, set(), None
            continue
        s = line.strip()
        if line.startswith("\tSSID: "):
            ssid = _plain(line[len("\tSSID: "):])
        elif s.startswith("signal:"):
            m = re.search(r"-?\d+(\.\d+)?", s)
            signal = float(m.group()) if m else None
        elif s.startswith("* Authentication suites:"):
            words = s.split(":", 1)[1]
            if re.search(r"\bSAE\b|00-0f-ac:[89]\b", words):       # (an older iw prints WPA3 as a number)
                auth.add("SAE")
            if "PSK" in words:
                auth.add("PSK")
            if "802.1X" in words:
                auth.add("802.1X")
    keep()
    return out


KNOWN: dict = {}                                  # what each network announced when it was last read (memory only)
LOOKS = 3                                         # connman scans on its own after a failed join: a scan of ours is refused ("busy") meanwhile


def _wlans() -> list:
    from .device import NET
    try:                                          # the one in use can be wlan0 or wlan1, beside an idle one
        return sorted(d.name for d in NET.iterdir() if (d / "phy80211").exists() or (d / "wireless").exists())
    except OSError:
        return []


def _read(dev, *way) -> bool:
    """One look with iw, kept in KNOWN. False: it gave nothing (refused, or an empty list)."""
    nets = {}
    for wlan in _wlans():
        for ssid, net in read_scan(dev.run("iw", "dev", wlan, *way, timeout=12) or "").items():
            was = nets.setdefault(ssid, {"auth": set(), "signal": None})
            was["auth"] |= net["auth"]
            was["signal"] = max((x for x in (was["signal"], net["signal"]) if x is not None), default=None)
    for ssid, net in nets.items():                # (one band can announce less than the other, and a scan can miss one of them)
        KNOWN[ssid] = {"auth": net["auth"] | KNOWN.get(ssid, {"auth": set()})["auth"], "signal": net["signal"]}
    return bool(nets)


def note_scan(dev) -> None:
    """Right after the network list was made: what each one announces, kept for the join. Typing a password takes longer than the scan's
    own list lasts (about 30 s), and 0.9.22 then didn't know that a network was mixed (SP, 2026-12-25)."""
    if dev.live and not _read(dev, "scan", "dump"):
        _read(dev, "scan")


def seen(dev, ssid: str) -> dict | None:
    """What `ssid` announces, or None when it can't be told (not in range, no iw)."""
    if not dev.live:
        return None
    _read(dev, "scan", "dump")                    # the last scan's list first; it forgets after half a minute
    for n in range(LOOKS):
        if ssid in KNOWN:
            return KNOWN[ssid]
        if n:
            time.sleep(2)
        if _read(dev, "scan") and n:              # (a scan that worked can miss one too: a second one, no more)
            break
    return KNOWN.get(ssid)


def mixed(net) -> bool:
    return bool(net) and {"PSK", "SAE"} <= net["auth"]


# -- how far a join got, from wpa_supplicant itself -----------------------------------------------------------------------------
BUS = "fi.w1.wpa_supplicant1"


def supplicant(dev) -> dict:
    """{its interface: (state, why it was last cut off, the router's last answer to a join)} from wpa_supplicant over D-Bus; the codes are
    those of IEEE 802.11, 0 = none. {} when it can't be asked. connman keeps these to itself: of a wrong password it said nothing at all
    (SP test, 2026-12-25)."""
    def ask(path, method, *args):
        return dev.run("gdbus", "call", "--system", "--timeout", "3", "--dest", BUS, "--object-path", path,
                       "--method", f"org.freedesktop.DBus.Properties.{method}", *args, timeout=5) or ""
    out = {}
    if not dev.live or not shutil.which("gdbus"):
        return out
    for path in re.findall(r"/fi/w1/wpa_supplicant1/Interfaces/\d+", ask("/fi/w1/wpa_supplicant1", "Get", BUS, "Interfaces")):
        text = ask(path, "GetAll", f"{BUS}.Interface")
        state = re.search(r"'State': <'(\w+)'>", text)
        codes = [re.search(rf"'{name}': <-?(\d+)>", text) for name in ("DisconnectReason", "AssocStatusCode")]      # (below 0: cut off by us)
        if state:
            out[path] = (state.group(1), *(int(c.group(1)) if c else 0 for c in codes))
    return out


# -- at power-on ---------------------------------------------------------------------------------------------------------------
def boot(conf_path) -> int:
    """0 = the copy is in place now and connman must start again; 1 = nothing to do."""
    from .device import BatoceraConf
    conf = BatoceraConf(Path(conf_path))
    if conf.get("wifi.enabled") != "1" or not noted(conf, conf.get("wifi.ssid")) or active():
        return 1
    return 0 if on() else 1


if __name__ == "__main__":
    sys.exit(boot(sys.argv[2]) if sys.argv[1:2] == ["boot"] and len(sys.argv) == 3 else 2)
