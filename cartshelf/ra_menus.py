"""Accounts > RetroAchievements page and the progress job's owner (2026-11-22; new file, the functionality
session wires it in: see the hook note in the manager notes folder).

The page (page(app)):
  handheld (Knulli): Enable / Username / Password / Hardcore mode (Knulli's own emulator sign-in, written to
      knulli.conf exactly as menus.achievements did) + Web API key / Test sign-in / Update achievements = 7 rows.
  PC and Android: CartShelf never writes emulator configs there (the user signs in inside RetroArch / their emulators), so
      the page has only the read-only progress part: RetroAchievements user / Web API key / Test sign-in /
      Update achievements.
  Under the rows, a status card (ra_look.account_panel): test result, "23 of 40 games matched", last update.
  draw_extra(c, menu) draws it; ui.Renderer._menu calls it after menu_look.draw.

The key: each user's OWN Web API key, typed with the on-screen keyboard as a secret text item (shown as
"set" / "not set", never any of it), stored by ra_progress.save_credentials in accounts.json. Never logged:
toasts and logs only ever carry test_profile's text, which never contains the key.

The Web API user: accounts.json "ra_user"; on the handheld it falls back to Knulli's
global.retroachievements.username (the same account), so most users only paste the key.

Controller (one per data folder): starts / cancels ra_progress's background job. App calls
ra_menus.start(app) after a library scan, ra_menus.cancel(app) before launching a game; the page's
"Update achievements" calls start(app, force=True). start() does nothing until a key and user are saved
(no SD-card hashing for anyone who hasn't set RetroAchievements up); saving the key or user starts it.
"""
from __future__ import annotations

import logging
import time
from pathlib import Path

from . import ra_badges, ra_look, ra_progress
from .menus import ON_OFF, Item, Menu, conf_choice, conf_text

log = logging.getLogger(__name__)

KEY_HELP = "Your own key: retroachievements.org > Settings > Keys. Shows your progress; never your password."
TEST_HELP = "Checks the user name and Web API key over Wi-Fi."
UPDATE_HELP = "Downloads your latest progress (otherwise every 15 minutes while CartShelf runs)."
# the handheld page's row names (owner's pick A, 2026-11-30); the PC / Android page has one sign-in and keeps "Web API key" / "Test sign-in"
HANDHELD_USER, HANDHELD_PASSWORD = "Username (for games)", "Password (for games)"
HANDHELD_KEY, HANDHELD_TEST = "Web API key (progress here)", "Test the key"


def accounts_path(app) -> Path:
    """accounts.json lives in cfg.secrets_dir: the data folder on the SP and PC, the app's PRIVATE folder on
    Android (owner, 2026-11-22: log-ins never in the shared /storage/emulated/0/CartShelf). The achievements
    cache stays in data_dir (it holds no secrets)."""
    return Path(getattr(app.cfg, "secrets_dir", None) or app.cfg.data_dir) / "accounts.json"


def on_knulli(app) -> bool:
    """The handheld build (profile build "lite"): only there do the Knulli rows (knulli.conf) mean anything. The PC
    and Android (RetroArch keeps its own RA sign-in there; Android session 2026-11-23) get the read-only page."""
    from .profiles import PROFILES
    return getattr(PROFILES.get(getattr(app.cfg, "profile", "")), "build", "lite") == "lite"


def knulli_user(app) -> str:
    if not on_knulli(app):
        return ""
    try:
        return (app.device.conf.get("global.retroachievements.username") or "").strip()
    except Exception:          # no device / conf on some test apps
        return ""


def web_user(app) -> str:
    """The user name for the Web API: accounts.json ra_user, else (handheld) Knulli's RA user name."""
    user, _ = ra_progress.load_credentials(accounts_path(app))
    return user or knulli_user(app)


def _key(app) -> str:
    return ra_progress.load_credentials(accounts_path(app))[1]


# -- the job owner ------------------------------------------------------------------------------

