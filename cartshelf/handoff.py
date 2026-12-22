"""Close CartShelf while playing (owner, 2026-11-29, memory option #2: "I dont want users complaining that cartshelf is taking up their
SP hardware"). On the handheld, CartShelf can hand a game over to its start loop and quit, so the game gets its ~140-165 MB; the loop
(device/knulli/cartshelf-loop.sh) runs the game and starts CartShelf again, which comes back where the user was.

The way there (App.launch, `leave`): everything a launch does up to the game itself (resume, play count, the state saved), then into
<data>/handoff/: place.json (where the user is, the game, the awake clock and the boot it was read in), frame.rsc (the picture on the
screen, shown first on the way back), plain.sh (the command without the controller arguments, for an old emulatorlauncher that
refuses them) and last run.sh (the exact command with the game's environment): the loop runs a game only when run.sh is there and
CartShelf ended with EXIT. The loop writes result ("code start end avail", /proc/uptime at the game's start and end, MemAvailable)
and, for a remote launch, "exited <code>" to /tmp/cartshelf_launch.result at once.

The way back (`after_game` at start, `pick_up` once the library is there): the picture first, the shelf and game, the play time (awake
time from the launch to the game's end; sleep isn't play time, another boot isn't counted), what a launch's end does today
(App._game_ended: time chip, last played, RetroAchievements), the eject. A start after a game skips the quiet rescan and starts the
art preparation PREP_AFTER s later.

The picture stays up (`Hold`, owner 2026-11-29: "I dont like how the desk shows dark on game exit while loading for a sec", picked
"Show last picture") until the live shelf has drawn READY_FRAMES frames in a row without a stand-in cart (every visible cart's art is
there), a press, or HOLD_MAX s; then it fades into the live shelf in FADE s and the eject and time chip start. frame.rsc is the screen
the player left (`screen_left`: drawn again without the idle dim / lamp / screensaver over it), stamped with place.json's "wall" so an
old one is never shown, and deleted once read. A missing, old, damaged or wrong-size one: the usual start-up screen, as before.

A game that hangs (owner 2026-11-30, "Hold-key way back"): Knulli's own MENU + START double press ends it (knulli-softreset ->
knulli-es-swissknife --emukill: TERM, then kill -9), and the loop brings CartShelf back. A MENU + START press during the game leaves
handoff/exit-pressed (device/knulli/game-exit-key.sh, run by Knulli's key service while the loop marks handoff/playing); a game that
then ends with an error code has "forced=1" in the result: the way back is exactly a normal quit's (play time, eject), with no
message (owner 2026-11-30: "Quiet, no message"); only the logs say it (boot.log, cartshelf.log).

Memory (the "game memory" line): the stay-open way logs CartShelf's own memory before the game (game_memory.free). This way CartShelf
is gone while the game runs, so it logs MemAvailable on the way back: place.json's "mem" (just before CartShelf closed) and the
loop's result "avail" (kB, just before the game started).

Per game (owner 2026-12-01: "keep it running behind globally ... and then on sts2 ... a game setting for that game"): START > This
game > While playing, Default / Close CartShelf / Stay open, saved in config.json "game_memory_games" (game key -> "exit" / "stay";
Default = no entry); `chosen` = the game's own choice, else the global one. The loop always starts CartShelf ready for a handoff, so
a game set to Close CartShelf is handed over even when the global setting is Stay open.

It happens only when every gate is open (`mode`): the setting (`chosen`: the game's, else cfg.game_memory, "exit"), the loop's CARTSHELF_HANDOFF=1, the handheld,
no dry run, no handoff-off file (the loop writes it when CartShelf didn't come back), and no background job (`busy`: those would be cut
off). Otherwise the game runs inside CartShelf as before, with game_memory.free (option #1)."""
from __future__ import annotations

import json
import logging
import os
import shlex
import struct
import threading
import time
from .record import record   # (not dataclasses: no exec() at import, 4b)
from pathlib import Path

log = logging.getLogger(__name__)

