"""CartShelf's side of the in-game menu: the System > Advanced row (owner 2026-12-01: "or we should have a setting to disable ingame
menu if they need to map the menu button"), RetroArch's network commands in knulli.conf while it is On, the pieces drawn before a game
(kit.prepare) and the watcher in "Stay open" mode (in "Close CartShelf" mode cartshelf-loop.sh starts it). SP only (the handheld
itself): nothing here does anything on a PC, a phone or in a dry run.
"""
from __future__ import annotations

import logging
import os
import subprocess
import time
import sys
from pathlib import Path

from . import retroarch

log = logging.getLogger(__name__)

KEY = "ingame_menu"
HELP = "Tap MENU in a game to pause it and open CartShelf's menu. Off: MENU is left to the game."
LOOK_KEY = "ingame_look"
RUN_KEY = "ingame_keep_running"      # (= watcher.RUN_KEY: the watcher reads it at each opening without importing this module)
RUN = "_run"
# One row (owner's pick A, 2026-12-04: "Fold into 'In-game menu'"; Advanced has no room for a row): what the game does behind the
# menu (Pause game, the default / Keep running, owner 2026-12-03) and the background (Themed, the default / Black, 2026-12-01).
# Settings from before map as they were: Themed -> Pause · Themed, Black -> Pause · Black, Off -> Off.
LOOKS = (("themed", "Pause · Themed"), ("black", "Pause · Black"), ("themed" + RUN, "Keep running · Themed"),
         ("black" + RUN, "Keep running · Black"), ("off", "Off"))
_PAUSE = "Tap MENU in a game to pause it and open CartShelf's menu"
_RUNS = ("Tap MENU in a game to open CartShelf's menu while the game and its sound keep running; your buttons work only the "
         "menu, and Save state saves the moment the menu closes")
ROW_HELPS = {
    "themed": _PAUSE + ", with your own wall or desk behind it.",
    "black": _PAUSE + " on a plain dark background.",
    "themed" + RUN: _RUNS + ". Your own wall or desk behind it.",
    "black" + RUN: _RUNS + ". A plain dark background.",
    "off": "MENU is left to the game: no CartShelf menu while you play.",
}


def on(cfg) -> bool:
    return getattr(cfg, KEY, True) is not False


def keep_running(cfg) -> bool:
    """In-game menu: Keep running (owner 2026-12-03): the game isn't frozen while the menu is open. Off (Pause game) by default."""
    return getattr(cfg, RUN_KEY, False) is True


def look(cfg) -> str:
    """The in-game menu's background: "themed" (the default: whatever theme the user is setting) or "black" (owner 2026-12-01)."""
    return "black" if getattr(cfg, LOOK_KEY, "themed") == "black" else "themed"


def here(cfg) -> bool:
    """The handheld itself (not a PC, a phone, a dry run or the demo)."""
    from .. import game_memory
    from ..config import on_device
    return game_memory.handheld(cfg) and on_device() and not getattr(cfg, "dry_run", False) and not getattr(cfg, "demo", False)


def apply(cfg, conf, guard=None) -> None:
    """knulli.conf: RetroArch listens for the menu's commands (save / load state, quit) while the setting is On AND the firewall rule
    that keeps them to the handheld itself is confirmed first (firewall.py: RetroArch listens on every interface; owner 2026-12-01,
    "no rule, no line"); else the line goes. Written only when it differs (read at every start and before every game)."""
    want = ""
    if on(cfg):
        from . import firewall
        if (guard or firewall.ensure)():
            want = "true"
    if (conf.get(retroarch.KNULLI_KEY, "") or "") != want:
        conf.set(retroarch.KNULLI_KEY, want)


def item(app):
    """System > Advanced > In-game menu  On / Off (under While playing)."""
    from ..config import save_setting
    from ..menus import Item
    cfg = app.cfg

    def put(v):
        save_setting(cfg, KEY, bool(v))
        apply(cfg, app.device.conf)
    return Item("In-game menu", "toggle", get=lambda: on(cfg), set=put, help=HELP)