class Controller:
    """Owns ra_progress's ProgressJob: one at a time, cancelled before a game starts."""

    def __init__(self, data_dir: Path, get=ra_progress.http_get, accounts: Path | None = None):
        self.data_dir = Path(data_dir)
        self.accounts = Path(accounts) if accounts else self.data_dir / "accounts.json"
        self.get = get
        self.job: ra_progress.ProgressJob | None = None
        self.last_test: dict = {"state": "untested"}

    @property
    def running(self) -> bool:
        return self.job is not None and not self.job.done

    def start(self, games, force: bool = False, user: str = "", after=None) -> bool:
        """Starts a job unless one is running (False then). `user` overrides the saved RA user (handheld
        fallback to Knulli's name). `after(job)`: run on the job's thread when it ends unstopped (prefetch)."""
        if self.running:
            return False
        saved_user, key = ra_progress.load_credentials(self.accounts)
        user = saved_user or user
        progress = ra_progress.RAProgress(ra_progress.RAStore(self.data_dir), user)
        ra_progress.activate(progress)
        client = ra_progress.RAClient(user, key, get=self.get) if user and key else None
        self.job = ra_progress.ProgressJob(games, progress, client, force=force)
        self.job.after = after
        self.job.start()
        return True

    def fetch(self, progress, user: str, after=None) -> bool:
        """The user's progress alone (ra_progress.FetchJob); False while a job runs or without a key."""
        saved_user, key = ra_progress.load_credentials(self.accounts)
        user = saved_user or user
        if self.running or not (user and key) or (progress.user or "").lower() != user.lower():
            return False
        self.job = ra_progress.FetchJob(progress, ra_progress.RAClient(user, key, get=self.get))
        self.job.after = after
        self.job.start()
        return True

    def cancel(self) -> None:
        if self.job is not None and not self.job.done:
            self.job.cancel()

    def wait(self, seconds: float = 5.0) -> None:
        if self.job is not None:
            self.job.join(seconds)

    def status(self) -> str:
        return self.job.status if self.job is not None else ""


_controllers: dict = {}


def ready(app) -> bool:
    """A Web API key and a user name are saved: only then does anything hash or fetch."""
    return bool(_key(app) and web_user(app))


def start(app, force: bool = False) -> bool:
    """The app hook: start the job over the whole library (after a scan; force = "Update achievements").
    Does nothing without a saved key and user (no SD-card hashing for a feature nobody set up), so the app can
    call it unconditionally; saving the key / user on the page calls it too."""
    if not ready(app):
        return False
    return controller(app).start(_games(app), force=force, user=web_user(app), after=lambda job: prefetch(app, job))


def after_game(app) -> bool:
    """The app hook: a game has ended (owner, 2026-11-23): the new achievements, in the background. Nothing without a key, or while a
    job runs; never more than one request in PROGRESS_MAX_AGE."""
    progress = ra_progress._active
    if progress is None or not ready(app):
        return False
    return controller(app).fetch(progress, web_user(app), after=lambda job: prefetch(app, job))


# -- badge prefetch (manager 2026-12-01, owner: "ach icons load kinda slow"): after a progress update, the badge pictures
# of the games played last and the ones in progress go into ra_badges' folder, so their page opens with real badges.

PREFETCH_GAMES = 3        # games looked at per update
PREFETCH_DETAILS = 2      # of those, at most this many achievement lists downloaded (one RA Web API call each)
PREFETCH_FILES = 120      # badge pictures queued per update at most (BG_PAUSE apart: two minutes or so at most)


def _online(app) -> bool:
    """Wi-Fi only on the handheld (its Wi-Fi switch); the PC / Android are online however they are connected."""
    device = getattr(app, "device", None)
    if device is not None and getattr(device, "live", False):
        return bool(device.wifi_enabled())
    return True


def prefetch_games(app, progress) -> list:
    """The RA game ids worth fetching badges for, best first: recently played (state.recents), then the other games in
    progress (some earned, not all); matched ones only, each once, PREFETCH_GAMES at most."""
    out = []
    state = getattr(app, "state", None)
    keys = list(getattr(state, "recents", []) or [])
    for key in keys + [g.key for g in _games(app) if g.key not in keys]:
        p = progress.progress_for(key)
        if not p or not p[1]:
            continue
        recent = key in keys
        if not recent and not (0 < p[0] < p[1]):
            continue
        gid = progress.ra_id(key)
        if gid and gid not in out:
            out.append(gid)
        if len(out) >= PREFETCH_GAMES:
            break
    return out


