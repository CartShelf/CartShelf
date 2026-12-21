"""Knulli's battery saver under CartShelf (owner, 2026-12-01: the SP "keeps going dim even though I turned off screen saver").

Knulli dims the handheld by itself: its idlewatcher daemon runs the hooks in /etc/idlewatcher/ after system.idlewatcher.timer seconds
without input (default 300) and acts on system.batterysaver.mode (default "dim": `knulli-brightness dim`, and with
system.batterysaver.mute=1, its default, the sound muted until the next press). Knulli's own menu for it is EmulationStation's, which
CartShelf replaces, so CartShelf's Screensaver row is the one setting people see.

What CartShelf does (owner's choice: link the two; this way, picked as the cleaner one): Knulli's idle dim is off
(system.batterysaver.mode=none) and CartShelf's Screensaver alone dims CartShelf's screens, as set (Off = nothing dims). Never both: a
Knulli dim on top of CartShelf's would lower the backlight under CartShelf's own veil, and the level card would see a brightness change
nobody made. Copying CartShelf's minutes into Knulli's timer instead would need the daemon restarted at every change (it reads its
timers only at start); its modes are read again at every idle, so mode=none needs no restart. In a game nothing dims now; the
handheld still SLEEPS: Knulli's extended mode (suspend, after system.idlewatcher.extendedtimer, 900 s by default) is always kept on
(owner's rule: the devices must be able to sleep). A sleep switched off (none) or a timer Knulli would refuse (under 60 s, not a
number) is set back to suspend / 900 s; a timer change restarts the daemon. Values and behaviour: SP operator, read-only, 2026-12-01
(S96idlewatcher-daemon, its hooks, knulli-brightness)."""
from __future__ import annotations

import logging
from pathlib import Path

log = logging.getLogger(__name__)

MODE = "system.batterysaver.mode"                 # dim | dispoff | suspend | shutdown | none (Knulli's default: dim)
SLEEP_MODE = "system.batterysaver.extendedmode"   # suspend | shutdown | none (default: suspend)
SLEEP_TIMER = "system.idlewatcher.extendedtimer"  # seconds, at least 60 (default: 900)
DIM_OFF = "none"
SLEEPS = ("suspend", "shutdown")
SLEEP_S = 900
DAEMON = "/etc/init.d/S96idlewatcher-daemon"      # restart: it copies the timers into its own conf only at start


def sync(device, never: bool = False) -> list:
    """Knulli's idle dim off and its sleep kept on, in knulli.conf (device.conf); the daemon restarted when a timer changed. `never`:
    the testing setting (cfg.sleep_never, System > Advanced) is on: no sleep by itself (extendedmode=none) until it is switched off.
    Returns what was changed (nothing when it already was so). Never raises: a file that can't be saved is said once (safe_fs)."""
    conf, changed, restart = device.conf, [], False
    try:
        if conf.get(MODE, "dim") != DIM_OFF and conf.set(MODE, DIM_OFF):
            changed.append(f"{MODE}={DIM_OFF}")
        if never:
            if conf.get(SLEEP_MODE, "suspend") != "none" and conf.set(SLEEP_MODE, "none"):
                changed.append(f"{SLEEP_MODE}=none (testing: never sleeps)")
        elif conf.get(SLEEP_MODE, "suspend") not in SLEEPS and conf.set(SLEEP_MODE, "suspend"):
            changed.append(f"{SLEEP_MODE}=suspend")
        timer = conf.get(SLEEP_TIMER, "")
        if timer and not (timer.isdigit() and int(timer) >= 60) and conf.set(SLEEP_TIMER, SLEEP_S):
            changed.append(f"{SLEEP_TIMER}={SLEEP_S}")
            restart = True
    except Exception as exc:  # noqa: BLE001 - the screen's dimming must never stop a start
        log.warning("Knulli's battery saver not set: %s", exc)
        return changed
    if restart:
        device.run(DAEMON, "restart")
    if changed:
        log.info("Knulli's battery saver: %s (CartShelf's Screensaver dims its screens; the handheld still sleeps)", ", ".join(changed))
    return changed


