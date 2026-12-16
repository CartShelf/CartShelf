"""The quiet CartShelf update check at every start (owner, 2026-12-15: "every time you open CartShelf, it auto checks for a new
CartShelf update if it's on Wi-Fi. Wait for Wi-Fi to connect before you check. If nothing is found, do nothing. If there's an
update, a toast-style pop-up asks if they want to install it").

  0. only on a full power-on (owner, 2026-12-15 8:46 PM): once this boot's check is done (<data>/update/checked-boot holds
     /proc/sys/kernel/random/boot_id), a restart of CartShelf (after a crash, after Melee, recovery) and waking from sleep
     never check again; and only when the last answered look is more than EVERY ago (owner 8:47 PM: 6 hours;
     <data>/update/last-check, compared after Wi-Fi is up so the clock has synced; a time in the future counts as stale);
  1. after_start (self_update.after_start, the start-up screen is drawn, handheld only, not after a handed-over game): Wi-Fi
     off in the settings = nothing this boot; else a thread waits for a network (a default route in /proc/net/route, read every WAIT_STEP s for at most WAIT_MAX; never a program
     started, nothing on the network) and never while a game is on screen;
  2. then ONE look at GitHub's latest release (self_update.latest_release, the same as the System Information row). Nothing new,
     set aside, no answer, no Wi-Fi: nothing is shown, only a log line;
  3. something new: the offer waits until CartShelf is on the shelf / Systems page with nothing open, then the pop-up shows
     (in App.resume_prompt's place, so every "something is open" check already knows it). A presses made in the first
     GUARD seconds don't count (an A meant for a game must not install). A = Install, B = Not now (asked again at the next power-on, 6 h on);
  4. Install: the System Information row's own Updater downloads it (its row shows the progress too), a toast says how far,
     and once it is checked and staged CartShelf restarts into it as soon as nothing is open (never during a game).
A version already downloaded and staged (app.new) is offered as "Restart into X?" instead.
Never logged: a URL.
"""
from __future__ import annotations

import logging
import threading
import time
from pathlib import Path

import pygame

from . import self_update

log = logging.getLogger(__name__)

WAIT_STEP = 3.0          # seconds between looks for a network
WAIT_MAX = 600.0         # give up waiting for Wi-Fi after this (it checks again at the next start)
GUARD = 0.6              # presses this soon after the pop-up shows are ignored
TOAST_EVERY = 0.10       # a progress toast every 10 %
MARK = "cartshelf-update"   # App.resume_prompt = (MARK, UpdatePrompt): this module's pop-up, not a game's resume prompt
INSTALL, LATER = "install", "later"
ROUTES = Path("/proc/net/route")
BOOT_ID = Path("/proc/sys/kernel/random/boot_id")
EVERY = 6 * 3600          # no new look within 6 h of the last answered one (owner, 2026-12-15)
BOOT_MARK, LAST = "checked-boot", "last-check"


def boot_id(path: Path = BOOT_ID) -> str:
    try:
        return path.read_text(encoding="ascii", errors="replace").strip()
    except OSError:
        return ""


def _read(data_dir, name: str) -> str:
    try:
        return (self_update.folder(data_dir) / name).read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _write(data_dir, name: str, value: str) -> None:
    try:
        d = self_update.folder(data_dir)
        d.mkdir(parents=True, exist_ok=True)
        (d / name).write_text(value + "\n", encoding="utf-8")
    except OSError as exc:
        log.warning("update check: %s not written: %s", name, exc)


def checked_this_boot(data_dir, boot: str) -> bool:
    return bool(boot) and _read(data_dir, BOOT_MARK) == boot


def recently(data_dir, now: float) -> bool:
    """The last answered look was less than EVERY ago. A time in the future (a clock that wasn't set yet) is stale."""
    try:
        last = float(_read(data_dir, LAST))
    except ValueError:
        return False
    return 0 <= now - last < EVERY


def online(routes: Path = ROUTES) -> bool:
    """A default route on an interface other than lo: Wi-Fi is connected (no program started, nothing sent)."""
    try:
        lines = routes.read_text(encoding="ascii", errors="replace").splitlines()[1:]
    except OSError:
        return False
    for line in lines:
        f = line.split()
        if len(f) >= 3 and f[0] != "lo" and f[1] == "00000000":
            return True
    return False


def wanted(app) -> bool:
    return bool(getattr(app.cfg, "update_check", True))