EXIT = 75                 # CartShelf ended to hand a game over (the loop's sign)
FOLDER = "handoff"
FRAME = "frame.rsc"       # the screen the player left: FRAME_HEAD, then w * h RGB bytes
FRAME_HEAD = struct.Struct("<4sIId")      # b"CSF2", width, height, the handoff's place.json "wall" (an old picture never shows)
FRAME_MAGIC = b"CSF2"
READY_FRAMES = 2          # live frames in a row without a stand-in cart: the shelf is there, the picture goes
HOLD_MAX = 3.0            # s: the picture never stays longer (a cart whose art never comes)
FADE = 0.2                # s: the picture fades into the live shelf
REHEARSE = (0.2, 0.45, 0.7, 0.95)   # points of the eject drawn once behind the picture before it goes (`rehearse`; owner 2026-12-02:
                                    # the eject's first frames took 0.35-0.5 s each on the SP; what they make is made unseen)
OFF = "handoff-off"       # the loop: CartShelf didn't come back after a game; launches stay inside until a newer app
PREP_AFTER = 20.0         # s after a start after a game: the art preparation begins
JOB_THREADS = {"quiet-rescan", "rescan", "device-job", "moonlight-pair", "trash-look", "art-download",
               "cartshelf-update", "knulli-update"}   # self_update / knulli_check (2026-12-01)
SETTING = [("exit", "Close CartShelf"), ("stay", "Stay open")]
CHOICES = ("exit", "stay")
GAMES = "game_memory_games"   # config.json: game key -> "exit" / "stay", this game's own While playing (START > This game)
SETTING_HELP = {"exit": "While a game runs, CartShelf closes so the game gets all the memory, and opens again where you were "
                        "(a few seconds).",
                "stay": "CartShelf stays open behind the game and is back at once; it lets go of what it can while the game runs."}


def folder(cfg) -> Path:
    return Path(cfg.data_dir) / FOLDER


def game_choice(cfg, game) -> str:
    """This game's own While playing: "exit", "stay", or "" (Default: the global setting)."""
    own = getattr(cfg, GAMES, None)
    key = getattr(game, "key", None)
    got = own.get(key) if isinstance(own, dict) and isinstance(key, str) else None
    return got if got in CHOICES else ""


def chosen(cfg, game=None) -> str:
    """What While playing says for this game: its own choice, else the global one ("exit" / "stay")."""
    got = game_choice(cfg, game) if game is not None else ""
    if got:
        return got
    value = getattr(cfg, "game_memory", "exit")
    return value if value in CHOICES else "exit"


def set_game(cfg, game, value: str) -> None:
    """This game's While playing: "exit" / "stay", or "" = Default (its entry goes)."""
    from .config import save_setting
    own = getattr(cfg, GAMES, None)
    own = {k: v for k, v in own.items() if isinstance(k, str) and k != game.key and v in CHOICES} if isinstance(own, dict) else {}
    if value in CHOICES:
        own[game.key] = value
    save_setting(cfg, GAMES, own)


def mode(cfg, environ=None, game=None) -> str:
    """"exit" when this launch (of `game`, None = the global setting only) may hand the game to the loop, else "stay"."""
    from . import game_memory
    env = os.environ if environ is None else environ
    if chosen(cfg, game) != "exit" or env.get("CARTSHELF_HANDOFF") != "1":
        return "stay"
    if getattr(cfg, "dry_run", False) or getattr(cfg, "demo", False) or not game_memory.handheld(cfg):
        return "stay"
    if (Path(cfg.data_dir) / OFF).exists():
        return "stay"
    return "exit"


def busy(app):
    """What would be cut off by quitting now, or None."""
    job = getattr(app, "job", None)
    if job is not None and getattr(job, "is_alive", lambda: False)():
        return "art download"
    if getattr(app, "scanning", None) is not None:
        return "rescan"
    quiet = getattr(app, "_quiet", None)
    if quiet is not None and not quiet.get("done"):
        return "background rescan"
    bg = getattr(app, "_bg", None)
    if bg is not None and not bg.get("finished"):
        return bg.get("label") or "device job"
    for t in threading.enumerate():
        if t.name in JOB_THREADS and t.is_alive():
            return t.name
    return None


def boot_id() -> str:
    try:
        return Path("/proc/sys/kernel/random/boot_id").read_text(encoding="ascii").strip()
    except OSError:
        return ""


def uptime() -> float | None:
    """/proc/uptime's first number (CLOCK_BOOTTIME: counts sleep too), or None."""
    try:
        return float(Path("/proc/uptime").read_text(encoding="ascii").split()[0])
    except (OSError, ValueError, IndexError):
        return None


def since_end(record, now_up=None) -> float | None:
    """ms from the handed-over game's end (the loop's result) to now, or None when either is unknown (start_steps.py's first step)."""
    end = ((record or {}).get("result") or {}).get("end")
    now_up = uptime() if now_up is None else now_up
    if end is None or now_up is None:
        return None
    return 1000 * max(0.0, now_up - end)