def prefetch(app, job=None) -> int:
    """After a progress update (ProgressJob / FetchJob's `after`, on that job's thread): queue the badge pictures of
    prefetch_games in ra_badges' background downloader (behind any page's, paced, capped). Nothing while a game runs,
    off Wi-Fi, without a key, or once the job was stopped; the downloader is cancelled when a game starts. Returns
    how many pictures were queued."""
    progress = ra_progress._active
    if progress is None or not ready(app) or getattr(app, "game_running", False) or not _online(app):
        return 0
    stopped = (lambda: job is not None and job.stopped)
    user = web_user(app)
    store = ra_progress.RAStore(Path(app.cfg.data_dir))
    client, details, names = None, 0, []
    for gid in prefetch_games(app, progress):
        if stopped() or getattr(app, "game_running", False):
            return 0
        saved = store.load_game(user, gid)
        rows = saved.get("achievements") if saved else None
        if rows is None and details < PREFETCH_DETAILS:
            details += 1
            if client is None:
                client = ra_progress.RAClient(user, _key(app), get=controller(app).get)
            try:
                rows = ra_progress.fetch_game_detail(client, store, gid)
            except (ra_progress.RAError, OSError) as exc:
                log.info("badge prefetch, game %s: %s", gid, exc)            # never the URL or the key
                rows = None
        names += [a.get("badge") for a in rows or () if a.get("badge")]
    if not names or stopped() or getattr(app, "game_running", False):
        return 0
    n = ra_badges.downloader(app.cfg.data_dir).want(names, background=True, cap=PREFETCH_FILES)
    if n:
        log.info("achievement badges: %d queued ahead of time", n)
    return n


def cancel(app) -> None:
    """The app hook: before launching a game (no hashing I/O while an emulator runs)."""
    controller(app).cancel()
    ra_badges.cancel_all()                   # (badge pictures too)


def controller(app) -> Controller:
    """The app's controller: app.ra if the app has one (hook), else one per data folder."""
    own = getattr(app, "ra", None)
    if isinstance(own, Controller):
        return own
    key = str(Path(app.cfg.data_dir).resolve())
    if key not in _controllers:
        _controllers[key] = Controller(app.cfg.data_dir, accounts=accounts_path(app))
    return _controllers[key]


# -- This game > Achievements (route R1, manager 2026-11-28: the row right after Favorite) ------------

def progress_words(p) -> str:
    """ "15 / 40", "Mastered", "Completed", "Beaten" (+ " 12 / 18" while not every achievement is earned)."""
    earned, total, award = p
    word = {"mastered": "Mastered", "completed": "Completed", "beaten": "Beaten"}.get(award)
    if word is None:
        return f"{earned} / {total}"
    return word if earned >= total else f"{word}  {earned} / {total}"


def game_row(app, game):
    """The "Achievements  15 / 40" row for This game (A opens the page: START, A, Down, A from the shelf), or None
    when the game has none / isn't matched (no row at all). menus.this_game puts it right after Favorite. The count
    sits in the label (a submenu row shows no value) and is read when This game opens."""
    p = ra_progress.progress_for(getattr(game, "key", ""))
    if not p or not p[1]:
        return None
    return Item(f"Achievements   {progress_words(p)}", "submenu", action=lambda: game_page(app, game),
                help="Every achievement: earned, locked and points.")


# -- the per-game page (owner's pick A, 2026-11-28: a list; 2026-12-01: X grid, Y sort, real badges: ra_badges) -----

DETAIL_MAX_AGE = ra_progress.PROGRESS_MAX_AGE


def _sort(app) -> str:
    s = getattr(app.cfg, "ra_sort", "ra")
    return s if s in ra_look.SORT_WORDS else "ra"


def _view(app) -> str:
    return "grid" if getattr(app.cfg, "ra_view", "list") == "grid" else "list"


def _remember(app, key: str, value: str) -> None:
    """X's view / Y's order: kept for every game's page, also after a restart (config.json)."""
    from .config import save_setting
    try:
        save_setting(app.cfg, key, value)
    except (KeyError, AttributeError, TypeError, OSError):
        setattr(app.cfg, key, value)