def _wifi_off(app) -> bool:
    try:
        return app.device.conf.get("wifi.enabled") == "0"
    except Exception:  # noqa: BLE001 - unknown: wait for a network as usual
        return False


def after_start(app, opener=None, routes: Path = ROUTES, sleep=time.sleep, step: float = WAIT_STEP, wait_max: float = WAIT_MAX,
                boot_path: Path = BOOT_ID, clock=time.time) -> None:
    """Start the quiet check: once per power-on, at most every EVERY."""
    if getattr(app, "_update_check", None) is not None or not wanted(app):
        return
    data, boot = app.cfg.data_dir, boot_id(boot_path)
    if checked_this_boot(data, boot):
        log.info("update check: already done since this power-on (a restart or a wake): not again")
        return
    job = app._update_check = {"offer": None, "done": False, "shown": False, "installing": None, "told": 0.0}
    if _wifi_off(app):
        _write(data, BOOT_MARK, boot)
        job["done"] = True
        log.info("update check: Wi-Fi is off: nothing this power-on")
        return

    def work():
        try:
            waited = 0.0
            while not online(routes) or getattr(app, "game_running", False):
                if not getattr(app, "running", True):
                    return                       # CartShelf ends first: the next start (same boot) waits again
                if waited >= wait_max:
                    _write(data, BOOT_MARK, boot)
                    log.info("update check: no Wi-Fi within %d s: nothing this power-on", int(wait_max))
                    return
                sleep(step)
                waited += step
            if recently(data, clock()):
                _write(data, BOOT_MARK, boot)
                log.info("update check: the last look was under %d h ago: not again yet", EVERY // 3600)
                return
            staged = self_update.staged(data)
            try:
                info = self_update.latest_release(opener or self_update._opener)
            except Exception as exc:  # noqa: BLE001 - offline, no release, a damaged answer: nothing shown
                log.info("update check at start: no answer (%s)", type(exc).__name__)
                _write(data, BOOT_MARK, boot)
                return
            _write(data, LAST, f"{clock():.0f}")
            _write(data, BOOT_MARK, boot)
            v = info["version"]
            if v in self_update.failed_versions(app.cfg.data_dir) or not self_update.offered(v):
                log.info("update check at start: nothing new (latest %s, this %s)", v, self_update.name())
                return
            job["offer"] = {**info, "staged": staged == v}
            log.info("update check at start: CartShelf %s is out (this %s)%s", v, self_update.name(), ", already downloaded" if staged == v else "")
        finally:
            job["done"] = True

    threading.Thread(target=work, name="cartshelf-update-check", daemon=True).start()


def _free(app) -> bool:
    """On the shelf or the Systems page with nothing open and nothing moving: a pop-up may show, a restart may happen."""
    return (getattr(app, "mode", None) in ("home", "shelf") and not app.covered() and not getattr(app, "game_running", False)
            and not app.fx.blocking(app.t) and getattr(app, "scanning", None) is None and not getattr(app, "loading", None))


def tick(app) -> None:
    """Each frame (App.update), cheap: show the offer when the screen is free; follow an install; restart when it is ready."""
    job = getattr(app, "_update_check", None)
    if job is None:
        return
    if job["offer"] is not None and not job["shown"] and _free(app):
        job["shown"] = True
        app.resume_prompt = (MARK, UpdatePrompt(job["offer"]["version"], job["offer"]["staged"], job["offer"].get("size", 0)))
        log.info("update check: the pop-up for %s shows", job["offer"]["version"])
        return
    up = job["installing"]
    if up is None:
        return
    if up.state == "downloading":
        if up.progress - job["told"] >= TOAST_EVERY:
            job["told"] = up.progress
            app.notify(f"Downloading CartShelf {job['offer']['version']}: {int(up.progress * 100)}%", 3)
    elif up.state == "error":
        job["installing"] = None
        app.notify("The update didn't download. START > System Information tries again.", 5)
    elif up.state == "ready" and not up.busy and _free(app):
        job["installing"] = None
        log.info("update check: %s is ready: restarting into it", job["offer"]["version"])
        app.notify(f"Restarting into CartShelf {job['offer']['version']}...", 3, whole=True)
        self_update.restart(app)


def answer(app, choice: str) -> None:
    """A or B on the pop-up (App._resume_action hands it here)."""
    job = app._update_check
    offer = job["offer"]
    if choice != INSTALL:
        log.info("update check: Not now for %s (asked again at a later power-on)", offer["version"])
        return
    up = _updater(app)
    if offer["staged"]:
        up.refresh()
        job["installing"] = up                    # "ready": the restart follows at once
        return
    up.info, up.state = {k: offer[k] for k in ("version", "zip", "sha", "size", "notes") if k in offer}, "available"
    log.info("update check: Install pressed for %s", offer["version"])
    app.notify(f"Downloading CartShelf {offer['version']}...", 3)
    job["installing"], job["told"] = up, 0.0
    up.press(app)                                 # the row's own download: checked (SHA-256), staged, never the running copy


def _updater(app):
    """The System Information row's Updater (menus.update_rows), made here when the page hasn't been opened yet."""
    if getattr(app, "_updates", None) is None:
        from . import knulli_check
        app._updates = (knulli_check.Checker(app.device.os_version()), self_update.Updater(app.cfg.data_dir))
    return app._updates[1]


# -- the pop-up ---------------------------------------------------------------------------------------------------------------

class UpdatePrompt:
    """A small card like a toast, its two buttons in a row. Install is chosen first; A / B answer it."""

    CHOICES = (INSTALL, LATER)

    def __init__(self, version: str, staged: bool = False, size: int = 0, now: float | None = None):
        self.version, self.staged, self.size = version, staged, size
        self.index = 0
        self.since = time.monotonic() if now is None else now

    @property
    def choice(self) -> str:
        return self.CHOICES[self.index]

    def handle(self, action: str, now: float | None = None):
        """None while choosing; "install" / "later" when done."""
        if (time.monotonic() if now is None else now) - self.since < GUARD:
            return None                           # a press meant for what was under it
        if action in ("left", "right", "up", "down"):
            self.index = 1 - self.index
        elif action in ("a", "start"):
            return self.choice
        elif action == "b":
            return LATER
        return None

    def words(self) -> tuple:
        head = f"CartShelf {self.version} is out"
        if self.staged:
            return head, "It's downloaded. Restart into it now?", ("Restart", "Not now")
        mb = max(1, round(self.size / 1e6)) if self.size else 0
        return head, f"Install it now?{f' ({mb} MB)' if mb else ''} It restarts CartShelf when it's ready.", ("Install", "Not now")

    def draw(self, c: pygame.Surface) -> None:
        draw_prompt(c, self)


def draw_prompt(c: pygame.Surface, prompt: UpdatePrompt) -> None:
    """Toast-style: a card at the bottom, in the toast's colours (no dimmed screen), the shelf stays in view."""
    from . import menu_look as ml
    from .art import font, text
    from .scale import px as Px
    W, H = c.get_size()
    head, line, buttons = prompt.words()
    pad = Px(16)
    cw = min(W - Px(40), Px(620))
    ch = Px(118)
    card = pygame.Rect((W - cw) // 2, H - ch - Px(26), cw, ch)
    surf = pygame.Surface(card.size, pygame.SRCALPHA)
    pygame.draw.rect(surf, (18, 19, 26, 240), surf.get_rect(), border_radius=Px(14))
    pygame.draw.rect(surf, (84, 88, 104), surf.get_rect(), max(1, Px(2)), border_radius=Px(14))
    pygame.draw.rect(surf, ml.colour(3), (Px(10), Px(14), Px(5), ch - Px(28)), border_radius=Px(2))
    c.blit(surf, card.topleft)
    x = card.x + pad + Px(12)
    c.blit(text(Px(20), head, ml.CREAM), (x, card.y + pad - Px(2)))
    c.blit(text(Px(15), line, ml.GREY), (x, card.y + pad + Px(26)))
    bw, bh, by = Px(150), Px(36), card.bottom - pad - Px(36)
    for i, word in enumerate(buttons):
        r = pygame.Rect(x + i * (bw + Px(12)), by, bw, bh)
        chosen = i == prompt.index
        pygame.draw.rect(c, ml.colour(3) if chosen else (52, 55, 70), r, border_radius=Px(10))
        w = text(Px(17), word, ml.INK if chosen else ml.CREAM)
        c.blit(w, w.get_rect(center=r.center))
    hint = text(Px(13), "A choose    B not now", ml.GREY)
    c.blit(hint, hint.get_rect(bottomright=(card.right - pad, card.bottom - pad)))
