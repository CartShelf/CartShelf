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

A network with both WPA2 and WPA3 is joined as WPA2 (wifi_wpa2.py). A join that fails says why, as far as the handheld can tell
(why_not): it used to blame the password every time (owner, 2026-12-25).

Switching also forgets connman's learned copy of the other saved networks
(/var/lib/connman/wifi_*_<ssid hex>_*, a tmpfs) while connman is stopped: that copy (Favorite, AutoConnect) is what
pulled the SPs back to home Wi-Fi during the hotspot test (2026-12-10).
"""
from __future__ import annotations

import contextlib
import hashlib
import logging
import os
import shutil
import sys
import threading
import time
from pathlib import Path

from . import wifi_wpa2

log = logging.getLogger(__name__)

P = "cartshelf.wifi"
MOST = 8                                          # saved networks kept (the oldest goes)
CONNMAN = Path("/var/lib/connman")
S20 = Path("/etc/init.d/S20connman")
WAIT = 20.0                                       # seconds for an IP address after connman starts
WAIT_JOIN = 45.0                                  # ... while the join is still under way: a real router can be slower than the test one
#                                                   (10 to 12 s), or cut off the first attempt (2026-12-25)
WAIT_JOIN_OLD = 30.0                              # ... the old way: a mixed network never gets in like that, and the WPA2 way may still come
WAIT_ADDRESS = 40.0                               # ... once the network let us in: connman asks for an address for 30 s
ASK_AGAIN, ASKS = 8.0, 3                          # connman leaves a network that failed alone until it is asked again
JOINING = {"authenticating", "associating", "associated", "4way_handshake", "group_handshake"}      # wpa_supplicant's states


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
        wifi_wpa2.note(conf, ssid, False)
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


def _drop(dev, others) -> None:
    """On the running connman: the other saved networks forgotten (a learned copy left there is Favorite + AutoConnect and
    took the SP back to home Wi-Fi in the owner's hotspot test, 2026-12-11)."""
    gone = {_hex_name(n) for n in others if n}
    for hx, sid in _services(dev):
        if hx in gone:
            dev.run("connmanctl", "config", sid, "--autoconnect", "no", timeout=10)
            dev.run("connmanctl", "config", sid, "--remove", timeout=10)


def _ask(dev, ssid):
    """connman asked to connect the chosen network, on a thread: the answer comes only when the join has ended, and how it goes is watched
    meanwhile. None: it isn't in connman's list yet."""
    for hx, sid in _services(dev):
        if hx == _hex_name(ssid):
            job = threading.Thread(target=lambda: dev.run("connmanctl", "connect", sid, timeout=60), daemon=True)
            job.start()
            return job
    return None


def _restart(dev, others, ssid="", wpa2=False, told=None) -> bool:
    """Connman reloaded with the settings as they are now, the others forgotten; True = an IP address came. `wpa2`: a network with
    WPA2 and WPA3 is joined as WPA2. `told` (a set) collects what connman said on the way: "listed", its states and errors."""
    if not dev.live:
        return True
    from .device import helper
    script = _init_script()
    before = wifi_wpa2.supplicant(dev)             # (an answer to an earlier join isn't one to this)
    if script is not None:
        dev.run(str(script), "stop", timeout=20)
        forget_learned(others)
        if wpa2:
            wifi_wpa2.on()
        else:
            wifi_wpa2.off()
        dev.run(str(script), "start", timeout=30)
        if wpa2 and "State" not in (dev.run("connmanctl", "state", timeout=10) or ""):      # it didn't start: the device's own again
            log.warning("Wi-Fi: connman didn't start as WPA2")
            wifi_wpa2.off()
            dev.run(str(script), "start", timeout=30)
    else:                                          # not the Knulli we know: its own helper
        dev.run(helper("wifi"), "enable", timeout=30)
    if ssid:
        time.sleep(2)                              # connman scanning after its start
        _drop(dev, others)
    return _watch(dev, ssid, wpa2, before, told if told is not None else set())


def _watch(dev, ssid, wpa2, before, told) -> bool:
    """The join, until there is an address (True), or it has ended or taken too long."""
    start = time.monotonic()
    job, asked, asks, let_in, mine = None, 0.0, 0, None, set()
    while True:
        if dev.ip_address() != "not connected" and _on(dev, ssid):
            return True
        said, states = _told(dev, ssid), set()
        for path, (state, reason, status) in wifi_wpa2.supplicant(dev).items():
            if path in before and before[path][1:] == (reason, status):
                reason = status = 0
            states.add(state)
            said |= ({state} & (JOINING | {"completed"})) | ({f"reason {reason}"} if reason else set()) \
                | ({f"status {status}"} if status else set())
        mine |= said
        told |= said
        now = time.monotonic()
        if "configuration" in said or "completed" in states:
            let_in = let_in or now
            limit = let_in + WAIT_ADDRESS
        elif ("association" in said or states & JOINING) and not refused(mine):
            let_in, limit = None, start + (WAIT_JOIN if wpa2 else WAIT_JOIN_OLD)
        else:
            let_in, limit = None, start + WAIT
            if ssid and asks < (ASKS if wpa2 else 1) and not refused(mine) and not (job and job.is_alive()) \
                    and (not asks or now - asked >= ASK_AGAIN):
                job = _ask(dev, ssid)
                if job:
                    asked, asks = now, asks + 1
        if now >= limit:
            return False
        time.sleep(0.5)


def refused(told: set) -> bool:
    """The router turned the password down: connman says so, or the router cut us off waiting for a good answer to its password question
    (reason 15), or the join got as far as that question and never past it."""
    return "invalid-key" in told or "reason 15" in told or \
        ("4way_handshake" in told and not told & {"group_handshake", "completed", "configuration"} and any(t.startswith("reason ") for t in told))


def _told(dev, ssid) -> set:
    """What connman says about this network now: "listed", its state ("configuration" = let in, no address yet) and its error
    ("invalid-key", "dhcp-failed", "connect-failed" ...)."""
    out = set()
    for hx, sid in _services(dev):
        if hx != _hex_name(ssid):
            continue
        out.add("listed")
        for line in (dev.run("connmanctl", "services", sid, timeout=10) or "").splitlines():
            name, _, value = line.strip().partition(" = ")
            if name in ("State", "Error") and value.strip():
                out.add(value.strip())
    return out


WEAK = -80                                         # dBm: below this a join often fails with the right password


def why_not(ssid: str, net, told: set, wpa2: bool, password: str | None = None) -> tuple:
    """(what to say, a word for the log) after a failed join. Only what the network or connman said; else that it isn't known."""
    auth = net["auth"] if net else set()
    typed = password is not None
    if auth == {"SAE"}:
        return f"{ssid} is WPA3 only: this device needs WPA2", "WPA3 only"
    if auth == {"802.1X"}:
        return f"{ssid} needs a user name: not supported here", "802.1X"
    if typed and "PSK" in auth and len(password) < 8:
        return "Wrong password: a Wi-Fi password has 8 or more characters", "password too short"
    if net is None and "listed" not in told:
        return f"{ssid} isn't in range", "not in range"
    if wifi_wpa2.mixed(net) and not wpa2:          # before what connman said: the right password gets through and the join still ends
        return f"{ssid} mixes WPA2 and WPA3: set the router to WPA2", "mixed, WPA2 not possible"
    if "status 31" in told:                        # 802.11: "robust management frame policy violation"
        return f"{ssid} asks for WPA3 protection: set the router to WPA2", "protected frames required"
    if "status 17" in told:
        return f"{ssid} takes no more devices: disconnect one, or restart the router", "router full"
    if told & {"configuration", "dhcp-failed"}:
        return f"{ssid} gave no address: try again, or restart the router", "no address"
    if net and net["signal"] is not None and net["signal"] < WEAK:
        return f"{ssid} is too weak here: move closer to the router", "weak signal"
    if told & {"invalid-key", "connect-failed"} and net is None and not (wpa2 and refused(told)):      # connman also says this of a mixed network it can't join: not known which
        return f"Could not connect to {ssid}: wrong password, or a WPA3 network", "refused, security unknown"
    if refused(told):
        return (f"{ssid} refused the password: check capitals and symbols" if typed
                else f"{ssid} refused the saved password: forget it (Y) and type it again"), "password refused"
    if "PSK" in auth and told & {"failure", "connect-failed"}:     # it answered and didn't let us in. A wrong password often comes back as
        return (f"{ssid} didn't let you in: check the password, or move closer" if typed      # no more than this (test, 2026-12-25)
                else f"{ssid} didn't let you in: move closer, or forget it (Y) and type it again"), "not let in"
    if password and (auth or net is None):         # connman may say nothing at all of a wrong password (test, 2026-12-25)
        return f"Could not connect to {ssid}: check the password, or move closer", "unknown"
    return f"Could not connect to {ssid}: no reason given, try again", "unknown"


def _on(dev, ssid) -> bool:
    """The chosen network is the connected one (an IP from another network is not a join)."""
    if not ssid:
        return True
    for line in (dev.run("connmanctl", "services", timeout=10) or "").splitlines():
        sid = line.split()[-1] if line.split() else ""
        if line[:3].strip().startswith("*") and ("R" in line[:3] or "O" in line[:3]) and _hex_name(ssid) in sid.lower():
            return True
    return False


LOCK = Path("/var/run/cartshelf-wifi.lock")


@contextlib.contextmanager
def _alone(dev):
    """One join at a time: the user's (CartShelf) and the one wifi-wake.sh asks for (other, below) are two programs. The second waits for the
    first to end, two and a half minutes at most."""
    if not dev.live or os.name != "posix":
        yield
        return
    import fcntl
    try:
        lock = open(LOCK, "a")
    except OSError as exc:
        log.warning("Wi-Fi: no lock file (%s): going on without", exc)
        lock = open(os.devnull, "a")
    with lock as f:
        end = time.monotonic() + 150
        while time.monotonic() < end:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                time.sleep(0.5)
        yield                                      # (closing the file, or the program's end, lets go)


def switch(dev, ssid: str, password: str | None = None, keep: bool | None = None, why: list | None = None) -> str:
    """_switch, one at a time."""
    with _alone(dev):
        return _switch(dev, ssid, password, keep, why)


def other(dev) -> int:
    """The chosen network is gone (wifi-wake.sh looked twice): join the first other saved one in range, newest first. 0 = joined, 1 = nothing
    to do, 2 = it didn't work and the chosen one is the chosen one again."""
    conf = dev.conf
    with _alone(dev):
        nets, kept = saved(conf), unsaved(conf)
        there = {hx for hx, _ in _services(dev)}
        if conf.get("wifi.enabled") != "1" or not nets or _hex_name(nets[0][0]) in there or dev.ip_address() != "not connected":
            return 1                               # (or the user was quicker)
        for ssid, key in nets[1:]:
            if key and _hex_name(ssid) in there:
                break
        else:
            return 1
        if _switch(dev, ssid) != "failed":
            return 0
        _write(conf, nets)
        conf.set(f"{P}.unsaved", kept)
        with dev.wifi_busy():
            _restart(dev, [], wpa2=wifi_wpa2.noted(conf, nets[0][0]))
        return 2


def _switch(dev, ssid: str, password: str | None = None, keep: bool | None = None, why: list | None = None) -> str:
    """Join `ssid`: with `password` (just typed) or with its saved key. Runs on a thread (App.background).
    `keep` = the password screen's Save key (None: the last choice). Returns "ok", "ok-typed" (joined with the password
    as typed: a WPA3-only network) or "failed"; then `why` gets the text to show."""
    conf = dev.conf
    nets = saved(conf)
    keys = dict(nets)
    old = nets[0][0] if nets else ""
    if old and old == conf.get(f"{P}.unsaved") and old != ssid:
        nets = nets[1:]                            # its password was never kept: off the list now
    keep = remember(conf) if keep is None else keep
    with dev.wifi_busy():
        net = wifi_wpa2.seen(dev, ssid)            # before connman stops: that empties the list
    both = wifi_wpa2.mixed(net)
    was = wifi_wpa2.noted(conf, ssid)
    if password is None:                           # (key, as WPA2): a saved network as it joined last time first
        key = keys.get(ssid, "")
        tries = [(key, was)] + ([(key, True)] if both and not was else [])
    else:
        key = wpa_key(ssid, password)
        tries = [(key, True)] if both or net is None and key else []      # not known what it is: as WPA2 first, which a plain WPA2 one takes too
        tries += [(k, False) for k in dict.fromkeys([key, password])]
    others = [n for n, _ in nets if n != ssid]
    if net is None and password is None:           # a saved one the scan missed: the WPA2 way still comes, last (sooner once it is seen, below)
        tries.append((key, True))
    result, told, as_wpa2, done, began = "failed", set(), False, set(), time.monotonic()
    while tries:
        key, wpa2 = tries.pop(0)
        if (key, wpa2) in done:
            continue
        _write(conf, [(ssid, key)] + [(n, k) for n, k in nets if n != ssid])
        conf.set(f"{P}.unsaved", "")
        if conf.get("wifi.enabled") != "1":
            conf.set("wifi.enabled", "1")
        if wpa2:
            told.clear()                           # what an old way ran into says nothing about this one
        with dev.wifi_busy():                      # wifi-wake.sh waits meanwhile
            joined = _restart(dev, others, ssid, wpa2, told)
            real = wpa2 and wifi_wpa2.active()     # the copy may not be possible here
        as_wpa2 = as_wpa2 or real
        done.add((key, real))
        if joined:
            result = "ok" if password is None or key != password or key == wpa_key(ssid, password) else "ok-typed"
            if real and net is None:               # joined: now it is in the list
                net = wifi_wpa2.seen(dev, ssid)
            wifi_wpa2.note(conf, ssid, real and (was or net is None or wifi_wpa2.mixed(net)))      # (a scan
            # may show only one band of it, WPA2 alone: that doesn't take the note away)
            break
        if net is None and tries:                  # connman has scanned meanwhile: another look
            with dev.wifi_busy():
                net = wifi_wpa2.seen(dev, ssid)
            if wifi_wpa2.mixed(net):
                tries = [(k, True) for k, w in tries if w][:1] or ([(key, True)] if not real else [])
            elif net is not None:
                tries = [t for t in tries if not t[1]]
        if real and (wifi_wpa2.mixed(net) or refused(told)):
            break                                  # such a network takes WPA2 from everyone: the other ways can't do better (a
            # wrong password took 65 s to be told, 2026-12-25)
    if result == "failed":
        text, word = why_not(ssid, net, told, as_wpa2, password)
        log.info("Wi-Fi: not joined: %s (security %s, signal %s, as WPA2 %s, %d s, said: %s)", word,
                 "+".join(sorted(net["auth"])) if net else "unknown", net["signal"] if net else "unknown", as_wpa2,
                 time.monotonic() - began, ", ".join(sorted(told)) or "nothing")
        if why is not None:
            why.append(text)
    if password is not None and (not keep or result == "failed"):
        # not kept (connman holds it until its next restart; the card never does), or it didn't work: a wrong password
        # is never saved, and picking the network again asks for it
        conf.set("wifi.key", "")
        conf.set(f"{P}.unsaved", ssid)
    owner_only(conf.path)
    if result == "ok-typed":
        log.info("Wi-Fi: joined with the password as typed (a WPA3-only network)")
    elif result == "ok" and as_wpa2:
        log.info("Wi-Fi: a network with WPA2 and WPA3, joined as WPA2")
    return result


def needs_password(conf, ssid: str, key: str) -> bool:
    """Picking this saved row asks for the password: it isn't kept (or never worked), or there is none (an open network
    takes an empty one)."""
    return not key or ssid == unsaved(conf)


if __name__ == "__main__":                         # wifi-wake.sh: python3 -m cartshelf.wifi_saved other DATA_DIR
    from .device import Device
    sys.exit(other(Device(Path(sys.argv[2]), live=True)) if sys.argv[1:2] == ["other"] and len(sys.argv) == 3 else 1)
