"""Talks to Knulli: its settings file, volume, brightness, Wi-Fi and system info.

Knulli is built on Batocera. Its settings live in /userdata/system/batocera.conf
(`key=value` lines, `#` comments), and `emulatorlauncher` reads that file at
every game launch. So writing e.g. `global.ratio=4/3` here changes games exactly
as Knulli's own menu would. "Default" in our menus means the key is removed.

The helper commands (batocera-audio, batocera-brightness, batocera-wifi) are
Batocera's. On a PC none of them run: settings go to dev_data/batocera.conf
and commands are only logged.
"""
from __future__ import annotations

import contextlib
import glob
import logging
import os
import re
import subprocess
from pathlib import Path
# (shutil and xml.etree: inside the functions that use them; lean imports, 2026-12-05: a start loads this module, few starts need them)

log = logging.getLogger(__name__)

# Knulli "Scarab" (2026) calls its settings file knulli.conf (same keys as Batocera's
# batocera.conf, which older Knulli and Batocera use). Checked on a real card 2026-11-19.
DEVICE_CONFS = (Path("/userdata/system/knulli.conf"), Path("/userdata/system/batocera.conf"))


def device_conf() -> Path:
    return next((p for p in DEVICE_CONFS if p.is_file()), DEVICE_CONFS[0])


