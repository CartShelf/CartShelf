"""Download art: its menus, its accounts and its job (moved from menus.py and app.py, 2026-11-25). Not in the Android app (art_download.py)."""
from __future__ import annotations

import threading
from pathlib import Path

ACCOUNTS_HELP = ("RetroAchievements and ScreenScraper sign-ins.", "ScreenScraper sign-in.")      # (handheld, others)
LIBRARY_HELP = "Rescan, download art, and what the shelves show."
DOWNLOAD_HELP = "Labels and box art for your games, over the internet."
PC_ART_HELP = "Labels and box art for your games, and Steam trailers."


def load_accounts(cfg):
    """The log-ins of the picture sites. Config.secrets_dir (Android: the app's private folder, owner 2026-11-23); data_dir everywhere else."""
    from .accounts import Accounts          # (not scraper: that would load the network code at every start, R1)
    return Accounts.load(Path(getattr(cfg, "secrets_dir", None) or cfg.data_dir) / "accounts.json")


def _acc_text(app, label, attr, secret=False, help_text=""):
    from .menus import Item
    acc = app.accounts

    def put(v):
        setattr(acc, attr, v.strip())
        acc.save()
    return Item(label, "text", secret=secret, help=help_text, get=lambda: getattr(acc, attr), set=put)


def art_items(app) -> list:
    """Download art (was Cart Art & Scraping)."""
    from .menus import Item, ask_first, submenu
    if app.job and not app.job.progress.finished:
        return [Item("Stop downloading art", action=app.job.cancel, close=True)]
    items = []
    if app.mode == "shelf" and app.shelf:
        shelf = app.shelf
        items.append(Item(f"Download art: {shelf.title}", close=True,
                          action=lambda: app.start_art(shelf.games)))
    items.append(Item("Download art: all systems", close=True,
                      action=lambda: app.start_art(app.all_games()),
                      help="Over Wi-Fi, games without art. Free box art with no account; labels with ScreenScraper."))

    def replace():
        app.menu = None
        app.start_art(app.all_games(), True)

    def ask():
        n = len(app.all_games())
        return ask_first(app, "Replace all art?", [f"Looks up {'the game' if n == 1 else f'all {n} games'} again and puts new pictures over the ones CartShelf downloaded.",
                                                  "The old ones can't be brought back."], "Replace all art", replace)
    items.append(submenu("Replace all art", ask, "Looks every game up again. Asks first."))
    items += auto_rows(app)
    from .menus import knulli_build
    if knulli_build(app):           # the handheld: here (its Look page has Text size, 8 rows with it); elsewhere on Look
        items.append(logo_labels_row(app))
    return items


def auto_rows(app) -> list:
    """Download art by itself (owner, 2026-12-19): a toggle on the row, no page of its own (Logo labels: the row under it on the handheld, on Look elsewhere)."""
    from .config import save_setting
    from .menus import Item

    def auto(on):
        save_setting(app.cfg, "auto_art", bool(on))
    return [Item("Download art by itself", "toggle", get=lambda: getattr(app.cfg, "auto_art", True), set=auto,
                 help="New games get their art over Wi-Fi a little after start-up. Free, no account needed.")]


def logo_labels_row(app):
    """Download art > Logo labels (owner's pick B, 2026-12-19; logo_label.py; on Look until 0.9.16)."""
    from . import art
    from .config import save_setting
    from .menus import Item

    def logos(on):
        save_setting(app.cfg, "logo_labels", bool(on))
        art.use_logo_labels(on)
        app.renderer.art.clear()
    return Item("Logo labels", "toggle", get=lambda: getattr(app.cfg, "logo_labels", True), set=logos,
                help="Games without a label scan show their logo on their blurred box art. Off: the box art itself.")


def account_rows(app) -> list:
    """The picture sites' rows on Accounts, above Moonlight."""
    from .menus import submenu
    rows = [submenu("ScreenScraper", lambda: screenscraper(app), "Your sign-in and the keys for cart labels and art.")]
    try:
        from .sgdb_art import account_row
    except ImportError:                     # (taken out: sgdb_art.py)
        return rows
    return rows + [account_row(app)]


def sign_out_row(app):
    from .menus import ask_first, submenu

    def sign_out():
        app.menu = app.menu.parent if app.menu is not None else None      # Accounts again
        app.sign_out()
    return submenu("Sign out (forget all)", lambda: ask_first(app, "Sign out?", ["Forgets your ScreenScraper sign-in and the scraper keys here. You would have to type them "
                                                                                 "again.", "RetroAchievements stays."], "Sign out", sign_out),
                   "Forget the ScreenScraper sign-in and the scraper keys. Asks first.")


