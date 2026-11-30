"""Shuffle the cart colours of all systems (owner's idea and OK of picture 2A, 2026-11-24): START > Look > Theme > Cart & console colours; also X on
the Cart Editor's Shell colour page.

theme.json: cart_shuffle = {"seed": n, "over": [...]}; {} = none. Each game's colour is worked out of the seed and its key: a known preset of its
console (cart_console.console_of: the shape decides), in that preset's own plastic. So nothing is stored per game, new games have one too, and "Back to
before" is the seed gone.

What wins: a colour picked for the game, then Shuffle's "Colours too" (cart_console.dealt), then a colour picked for its system, then this. "My own
colours too" puts the picked ones of that moment in "over" (a game's key, or SYSTEM + a system's id): those show the shuffle until one is picked anew.
No presets (SNES; discs, the Deck, floppy, PICO-8): as they are. A console with one or two presets also keeps some as drawn.

Off on the handheld until its speed test there (offered); its pictures don't change even if theme.json has a seed."""
from __future__ import annotations

import hashlib
import random

from . import cart_console as own_console, console_colours as cc, shapes

ON = [False]                             # App: offered here
SYSTEM = "system:"
DISCS = ("cd", "disc", "dvd", "gcdisc")
FEW = 3


def offered(cfg) -> bool:
    """The PC and Android; the handheld only with a file called cart_shuffle in CartShelf's data folder (for its speed test)."""
    from .profiles import PROFILES
    if getattr(PROFILES.get(cfg.profile), "build", "lite") != "lite":
        return True
    from . import safe_fs
    return safe_fs.is_file(cfg.data_dir / "cart_shuffle")


def state(theme) -> dict:
    got = getattr(theme, "cart_shuffle", None)
    return got if isinstance(got, dict) and isinstance(got.get("seed"), int) else {}


def over(theme) -> list:
    got = state(theme).get("over")
    return got if isinstance(got, list) else []


def colours(system) -> list:
    """What a cart of this system may get: [(colour, finish)], None among them = as drawn; [] = it stays."""
    sid = own_console.console_of(system)
    got = [(c, f) for _, c, f in cc.palette(sid)] if sid else []
    return got + [None] if got and len(got) < FEW else got


def of(theme, game):
    """(colour, finish) of this game while the carts are shuffled ("original": as drawn); None = not shuffled, or none for it. Not what wins over it."""
    if not ON[0] or not state(theme):
        return None
    got = colours(game.system)
    if not got:
        return None
    n = int.from_bytes(hashlib.md5(f"{state(theme)['seed']}|{game.key}".encode("utf-8")).digest()[:4], "big")
    return got[n % len(got)] or ("original", cc.SOLID)


def picked(theme, key: str) -> None:
    """A colour was picked by hand for this game (or SYSTEM + id): it shows, also after "My own colours too"."""
    if key in over(theme):
        theme.cart_shuffle = {**state(theme), "over": [k for k in over(theme) if k != key]}


def by_hand(theme) -> list:
    """The games and systems with a colour of their own."""
    def has(entry) -> bool:
        return isinstance(entry, dict) and entry.get("colour", "default") not in ("default", "original")
    return [k for k, e in (theme.cart_games or {}).items() if isinstance(e, dict) and e.get("colour", "default") != "default"] \
        + [SYSTEM + k for k, e in (theme.cart_systems or {}).items() if has(e)]


def _apply(app, value: dict) -> None:
    app.theme.cart_shuffle = value
    app.theme.save()
    app.renderer.art.clear()
    app.renderer._warmed.clear()


def shuffle(app, own: bool, rng=random) -> None:
    _apply(app, {"seed": rng.randrange(1, 2 ** 31), "over": by_hand(app.theme) if own else []})


def back(app) -> None:
    _apply(app, {})


def counted(app, own: bool) -> tuple:
    """(games that get a colour, all games, what stays: words) for the page."""
    hidden, hand = set(app.state.hidden), set(by_hand(app.theme))
    n, every, stays, known = 0, 0, set(), {}            # known: a system asked once (thousands of games on a TV's processor)
    for games in app.library.values():
        for g in games:
            if g.key in hidden:
                continue
            every += 1
            at = (g.system.id, g.system.media)
            if at not in known:
                known[at] = bool(colours(g.system))
                if not known[at]:
                    stays.add("programs" if g.system.media == shapes.PLAIN else "discs" if g.system.media in DISCS
                              else "others" if g.system.media in own_console.NONE else g.system.short)
            if known[at] and (own or not (g.key in hand or SYSTEM + g.system.id in hand)):
                n += 1
    last = ("discs", "programs", "others")
    return n, every, ", ".join(sorted(stays, key=lambda w: (last.index(w) + 1 if w in last else 0, w)))


def from_editor(st) -> bool:
    """X on the Cart Editor's Shell colour page (owner, 2026-11-24): the editor closes, the page is up over the shelf. False = not offered here."""
    app = st.app
    if not ON[0]:
        return False
    app.close_studio()
    app.studio_move = None
    app.sounds.play("open")
    app.menu = page(app).load()
    return True


# -- its page -------------------------------------------------------------------------------------------------------------------

def page(app):
    from .menus import Item, Menu, info
    th = app.theme
    chosen = {"own": bool(over(th))}

    def rows():
        on = bool(state(th))
        n, every, stays = counted(app, chosen["own"])

        def go():
            shuffle(app, chosen["own"])
            again()
            app.notify(f"{n} carts shuffled")

        def own(v):
            chosen["own"] = bool(v)
            if state(th):                        # at once, the same colours
                _apply(app, {**state(th), "over": by_hand(th) if v else []})
            again()

        def undo():
            if state(th):
                back(app)
                app.notify("As they were")
            again()
        hand = len(by_hand(th))
        out = [Item("Shuffle again" if on else "Shuffle all systems", action=go, help="Each cart gets a known colour of its console."),
               Item("My own colours too", "toggle", get=lambda: chosen["own"], set=own,
                    help="Off: the ones you coloured yourself keep theirs." if hand else "You have coloured none yourself."),
               info("Coloured" if on else "To colour", lambda: f"{n} of {every} games")]
        if stays:
            out.append(info("As they are", lambda: stays))
        # only once something is shuffled (owner's pick A, 2026-11-30, inner-menus review item 23): before, it only said "Nothing is shuffled"
        return out + ([Item("Back to before", action=undo, help="Every cart as it was before.")] if on else [])

    def again():
        menu.items[:] = rows()
        menu.sel = min(menu.sel, len(menu.items) - 1)          # (Back to before goes with what it brought back)
        menu.load()
    menu = Menu("Shuffle cart colours", rows(), preview=True)
    return menu