def _script(cmd) -> str:
    from . import launcher
    lines = ["#!/bin/bash", "# written by CartShelf for its start loop (handoff.py): the game, as launcher.run starts it"]
    for key, value in launcher.DEVICE_ENV.items():      # launcher.game_env: Knulli's values where they are missing (HOME=/ too)
        test = f'[ -z "${key}" ] || [ "${key}" = / ]' if key == "HOME" else f'[ -z "${key}" ]'
        lines.append(f"{test} && export {key}={shlex.quote(value)}")
    cwd = getattr(cmd, "cwd", None)
    if cwd:
        lines.append(f"cd {shlex.quote(str(cwd))} || exit 127")
    lines.append("exec " + " ".join(shlex.quote(str(a)) for a in cmd))
    return "\n".join(lines) + "\n"


def _write(path: Path, data, binary=False) -> None:
    from . import safe_fs
    tmp = path.with_name(path.name + ".part")
    if binary:
        tmp.write_bytes(data)
    else:
        tmp.write_text(data, encoding="utf-8", newline="\n")
    safe_fs.replace(tmp, path)


def place_of(app, game) -> dict:
    shelf = getattr(app, "shelf", None) if app.mode == "shelf" else None
    home = app.shelves[app.home_i].id if 0 <= getattr(app, "home_i", -1) < len(app.shelves) else None
    return {"game": game.key, "title": game.title, "mode": app.mode, "shelf": getattr(shelf, "id", None), "home": home}


def screen_left(app):
    """The library as the player left it: the last frame on the canvas, or, when the idle dim, the lamp or the screensaver was over it
    (a remote launch while nobody touched the handheld), the same screen drawn again without them. None when it can't be drawn."""
    saver = getattr(app, "saver", None)
    from . import night_light
    import pygame
    if getattr(app, "lamp", None) is None and not getattr(saver, "active", False):
        due = getattr(app, "_tint_due", None)
        if not due:
            return app.canvas
        surf = app.canvas.copy()             # the night light was put on as the frame was shown: the kept picture has it in it
        night_light.tint(surf, due)
        return surf
    try:
        surf = app.canvas.copy()
        app.renderer.draw(surf, app)
        tint = app.warmth_tint()
        if tint:
            night_light.tint(surf, tint)
        return surf
    except Exception as exc:  # noqa: BLE001 - a picture must never stop a launch
        log.warning("game handoff: the screen not drawn again for the way back: %s", exc)
        return None


def _frame_bytes(surf, stamp: float) -> bytes:
    import pygame
    return FRAME_HEAD.pack(FRAME_MAGIC, *surf.get_size(), stamp) + pygame.image.tobytes(surf, "RGB")


def leave(app, game, cmd, remote: bool = False) -> bool:
    """Hand this launch to the loop: the files, the picture on the screen; True when all of it is written (then App ends with EXIT)."""
    from . import awake, game_memory, launcher
    import pygame
    d = folder(app.cfg)
    try:
        d.mkdir(parents=True, exist_ok=True)
        for old in ("run.sh", "plain.sh", "result", "remote", FRAME):
            (d / old).unlink(missing_ok=True)
        place = {"version": 1, **place_of(app, game), "awake": awake.now(), "boot": boot_id(), "wall": time.time(),
                 "mem": game_memory.available_mb()}
        _write(d / "place.json", json.dumps(place))
        pic = screen_left(app)
        if pic is not None:                             # (none: the usual start-up screen on the way back)
            _write(d / FRAME, _frame_bytes(pic, place["wall"]), binary=True)
        if remote:
            _write(d / "remote", "1\n")
        plain = [a for i, a in enumerate(cmd) if not launcher._is_pad_arg(cmd, i)]
        if len(plain) != len(cmd):
            _write(d / "plain.sh", _script(plain))
        _write(d / "run.sh", _script(cmd))
    except (OSError, pygame.error) as exc:
        log.warning("game handoff not written, the game runs inside CartShelf: %s", exc)
        for name in ("run.sh", "plain.sh"):
            try:
                (d / name).unlink(missing_ok=True)
            except OSError:
                pass
        return False
    log.info("game handoff: %s; CartShelf closes while it runs", game.title)
    return True