def screenscraper(app):
    """Everything the picture sites need on one page (owner's pick A, 2026-11-30): it was the sign-in here and the keys on "Scraper keys",
    a row further down Accounts, and Test said "Add the developer ID and password first" without saying where. Test is the last, big
    button, dim until the developer ID and password are in."""
    from .menus import Item, Menu
    return Menu("ScreenScraper", [
        _acc_text(app, "User", "ss_user", help_text="Free account at screenscraper.fr: more art a day. You can leave it empty."),
        _acc_text(app, "Password", "ss_password", True, "Your screenscraper.fr password."),
        _acc_text(app, "Developer ID", "ss_devid", help_text="Required by ScreenScraper's API."),
        _acc_text(app, "Developer password", "ss_devpassword", True, "Required by ScreenScraper's API."),
        _acc_text(app, "TheGamesDB key", "tgdb_key", True, "Used when ScreenScraper has no art. You can leave it empty."),
        Item("Test sign-in", action=app.test_signin, off=lambda: not app.accounts.ss_ready,
             help="Checks the sign-in and the keys with ScreenScraper."),
    ], form=True)


def test_signin(app) -> None:
    from .scraper import Accounts, ScrapeError, ScreenScraper
    if not app.accounts.ss_ready:
        app.notify("Add the developer ID and password above first", 3)
        return
    app.notify("Checking ScreenScraper...", 10)
    acc = Accounts(**{k: getattr(app.accounts, k) for k in Accounts.FIELDS})

    def work():
        try:
            user = ScreenScraper(acc).user_info()
            name = user.get("id") or acc.ss_user or "developer account"
            left = ""
            if user.get("maxrequestsperday"):
                used = int(user.get("requeststoday") or 0)
                left = f", {int(user['maxrequestsperday']) - used} requests left today"
            app._signin_result = f"Signed in as {name}{left}"
        except ScrapeError as exc:
            app._signin_result = str(exc)
    threading.Thread(target=work, name="art-menu", daemon=True).start()


def start_art(app, games, force: bool = False, one=None) -> None:
    """Download art in the background (ScrapeJob). `one`: just this game, looked up again (This game > Download art): App's poll
    then names it, forgets its old picture and swaps the shelf in quietly instead of a full rescan."""
    from .scraper import ScrapeJob
    if not games:
        app.notify("No games to look up")
        return
    if app.job is not None:          # a self-started one (App._auto_art) gives way to the one asked for
        app.job.cancel()
    app.job = ScrapeJob(games, app.cfg.labels_dir, app.accounts, force=force, logos=getattr(app.cfg, "logo_labels", True),
                        id_only=getattr(app.cfg, "ss_id_only", False),
                        ss_asked=getattr(app, "_asked_now", getattr(app, "_art_asked", tuple))())
    app.job.on_asked = getattr(app, "_remember_asked", None)      # each answer kept as it comes (a restart carries on)
    app.job.one = one
    app.job.start()
    app.notify(f"Looking up art for {one.title}" if one is not None
               else f"Looking up art for {len(games)} {'game' if len(games) == 1 else 'games'}")


def can_download(game) -> bool:
    """Download art fits this game: any console game, and a port, looked up as the console game it is named after
    (port_origins.py, owner 2026-12-22); a port with no such game keeps its own art."""
    if game.system.id != "ports":
        return True
    from . import port_origins
    return port_origins.is_candidate(game)


def game_row(app, game):
    """This game > Download art (owner 2026-12-21: "go to one individual game and just hit scrape on it"): one press, this game
    looked up again over Wi-Fi in the background (the best picture: real label / cart scan when signed in, else box art)."""
    from .menus import Item
    busy = app.job is not None and not app.job.progress.finished and not getattr(app.job, "auto", False)
    return Item("Download art", close=True, action=lambda: start_art(app, [game], True, one=game),
                help="Busy with another download: this one replaces it." if busy else
                _port_help(game) or f"Looks {game.title} up again over Wi-Fi and puts the new picture on its cart.")


def _port_help(game) -> str:
    from . import port_origins
    if not port_origins.is_candidate(game):
        return ""
    return (f"Looks {game.title} up as the console game of that name: its disc or cart scan and box art. "
            "Your own pictures stay.")


def system_row(app, system):
    """The Systems page > START > This system > Download art (owner 2026-12-21: "and also for a whole system"): its games that
    have no art yet (and box-art games a sign-in can upgrade to real scans), in the background. Replace all art redoes them all."""
    from .menus import Item
    games = [g for g in app.library.get(system.id, []) if can_download(g)]     # Ports: the console games among them
    return Item("Download art", close=True, action=lambda: start_art(app, games),
                help="Over Wi-Fi, ports named after a console game get that game's art." if system.id == "ports" else
                f"Over Wi-Fi, art for the {system.short} games that have none yet.")