def choice(cfg) -> str:
    """The row's value from the three settings: "off", else the background, + RUN with Keep running."""
    if not on(cfg):
        return "off"
    return look(cfg) + (RUN if keep_running(cfg) else "")


def row(app):
    """System > Advanced > In-game menu  Pause · Themed / Pause · Black / Keep running · Themed / Keep running · Black / Off: one row,
    the background (owner 2026-12-01: "it should use what ever theme the user is setting, but there should be a setting to go back
    to the black background") and the game behind the menu (owner 2026-12-03, Keep running; the fold: owner's pick A, 2026-12-04)
    chosen inline: Advanced is at its 8 rows, so neither has a row of its own. The help paragraph follows the choice. Off keeps
    the background and Pause / Keep running chosen before. The first-launch page keeps the plain On / Off (item)."""
    from ..config import save_setting
    from ..menus import Item
    cfg = app.cfg

    def put(v):
        if v != "off":
            base, run = (v[:-len(RUN)], True) if v.endswith(RUN) else (v, False)
            if base in ("themed", "black") and look(cfg) != base:
                save_setting(cfg, LOOK_KEY, base)
            if keep_running(cfg) != run:
                save_setting(cfg, RUN_KEY, run)
        if on(cfg) != (v != "off"):
            save_setting(cfg, KEY, v != "off")
            apply(cfg, app.device.conf)
        item.help = ROW_HELPS.get(v, ROW_HELPS["themed"])
    item = Item("In-game menu", "choice", options=list(LOOKS), get=lambda: choice(cfg), set=put,
                help=ROW_HELPS.get(choice(cfg), ROW_HELPS["themed"]))
    return item


def prepare(app, game) -> None:
    """Before a game starts: the firewall rule and the knulli.conf line again (the rule isn't stored and could be gone; Knulli copies
    the line into RetroArch's config as the game starts, after this), then its name and info line and the pre-drawn pieces
    (kit.py). Never fails a launch."""
    if not here(app.cfg):
        return
    try:
        apply(app.cfg, app.device.conf)
    except Exception as exc:          # noqa: BLE001
        log.warning("in-game menu: knulli.conf not checked: %s", exc)
    if not on(app.cfg):
        return
    try:
        from ..state import played_text
        from . import kit
        system = getattr(getattr(game, "system", None), "name", "") or ""
        played = played_text(app.state.play_secs(game.key)) if hasattr(app.state, "play_secs") else ""
        info = "  ·  ".join(w for w in (system, played) if w)
        from . import extras
        kit.prepare(app.cfg.data_dir, getattr(game, "title", "") or "", info, extras.game_data(app, game), panel=themed_panel(app))
    except Exception as exc:          # noqa: BLE001
        log.warning("in-game menu not prepared: %s", exc)


def themed_panel(app):
    """The themed look's still panel in this user's theme (R1, owner's pick 2026-12-01), or None (the plain panel): the user chose
    Black, or it can't be drawn."""
    if look(app.cfg) == "black":
        return None
    try:
        from . import themed
        return themed.from_app(app)
    except Exception as exc:          # noqa: BLE001 - the plain panel still works
        log.warning("in-game menu: the themed panel wasn't drawn (plain look): %s", exc)
        return None