def after_game(cfg, environ=None):
    """At start: the last handoff's record ({"place", "result"}) when the loop started us after a game, else None. Never raises."""
    env = os.environ if environ is None else environ
    if env.get("CARTSHELF_AFTER_GAME") != "1":
        return None
    d = folder(cfg)
    try:
        place = json.loads((d / "place.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    result = {}
    try:
        for part in (d / "result").read_text(encoding="ascii").split():
            k, _, v = part.partition("=")
            result[k] = float(v)
    except (OSError, ValueError):
        pass
    return {"place": place, "result": result} if isinstance(place, dict) else None


@record
class Hold:
    """The picture the player left, over the live shelf until that is ready (App._held; `over` each frame)."""
    pic: object                     # pygame.Surface
    shown: float                    # time.monotonic() when it went up
    end: float | None = None        # /proc/uptime at the game's end (the loop's result), for the log
    first: float | None = None      # the first live frame (HOLD_MAX counts from here: the start-up before it is seconds on the SP)
    fade_at: float | None = None    # when the live shelf took over
    clean: int = 0                  # live frames in a row without a stand-in cart
    eject: tuple | None = None      # (game key, seconds): the eject, started when the picture goes
    rehearsed: bool = False         # the eject drawn once behind the picture (`rehearse`)


def _read_frame(path: Path, size, stamp):
    """The picture's surface, or None (missing, damaged, another size, from another handoff). Never raises."""
    import pygame
    try:
        data = path.read_bytes()
        magic, w, h, at = FRAME_HEAD.unpack_from(data)
        if magic != FRAME_MAGIC or (w, h) != tuple(size) or len(data) != FRAME_HEAD.size + w * h * 3 or stamp is None or at != stamp:
            return None
        return pygame.image.frombytes(data[FRAME_HEAD.size:], (w, h), "RGB")
    except (OSError, ValueError, struct.error, pygame.error, AttributeError, TypeError):
        return None


def show_frame(app, record) -> bool:
    """The picture that was on the screen at the handoff, at once (before the library loads); it stays up as App._held until the live
    shelf is ready (`over`). The file goes once read, shown or not."""
    import pygame
    path = folder(app.cfg) / FRAME
    place = (record or {}).get("place") or {}
    pic = _read_frame(path, app.canvas.get_size(), place.get("wall"))
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass
    if pic is None:
        return False
    try:
        if pygame.display.get_surface() is not None:
            pic = pic.convert()                         # (the display's format: the fade's blits are quicker)
        app.canvas.blit(pic, (0, 0))
        app.present()
        pygame.event.pump()
    except pygame.error:
        return False
    app._held = Hold(pic, time.monotonic(), end=((record or {}).get("result") or {}).get("end"))
    now_up = uptime()
    if app._held.end is not None and now_up is not None:
        log.info("after the game: the last picture shown %.0f ms after the game ended", 1000 * max(0.0, now_up - app._held.end))
    return True


def over(app, standins: int, now: float | None = None) -> None:
    """End of App.render, while App._held: the picture over the live frame until that frame is ready (`standins`: the stand-in carts
    it drew), then the fade. A frame that is not ready is never seen."""
    h = getattr(app, "_held", None)
    if h is None:
        return
    now = time.monotonic() if now is None else now
    if h.fade_at is None:
        if h.first is None:
            h.first = now
        h.clean = h.clean + 1 if standins == 0 else 0
        why = "ready" if h.clean >= READY_FRAMES else "timed out" if now - h.first >= HOLD_MAX else None
        if why is None:
            app.canvas.blit(h.pic, (0, 0))
            return
        if why == "ready" and h.eject is not None and not h.rehearsed:
            h.rehearsed = True
            rehearse(app, h.eject)          # behind the picture: this frame still shows it, the next one lets go
            app.canvas.blit(h.pic, (0, 0))
            return
        let_go(app, why, now)
        h = app._held
        if h is None:
            return
    k = (now - h.fade_at) / FADE
    if k >= 1:
        app._held = None
        return
    h.pic.set_alpha(max(0, min(255, round(255 * (1 - k)))))
    app.canvas.blit(h.pic, (0, 0))


def rehearse(app, eject) -> int:
    """Draw the eject at REHEARSE points once, under the picture (which is put back over the canvas after): the cart at its slot sizes,
    the bar sliding, whatever those frames make for the first time is made now, unseen, so the eject itself runs smoothly (owner
    2026-12-02, picked D: on the SP its first two frames took 0.35-0.5 s each). Nothing stays: the animation clock and the effects are
    put back. Returns the frames drawn."""
    key, secs = eject
    if not getattr(app.cfg, "animations", True) or app.mode != "shelf" or app.game is None or app.game.key != key:
        return 0
    from . import slot_show
    t, drawn = app.t, 0
    fx = app.fx.add("eject", t - slot_show.SEATED * secs, secs, key=key, played=slot_show.depth())
    try:
        for p in REHEARSE:
            app.t = fx.start + p * secs
            app._render_live()
            drawn += 1
    except Exception:  # noqa: BLE001 - a head start must never stop the way back
        log.exception("after the game: the eject not drawn ahead")
    finally:
        app.t = t
        if fx in app.fx.items:
            app.fx.items.remove(fx)
    return drawn


def let_go(app, why: str, now: float | None = None) -> None:
    """The live shelf takes over from the picture: the log line, the eject and the time chip from here; the fade (none with
    animations off)."""
    h = getattr(app, "_held", None)
    if h is None or h.fade_at is not None:
        return
    now = time.monotonic() if now is None else now
    h.fade_at = now
    held = 1000 * (now - h.shown)
    now_up = uptime()
    if h.end is not None and now_up is not None:
        log.info("after the game: the live shelf replaced the last picture %.0f ms after the game ended (held %.0f ms, %s)",
                 1000 * max(0.0, now_up - h.end), held, why)
    else:
        log.info("after the game: the live shelf replaced the last picture (held %.0f ms, %s)", held, why)
    if h.eject is not None:
        key, secs = h.eject
        h.eject = None
        if app.mode == "shelf" and app.game is not None and app.game.key == key:
            from . import slot_show
            app.fx.add("eject", app.t - slot_show.SEATED * secs, secs, key=key, played=slot_show.depth())
    chip = getattr(app, "time_chip", None)
    if chip is not None:
        chip.start = None                               # (it starts once the cart is out, not behind the picture)
    if not getattr(app.cfg, "animations", True):
        app._held = None


def played(record, now_mono=None, now_up=None, boot=None):
    """(seconds played, wall-clock end) of the handed-over game: awake time from the launch to the game's end, or (None, None) when it
    can't be known (another boot, no end in the result)."""
    from . import awake
    place, result = record["place"], record["result"]
    end_up = result.get("end")
    now_up = uptime() if now_up is None else now_up
    if end_up is None or now_up is None or (boot if boot is not None else boot_id()) != place.get("boot"):
        return None, None
    since_end = max(0.0, now_up - end_up)              # (CartShelf's restart: no sleep in it)
    now_mono = awake.now() if now_mono is None else now_mono
    secs = max(0.0, now_mono - since_end - float(place.get("awake", now_mono)))
    return secs, time.time() - since_end


def pick_up(app, record) -> None:
    """Back after a handed-over game: where the user was, then what the end of a launch does. The record's files go first."""
    from . import anim, launcher
    d = folder(app.cfg)
    for name in ("place.json", "result", "remote", "run.sh", "plain.sh", FRAME):
        try:
            (d / name).unlink(missing_ok=True)
        except OSError:
            pass
    place, result = record["place"], record["result"]
    memory(place, result)
    ids = [s.id for s in app.shelves]
    if place.get("home") in ids:
        app.home_i = ids.index(place["home"])
        app.home_cam = float(app.home_i)
    game = None
    if place.get("mode") == "shelf" and place.get("shelf") in ids:
        app.mode = "home"
        app.enter_shelf(ids.index(place["shelf"]))
        app.shelf_t = 1.0
        app.fx.items.clear()                            # no shelf opening, no name: the shelf was never left (as today's return)
        app.shelf_label = None
        keys = [g.key for g in app.shelf.games]
        if place.get("game") in keys:
            app.set_index(keys.index(place["game"]))
            app.cam = float(app.index)
            game = app.game
    elif place.get("mode") == "home":
        app.mode = "home"
    if game is None:                                    # (a shelf that is gone now: the game itself is enough for its time)
        game = next((g for s in app.shelves for g in s.games if g.key == place.get("game")), None)
    code = result.get("code")
    launcher.LAST_EXIT[0] = None if code is None else int(code)
    if game is None or code is None:
        log.info("after the game: %s, its record incomplete (code %s): nothing counted", place.get("title"), code)
        return
    secs, end = played(record)
    started = float(place.get("wall", time.time()))
    app.last_game = (started, end if end is not None else time.time())
    forced = bool(result.get("forced"))                 # MENU + START pressed, then an error end (Knulli's double press): an end, not an error
    ok = int(code) == 0 or forced
    log.info("after the game: %s, exit code %s%s, %s s played", place.get("title"), int(code),
             " (closed with MENU + START)" if forced else "", "?" if secs is None else round(secs))
    app._game_ended(game, ok, "" if ok else f"Emulator exited with code {int(code)}", secs if secs is not None else 0.0)
    if ok and app.cfg.animations and app.mode == "shelf" and app.game is not None and app.game.key == game.key:
        from . import slot_show
        s = anim.EJECT[anim.kind_of(game.system.media)]
        held = getattr(app, "_held", None)
        if held is not None and held.fade_at is None:
            held.eject = (game.key, s)                  # behind the picture it would be over unseen: it starts when the picture goes
        else:
            app.fx.add("eject", app.t - slot_show.SEATED * s, s, key=game.key, played=slot_show.depth())


def memory(place, result) -> None:
    """cartshelf.log's "game memory" line for a handed-over game: MemAvailable just before CartShelf closed (place.json "mem", MB)
    and just before the game started (the loop's result "avail", kB). Nothing when either is unknown (not Linux, an old loop)."""
    before, avail = place.get("mem"), result.get("avail")
    if isinstance(before, (int, float)) and avail is not None:
        log.info("game memory: %.0f MB -> %.0f MB available for the game (CartShelf closed while it ran)", before, avail / 1024)


SHOWN = "first-frame"   # written at the first frame after a game: the start loop stops waiting for it (its FIRST_FRAME_S)


def loop_waits(environ=None):
    """None, unless the start loop started us after a game: then it waits for our first frame, whether or not the game's record can be
    read. Returned: the loop's file in RAM to write then (CARTSHELF_FIRST_FRAME, /tmp/cartshelf_first_frame; "" from an older loop)."""
    env = os.environ if environ is None else environ
    if env.get("CARTSHELF_AFTER_GAME") != "1":
        return None
    return env.get("CARTSHELF_FIRST_FRAME", "")


def shown(cfg, ram: str = "") -> bool:
    """At the first frame of a start after a game (loop_waits): tell the start loop CartShelf came back (owner 2026-12-03: after
    StS2's 20:01 end CartShelf hung before its first frame, until a power-off). Also with no readable record: without it the loop
    would end a CartShelf that is fine. Two places, either one counts: `ram` (/tmp: written even with the card full or read-only)
    and DATA/handoff/SHOWN. True when at least one was written."""
    done = False
    for path in ([Path(ram)] if ram else []) + [folder(cfg) / SHOWN]:
        try:
            if path.parent == folder(cfg):
                path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("1\n", encoding="utf-8")
            done = True
        except OSError as exc:
            log.warning("after the game: %s not written: %s", path, exc)
    return done


def first_frame(app, record) -> None:
    """perf.log / cartshelf.log: how long the way back took, from the game's end to CartShelf's first frame."""
    end_up, now_up = record["result"].get("end"), uptime()
    if end_up is not None and now_up is not None:
        log.info("after the game: first frame %.0f ms after the game ended", 1000 * max(0.0, now_up - end_up))


def setting_item(app):
    """System > Advanced: one row, on the handheld only."""
    from .config import save_setting
    from .menus import Item
    cfg = app.cfg

    def put(v):
        save_setting(cfg, "game_memory", v)
        item.help = SETTING_HELP[v]
    value = getattr(cfg, "game_memory", "exit")
    item = Item("While playing", "choice", options=SETTING, get=lambda: getattr(cfg, "game_memory", "exit"), set=put,
                help=SETTING_HELP.get(value, SETTING_HELP["exit"]))
    return item


def game_item(app, game):
    """START > This game > While playing (owner 2026-12-01): Default (the global setting, in its words) / Close CartShelf / Stay open,
    for this game only. On the handheld only, as the global row."""
    from .menus import Item
    cfg = app.cfg
    words = dict(SETTING)

    def options():
        return [("", f"Default: {words[chosen(cfg)]}")] + SETTING

    def help_words():
        return f"For this game only. Default follows System > Advanced > While playing (now: {words[chosen(cfg)]})."
    return Item("While playing", "choice", options=options(), get=lambda: game_choice(cfg, game),
                set=lambda v: set_game(cfg, game, v), help=help_words())