def control(cfg) -> bool:
    """"Let CartShelf control dimming and sleep" (welcome.py, owner 2026-12-01): Off on a new install until the person says so; a config
    from before it (no key: the owner's SP, the gift SPs) keeps CartShelf in control, as it was."""
    return getattr(cfg, "sleep_control", True) is not False


def set_control(app, on: bool) -> None:
    """The welcome page's row, Display & Sound's row (CONTROL_LABEL), and any change to Screensaver / Sleep after / Never sleep (that is
    the person choosing it): saved, and at once on the handheld: On = Knulli's own values remembered first (only when it was Off: after
    that the values are CartShelf's), then synced; Off = Knulli's own values put back (`release`)."""
    from .config import save_setting
    was = control(app.cfg)
    device = getattr(app, "device", None)
    live = device is not None and getattr(device, "live", False)
    mine = own_timer(app.cfg.data_dir)                    # CartShelf's Sleep after from before an Off (SP 4 test 2026-12-21: lost after Off, On)
    if on and not was and live:
        remember(device, app.cfg.data_dir)
    save_setting(app.cfg, "sleep_control", bool(on))
    if not live:
        return
    if on:
        if not was and mine and device.conf.get(SLEEP_TIMER, "") != mine and device.conf.set(SLEEP_TIMER, mine):
            device.run(DAEMON, "restart")                  # (it reads its timers only at start)
            log.info("Knulli's sleep: CartShelf's Sleep after back (%s s)", mine)
        sync(device, bool(getattr(app.cfg, "sleep_never", False)))
        apply_charger(app.cfg.data_dir)
    elif was:
        release(device, app.cfg.data_dir)


# Off again (owner via the manager, 2026-12-21: the welcome page says each choice "can be changed later in Settings", and this one could
# only go On). Knulli's three values as they were before CartShelf first took over are kept in <data>/KNULLI_BEFORE ("" = the key wasn't
# there: Knulli's own default); an install that took over before this file existed (the owner's SP, the gift SPs) has none, so Off gives
# Knulli's defaults (dim after 5 min, sleep after 15).
KNULLI_BEFORE = "knulli-saver-before.json"
KEYS = (MODE, SLEEP_MODE, SLEEP_TIMER)
CARTSHELF_KEY = "cartshelf"                                    # in that file: CartShelf's own Sleep after, kept at an Off for the next On
CONTROL_LABEL = "Let CartShelf control dimming and sleep"      # (welcome.SLEEP: the same words)
CONTROL_HELP = ("On: CartShelf's Idle after and Sleep after rows decide, and Knulli's own dimming is off. Off: Knulli's own battery saver "
                "decides again, as it did before CartShelf. Changing Idle after or Sleep after turns this On.")


def own_timer(data_dir) -> str:
    """CartShelf's own Sleep after (seconds) as it was when control went Off; "" when none was kept."""
    import json
    try:
        saved = json.loads((Path(data_dir) / KNULLI_BEFORE).read_text(encoding="utf-8"))
        value = str((saved.get(CARTSHELF_KEY) or {}).get(SLEEP_TIMER) or "")
    except (OSError, ValueError, AttributeError):
        return ""
    return value if value.isdigit() and int(value) >= 60 else ""


def remember(device, data_dir, cartshelf_timer: str = "") -> bool:
    """Knulli's own values, saved before CartShelf changes them (and, at an Off, CartShelf's own Sleep after under CARTSHELF_KEY, for
    the next On). True when saved. Never raises."""
    import json
    try:
        values = {key: device.conf.get(key, "") for key in KEYS}
        if cartshelf_timer:
            values[CARTSHELF_KEY] = {SLEEP_TIMER: cartshelf_timer}
        path = Path(data_dir) / KNULLI_BEFORE
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(values, indent=1) + "\n", encoding="utf-8")
    except Exception as exc:  # noqa: BLE001 - the switch must never fail on this
        log.warning("Knulli's battery saver values not remembered: %s", exc)
        return False
    return True