def start(app):
    """"Stay open" mode: the watcher beside the game CartShelf waits for; None when it isn't wanted here. The caller stops it."""
    if not here(app.cfg) or not on(app.cfg):
        return None
    root = Path(__file__).resolve().parent.parent.parent
    quit_asked(app.cfg)                   # (an old mark is never this game's)
    from . import kit
    for mark in (LAYER_READY, LAYER_NONE):
        try:
            (kit.folder(app.cfg.data_dir) / mark).unlink()     # (an old mark is never this game's)
        except OSError:
            pass
    try:
        proc = subprocess.Popen([sys.executable, "-S", "-m", "cartshelf.ingame.watcher", "--data", str(app.cfg.data_dir)], cwd=str(root),
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as exc:
        log.warning("in-game menu watcher not started: %s", exc)
        return None
    wait_layer(app.cfg.data_dir, proc)
    return proc


def use_copy(cfg, cmd):
    """The launch command, its pad paths pointing at the button layer's copy when the layer is up: the real pad's node is hidden
    while it runs, so emulatorlauncher's -pNdevicepath (evmapy's hotkeys, standalone emulators) would name a node that isn't
    there (SP 5 12-18: the always-on layer moves the pad's node). Changed in place; returns it."""
    from . import kit
    try:
        copy = (kit.folder(cfg.data_dir) / LAYER_READY).read_text(encoding="utf-8").strip()
    except OSError:
        return cmd
    if not copy or not isinstance(cmd, list):
        return cmd
    for i in range(len(cmd) - 1):
        a = cmd[i]
        if isinstance(a, str) and a.startswith("-p") and a.endswith("devicepath") and not os.path.exists(str(cmd[i + 1])):
            log.info("launch: %s %s -> the layer's copy %s", a, cmd[i + 1], copy)
            cmd[i + 1] = copy
    return cmd


LAYER_READY = "layer-ready"               # (watcher.LAYER_READY)
LAYER_NONE = "layer-none"                 # (watcher.LAYER_NONE: none for this game, nothing to wait for)
LAYER_WAIT_S = 2.5                        # (the watcher's imports, then the layer's own start: ~0.5 s on the SP)


def wait_layer(data_dir, proc, wait_s: float = LAYER_WAIT_S, sleep=time.sleep, clock=time.monotonic) -> bool:
    """Every game but own-controls ones: wait (at most `wait_s`) until the watcher's button layer is up, so the game finds only the
    remapped copy of the pad when it starts. True when the layer said it is ready."""
    from . import kit
    ctl = kit.game_info(data_dir).get("controls") or {}
    if not isinstance(ctl, dict) or not ctl or ctl.get("own"):   # (an empty map too: a pass-through copy, so a change mid-game works at once, owner 12-18)
        return False
    ready, end = kit.folder(data_dir) / LAYER_READY, clock() + wait_s
    while clock() < end:
        if ready.exists():
            return True
        if (kit.folder(data_dir) / LAYER_NONE).exists() or proc is not None and proc.poll() is not None:
            break
        sleep(0.02)
    log.warning("button layer not ready: the game starts with the real pad")
    return False


QUIT_MARK = "quit-asked"


def quit_asked(cfg) -> bool:
    """The game was closed from the in-game menu (the watcher left the mark); the mark goes."""
    from . import kit
    mark = kit.folder(cfg.data_dir) / QUIT_MARK
    try:
        mark.unlink()
        return True
    except OSError:
        return False


DISP = "/dev/disp"


def clear_layer(disp: str = DISP, clear=None) -> bool:
    """The in-game menu's hardware layer (layer.py, ch0 lyr0) switched off if something left it on over the screen: a watcher killed
    with -9 or by the OOM killer, a power cut mid-menu. At CartShelf's start (SP only) and after a watcher that didn't end cleanly.
    Never the screen's own layer; nothing at all where there is no display engine. True when one was switched off."""
    import os
    if clear is None and not os.path.exists(disp):
        return False
    try:
        if clear is None:
            from . import layer
            clear = layer.clear_stray
        return bool(clear())
    except Exception as exc:          # noqa: BLE001 - CartShelf starts anyway
        log.warning("in-game menu: the hardware layer wasn't checked: %s", exc)
        return False


STOP_WAIT_S = 15.0         # > the watcher's close sweep after its Quit (procs.close_port: 8 s for the launcher, then TERM, 4 s, kill -9)


def stop(proc, clear=None, wait_s: float = STOP_WAIT_S) -> None:
    """The "Stay open" watcher: TERM (it gives the game, the pad and its layer back first, and finishes a Quit's close sweep), then
    kill. Any end but a clean 0: the layer is switched off from here."""
    if proc is None:
        return
    try:
        proc.terminate()
        proc.wait(timeout=wait_s)
    except Exception:                 # noqa: BLE001
        try:
            proc.kill()
            proc.wait(timeout=3)
        except Exception:             # noqa: BLE001
            pass
    if getattr(proc, "returncode", 0) != 0:
        clear_layer(clear=clear)


def end_layer(cfg) -> None:
    """After the game, on the handheld: the button layer ended if it is still up (a watcher that died leaves it running, the game
    keeps its buttons), and any pad node it couldn't put back is made again (remap.end)."""
    if not here(cfg):
        return
    try:
        from . import remap
        remap.end(cfg.data_dir, log=log.info)
    except Exception as exc:          # noqa: BLE001
        log.warning("button layer not ended: %s", exc)


def game_mark(cfg) -> str | None:
    """"Stay open": this game's own mark for its environment (leftovers.py), on the handheld only; None elsewhere."""
    if not here(cfg):
        return None
    from . import leftovers
    return leftovers.token()


def end_leftovers(mark, sweep=None) -> list:
    """After the game: whatever of it still runs (its mark in the environment) gets TERM, then kill -9 (G3 2026-12-04: StS2 left
    running with 422 MB after a Quit). Never CartShelf (this process, an ancestor of none of the game) or the system's own."""
    if not mark:
        return []
    kept: dict = {}
    try:
        if sweep is None:
            from . import leftovers
            done = leftovers.sweep(mark, kept=kept)      # (system daemons the game handed back stay: kept)
        else:
            done = sweep(mark)
    except Exception as exc:          # noqa: BLE001 - CartShelf comes back anyway
        log.warning("the game's leftovers weren't checked: %s", exc)
        return []
    if done or kept:
        from . import leftovers
        log.warning("%s", leftovers.line(done, kept))
    return done


def note_swaps(cfg) -> None:
    """"Stay open", before a game: which swaps are on, once an earlier game's own is off (swaps.py; the start loop does it otherwise)."""
    if not here(cfg):
        return
    try:
        from . import swaps
        for line in swaps.back(now=True):
            log.warning("%s", line)
        swaps.note()
        log.info("swap before the game: %s", swaps.words(swaps.read()))
    except Exception as exc:          # noqa: BLE001 - the launch goes on
        log.warning("swaps weren't noted before the launch: %s", exc)


def swaps_back(cfg, start: bool = False):
    """"Stay open", after a game: the compressed swap it left on goes off, beside CartShelf's return. `start`: CartShelf's own start, only
    when a note is still there: the one before was closed before it was done (SP 4 2026-12-28, very likely: a test restarted CartShelf
    after a killed game, and its swap stayed on for 14 minutes without a word). Returns the thread, or None."""
    if not here(cfg):
        return None
    from . import swaps
    if start and not os.path.exists(swaps.NOTE):
        return None

    def run():
        try:
            swaps.back(say=lambda line: log.info("%s", line))
        except Exception as exc:      # noqa: BLE001
            log.warning("the game's swap wasn't checked: %s", exc)
    import threading
    th = threading.Thread(target=run, name="swaps-back", daemon=True)
    th.start()
    return th


def one_listener(cfg):
    """After a game, and at CartShelf's start: Knulli's key service listens to each button device once again, not once more per game
    played (key_service.py). On a thread of its own, a few seconds later; returns it, or None."""
    if not here(cfg):
        return None

    def run():
        try:
            from . import key_service
            key_service.after(say=lambda line: log.info("%s", line))
        except Exception as exc:      # noqa: BLE001
            log.warning("the key service wasn't checked: %s", exc)
    import threading
    th = threading.Thread(target=run, name="key-service", daemon=True)
    th.start()
    return th


def end_old_games(cfg, sweep=None) -> list:
    """Before a game starts (handheld only): any game an earlier CartShelf started that still runs (its mark, whichever game) is
    ended first: TERM (CONT first, for one the in-game menu froze), then kill -9 (leftovers.sweep(ANY)). Gift SP 3, 2026-12-14:
    after a crash during a RetroArch game, the old RetroArch kept drawing into the screen beside the next picture ("two games at
    once"). Never CartShelf, the in-game watcher or the system's own (leftovers' spared list)."""
    if not here(cfg):
        return []
    from . import leftovers
    try:
        done = (sweep or leftovers.sweep)(leftovers.ANY)
    except Exception as exc:          # noqa: BLE001 - the launch goes on
        log.warning("old games weren't checked before the launch: %s", exc)
        return []
    if done:
        log.warning("before the launch: %s", leftovers.line(done))
    return done
