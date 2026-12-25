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
import subprocess
import sys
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


def seen(dev, ssid: str) -> dict | None:
    """What `ssid` announces, or None when it can't be told (not in range, no iw)."""
    if not dev.live:
        return None
    from .device import NET
    try:                                          # the one in use can be wlan0 or wlan1, beside an idle one
        wlans = sorted(d.name for d in NET.iterdir() if (d / "phy80211").exists() or (d / "wireless").exists())
    except OSError:
        wlans = []
    for way in (("scan", "dump"), ("scan",)):     # the last scan's list first; it forgets after half a minute
        for wlan in wlans:
            net = read_scan(dev.run("iw", "dev", wlan, *way, timeout=12) or "").get(ssid)
            if net is not None:
                return net
    return None


def mixed(net) -> bool:
    return bool(net) and {"PSK", "SAE"} <= net["auth"]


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