def before(data_dir) -> dict:
    """Knulli's values from before CartShelf took over; Knulli's defaults ("" = no key) when none were saved or the file is odd."""
    import json
    try:
        saved = json.loads((Path(data_dir) / KNULLI_BEFORE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = {}
    if not isinstance(saved, dict):
        saved = {}
    return {key: str(saved.get(key) or "") for key in KEYS}


def release(device, data_dir) -> list:
    """CartShelf's control switched Off: Knulli's own dim / sleep values back in knulli.conf, the daemon restarted when its timer changed,
    and CartShelf's charger pause gone (its watcher stopped). Returns what was changed. Never raises."""
    conf, changed, restart = device.conf, [], False
    knulli = before(data_dir)
    try:
        timer = conf.get(SLEEP_TIMER, "")
        if timer.isdigit() and int(timer) >= 60:              # CartShelf's Sleep after, back at the next On (Knulli's values kept as they are)
            _keep(data_dir, knulli, timer)
    except Exception as exc:  # noqa: BLE001
        log.warning("CartShelf's Sleep after not kept: %s", exc)
    try:
        for key, value in knulli.items():
            if conf.get(key, "") != value and conf.set(key, value):
                changed.append(f"{key}={value or '(Knulli default)'}")
                restart = restart or key == SLEEP_TIMER
    except Exception as exc:  # noqa: BLE001
        log.warning("Knulli's battery saver not put back: %s", exc)
    if restart:
        device.run(DAEMON, "restart")
    try:
        CHARGE_PAUSE.unlink(missing_ok=True)
    except OSError as exc:
        log.warning("charger pause not removed: %s", exc)
    stop_charger_watch()
    log.info("Knulli's battery saver is Knulli's again: %s", ", ".join(changed) or "nothing to change")
    return changed


def _keep(data_dir, knulli: dict, timer: str) -> None:
    import json
    path = Path(data_dir) / KNULLI_BEFORE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({**knulli, CARTSHELF_KEY: {SLEEP_TIMER: timer}}, indent=1) + "\n", encoding="utf-8")


def control_item(app):
    """Display & Sound's row, above Idle after (the handheld only)."""
    from .menus import Item
    return Item(CONTROL_LABEL, "toggle", get=lambda: control(app.cfg), set=lambda v: set_control(app, v), help=CONTROL_HELP)


def at_start(app) -> None:
    """On a Knulli handheld (a live device, the handheld's build): sync once at every start, so every SP gets it; not while the person
    hasn't let CartShelf control dimming and sleep (a new install: welcome.py)."""
    device = getattr(app, "device", None)
    if not control(getattr(app, "cfg", None)):
        return
    if device is not None and getattr(device, "live", False) and getattr(app, "build", "") == "lite":
        cfg = getattr(app, "cfg", None)
        sync(device, bool(getattr(cfg, "sleep_never", False)))
        if getattr(cfg, "data_dir", None):
            apply_charger(cfg.data_dir)          # (the charger may have gone in or out while CartShelf was closed)
            charger_watch(cfg.data_dir)          # the watcher runs only with a ", not charging" choice


def sleep_minutes(device) -> int:
    """After how many minutes without a button Knulli puts the handheld to sleep (for the Screensaver row's help)."""
    timer = device.conf.get(SLEEP_TIMER, "")
    return (int(timer) if timer.isdigit() and int(timer) >= 60 else SLEEP_S) // 60


# Display & Sound > Sleep after (owner, 2026-12-01: "can this be a setting we control in our menus? default to 15?"). No "never":
# the devices must be able to sleep (owner's rule). Kept in knulli.conf itself (Knulli's own key), so CartShelf has no copy to disagree.
SLEEP_CHOICES = (5, 10, 15, 30, 60)


def sleep_label(minutes: int) -> str:
    return "1 hour" if minutes == 60 else f"{minutes} min"


# "..., not charging" (owner's pick A, 2026-12-01: "while the sp is plugged in? ... I am sick of waking up the sp every time"): on the
# charger the SP doesn't sleep by itself, on battery after the time. Knulli's sleep hook does nothing while any
# /var/run/battery-saver/*.pause exists (memory only: gone at a reboot, never stuck on); CARTSHELF's own pause file is made and removed
# when the charger goes in or out (device/knulli/charger-pause.sh watch: blocked on `udevadm monitor`, no polling; it runs only while
# such a choice is set: charger_watch, below) and by CartShelf itself at start and when the row changes. <data>/AWAKE_FLAG is the setting, for that script too.
CHARGE_PAUSE = Path("/var/run/battery-saver/cartshelf-charging.pause")
AWAKE_FLAG = "awake-on-charger"
POWER = Path("/sys/class/power_supply")


def on_charger(power=None) -> bool:
    """Plugged in: a USB or mains supply that is online (the SP: axp2202-usb/online = 1; SP operator 2026-12-01), else a battery saying
    Charging or Full (as the bottom bar's battery icon reads it). The same rule as device/knulli/charger-pause.sh."""
    root = Path(power or POWER)
    try:
        supplies = sorted(d for d in root.iterdir() if d.is_dir())
    except OSError:
        return False

    def read(d, name):
        try:
            return (d / name).read_text(encoding="ascii", errors="replace").strip()
        except OSError:
            return ""
    for d in supplies:
        if read(d, "type") in ("USB", "Mains") and read(d, "online") == "1":
            return True
    return any(read(d, "status") in ("Charging", "Full") for d in supplies if (d / "capacity").is_file())


def awake_on_charger(data_dir) -> bool:
    return (Path(data_dir) / AWAKE_FLAG).is_file()


def apply_charger(data_dir, power=None, pause=None) -> bool:
    """The pause file as the setting and the charger say now; True when the sleep is paused. Never raises."""
    want = awake_on_charger(data_dir) and on_charger(power)
    pause = Path(pause or CHARGE_PAUSE)
    try:
        if want:
            pause.parent.mkdir(parents=True, exist_ok=True)
            pause.touch()
        else:
            pause.unlink(missing_ok=True)
    except OSError as exc:
        log.warning("charger pause not %s: %s", "made" if want else "removed", exc)
    return want


def row_options() -> list:
    """Sleep after's choices: (minutes, not while charging) -> words."""
    return ([((m, False), sleep_label(m)) for m in SLEEP_CHOICES]
            + [((m, True), f"{sleep_label(m)}, not charging") for m in SLEEP_CHOICES])


def row_value(app) -> tuple:
    return sleep_choice(app.device), awake_on_charger(app.cfg.data_dir)


def set_row(app, value) -> None:
    """The row changed: the time (knulli.conf), the charger rule (<data>/AWAKE_FLAG) and, on the handheld, the pause file at once."""
    minutes, charging = value
    if not control(app.cfg):
        set_control(app, True)                    # (changing it is the person choosing CartShelf's control: welcome.py)
    set_sleep(app.device, int(minutes), never=bool(getattr(app.cfg, "sleep_never", False)))
    flag = Path(app.cfg.data_dir) / AWAKE_FLAG
    try:
        if charging:
            flag.parent.mkdir(parents=True, exist_ok=True)
            flag.write_text("CartShelf: the SP doesn't sleep by itself while it is charging (Display & Sound > Sleep after).\n", encoding="utf-8")
        else:
            flag.unlink(missing_ok=True)
    except OSError as exc:
        log.warning("Sleep after's charger rule not saved: %s", exc)
    if getattr(app.device, "live", False):
        apply_charger(app.cfg.data_dir)
        charger_watch(app.cfg.data_dir)


def sleep_choice(device) -> int:
    """The row's value: Knulli's timer, as the nearest choice (a timer set by hand elsewhere shows as the closest one)."""
    m = sleep_minutes(device)
    return min(SLEEP_CHOICES, key=lambda c: (abs(c - m), c))


def set_sleep(device, minutes: int, never: bool = False) -> bool:
    """Sleep after `minutes` without a button (suspend), in knulli.conf; the daemon restarted only when the timer changed (it reads its
    timers only at start). True when it is saved."""
    minutes = min(SLEEP_CHOICES, key=lambda c: abs(c - int(minutes)))      # (only the choices: never 0, never "never")
    conf, ok = device.conf, True
    if not never and conf.get(SLEEP_MODE, "suspend") != "suspend":      # (the testing setting keeps its "none")
        ok = conf.set(SLEEP_MODE, "suspend") and ok
    if (conf.get(SLEEP_TIMER, "") or str(SLEEP_S)) != str(minutes * 60):         # (no key: Knulli's own default, 900 s)
        if not conf.set(SLEEP_TIMER, minutes * 60):
            return False
        device.run(DAEMON, "restart")
        log.info("Knulli's sleep: after %s minutes without a button", minutes)
    return ok


# System > Advanced > Never sleep (testing) (owner, 2026-12-01: "can we have a dev setting for never? ... for testing purposes? I am sick of
# waking up the sp every time"). Off by default; only the person switches it on (sessions never do). On: Knulli's extendedmode=none, so the SP
# never sleeps by itself (its power button still does); off: the sleep comes back with the Sleep after time. Kept in CartShelf's config, so
# the start-up sync knows this "none" is wanted.
NEVER_LABEL = "Never sleep (testing)"
NEVER_HELP = ("For testing: the handheld never goes to sleep by itself, so it uses battery the whole time. The power button still puts it "
              "to sleep. Off: it sleeps after the Sleep after time again.")


def set_never(app, on: bool) -> None:
    from .config import save_setting
    if not control(app.cfg):
        set_control(app, True)
    save_setting(app.cfg, "sleep_never", bool(on))
    app.device.conf.set(SLEEP_MODE, "none" if on else "suspend")
    log.info("Knulli's sleep: %s", "never by itself (testing setting on)" if on else "back on (testing setting off)")


def never_item(app):
    """The Advanced row (the SP only)."""
    from .menus import Item
    return Item(NEVER_LABEL, "toggle", get=lambda: bool(getattr(app.cfg, "sleep_never", False)), set=lambda v: set_never(app, v),
                help=NEVER_HELP)


# The watcher (device/knulli/charger-pause.sh watch: `udevadm monitor`, blocked on the kernel's events) runs ONLY while a ", not charging"
# choice is set (manager, 2026-12-01: the no-overhead rule; a plain "15 min" runs nothing). Started detached, in its own session, so it
# keeps the pause file in step while CartShelf is closed for a game; stopped with TERM when a plain time is chosen (it also ends by itself
# at the next power event once the choice is gone). Its pid file says whether it runs.
WATCH_PID = Path("/var/run/cartshelf-charger.pid")


def _script() -> Path:
    from .config import PROJECT_ROOT
    return PROJECT_ROOT / "device" / "knulli" / "charger-pause.sh"


def watching(pidfile=None, proc=Path("/proc")):
    """The watcher's pid while it runs, else None (a stale pid file, or that pid used again by something else: None)."""
    try:
        pid = int(Path(pidfile or WATCH_PID).read_text(encoding="ascii").strip())
        cmd = (Path(proc) / str(pid) / "cmdline").read_bytes()
    except (OSError, ValueError):
        return None
    return pid if b"charger-pause" in cmd else None


def charger_watch(data_dir, script=None, pidfile=None, proc=Path("/proc"), popen=None) -> str:
    """Start the watcher when the choice is set and it isn't running, stop it when the choice isn't set: "started", "stopped" or "".
    Never raises."""
    import os
    import signal
    import subprocess
    pid = watching(pidfile, proc)
    want = awake_on_charger(data_dir)
    try:
        if want and pid is None:
            (popen or subprocess.Popen)(["/bin/sh", str(script or _script()), "watch", str(data_dir)], stdin=subprocess.DEVNULL,
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            log.info("charger watch started (Sleep after: not charging)")
            return "started"
        if not want and pid is not None:
            os.kill(pid, signal.SIGTERM)
            log.info("charger watch stopped (Sleep after: a plain time)")
            return "stopped"
    except OSError as exc:
        log.warning("charger watch not %s: %s", "started" if want else "stopped", exc)
    return ""


def stop_charger_watch(pidfile=None, proc=Path("/proc")) -> bool:
    """The watcher stopped whatever the setting says (CartShelf's control switched Off). True when one was running. Never raises."""
    import os
    import signal
    pid = watching(pidfile, proc)
    if pid is None:
        return False
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError as exc:
        log.warning("charger watch not stopped: %s", exc)
        return False
    log.info("charger watch stopped (CartShelf doesn't control sleep)")
    return True
