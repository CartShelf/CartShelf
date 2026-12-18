"""Saved Wi-Fi networks on the handheld (owner 2026-12-11: switch between home Wi-Fi and a phone hotspot without typing
the password again; keeping the password is optional; kept safely).

Where they live: only in Knulli's own settings file (knulli.conf), never in CartShelf's config.json or a log.
  wifi.ssid / wifi.key            the network in use: Knulli's own keys; its S20connman turns them into connman's
                                  config at every boot and every Wi-Fi reload, so the choice sticks after a restart
  wifi2.* / wifi3.*               Knulli's 2nd and 3rd networks: read (set from Knulli's own menu), then moved to the
                                  list below, so only the chosen network joins by itself
  cartshelf.wifi.N.ssid / .key    the other saved networks (N = 1, 2 ...): Knulli doesn't read these, so they never
                                  join by themselves
  cartshelf.wifi.remember         the password screen's last "Save" choice ("0" = Off; default On)
  cartshelf.wifi.unsaved          the network in use whose password isn't kept: dropped when another is chosen

Safely: a WPA password is never written as typed. Its 64-hex WPA key (PBKDF2-HMAC-SHA1(password, SSID, 4096), what
wpa_passphrase prints) goes in its place: connman hands a 64-hex "Passphrase" to wpa_supplicant as the raw key, so it
joins exactly as before, but the password itself (often used elsewhere too) can't be read back from the SD card or
from the copy Knulli keeps in /boot. A WPA3-only (SAE) network can't use that key: when the key fails, the password
as typed is tried once and kept only if it works. knulli.conf is made owner-only (0600) where the file system can.
Nothing here logs a password or a key.

Switching also forgets connman's learned copy of the other saved networks
(/var/lib/connman/wifi_*_<ssid hex>_*, a tmpfs) while connman is stopped: that copy (Favorite, AutoConnect) is what
pulled the SPs back to home Wi-Fi during the hotspot test (2026-12-10).
"""
from __future__ import annotations

import hashlib
import logging
import os
import shutil
import time
from pathlib import Path

log = logging.getLogger(__name__)

P = "cartshelf.wifi"
MOST = 8                                          # saved networks kept (the oldest goes)
CONNMAN = Path("/var/lib/connman")
S20 = Path("/etc/init.d/S20connman")
WAIT = 20.0                                       # seconds for an IP address after connman starts


def wpa_key(ssid: str, password: str) -> str:
    """The 64-hex WPA key for a password of 8-63 printable ASCII characters, else the password unchanged (a 64-hex key
    typed in, a WEP key, an open network's "")."""
    raw = password.encode("utf-8", "replace")
    if 8 <= len(raw) <= 63 and all(32 <= b < 127 for b in raw):
        return hashlib.pbkdf2_hmac("sha1", raw, ssid.encode("utf-8"), 4096, 32).hex()
    return password


def remember(conf) -> bool:
    return conf.get(f"{P}.remember", "1") != "0"


def saved(conf) -> list:
    """[(ssid, key)] the one in use first, then the others newest first; Knulli's own wifi2 / wifi3 are read too
    (set from its menu before CartShelf kept a list), each name once."""
    out, seen = [], set()

    def add(ssid, key):
        if ssid and ssid not in seen:
            seen.add(ssid)
            out.append((ssid, key))
    add(conf.get("wifi.ssid"), conf.get("wifi.key"))
    for n in range(1, MOST + 1):
        add(conf.get(f"{P}.{n}.ssid"), conf.get(f"{P}.{n}.key"))
    for x in ("2", "3"):
        add(conf.get(f"wifi{x}.ssid"), conf.get(f"wifi{x}.key"))
    return out


def unsaved(conf) -> str:
    """The network in use whose password isn't kept (shown, dropped when another is chosen)."""
    return conf.get(f"{P}.unsaved")


def _write(conf, nets: list) -> None:
    """nets[0] = the one in use (wifi.ssid / wifi.key); the rest saved. Only changed keys are written."""
    def put(key, value):
        if conf.get(key) != (value or ""):
            conf.set(key, value)
    first = nets[0] if nets else ("", "")
    put("wifi.ssid", first[0])
    put("wifi.key", first[1])
    rest = nets[1:MOST]
    for n in range(1, MOST + 1):
        ssid, key = rest[n - 1] if n <= len(rest) else ("", "")
        put(f"{P}.{n}.ssid", ssid)
        put(f"{P}.{n}.key", key)
    for x in ("2", "3"):                           # Knulli's own 2nd / 3rd: in the list above now, so they don't join by themselves
        put(f"wifi{x}.ssid", "")
        put(f"wifi{x}.key", "")
    owner_only(conf.path)


def owner_only(path) -> None:
    """knulli.conf readable by its owner (root) only, where the file system keeps modes (not FAT / exFAT)."""
    try:
        if os.name == "posix" and Path(path).is_file() and Path(path).stat().st_mode & 0o077:
            os.chmod(path, 0o600)
    except OSError:
        pass


def set_remember(conf, on: bool) -> None:
    conf.set(f"{P}.remember", "" if on else "0")
    owner_only(conf.path)


def forget(conf, ssid: str) -> None:
    """Off the list. The network in use keeps its name (Knulli's wifi.ssid) but loses its key."""
    nets = saved(conf)
    if nets and nets[0][0] == ssid:
        nets[0] = (ssid, "")
        conf.set(f"{P}.unsaved", ssid)
    else:
        nets = [n for n in nets if n[0] != ssid]
    _write(conf, nets)