def _rows_items(menu, rows: list) -> list:
    """One choosable row per achievement (info + help: the description, also what the touch menu shows). Y on any
    row: the next order (owner 2026-12-01: RA order > Locked first > Most points), the same in the list and the grid."""
    def next_sort():
        names = [k for k, _ in ra_look.SORTS]
        _remember(menu.ra_app, "ra_sort", names[(names.index(_sort(menu.ra_app)) + 1) % len(names)])
        _order(menu)
    words = f"Sort: {ra_look.SORT_WORDS[_sort(menu.ra_app)]}"
    return [Item(a["title"] or "Achievement", "info", value=str(a["points"]), help=a["description"] or " ",
                 alt=next_sort, alt_words=words) for a in rows]


def _order(menu) -> None:
    """The rows in Y's order; the chosen achievement stays chosen."""
    chosen = menu.ra_rows[menu.sel] if 0 <= menu.sel < len(menu.ra_rows) else None
    rows = ra_look.sorted_rows(menu.ra_all, _sort(menu.ra_app))
    menu.ra_rows = rows
    menu.items = _rows_items(menu, rows)
    menu.sel = next((i for i, a in enumerate(rows) if a is chosen), min(menu.sel, max(0, len(rows) - 1)))


def _fill(menu, rows: list) -> None:
    menu.ra_all = rows
    menu.paragraph = ()
    menu.ra_note = "" if rows else "No achievements listed for this game."
    _order(menu)
    names = [a.get("badge") for a in menu.ra_rows if a.get("badge")]      # in the page's order: the first screenful first
    if names:                                     # the pictures not saved yet, in the background (drawn tiles meanwhile)
        ra_badges.downloader(menu.ra_app.cfg.data_dir).want(names)


def _press(menu, a: str):
    """The page's own keys (app.menu_action asks first): X = list / grid (remembered); in the grid, the d-pad moves
    across and down (L / R: a screenful). The sound to play, "" = taken quietly, None = not this page's."""
    if not menu.ra_rows:
        return None
    if a == "x":
        _remember(menu.ra_app, "ra_view", "list" if _view(menu.ra_app) == "grid" else "grid")
        menu.ra_top = 0                                   # (the drawing brings the chosen one into view)
        return "select"
    if _view(menu.ra_app) == "grid" and a in ("up", "down", "left", "right", "l", "r"):
        was = menu.sel
        menu.sel = ra_look.grid_move(len(menu.ra_rows), menu.sel, a)
        return "move" if menu.sel != was else ""
    return None


def game_page(app, game) -> Menu:
    """The list (pick A): saved achievements at once; a background refresh when they are older than
    DETAIL_MAX_AGE (no Update press). Offline: the saved list, or one line saying none is saved yet."""
    progress = ra_progress._active
    gid = progress.ra_id(game.key) if progress is not None else None
    user = web_user(app)
    menu = Menu(f"{getattr(game, 'title', '')}: Achievements", [])
    menu.ra_game_page = True
    menu.custom_draw = draw_game_page
    menu.on_press = lambda a: _press(menu, a)
    menu.ra_app = app
    menu.ra_all, menu.ra_rows, menu.ra_top, menu.ra_note = [], [], 0, ""
    if not gid:
        menu.ra_note = "This game isn't matched with RetroAchievements."
        menu.paragraph = (menu.ra_note,)
        return menu
    store = ra_progress.RAStore(Path(app.cfg.data_dir))
    saved = store.load_game(user, gid)
    if saved:
        _fill(menu, saved["achievements"])
    age = store.game_age(user, gid)
    if ready(app) and (age is None or age > DETAIL_MAX_AGE):
        if not saved:
            menu.ra_note = "Downloading the achievements..."
            menu.paragraph = (menu.ra_note,)
        ctl = controller(app)
        client = ra_progress.RAClient(user, _key(app), get=ctl.get)

        def done(result):
            if isinstance(result, list):
                _fill(menu, result)
            elif not menu.ra_all:
                menu.ra_note = "Couldn't download them: check Wi-Fi, then open this page again."
                menu.paragraph = (menu.ra_note,)

        def work():
            try:
                return ra_progress.fetch_game_detail(client, store, gid)
            except (ra_progress.RAError, OSError) as exc:
                log.info("achievements for game %s: %s", gid, exc)        # never the URL or the key
                return None
        app.background("Loading achievements...", work, done)
    elif not saved:
        menu.ra_note = "Not downloaded yet: add your Web API key in Accounts > RetroAchievements."
        menu.paragraph = (menu.ra_note,)
    return menu


