"""Remote test commands on the handheld (owner-approved, 2026-11-22), next to the remote-launch hook.

A test session writes ONE command to /tmp/cartshelf_cmd (e.g. `echo ping > /tmp/cartshelf_cmd`);
CartShelf reads it at most every CHECK_EVERY seconds, deletes it, logs it, runs it and writes one
line to /tmp/cartshelf_cmd.result (replaced whole, via .tmp + rename):
  "ok ..."          it ran (ping: "ok <profile> <screen>"; restart: "ok restarting";
                    selftest: "ok SELFTEST: N passed, W warnings, F failed", after about a minute)
  "error <reason>"  refused: empty / several lines / unknown command / bad arguments / a game is
                    running / the request was written while a game was running
Device profiles only: on a PC the channel doesn't exist (Channel(None)), so nothing is read.

Adding a command: write `def _name(app, args, reply)` and decorate it with @command("name", "help").
`reply(line)` writes the result; a command that ends CartShelf (restart) replies BEFORE doing it.
Ideas for later (not built): `screenshot`, `open <menu>`. `selftest` blocks CartShelf while it runs
(like the diagnostics), then leaves its result page open.
"""
from __future__ import annotations

import logging
from pathlib import Path

log = logging.getLogger(__name__)

REQUEST, RESULT = "cartshelf_cmd", "cartshelf_cmd.result"
CHECK_EVERY = 0.5
MAX_LEN = 200
COMMANDS: dict = {}      # name -> (function(app, args, reply), help)


def command(name: str, help_text: str):
    def add(fn):
        COMMANDS[name] = (fn, help_text)
        return fn
    return add


def parse(text: str):
    """(name, args) or (None, reason). One command, one line; the name is case-insensitive."""
    text = (text or "").strip()
    if not text:
        return None, "empty request"
    if "\n" in text or "\r" in text:
        return None, "one command per request"
    if len(text) > MAX_LEN:
        return None, "request too long"
    name, *args = text.split()
    name = name.lower()
    if name not in COMMANDS:
        return None, f"unknown command {name!r} (known: {', '.join(sorted(COMMANDS))})"
    return name, args


def screen(app) -> str:
    """What's on screen now, as one word or two (for ping)."""
    ld = getattr(app, "loading", None)
    if ld:
        return "launch-error" if ld.get("error") else "loading"
    if getattr(app, "wizard", None) is not None:
        return "button-setup"
    if getattr(app, "scanning", None) is not None:
        return "rescan"
    if getattr(app, "desk_editor", None) is not None:
        return "desk-editor"
    if getattr(app, "studio", None) is not None:
        return "cart-editor"
    if getattr(app, "search", None) is not None:
        return "search"
    if getattr(app, "entry", None) is not None:
        return "keyboard"
    menu = getattr(app, "menu", None)
    if menu is not None:
        return "menu:" + "-".join(str(getattr(menu, "title", "?")).lower().split())
    if app.mode == "shelf" and app.shelf is not None:
        return f"shelf:{app.shelf.id}"
    return "systems"


@command("ping", "reply ok, the profile and what's on screen")
def _ping(app, args, reply):
    if args:
        return reply("error ping takes no arguments")
    reply(f"ok {app.cfg.profile} {screen(app)}")


@command("restart", "restart the handheld exactly like START > Quit > Reboot")
def _restart(app, args, reply):
    if args:
        return reply("error restart takes no arguments")
    reply("ok restarting")          # first: CartShelf ends as the restart starts
    app.reboot()


@command("selftest", "run the settings self-test; replies its summary (report: system/retroshelf/selftest.txt)")  # RENAME-STEP2
def _selftest(app, args, reply):
    if args:
        return reply("error selftest takes no arguments")
    summary = app.run_selftest()
    reply(f"ok {summary}" if summary else "error selftest wrote no report (see selftest.log)")


def report_summary(path, since: float | None = None):
    """The diagnostics report's count line ("20 passed, 1 warnings, 2 failed"), or None when there is none
    (or the report is older than `since`, a time.time())."""
    import re
    try:
        if since is not None and Path(path).stat().st_mtime < since - 1:
            return None
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    found = re.findall(r"^\s*(\d+ passed, \d+ warnings?, \d+ failed)\s*$", text, re.M)
    return found[-1] if found else None


@command("diagnostics", "run the diagnostics exactly like START > System > Diagnostics; replies the counts "
                        "(report: system/retroshelf/diagnostics.txt)")  # RENAME-STEP2
def _diagnostics(app, args, reply):
    """Manager, 2026-11-22: the SP operator can't press buttons, and the launch hook refuses the hidden
    Diagnostics port. Runs like the menu item (CartShelf lets go of the screen; about a minute)."""
    if args:
        return reply("error diagnostics takes no arguments")
    import time
    started = time.time()
    app.run_diagnostics()
    summary = report_summary(app.cfg.data_dir / "diagnostics.txt", since=started)
    reply(f"ok {summary}" if summary else "error diagnostics wrote no new report (see cartshelf.log)")


class Channel:
    """The command file in `folder` (/tmp on the device; None = off, e.g. any PC profile)."""

    def __init__(self, folder):
        self.folder = Path(folder) if folder else None
        self.checked = -1.0

    def reply(self, line: str) -> None:
        try:
            out = self.folder / RESULT
            tmp = out.with_suffix(".tmp")
            tmp.write_text(line + "\n", encoding="utf-8")
            from . import safe_fs
            safe_fs.replace(tmp, out)   # retried: Windows may hold the file a moment
        except OSError as exc:
            log.warning("remote command result not written: %s", exc)

    def check(self, app, now: float) -> None:
        if self.folder is None or now - self.checked < CHECK_EVERY:
            return
        self.checked = now
        req = self.folder / REQUEST
        try:
            if not req.exists():
                return
            written = req.stat().st_mtime
            text = req.read_text(encoding="utf-8", errors="replace")
            req.unlink()
        except OSError as exc:
            log.warning("remote command unreadable: %s", exc)
            return
        log.info("remote command: %r", text.strip()[:MAX_LEN])
        if getattr(app, "game_running", False) or getattr(app, "playing", None):
            return self._refuse("a game is running")
        window = getattr(app, "last_game", None)       # (start, end) wall-clock of the last game
        if window and window[0] <= written <= window[1]:
            return self._refuse("a game was running when this was sent")
        name, args = parse(text)
        if name is None:
            return self._refuse(args)
        try:
            COMMANDS[name][0](app, args, self.reply)
        except Exception as exc:     # a test command must never take CartShelf down
            log.exception("remote command %s failed", name)
            self.reply(f"error {name} failed: {exc}")

    def _refuse(self, reason: str) -> None:
        log.warning("remote command refused: %s", reason)
        self.reply(f"error {reason}")