def _hex_name(ssid: str) -> str:
    return ssid.encode("utf-8").hex()


def forget_learned(names, root: Path = CONNMAN) -> int:
    """Delete connman's learned settings of these networks (wifi_<mac>_<ssid hex>_managed_<security>). Connman must be
    stopped: a running one writes them back."""
    wanted = {_hex_name(n) for n in names if n}
    gone = 0
    try:
        entries = list(root.glob("wifi_*"))
    except OSError:
        return 0
    for d in entries:
        parts = d.name.split("_")
        if len(parts) >= 3 and parts[2].lower() in wanted and d.is_dir():
            shutil.rmtree(d, ignore_errors=True)
            gone += 1
    return gone


def _init_script():
    """Knulli's connman start script (S20connman on the Knulli we read; the number may differ)."""
    if S20.is_file():
        return S20
    found = sorted(Path("/etc/init.d").glob("S*connman"))
    return found[0] if found else None


def _services(dev) -> list:
    """[(ssid hex, service id)] from `connmanctl services`."""
    out = []
    for line in (dev.run("connmanctl", "services", timeout=10) or "").splitlines():
        sid = line.split()[-1] if line.split() else ""
        parts = sid.split("_")
        if sid.startswith("wifi_") and len(parts) >= 3:
            out.append((parts[2].lower(), sid))
    return out


def _pick(dev, ssid, others) -> None:
    """On the running connman: the other saved networks forgotten (a learned copy left there is Favorite + AutoConnect and
    took the SP back to home Wi-Fi in the owner's hotspot test, 2026-12-11), then the chosen one asked to connect."""
    gone = {_hex_name(n) for n in others if n}
    want = _hex_name(ssid)
    for hx, sid in _services(dev):
        if hx in gone:
            dev.run("connmanctl", "config", sid, "--autoconnect", "no", timeout=10)
            dev.run("connmanctl", "config", sid, "--remove", timeout=10)
    for hx, sid in _services(dev):
        if hx == want:
            dev.run("connmanctl", "connect", sid, timeout=25)
            break


def _restart(dev, others, ssid="") -> bool:
    """Connman reloaded with the settings as they are now, the others forgotten; True = an IP address came."""
    if not dev.live:
        return True
    from .device import helper
    script = _init_script()
    if script is not None:
        dev.run(str(script), "stop", timeout=20)
        forget_learned(others)
        dev.run(str(script), "start", timeout=30)
    else:                                          # not the Knulli we know: its own helper
        dev.run(helper("wifi"), "enable", timeout=30)
    end = time.monotonic() + WAIT
    picked = False
    while time.monotonic() < end:
        if not picked and ssid:
            time.sleep(2)                          # connman scanning after its start
            _pick(dev, ssid, others)
            picked = True
        if dev.ip_address() != "not connected" and _on(dev, ssid):
            return True
        time.sleep(0.5)
    return False


def _on(dev, ssid) -> bool:
    """The chosen network is the connected one (an IP from another network is not a join)."""
    if not ssid:
        return True
    for line in (dev.run("connmanctl", "services", timeout=10) or "").splitlines():
        sid = line.split()[-1] if line.split() else ""
        if line[:3].strip().startswith("*") and ("R" in line[:3] or "O" in line[:3]) and _hex_name(ssid) in sid.lower():
            return True
    return False


def switch(dev, ssid: str, password: str | None = None, keep: bool | None = None) -> str:
    """Join `ssid`: with `password` (just typed) or with its saved key. Runs on a thread (App.background).
    `keep` = the password screen's Save key (None: the last choice). Returns "ok", "ok-typed" (joined with the password
    as typed: a WPA3-only network) or "failed"."""
    conf = dev.conf
    nets = saved(conf)
    keys = dict(nets)
    old = nets[0][0] if nets else ""
    if old and old == conf.get(f"{P}.unsaved") and old != ssid:
        nets = nets[1:]                            # its password was never kept: off the list now
    keep = remember(conf) if keep is None else keep
    tries = [keys.get(ssid, "")] if password is None else list(dict.fromkeys([wpa_key(ssid, password), password]))
    others = [n for n, _ in nets if n != ssid]
    result = "failed"
    for i, key in enumerate(tries):
        _write(conf, [(ssid, key)] + [(n, k) for n, k in nets if n != ssid])
        conf.set(f"{P}.unsaved", "")
        if conf.get("wifi.enabled") != "1":
            conf.set("wifi.enabled", "1")
        with dev.wifi_busy():                      # wifi-wake.sh waits meanwhile
            joined = _restart(dev, others, ssid)
        if joined:
            result = "ok" if i == 0 else "ok-typed"
            break
    if password is not None and (not keep or result == "failed"):
        # not kept (connman holds it until its next restart; the card never does), or it didn't work: a wrong password
        # is never saved, and picking the network again asks for it
        conf.set("wifi.key", "")
        conf.set(f"{P}.unsaved", ssid)
    owner_only(conf.path)
    if result == "ok-typed":
        log.info("Wi-Fi: joined with the password as typed (a WPA3-only network)")
    return result


def needs_password(conf, ssid: str, key: str) -> bool:
    """Picking this saved row asks for the password: it isn't kept (or never worked), or there is none (an open network
    takes an empty one)."""
    return not key or ssid == unsaved(conf)