def draw_game_page(c, menu) -> None:
    """menu_look's custom page hook: the header, then ra_look's list and the hints."""
    from . import menu_look
    menu_look.header(c, menu.title)
    app = getattr(menu, "ra_app", None)
    data_dir = app.cfg.data_dir if app is not None else None
    view = _view(app) if app is not None else "list"
    badge = (lambda name, locked, size: ra_badges.picture(data_dir, name, locked, size)) if data_dir is not None else None
    menu.ra_top = ra_look.achievement_page(c, getattr(menu, "ra_rows", []), menu.sel, getattr(menu, "ra_top", 0),
                                           getattr(menu, "ra_note", ""), view, badge)
    pairs = [("B", "Back")]
    if getattr(menu, "ra_rows", None):
        pairs.append(("X", "List" if view == "grid" else "Grid"))
        pairs.append(("Y", f"Sort: {ra_look.SORT_WORDS[_sort(app)]}"))
    menu_look.hints(c, pairs)


# -- the page ----------------------------------------------------------------------------------------

def _ago(seconds) -> str:
    if seconds is None:
        return ""
    seconds = max(0, int(seconds))
    if seconds < 90:
        return "just now"
    if seconds < 90 * 60:
        return f"{seconds // 60} min ago"
    if seconds < 36 * 3600:
        return f"{seconds // 3600} h ago"
    return f"{seconds // 86400} days ago"


def status_info(app) -> dict:
    """The status card's numbers, read once when the page opens (and after a test / update)."""
    ctl = controller(app)
    info = dict(ctl.last_test)
    if info.get("state") == "untested" and not (web_user(app) and _key(app)):
        info = {"state": "untested", "message": "Add your user name and Web API key"}
    games = [g for g in _games(app) if getattr(getattr(g, "system", None), "id", "") in ra_progress.RA_CONSOLES]
    active = ra_progress._active
    if games and active is not None:
        counts = active.summary([g.key for g in games])
        info.update(games=len(games), matched=counts["matched"], unsupported=counts["unsupported"])
    user = web_user(app)
    if user:
        age = ra_progress.RAStore(Path(app.cfg.data_dir)).progress_age(user)
        if age is not None:
            info["updated"] = _ago(age)
    if ctl.running:
        info["updated"] = ctl.status()
    return info


def _games(app) -> list:
    try:
        return list(app.all_games())
    except Exception:
        return []


def _refresh(app, menu: Menu) -> None:
    menu.ra_status = status_info(app)
    menu.ra_status["test"] = HANDHELD_TEST if on_knulli(app) else "Test sign-in"      # the card names the page's own test row


def _test(app, menu: Menu) -> None:
    ctl = controller(app)
    user, key = web_user(app), _key(app)
    if not (user and key):
        ctl.last_test = {"state": "error", "message": "Add your user name and Web API key first"}
        _refresh(app, menu)
        app.notify(ctl.last_test["message"], 3)
        return
    ctl.last_test = {"state": "checking"}
    _refresh(app, menu)

    def done(result):
        ok, text = result
        ctl.last_test = {"state": "ok" if ok else "error", "message": text}
        _refresh(app, menu)
        app.notify(text, 3)
        if ok:
            start(app)                              # first sign-in: fetch at once
    getter = ctl.get
    if not app.background("Checking RetroAchievements...", lambda: ra_progress.test_profile(user, key, get=getter),
                          done):
        ctl.last_test = {"state": "untested"}
        _refresh(app, menu)


def _update(app, menu: Menu) -> None:
    ctl = controller(app)
    if not (web_user(app) and _key(app)):
        app.notify("Add your user name and Web API key first", 3)
        return
    if start(app, force=True):
        app.notify("Updating achievements...", 2)
    else:
        app.notify("Already updating achievements", 2)
    _refresh(app, menu)