def light_raw(percent: int) -> int:
    """The RG SP's raw backlight for a percent: 100 % = osd.LIGHT_TOP (254), never 0."""
    from .osd import LIGHT_TOP
    return max(1, (max(0, min(100, percent)) * LIGHT_TOP + 50) // 100)


def helper(name: str) -> str:
    """A system helper command: knulli-<name> on newer Knulli, else batocera-<name>."""
    import shutil
    for cmd in (f"knulli-{name}", f"batocera-{name}"):
        if shutil.which(cmd):
            return cmd
    return f"batocera-{name}"
ES_SYSTEMS = (Path("/userdata/system/configs/emulationstation/es_systems.cfg"),
              Path("/usr/share/emulationstation/es_systems.cfg"))
VERSION_FILES = (Path("/usr/share/batocera/batocera.version"), Path("/usr/share/knulli/knulli.version"))
WIFI_BUSY = Path("/var/run/cartshelf-wifi-busy")       # see Device.wifi_busy
WIFI_NOW = Path("/var/run/cartshelf-wifi-now")         # see Device.wifi_back_soon
ROUTES = Path("/proc/net/route")
NET = Path("/sys/class/net")
# a key may hold a quoted game name with spaces and brackets: n64["Dr. Mario 64 (USA).zip"].core
# (Knulli's per-game settings; 2026-11-22, the per-game Emulator item needs to read and replace them)
_LINE = re.compile(r'^\s*(#?)\s*((?:[A-Za-z0-9_.\-]|\[\"[^"]*\"\])+)\s*=(.*)$')


class BatoceraConf:
    """Reads and edits batocera.conf, keeping every other line as it was."""

    def __init__(self, path: Path):
        self.path = path

    def _lines(self) -> list:
        try:
            return self.path.read_text(encoding="utf-8", errors="replace").splitlines()
        except FileNotFoundError:
            return []

    def get(self, key: str, default: str = "") -> str:
        value = default
        try:
            lines = self._lines()
        except OSError as exc:
            log.warning("%s can't be read: %s", self.path.name, exc)
            return default
        for line in lines:
            m = _LINE.match(line)
            if m and not m.group(1) and m.group(2) == key:
                value = m.group(3).strip()
        return value

    def set(self, key: str, value) -> bool:
        """Set key=value, or remove the key when value is None or "". False = not saved (the owner is told): a file that can't be read or
        written stays as it is."""
        from . import safe_fs
        try:
            self._set(key, value)
        except OSError as exc:
            log.error("%s: %s not saved: %s", self.path.name, key, exc)
            safe_fs.save_failed(self.path)
            return False
        safe_fs.save_worked(self.path)
        return True

    def _set(self, key: str, value) -> None:
        lines = self._lines()
        out, done = [], False
        for line in lines:
            m = _LINE.match(line)
            if m and m.group(2) == key:
                if value in (None, "") or done:
                    if not m.group(1):
                        continue  # drop active duplicates / removed key
                    out.append(line)
                    continue
                out.append(f"{key}={value}")
                done = True
            else:
                out.append(line)
        if not done and value not in (None, ""):
            out.append(f"{key}={value}")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text("\n".join(out) + "\n", encoding="utf-8")
        try:                              # the file's mode kept (wifi_saved.py makes knulli.conf owner-only, 2026-12-11)
            os.chmod(tmp, self.path.stat().st_mode & 0o777)
        except OSError:
            pass
        from . import safe_fs
        safe_fs.replace(tmp, self.path)   # retried: Windows may hold the file a moment


def parse_es_cores(path: Path) -> dict:
    """{system id: [(emulator, core), ...]} from an es_systems.cfg, default first."""
    import xml.etree.ElementTree as ET
    try:
        root = ET.parse(path).getroot()
    except (ET.ParseError, OSError):
        return {}
    out = {}
    for system in root.iter("system"):
        name = (system.findtext("name") or "").strip()
        choices = []
        for emu in system.iter("emulator"):
            emu_name = emu.get("name", "")
            cores = list(emu.iter("core"))
            if not cores:
                choices.append((emu_name, "", emu.get("default") == "true"))
            for core in cores:
                choices.append((emu_name, (core.text or "").strip(), core.get("default") == "true"))
        choices.sort(key=lambda c: not c[2])
        if name and choices:
            out[name] = [(e, c) for e, c, _ in choices]
    return out


class Device:
    def __init__(self, data_dir: Path, live: bool):
        self.live = live
        self.data_dir = Path(data_dir)
        self.conf = BatoceraConf(device_conf() if live else data_dir / "batocera.conf")
        self._cores = None

    # -- commands -------------------------------------------------------------

    def run(self, *cmd, timeout: float = 10) -> str | None:
        if not self.live:
            log.info("(pc) would run: %s", " ".join(cmd))
            return None
        try:
            done = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
            return done.stdout
        except (OSError, subprocess.SubprocessError) as exc:
            log.warning("%s failed: %s", cmd[0], exc)
            return None

    @staticmethod
    def _int(text, default: int) -> int:
        m = re.search(r"\d+", text or "")
        return max(0, min(100, int(m.group()))) if m else default

    # -- sound and screen ---------------------------------------------------

    def volume(self) -> int:
        out = self.run(helper("audio"), "getSystemVolume")
        return self._int(out, self._int(self.conf.get("audio.volume", "80"), 80))

    def set_volume(self, value: int) -> None:
        self.run(helper("audio"), "setSystemVolume", str(value))
        self.conf.set("audio.volume", value)
        from . import sound_guard
        sound_guard.note(value)

    def brightness(self) -> int:
        live = self.live_brightness()
        return live if live is not None else self._int(self.conf.get("display.brightness", "80"), 80)

    def live_brightness(self):
        """The screen's brightness now in %, or None when it can't be read: never the stored value (the level card
        took the stored 80 while knulli-brightness was busy and jumped: SP operator, 2026-11-25)."""
        if not self.live:
            return getattr(self, "_dry_brightness", None)    # a PC: what was last set
        # the backlight first (osd.Backlight: /sys/class/backlight, the RG SP's display driver, `brightness get`):
        # knulli-brightness answers nothing while it fades (it locks itself), which made the brightness bar jump (2026-11-20)
        from .osd import BACKLIGHT
        value = BACKLIGHT.percent()
        if value is not None:
            return value
        out = self.run(helper("brightness"))
        m = re.search(r"\d+", out or "")
        return max(0, min(100, int(m.group()))) if m else None

    def set_brightness(self, value: int) -> None:
        value = max(1, value)  # never fully black: 1 % is the dimmest step (owner, 2026-12-01; was 5 %)
        if not self.set_backlight(value):
            self.run(helper("brightness"), str(min(value, 99)))    # (its 100 % = raw 255 = 78 % on the RG SP: see set_backlight)
        self.conf.set("display.brightness", value)

    def set_backlight(self, percent: int) -> bool:
        """Set the screen's backlight straight away, the way knulli-brightness does it
        underneath (its percent_to_abs: percent * max / 100, rounded). The script itself
        drops requests while it fades (`flock -n ... || exit 0`), so holding a button
        through it lost steps (2026-11-20). False when there's no backlight to write."""
        if not self.live:
            self._dry_brightness = percent
            return True
        for path in glob.glob("/sys/class/backlight/*/brightness"):
            try:
                top = int(Path(path).with_name("max_brightness").read_text())
                Path(path).write_text(str(max(1, (percent * top + 50) // 100)))
                return True
            except (OSError, ValueError):
                pass
        import shutil
        if shutil.which("brightness"):
            # the RG SP (no /sys/class/backlight): Knulli's own program, raw 0-254. Not knulli-brightness: at 100 % it asks for
            # 255, which `brightness set` turns into 200 (78 %) (SP operator, 2026-11-28; owner: "Fix it")
            return self.run("brightness", "set", str(light_raw(percent)), timeout=3) is not None
        return False

    # -- Wi-Fi --------------------------------------------------------------

    def wifi_enabled(self) -> bool:
        return self.conf.get("wifi.enabled") == "1"

    @contextlib.contextmanager
    def wifi_busy(self):
        """CartShelf is using Wi-Fi's switch (a scan, a join, off): device/knulli/wifi-wake.sh, which brings a dropped connection
        back by itself, keeps its hands off while this file is there (2026-12-16). In memory: gone at a restart."""
        if not self.live:
            yield
            return
        try:
            WIFI_BUSY.write_text("", encoding="utf-8")
            os.utime(WIFI_BUSY)                     # (its time says how old it is: a left-over one is ignored after 3 minutes)
        except OSError:
            pass
        try:
            yield
        finally:
            try:
                WIFI_BUSY.unlink()
            except OSError:
                pass

    def wifi_scan(self) -> list:
        with self.wifi_busy():
            out = self.run(helper("wifi"), "scanlist", timeout=20)
            from . import wifi_wpa2
            wifi_wpa2.note_scan(self)              # (each one's security, for the join after the password page)
        if out is None:
            return [] if self.live else ["Home Network", "Cafe Guest"]
        seen = []
        for line in out.splitlines():
            ssid = line.strip()
            if ssid and ssid not in seen:
                seen.append(ssid)
        return seen

    def wifi_connect(self, ssid: str, key: str) -> None:
        self.conf.set("wifi.ssid", ssid)
        self.conf.set("wifi.key", key)
        self.conf.set("wifi.enabled", "1")
        with self.wifi_busy():
            self.run(helper("wifi"), "enable", timeout=30)

    def wifi_disable(self) -> None:
        self.conf.set("wifi.enabled", "0")
        with self.wifi_busy():
            self.run(helper("wifi"), "disable", timeout=15)

    def wifi_back_soon(self) -> bool:
        """A game has ended (owner 2026-12-18): when there is no connection, device/knulli/wifi-wake.sh, which waits while a game runs, tries
        at its next look (within 20 s) instead of when it would be due. Only small files are read here: no program, no waiting."""
        if not self.live or self.network_state()[0]:
            return False
        if not self.wifi_enabled() or not self.conf.get("wifi.ssid"):
            return False
        try:
            WIFI_NOW.write_text("", encoding="utf-8")
        except OSError:
            return False
        return True

    # -- information --------------------------------------------------------

    @staticmethod
    def link_up(name: str) -> bool:
        """False: that interface is off or has lost its network. It can keep its old IP address then."""
        link = NET / name / "carrier"
        try:
            return link.read_text(encoding="ascii").strip() != "0"
        except FileNotFoundError:
            return True                            # can't tell
        except OSError:
            return False                           # (reading it fails while the interface is off)

    def network_state(self) -> tuple:
        """(a way out over a link that is up, what that was read from). Cheap: two or three small files, no program."""
        try:
            lines = ROUTES.read_text(encoding="ascii", errors="replace").splitlines()[1:]
        except OSError:
            return (False, ())
        ways = [f[0] for f in (line.split() for line in lines) if len(f) >= 3 and f[0] != "lo" and f[1] == "00000000"]
        state = tuple((name, self.link_up(name)) for name in ways)
        return (any(up for _name, up in state), state)

    def ip_address(self) -> str:
        """The address, or "not connected": also when the link is gone and only its old address is left, or when the network gave none
        (169.254...: the device's own stand-in)."""
        out = self.run("ip", "-o", "-4", "addr", "show")
        for line in (out or "").splitlines():
            m = re.search(r"\d+:\s+(\S+)\s+inet\s+([\d.]+)", line)
            if m and m.group(1) != "lo" and not m.group(2).startswith("169.254.") and self.link_up(m.group(1)):
                return m.group(2)
        return "not connected"

    def os_version(self) -> str:
        for path in VERSION_FILES:
            try:
                return path.read_text().strip().splitlines()[0]
            except (OSError, IndexError):
                continue
        return "unknown (not on Knulli)"

    def free_space(self, folder: Path) -> str:
        import shutil
        try:
            usage = shutil.disk_usage(folder if folder.exists() else folder.parent)
        except OSError:
            return "unknown"
        return f"{usage.free / 2**30:.1f} GB free of {usage.total / 2**30:.0f} GB"

    def cores(self) -> dict:
        """Every system's emulators / cores: Knulli's own es_systems.cfg, with the user's file in
        system/configs/emulationstation replacing the systems it lists (2026-11-22: only the first file was
        read, so a user file listing a few systems hid Knulli's choices for all the others)."""
        if self._cores is None:
            merged = {}
            for path in reversed(ES_SYSTEMS):       # Knulli's own first, the user's over it
                if path.is_file():
                    merged.update(parse_es_cores(path))
            self._cores = merged
        return self._cores


# -- starting CartShelf at power-on (device/knulli/custom.sh) -------------------

CUSTOM_SH = Path("/userdata/system/custom.sh")


def boot_script_installed(path: Path = CUSTOM_SH) -> bool:
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
        return "CartShelf" in text or "RetroShelf" in text  # OLD-NAME: files from before the rename (2026-11-28) say RetroShelf
    except OSError:
        return False


KEYS_CONF = Path("/userdata/system/configs/multimedia_keys.conf")
KEY_SCRIPTS = ("volume-key.sh", "game-exit-key.sh", "power-key.sh")   # MENU + volume = brightness; MENU + START during a handed-over game: a normal quit (2026-11-30); the power key (2026-12-10)


def install_boot(app_dir: Path, data_dir: Path) -> str:
    """Set up starting at power-on from inside CartShelf (2026-11-20: so a PortMaster
    install needs no PC): Knulli's system/custom.sh (the boot takeover) and the MENU +
    volume key fix (system/configs/multimedia_keys.conf + its script in the settings
    folder). Never replaces someone else's custom.sh or key file. Returns "" when done,
    else why not."""
    src = Path(app_dir) / "device" / "knulli"
    if CUSTOM_SH.exists() and not boot_script_installed():
        return "system/custom.sh is someone else's: not replaced"
    try:
        CUSTOM_SH.write_bytes((src / "custom.sh").read_bytes())
        data_dir = Path(data_dir)
        data_dir.mkdir(parents=True, exist_ok=True)
        for script in KEY_SCRIPTS:      # what multimedia_keys.conf runs from the settings folder
            (data_dir / script).write_bytes((src / script).read_bytes())
        conf = KEYS_CONF.read_text(encoding="utf-8", errors="ignore") if KEYS_CONF.exists() else ""
        mine = KEYS_CONF.exists() and ("CartShelf" in conf or "RetroShelf" in conf)  # OLD-NAME: files from before the rename (2026-11-28) say RetroShelf
        if not KEYS_CONF.exists() or mine:
            KEYS_CONF.parent.mkdir(parents=True, exist_ok=True)
            KEYS_CONF.write_bytes((src / "multimedia_keys.conf").read_bytes())
    except OSError as exc:
        return f"couldn't set up: {exc}"
    return ""


def boot_enabled(data_dir: Path) -> bool:
    return not (data_dir / "disable").exists()


def set_boot_enabled(data_dir: Path, enabled: bool) -> None:
    """custom.sh skips CartShelf at power-on while a 'disable' file exists."""
    flag = data_dir / "disable"
    if enabled:
        flag.unlink(missing_ok=True)
    else:
        flag.parent.mkdir(parents=True, exist_ok=True)
        flag.write_text("CartShelf will not start at power-on while this file exists.\n")