def _save(app, user, key) -> bool:
    """None = unchanged. False = not saved (the person is told, App.update); accounts.json stays as it is."""
    from . import safe_fs
    path = accounts_path(app)
    try:
        ra_progress.save_credentials(path, user, key)
    except (ra_progress.RAError, OSError) as exc:
        log.error("RetroAchievements sign-in not saved: %s", exc)
        safe_fs.save_failed(path)
        return False
    safe_fs.save_worked(path)
    return True


def _key_item(app, menu_ref: list) -> Item:
    def put(value):
        # only the key changes: an empty ra_user keeps following Knulli's user name on the handheld
        if not _save(app, None, value or ""):
            return
        controller(app).last_test = {"state": "untested"}
        start(app)                     # a key was just set: match and fetch now (no-op without a user)
        if menu_ref:
            _refresh(app, menu_ref[0])
    return Item("Web API key", "text", secret=True, help=KEY_HELP, get=lambda: _key(app), set=put)


def _user_item(app, menu_ref: list) -> Item:
    """PC / Android: the RetroAchievements user name for the Web API (accounts.json ra_user)."""
    def put(value):
        if not _save(app, value or "", None):
            return
        controller(app).last_test = {"state": "untested"}
        start(app)                     # no-op until a key is saved too
        if menu_ref:
            _refresh(app, menu_ref[0])
    return Item("RetroAchievements user", "text", help="Your user name on retroachievements.org.",
                get=lambda: ra_progress.load_credentials(accounts_path(app))[0], set=put)


def page(app) -> Menu:
    ref: list = []
    if not on_knulli(app):
        items = [_user_item(app, ref)]
    else:
        # the handheld has two sign-ins on this page; each row says what it is for (owner's pick A, 2026-11-30, inner-menus review item 9):
        # the user name + password let the games earn achievements, the Web API key shows the progress here
        items = [
            conf_choice(app, "Enable", "global.retroachievements", ON_OFF[1:],
                        "Free account at retroachievements.org.", unset="0"),
            conf_text(app, HANDHELD_USER, "global.retroachievements.username"),
            conf_text(app, HANDHELD_PASSWORD, "global.retroachievements.password", secret=True),
            conf_choice(app, "Hardcore mode", "global.retroachievements.hardcore", ON_OFF[1:],
                        "No save states or rewind; earns hardcore points.", unset="0"),
        ]
    key = _key_item(app, ref)
    items.append(key)
    menu = Menu("RetroAchievements", items)
    test = Item("Test sign-in", "action", help=TEST_HELP, action=lambda: _test(app, menu))
    if on_knulli(app):
        key.label, test.label = HANDHELD_KEY, HANDHELD_TEST
    items.append(test)
    items.append(Item("Update achievements", "action", help=UPDATE_HELP, action=lambda: _update(app, menu)))
    ref.append(menu)
    menu.ra_page = True
    _refresh(app, menu)
    return menu


# -- drawing (the status card under the rows) ------------------------------------------------------

PANEL_TOP = 340          # handheld units: under 7 rows (ROW_TOP 96 + 6 x 38 + half a row), above the help line
PANEL_H = 62


def draw_extra(c, menu) -> None:
    """Call after menu_look.draw(c, menu): draws the status card on a RetroAchievements page, else nothing.
    On the PC page (4 rows) the card moves up under the last row."""
    if not getattr(menu, "ra_page", False):
        return
    import pygame
    from . import ra_look
    from .menu_look import ROW_PITCH, ROW_TOP
    from .scale import px as Px
    rows = len(menu.items)
    top = min(PANEL_TOP, ROW_TOP + (rows - 1) * ROW_PITCH + ROW_PITCH // 2 + 18)
    rect = pygame.Rect(Px(40), Px(top), c.get_width() - Px(80), Px(PANEL_H))
    ra_look.account_panel(c, rect, getattr(menu, "ra_status", {}) or {})


def poll(app, menu) -> None:
    """Optional, once a second while the page is open: keeps the card's "updating" / match counts fresh."""
    if getattr(menu, "ra_page", False) and controller(app).job is not None:
        now = time.monotonic()
        if now - getattr(menu, "_ra_polled", 0.0) >= 1.0:
            menu._ra_polled = now
            _refresh(app, menu)
