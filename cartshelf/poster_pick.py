"""Choosing a poster's game and picture (owner 2026-12-21): the game is chosen on the shelf itself, only pictures that suit
the poster are offered, and more can be fetched for that one game, so the device never holds every picture of every game.

The Desk Editor's style picker (desk.Editor.styles) hands over here with the style chosen ("poster_game"):
  1. the shelf as always, with a banner: "Pick a game for a poster". A = this game, B = back to the wall. The D-pad and L2 / R2 move
     as on any shelf, L1 searches: while the search is open every press is its own (up to 0.9.20 A and B went to the picker hidden behind
     it), its matches are a shelf to pick from, and B there goes back to the shelf before. Nothing else does anything (no game starts, no
     menu opens, no sort or filter changes).
  2. that game's pictures that fit the style (`fits`: the crop loses at most a quarter), a big preview of the chosen one, and "Get more
     art": the pictures that suit the style for THAT game only (scraper.fetch_art, ScreenScraper then libretro), into a folder of
     its own. A = this one on the wall (back in the Desk Editor, held, to be placed); B = another game; X = Get more art.
Only the picture picked is kept (posters/<game>-<kind>.<ext> in the data folder); the other fetched ones go when the choice ends,
and a kept one is set aside once no poster on the wall uses it (`tidy`). Picture sizes come from the file's header (no picture is opened on
the frame); the previews are made on the poster thread (poster_look).
"""
from __future__ import annotations

import hashlib
import logging
import struct
from functools import partial
from pathlib import Path

import pygame

from . import art_kinds, give_way
from . import poster_look
from . import menu_look as ml
from .art import text
from .scale import px as P

log = logging.getLogger(__name__)

FIT = 1.34          # a picture fits a style when the crop keeps at least ~3/4 of it (aspect ratios at most this far apart)
SQUARE = 1.0
TARGET = {"square": SQUARE, "frame": SQUARE, "frame_tall": 0.69, "frame_wide": 1.47, "record": SQUARE, "picture_disc": SQUARE, "picture_disc_black": SQUARE, "sleeve": SQUARE, "tall": 2 / 3, "wide": 3 / 2}
# what Get more art asks for, per style (ScreenScraper media types; scraper.LIBRETRO_KINDS has libretro's)
POSTER_KINDS = ("box-2D", "fanart")   # (and art_kinds.FAN_MADE) what a poster may show: front box art, official background / character art. Never
# screenshots (a gameplay HUD looks wrong on a wall), title screens, logos / marquees, cart or disc pictures
OWN_KINDS = ("art", "")                 # the game's own pictures: its box art, or one whose type isn't known (kept as it was)
# what the game's fetch asks for, per style (ScreenScraper media types; scraper.LIBRETRO_KINDS has libretro's)
WANT = {shape: POSTER_KINDS for shape in ("", "square", "frame", "frame_tall", "frame_wide", "record", "picture_disc",
                                          "picture_disc_black", "sleeve", "tall", "wide")}
KIND_NAMES = {**art_kinds.NAMES, "box-2D": "Box art", "support-2D": "Cart / disc", "support-texture": "Label", "fanart": "Background",
              "sstitle": "Title screen", "ss": "Screenshot", "wheel": "Logo", "screenmarquee": "Marquee", "box-3D": "3D box",
              "label": "Label", "cart": "Cart photo", "art": "Box art", "shape": "Cart art", "square": "Square art",
              "alt": "Other art", "icon": "Icon"}
EXTS = (".png", ".jpg", ".jpeg")
FOLDER = "posters"
SMALL = 240             # pixels: a fetched picture with no side this long goes last
EMPTY = 0.02            # bytes for each pixel: with less there is next to nothing on it
FETCHED = "Kept only if you pick it"       # (just fetched)
NO_ACCOUNT = "Nothing new without an account. X: add ScreenScraper or SteamGridDB"
COMPARED = 16           # of each fan-made type, the first this many are told apart as versions of one painting (every pair is looked at)
ENOUGH = 6              # Load more goes on until this many more fit the style (or there are no more)


# -- picture sizes without opening them ---------------------------------------------------------------------------------------------

def image_size(path) -> tuple | None:
    """(width, height) from a PNG / JPEG / GIF header; None when it can't be told."""
    try:
        with open(path, "rb") as f:
            head = f.read(32)
            if head[:8] == b"\x89PNG\r\n\x1a\n":
                return struct.unpack(">II", head[16:24])
            if head[:6] in (b"GIF87a", b"GIF89a"):
                return struct.unpack("<HH", head[6:10])
            if head[:2] != b"\xff\xd8":
                return None
            f.seek(2)
            for _ in range(400):
                b = f.read(1)
                while b and b != b"\xff":
                    b = f.read(1)
                while b == b"\xff":
                    b = f.read(1)
                if not b:
                    return None
                marker = b[0]
                if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                    continue
                n = struct.unpack(">H", f.read(2))[0]
                if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                    h, w = struct.unpack(">xHH", f.read(5))
                    return (w, h)
                f.seek(n - 2, 1)
    except (OSError, struct.error):
        return None
    return None


def fits(size, shape: str, path=None, system: str = "", kind: str = "") -> bool:
    """A picture of `size` can be this style: it fills the shape as it is, or after the smart crop (title whole, a console banner
    cut off completely: smart_crop.py). Without its path (no picture to look at) only a shape close to the style's counts."""
    if shape not in TARGET:
        return size is not None                       # Own shape: any picture
    if not size or not size[0] or not size[1]:
        return False
    if path is None:
        a, t = size[0] / size[1], TARGET[shape]
        return max(a / t, t / a) <= FIT
    from . import smart_crop
    info = _info(path, system, kind)
    return info is not None and _fills(size, info, shape)


def _fills(size, info: dict, shape: str) -> bool:
    from . import smart_crop
    from .poster_look import DISCS
    return smart_crop.plan(tuple(size), info, TARGET[shape], round_=shape in DISCS,
                           hole=0.18 if shape in ("picture_disc", "picture_disc_black") else 0.0) is not None


def _info(path, system: str = "", kind: str = "") -> dict | None:
    """What the picture holds (smart_crop.learn; opened the first time only), None when it can't be opened."""
    from . import smart_crop
    info = smart_crop.known(path)
    if info is None:
        if system:
            smart_crop.SYSTEM_OF.setdefault(str(path), system)
        if kind:
            smart_crop.KIND_OF.setdefault(str(path), kind)
        try:
            info = smart_crop.learn(str(path), pygame.image.load(str(path)))
        except (pygame.error, OSError, ValueError, MemoryError):
            return None
    return info


def fan_made_kinds(shape: str) -> tuple:
    """SteamGridDB's types whose shape can fill this style, however the title sits."""
    from . import sgdb_art
    return tuple(k for k, (_w, _q, size, _n) in sgdb_art.KINDS.items() if shape not in TARGET or _fills(size, {"b": 0.0, "t": None}, shape))


def _safe(key: str) -> str:
    return hashlib.sha1(key.encode("utf-8", "replace")).hexdigest()[:12]


def folder(data_dir) -> Path:
    return Path(data_dir) / FOLDER


def fetch_dir(data_dir, key: str) -> Path:
    return folder(data_dir) / "fetched" / _safe(key)


def allowed(kind: str, own: bool = False) -> bool:
    """A picture of this kind may be a poster. `kind`: a media type, or a fetched file's stem ("box-2D~jp", "fanart~pc~2": the
    type is the part before the first "~"); `own`: one of the game's own pictures on the SD card."""
    base = (kind or "").split("~", 1)[0]
    return base in POSTER_KINDS or base in art_kinds.FAN_MADE or (own and base in OWN_KINDS)


def _later(c) -> bool:
    """Fetched art that goes after the rest (owner 12-22): no title or logo is seen on it, it is small for a wall, or there is next to nothing on
    it (a wide background of 10 KB, SP 4). Box art always has a title, and art too busy to tell stays where it is; so do the game's
    own and kept pictures."""
    _name, path, where, size, kind = c
    if where != FETCHED:
        return False
    if size and max(size) < SMALL and kind not in art_kinds.FAN_MADE:     # (those are small previews of large ones)
        return True
    try:
        if size and Path(path).stat().st_size < EMPTY * size[0] * size[1]:
            return True
    except OSError:
        pass
    from . import smart_crop
    return kind != "box-2D" and (smart_crop.known(path) or {}).get("t", "") is None


def _versions_last(pics: list, every: list) -> list:
    """Each painting of the fan-made art once, its other versions after everything else, saying so. Told among `every` picture of the
    game: two versions may only be linked by a third that doesn't fit this style. Only what tell_versions has found so far."""
    from . import versions
    painting = {}
    for made in art_kinds.FAN_MADE:
        paths = [c[1] for c in every if c[2] == FETCHED and c[4] == made]
        painting.update(zip(paths, ((made, g) for g in versions.groups(paths[:COMPARED], look=False))))
    first, others, shown = [], [], {}
    for c in pics:
        which = painting.get(c[1])
        if which in shown:
            others.append((c[0], c[1], f"Another version of {shown[which]}", c[3], c[4]))
        else:
            first.append(c)
            if which is not None:
                shown[which] = c[0]
    return first + others


def tell_versions(game, data_dir, stop, rest=lambda: None) -> bool:
    """Find out which of the game's fetched fan-made pictures show one painting; True when some do. A second or more on the handheld with
    many pictures, so it is done once they are shown, and `rest()` waits while the person goes through them."""
    from . import versions
    got = fetch_dir(data_dir, game.key) if data_dir else None
    pics = [p for p in sorted(got.iterdir(), key=lambda p: art_kinds.order(p.stem)) if p.suffix.lower() in EXTS] if got and got.is_dir() else []
    some = False
    for made in art_kinds.FAN_MADE:
        paths = [str(p) for p in pics if art_kinds.base(p.stem) == made]
        paths = paths[:COMPARED]
        some |= versions.groups(paths, stop=stop, rest=rest) != list(range(len(paths)))
    return some


def _every(game, data_dir) -> list:
    """Each (name, path, where, size, kind) for this game: its own, kept ones, just fetched ones."""
    seen, out = set(), []

    def add(name, path, where, kind="", own=False):
        if path is None or not str(path).lower().endswith(EXTS) or not allowed(kind, own):
            return
        k = str(Path(path)).lower()
        if k in seen:
            return
        seen.add(k)
        out.append((name, str(path), where, image_size(path), kind))
    label = getattr(game, "label", None)
    kinds = dict((str(p), kind) for kind, p in (getattr(game, "choices", ()) or ()))
    system = _system(game)

    def own(kind):                 # a port's own picture is often a screenshot or a key art: not called box art
        if system == "ports" and kind in ("", "art", "label"):
            return "Your picture"
        return KIND_NAMES.get(kind, "Box art" if not kind else "Art")
    add(own(kinds.get(str(label), "")), label, "Yours: already on the SD card", kinds.get(str(label), ""), True)
    for kind, p in getattr(game, "choices", ()) or ():
        add(own(kind), p, "Yours: already on the SD card", kind, True)
    if data_dir is not None:
        base = folder(data_dir)
        stem = _safe(game.key)
        for p in sorted(base.glob(stem + "-*")) if base.is_dir() else ():
            name = p.stem[len(stem) + 1:]
            add(art_kinds.label(name, KIND_NAMES), p, "Kept for a poster", art_kinds.base(name))
        got = fetch_dir(data_dir, game.key)
        for p in sorted(got.iterdir(), key=lambda p: art_kinds.order(p.stem)) if got.is_dir() else ():
            add(art_kinds.label(p.stem), p, FETCHED, art_kinds.base(p.stem))
    return out


def _system(game) -> str:
    return game.key.split(":", 1)[0] if ":" in getattr(game, "key", "") else ""


def candidates(game, shape: str, data_dir, every: list | None = None, later_batches: dict | None = None) -> tuple[list, bool]:
    """(pictures, they fit): each (name, path, where) for this game. Only the ones that fit the style (fits: as it is, or smart-cropped
    with its title whole); when none fit, none, and False. `every`: what _every found (asked for several styles at once).
    `later_batches`: file name -> its place among the pictures fetched while the person was already looking: these stay behind the ones that
    were there, as they came, or they would slip in where the person has been."""
    out = _every(game, data_dir) if every is None else every
    system = _system(game)
    good = [c for c in out if fits(c[3], shape, c[1], system, c[4])]
    if len(good) > 1:                              # one cover once: its own, else the kept one, else the fetched one (they come in this order)
        from . import looks
        seen_looks = looks.Looks()                 # (the fan-made ones were compared with all of these as they were fetched: hundreds here)
        good = [c for c in good if c[4] in art_kinds.FAN_MADE and c[2] == FETCHED or seen_looks.new_file(c[1])]
    place = {c[1]: (later_batches or {}).get(Path(c[1]).stem, 0) for c in good}
    first = sorted((c for c in good if not place[c[1]]), key=_later)       # (stable: otherwise as they came)
    if len(first) > 1:
        first = _versions_last(first, out)
    good = first + sorted((c for c in good if place[c[1]]), key=lambda c: place[c[1]])
    return [c[:3] for c in good], bool(good)       # (none fit: none offered, owner 12-22: never filled round, never cut wrong)


def keep(data_dir, key: str, path: str) -> str:
    """The picture picked, as the poster's `art` (relative to the data folder): a just-fetched one moves to posters/ (the rest of that
    fetch goes in `drop_fetched`); the user's own art stays where it is and is named as it is."""
    p = Path(path)
    got = fetch_dir(data_dir, key)
    if got in p.parents:
        from . import smart_crop
        info = smart_crop.known(p)
        base = folder(data_dir)
        to = base / f"{_safe(key)}-{p.stem}{p.suffix.lower()}"
        try:
            base.mkdir(parents=True, exist_ok=True)
            import shutil                     # (not at the top: start-up imports, test_lean_start_imports)
            shutil.move(str(p), str(to))
            if info is not None:
                smart_crop.put(to, info)      # (cut on the wall as it was shown here)
            return f"{FOLDER}/{to.name}"
        except OSError as exc:
            log.warning("poster picture not kept: %s", exc)
            return ""
    try:
        return str(p.relative_to(Path(data_dir)))
    except ValueError:
        return str(p)


def drop_fetched(data_dir, key: str) -> None:
    """The fetched pictures not picked: gone (only CartShelf's own fetch folder for that game)."""
    if not data_dir:
        return
    got = fetch_dir(data_dir, key)
    if got.is_dir():
        import shutil                     # (not at the top: start-up imports, test_lean_start_imports)
        shutil.rmtree(got, ignore_errors=True)


def clear_fetched(data_dir) -> None:
    """Every game's fetched pictures not picked (a picker left by a crash or a power-off): gone. Only posters/fetched/."""
    got = folder(data_dir) / "fetched"
    if got.is_dir():
        import shutil                     # (not at the top: start-up imports, test_lean_start_imports)
        shutil.rmtree(got, ignore_errors=True)


OLD = "old"              # posters/old/<number>/: pictures no poster uses any more, one folder for each time some were set aside
OLD_KEPT = 10            # ...the newest ones kept (a count, not days: a handheld's clock can be wrong)


def _old_folders(base: Path) -> list:
    """posters/old/<number>/, the newest first."""
    try:
        return sorted((d for d in (base / OLD).iterdir() if d.name.isdigit() and d.is_dir()), key=lambda d: -int(d.name))
    except OSError:
        return []


def bring_back(data_dir, placements) -> int:
    """A poster's kept picture that was set aside, wanted again (a restored backup, an undo, a wall file read again after it was
    damaged): back in its place. How many."""
    n = 0
    for p in placements:
        art = str(getattr(p, "art", "") or "")
        to = folder(data_dir) / Path(art).name
        if not art.startswith(FOLDER + "/") or to.exists():
            continue
        for d in _old_folders(folder(data_dir)):
            if (d / to.name).is_file():
                try:
                    (d / to.name).rename(to)
                    n += 1
                except OSError as exc:
                    log.warning("poster picture not brought back: %s", exc)
                break
    return n


def tidy(data_dir, placements) -> None:
    """Kept pictures no poster uses any more (removed, or changed to another picture): set aside in posters/old/, the last OLD_KEPT
    times' ones kept (they were deleted at once until 2026-12-24: with an older wall back, its posters had lost their pictures).
    Only files in posters/ itself."""
    base = folder(data_dir)
    if not base.is_dir():
        return
    clear_fetched(data_dir)
    bring_back(data_dir, placements)
    used = {Path(getattr(p, "art", "") or "").name for p in placements if str(getattr(p, "art", "")).startswith(FOLDER + "/")}
    gone = [p for p in base.iterdir() if p.is_file() and p.suffix.lower() in EXTS and p.name not in used]
    if not gone:
        return
    old = _old_folders(base)
    to = base / OLD / str(int(old[0].name) + 1 if old else 1)
    try:
        to.mkdir(parents=True)
        for p in gone:
            p.rename(to / p.name)
    except OSError as exc:
        log.warning("unused poster pictures not set aside: %s", exc)       # (they stay where they are)
        return
    import shutil                         # (not at the top: start-up imports, test_lean_start_imports)
    for d in old[OLD_KEPT - 1:]:
        shutil.rmtree(d, ignore_errors=True)


# -- the choice -------------------------------------------------------------------------------------------------------------------

ALL_KINDS = tuple(dict.fromkeys(k for kinds in WANT.values() for k in kinds))   # what the game's fetch asks for: every style's wants


class Flow:
    """A poster's game, then the styles its art fills, then the picture (owner 12-22: all its art is
    fetched into a temporary folder first, and only the styles that art fits are offered), while the Desk Editor waits (`editor`).
    stage: "game" (on the shelf) -> "style" -> "art" (skipped when one picture fits the style)."""

    def __init__(self, editor, shape, was_mode: str):
        self.editor = editor
        self.shape = shape                 # the style chosen ("" = own shape); None before
        self.was_mode = was_mode
        self.stage = "game"
        self.game = None
        self.styles: list = []             # [(shape, [(name, path, where), ...]), ...]: the styles some picture fills, in SHAPES order
        self.style_sel = 0
        self.cands: list = []
        self.fit = True
        self.sel = 0
        self.top = 0                       # the first row of pictures shown (draw_art keeps the chosen one in view)
        self.job = None                    # the game's art fetch (scraper.ArtFetch)
        self.looking = None                # the thread working out which styles the pictures fill
        self.shown_gen = 0                 # ...the last one that has shown them: what it still does (tell_versions) is waited for by nobody
        self.note = ""
        self.looked = 0                    # how many of the fetch's pictures the styles were last worked out with
        self._gen = 0
        self.needs = ""                    # nothing could be asked for this port: what would help (scraper.ArtFetch.needs)
        self.asked_with = None             # the picture sites' log-ins of the last fetch (_accounts)
        self.dimmed = None                 # (the wall, it dimmed with the words' card): _veil
        self.fetched = None                # the last finished fetch: its SteamGridDB search goes on from there (_more)
        self.first_ones: set = set()       # the names the first fetch found
        self.later: dict = {}              # file name -> its place, of the pictures of the batches after the first
        self.more_from = None              # Load more pressed: how many pictures there were
        self.cart = False                  # not for the wall: a picture for this game's cart (cart_pick.py), nothing but the "art" stage
        self.putting = None                # the thread getting the full picture of the one picked, then what it is for (_put)
        self.own_search = False            # the Search shelf there is was made while picking: it goes when the picking ends

    @property
    def busy(self) -> bool:
        # (a finished fetch counts until poll() has taken it: its last pictures aren't among the styles yet)
        return self.job is not None or self.opening()

    def opening(self) -> bool:
        """The pictures here are being opened and aren't shown yet."""
        return self.looking is not None and self.looking.is_alive() and self.shown_gen != self._gen


def start(app) -> None:
    """The editor's Poster tile: to the shelf to pick the game."""
    from . import drop_sort
    drop_sort.take_key(app)                 # (a SteamGridDB key file just copied over)
    editor = app.desk_editor
    flow = Flow(editor, editor.want, app.mode)
    store = getattr(app, "store_shelf", None)            # ("Get more ports": nothing there is a game yet)
    if app.mode != "shelf" or app.game is None or (store is not None and app.shelf is store):
        order = [app.home_i] + [i for i in range(len(app.shelves)) if i != app.home_i]
        for i in order:
            if 0 <= i < len(app.shelves) and app.shelves[i].program is None and app.shelves[i].games:
                app.enter_shelf(i)
                break
    if app.game is None:
        app.notify("No games to make a poster from")
        return
    app.desk_editor = None
    app.poster_pick = flow


def _stop(flow) -> None:
    from . import looks, versions
    flow._gen += 1                          # (a survey still running is ignored when it ends)
    flow.fetched, flow.later, flow.putting, flow.more_from = None, {}, None, None
    if flow.job is not None:
        flow.job.cancel()
        flow.job = None
    looks.forget()                          # (each game's pictures were kept until the next ones pushed them out: 7 to 9 MB a game)
    versions.forget()
    poster_look.forget_previews()


def leave(app) -> None:
    """Something else takes the screen (a game started from outside): the editor is back as it was, with every poster put up so far."""
    if getattr(app, "poster_pick", None) is not None:
        _back_to_editor(app, app.poster_pick, picking=False)


def _own_matches(app, flow) -> bool:
    """The Search shelf made while picking is there."""
    return flow.own_search and getattr(app, "search_shelf", None) is not None


def _back_to_editor(app, flow, picking: bool) -> None:
    app.poster_pick = None
    app.search = None
    if _own_matches(app, flow):
        app.close_search_shelf()                           # (back on the shelf the search was opened on)
    _stop(flow)
    if flow.game is not None and app.cfg.data_dir:
        drop_fetched(app.cfg.data_dir, flow.game.key)
    if flow.was_mode == "home":
        app.mode = "home"
    if flow.cart:                                          # (no Desk Editor waits)
        return
    flow.editor.picking = picking
    flow.editor.want = None
    app.desk_editor = flow.editor


def had_any(game, data_dir) -> bool:
    """The game has some picture (that fits this style or not)."""
    return bool(getattr(game, "label", None)) or bool(getattr(game, "choices", ()))


def survey(game, data_dir, shapes=None, later_batches: dict | None = None, new_only: bool = False,
           gone=frozenset()) -> list:
    """[(shape, pictures that fill it)] for every style some picture of the game fills (opens each picture once: a thread's work).
    `new_only`: without the game's own and kept pictures; `gone`: names of fetched ones not to be shown (scraper.ArtFetch.gone)."""
    out, every = [], [c for c in _every(game, data_dir) if (Path(c[1]).stem not in gone if c[2] == FETCHED else not new_only)]
    for shape in (poster_look.SHAPES if shapes is None else shapes):
        got, ok = candidates(game, shape, data_dir, every, later_batches)
        if ok:
            out.append((shape, got))
    from . import smart_crop
    smart_crop.save()                        # (once, when every style has been looked at)
    return out


PRESS_QUIET_S = 0.6        # no press for this long: the person has stopped going through the pictures


def _pressing(app) -> bool:
    """A press just now: sorting the versions took the drawing's turns, 9 ms of each press (2026-12-24)."""
    import time
    return time.monotonic() - getattr(app, "last_press", 0.0) < PRESS_QUIET_S


def _look(app, flow) -> None:
    """Which styles the game's pictures fill, worked out on a thread of its own (pictures opened and looked at: never on a frame)."""
    import threading
    flow._gen += 1
    gen, game, data_dir, later = flow._gen, flow.game, app.cfg.data_dir, dict(flow.later)
    only = {"shapes": (flow.shape,), "new_only": True} if flow.cart else {}
    only["gone"] = getattr(flow.job or flow.fetched, "gone", frozenset())

    def old():
        return gen != flow._gen

    def work():
        from .background_work import Breather
        try:
            with give_way.working():
                show(survey(game, data_dir, later_batches=later, **only))
            if tell_versions(game, data_dir, old, Breather(lambda: _pressing(app), old)):
                with give_way.working():
                    show(survey(game, data_dir, later_batches=later, **only))  # (one painting's other versions now at the end)
        except Exception:                    # (a broken picture: no styles from it, the picker stays usable)
            log.exception("poster styles not worked out")
            if flow.styles and gen == flow._gen and flow.shown_gen == gen:
                return                       # (already shown: only the sorting failed)
            show([])

    def show(got):
        if gen != flow._gen:
            return
        flow.shown_gen = gen
        was = flow.styles[flow.style_sel][0] if flow.styles and flow.style_sel < len(flow.styles) else None
        flow.styles = got
        flow.style_sel = next((i for i, (s, _) in enumerate(got) if s == was), 0)
        if flow.stage == "art":
            at = flow.cands[flow.sel][1] if flow.sel < len(flow.cands) else None
            end = len(flow.cands)
            flow.cands = dict(got).get(flow.shape, flow.cands)
            if at is not None or flow.more_from is None:
                flow.sel = next((i for i, c in enumerate(flow.cands) if c[1] == at), min(flow.sel, max(0, len(flow.cands) - 1)))   # (still on the same picture)
            else:
                flow.sel = min(flow.sel, end)              # on Load more: the first new picture comes under it
    flow.looking = threading.Thread(target=work, name="poster-styles", daemon=True)
    flow.looking.start()


def _open_styles(app, flow, game) -> None:
    """The game picked: the styles its pictures already on the SD card fill at once, and its art fetched (that game only)."""
    flow.game, flow.stage, flow.style_sel, flow.styles, flow.note = game, "style", 0, [], ""
    _look(app, flow)
    _get_more(app, flow)


def _get_more(app, flow) -> None:
    if flow.job is not None and not flow.job.finished or flow.game is None or not app.cfg.data_dir:
        return
    from . import scraper
    flow.fetched, flow.more_from = None, None
    flow.note, flow.looked, flow.needs, flow.asked_with = "Getting more art for this game...", 0, "", _accounts(app)
    dest = fetch_dir(app.cfg.data_dir, flow.game.key)
    try:
        flow.job = scraper.fetch_art(app, flow.game, ALL_KINDS, dest, more=True, **({"fan_made_kinds": fan_made_kinds(flow.shape)} if flow.cart else {}))
    except Exception as exc:                 # (no network stack, no accounts: what's on the SD card only)
        log.warning("poster art fetch not started: %s", exc)
        flow.job, flow.note = None, "Only the art on your SD card (no fetch)"


def can_load_more(flow) -> bool:
    """SteamGridDB has pictures for the style on the screen that nobody has looked at yet: the row ends in a Load more tile."""
    search = getattr(flow.fetched, "fan_made", None)
    return search is not None and flow.job is None and not search.ended(fan_made_kinds(flow.shape))


def _load_more(flow) -> None:
    """The next best of SteamGridDB's pictures for this style, behind the ones there (owner 2026-12-24)."""
    from . import scraper
    flow.job = scraper.MoreFanMade(flow.fetched, fan_made_kinds(flow.shape))
    flow.looked = len(flow.fetched.found)
    flow.job.start()


def seen_of_all(flow) -> str:
    """", 34 of 212 on SteamGridDB looked at" for the style on the screen, "" without them."""
    search = getattr(flow.job or flow.fetched, "fan_made", None)
    if search is None:
        return ""
    looked, total = search.count(fan_made_kinds(flow.shape))
    return f", {looked} of {total} on SteamGridDB looked at" if total else ""


def _accounts(app) -> tuple:
    """Whether the picture sites can be asked with a log-in, and whether there is a SteamGridDB key (never the words themselves)."""
    acc = getattr(app, "accounts", None)
    return bool(getattr(acc, "ss_use", False)), bool(getattr(acc, "sgdb_key", ""))


def _no_account(flow) -> bool:
    """The last search had neither a ScreenScraper sign-in nor a SteamGridDB key (only libretro's box art, or nothing, was asked)."""
    return flow.asked_with == (False, False)


def _over(app) -> bool:
    """Accounts (or its keyboard) is open over the picker: the presses and the screen are its own."""
    return getattr(app, "menu", None) is not None or bool(getattr(app, "entry", None))


def _open_accounts(app) -> None:
    """The picture sites' rows of Accounts, over the picker; B comes back to the same game (poll looks again when one was added)."""
    from . import art_menus
    from .menus import Menu
    app.menu = Menu("Accounts", art_menus.account_rows(app)).load()


def poll(app) -> None:
    """Each frame while it's open: a finished fetch has its pictures looked at (on the thread) and the styles grow."""
    flow = getattr(app, "poster_pick", None)
    if flow is not None:
        poll_flow(app, flow)


def poll_flow(app, flow) -> None:
    """The same for a search of its own (label_search.py)."""
    if flow.putting is not None and flow.putting.done:
        _put_now(app, flow, flow.putting.path)
        return
    if flow.more_from is not None and not flow.busy:       # Load more: on until some fit (a page of them may all be cut wrong)
        if len(flow.cands) - flow.more_from < ENOUGH and flow.stage == "art" and can_load_more(flow):
            _load_more(flow)
        else:
            flow.more_from = None
            flow.sel = min(flow.sel, max(0, len(flow.cands) - 1))
    if flow.job is None:
        if (flow.needs or _no_account(flow)) and (flow.stage == "style" or flow.cart) and not _over(app) and _accounts(app) != flow.asked_with:
            _get_more(app, flow)               # an account or a key was added (typed, or from a key file)
        return
    if not flow.job.finished:                              # shown as they come in (one look at a time)
        n = len(getattr(flow.job, "found", {}) or {})
        if n > flow.looked and not flow.opening():
            flow.looked = n
            _place(flow)
            flow.note = f"Getting more art for this game... {n} so far"
            _look(app, flow)
        return
    _place(flow)
    job, flow.job = flow.job, None
    flow.fetched = job
    flow.needs = getattr(job, "needs", "")
    n = len(getattr(job, "found", {}) or {})
    said = getattr(job, "message", "") or ""
    if flow.more_from is not None and said and not said.startswith("No pictures found"):
        flow.note = said                                     # (a later batch: why there are no more)
    elif n:
        flow.note = f"Fetched for this game only: {n} more picture{'s' if n != 1 else ''}"
    elif not said or said.startswith("No pictures found"):   # (the fetch's own words name nothing new, not nothing at all)
        flow.note = "No new pictures found for this game: the ones on your SD card"
        if _no_account(flow):                                # (the two sites with the most art weren't asked)
            flow.note = "No new pictures: add an account in Accounts" if flow.cart else NO_ACCOUNT
    elif said.startswith("network error"):                   # (the whole reason, with the site's address, is in the log)
        flow.note = "No new pictures: no answer from the internet"
    else:
        flow.note = f"No new pictures: {said}"
    _look(app, flow)


def _place(flow) -> None:
    """The pictures of a later batch get their place behind the ones that were there."""
    if flow.fetched is not None:
        for name in tuple(flow.job.found):          # (a copy: the fetch's thread goes on adding to it; SP 5 2026-12-24)
            if name not in flow.first_ones and name not in flow.later:
                flow.later[name] = len(flow.later) + 1
    else:
        flow.first_ones = set(getattr(flow.job, "found", {}) or {})


def placed_fits(app, placement, shape: str) -> bool:
    """X on a poster on the wall: its picture fills that style (else the style is skipped). A picture that can't be told: True."""
    from .poster import game_key
    path = None
    if getattr(placement, "art", ""):
        art = Path(placement.art)
        path = art if art.is_absolute() or not app.cfg.data_dir else Path(app.cfg.data_dir) / art
    else:
        key = game_key(placement.sticker)
        path = poster_look.STATE["source"].art.get(key) if key else None
    if path is None:
        return True
    size = image_size(path)
    if not size:
        return True
    key = game_key(placement.sticker) or ""
    return fits(size, shape, str(path), key.split(":", 1)[0] if ":" in key else "")


class _Full:
    """The full picture of the small preview picked, on a thread; `path` then is it, or the preview when it couldn't be had. `shape`: also
    `cut` to that cart's label."""

    def __init__(self, url: str, preview, shape: str = ""):
        import threading
        self.path, self.done, self.cut = preview, False, b""
        self._url, self._shape = url, shape
        threading.Thread(target=self._work, name="poster-full", daemon=True).start()

    def _work(self):
        from . import scraper
        try:
            with give_way.working():
                if self._url:
                    self.path = str(scraper.full_picture(self._url, Path(self.path)))
                if self._shape:
                    from . import cart_pick
                    self.cut = cart_pick.cut(self.path, self._shape)
        except Exception as exc:                 # (the preview is a picture too)
            log.warning("full poster picture not fetched (%s)", type(exc).__name__)
        self.done = True


def _put(app, flow, path) -> None:
    url = getattr(flow.fetched or flow.job, "full", {}).get(Path(path).stem, "") if path else ""
    if flow.cart:
        flow.putting = _Full(url, path, flow.shape)
    elif url and fetch_dir(app.cfg.data_dir, flow.game.key) in Path(path).parents:
        flow.putting = _Full(url, path)                  # (poll puts it up as soon as it is here)
    else:
        _put_now(app, flow, path)


def _put_now(app, flow, path) -> None:
    if flow.cart:
        from . import cart_pick
        cut, game = flow.putting.cut, flow.game
        _back_to_editor(app, flow, picking=False)
        try:
            if not cut:
                raise OSError("the picture couldn't be opened")
            cart_pick.use(app, game, cart_pick.keep(app.cfg.labels_dir, game, cut))
        except OSError as exc:
            log.warning("cart picture not kept: %s", exc)
            app.notify("That picture couldn't be saved", 4)
        return
    if str(path) == str(getattr(flow.game, "label", None)):
        art = ""                                         # its own label picture: the game's art as it is (follows a new scrape)
    else:
        art = keep(app.cfg.data_dir, flow.game.key, path) if app.cfg.data_dir else path
    if not flow.editor.put_poster(flow.game.key, flow.shape, art):
        app.notify(flow.editor.message)
    _back_to_editor(app, flow, picking=False)


def action(app, a: str) -> bool:
    """A press while a poster's game, style or picture is chosen; True = taken."""
    flow = getattr(app, "poster_pick", None)
    if flow is None or _over(app) or getattr(app, "search", None) is not None:
        return False                                       # (the search is open over the shelf: the press is its own)
    if flow.stage == "game":
        if a == "l" and getattr(app, "search_shelf", None) is None:
            flow.own_search = True
        if a in ("left", "right", "up", "down", "l", "l2", "r2"):
            return False                                   # the shelf moves, or is searched, as always
        if a == "a" and app.game is not None:
            _open_styles(app, flow, app.game)
        elif a == "b" and _own_matches(app, flow):         # from the matches: every game again
            app.sounds.play_nav("back")
            app.close_search_shelf()
        elif a == "b":
            _back_to_editor(app, flow, picking=flow.editor.rotating)
        return True
    if flow.putting is not None:                           # the one picked is on its way: only B, which lets go of it
        if a == "b":
            flow.putting = None
        return True
    if flow.stage == "style":
        n = len(flow.styles)
        if a in ("left", "right", "up", "down") and n:
            flow.style_sel = _step(min(flow.style_sel, n - 1), a, n)
        elif a == "a" and n:
            flow.shape, pics = flow.styles[flow.style_sel]
            if len(pics) == 1 and not flow.busy and not can_load_more(flow):           # one picture fits: no picture step (owner 12-22, one press fewer); not
                # while more are being looked for: the first one in would be the only choice
                _put(app, flow, pics[0][1])
            else:
                flow.stage, flow.cands, flow.fit, flow.sel, flow.top = "art", list(pics), True, 0, 0
        elif a == "x" and n and _no_account(flow) and not flow.busy:
            _open_accounts(app)
        elif a == "a" and flow.needs and not flow.busy:   # no site can be asked yet: to where that is changed
            _open_accounts(app)
        elif a in ("a", "x") and not n and not flow.needs and not flow.busy:   # nothing fits: the fetch once more (Wi-Fi back)
            _get_more(app, flow)
        elif a == "b":
            _stop(flow)
            drop_fetched(app.cfg.data_dir, flow.game.key)
            flow.stage, flow.game, flow.styles, flow.note = "game", None, [], ""
        return True
    n = len(flow.cands)
    tiles = n + (can_load_more(flow) or flow.more_from is not None)
    if a in ("left", "right", "up", "down", "l", "r") and n:   # L1 / R1: a page at a time (there can be hundreds)
        flow.sel = _step(min(flow.sel, tiles - 1), a, tiles)
    elif a == "a" and flow.sel >= n and tiles > n:         # Load more
        if flow.more_from is None:
            flow.more_from = n
            _load_more(flow)
    elif a == "a" and n:
        _put(app, flow, flow.cands[flow.sel][1])
    elif a == "a" and flow.cart and not flow.busy:         # nothing there: to Accounts, or once more
        (_open_accounts if flow.needs else partial(_get_more, flow=flow))(app)
    elif a == "b" and flow.cart:
        app.sounds.play_nav("back")
        _back_to_editor(app, flow, picking=False)
    elif a == "b":
        flow.stage, flow.more_from = "style", None         # back to the styles (the fetch kept)
    return True


# -- drawing ----------------------------------------------------------------------------------------------------------------------

def _card(w, h, alpha=232):
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    pygame.draw.rect(s, (18, 19, 26, alpha), s.get_rect(), border_radius=P(14))
    return s


def hints(app) -> tuple:
    """The buttons under the shelf while a poster's game is picked."""
    return ("A", "This game"), ("B", "All games" if _own_matches(app, app.poster_pick) else "Back to the wall"), ("L", "Search")


def draw_banner(c, flow, found: bool = False) -> None:
    """Over the shelf: what to do now. `found`: the shelf is the matches of a search made here."""
    w, h = P(430), P(46)
    at = ((c.get_width() - w) // 2, P(10))
    c.blit(_card(w, h), at)
    icon = poster_look.style_tile("frame", P(34))
    c.blit(icon, (at[0] + P(10), at[1] + (h - icon.get_height()) // 2))
    t = text(P(17), "Pick a game for a poster", ml.CREAM)
    c.blit(t, (at[0] + P(56), at[1] + P(5)))
    t = text(P(12), "A: this game   B: all games   L1: search again" if found else
             "A: this game   B: the wall   L1: search   Up / Down: system", (176, 176, 184))
    c.blit(t, (at[0] + P(56), at[1] + P(26)))


COLS, ROWS = 4, 3          # the picker's grid: every style on one page (11 fit as 4 + 4 + 3), pictures 12 at a time, up / down
VEIL = 90                  # how much the wall round the panel is dimmed: as much of it as can be shown stays in view


def covers(app) -> bool:
    """The picker's panel is on the screen (a style or a picture being chosen): the shelf behind it doesn't show, so its cart
    doesn't bob (SP 5 g1: the hidden bob redrew the whole screen 15 times a second, 13 ms each)."""
    pick = getattr(app, "poster_pick", None)
    return pick is not None and pick.stage in ("style", "art") and getattr(app, "menu", None) is None


def sliding(app) -> bool:
    """The panel's spinner turns (pictures still on their way), or the Cart Editor's Label page's: drawn SPIN_FPS times a second, else the
    picker is a still page."""
    if getattr(getattr(app, "studio", None), "search", None) is not None:
        from . import label_search
        return bool(label_search.words(app))
    return covers(app) and bool(working(app.poster_pick))


def panel_rect(c) -> pygame.Rect:
    """The picker's panel: large, with the wall showing round it (not the whole screen), above the button hints."""
    W, H = c.get_size()
    return pygame.Rect(P(48), P(26), W - 2 * P(48), H - P(26) - P(54))


def _veil(c, flow, background, title, note):
    """The dimmed wall and the panel with the words; the rect the tiles go in. The dimmed wall and the panel are kept with the
    flow: one plain copy a frame instead of a whole see-through screen (it was half of the picker's frame)."""
    kept = flow.dimmed
    rect = panel_rect(c)
    if kept is None or kept[0] is not background or kept[1].get_size() != c.get_size():
        wall = c.copy()
        wall.blit(background, (0, 0))
        veil = pygame.Surface(c.get_size(), pygame.SRCALPHA)
        veil.fill((10, 10, 14, VEIL))
        wall.blit(veil, (0, 0))
        wall.blit(_card(rect.w, rect.h, 214), rect.topleft)
        kept = flow.dimmed = (background, wall)
    c.blit(kept[1], (0, 0))
    c.blit(text(P(19), title, ml.CREAM), (rect.x + P(16), rect.y + P(9)))
    c.blit(text(P(13), note, (176, 176, 184)), (rect.x + P(16), rect.y + P(34)))
    return _content(c)


BIG = 0.42       # the share of the panel's width for the hovered tile shown large at its right (owner 12-28)


def _content(c) -> pygame.Rect:
    """Where the tiles go in the panel: its left part; the right part shows the hovered one large (_big_rect)."""
    rect = panel_rect(c)
    big = round(rect.w * BIG)
    return pygame.Rect(rect.x + P(14), rect.y + P(58), rect.w - P(28) - big - P(10), rect.h - P(58) - P(12))


def _big_rect(c) -> pygame.Rect:
    """The panel's right part: the hovered tile's picture large, and what it is under it."""
    grid = _content(c)
    full = panel_rect(c)
    return pygame.Rect(grid.right + P(10), grid.y, full.right - P(14) - grid.right - P(10), grid.h)


def _big(c, pic, name, words) -> None:
    """The hovered tile, large (owner 12-28):
    its picture as it will look in this style, its name and where it is from under it."""
    r = _big_rect(c)
    pygame.draw.rect(c, ml.TILE, r, border_radius=P(14))
    lines = ml.wrap(words, ml.font(P(12)), r.w - P(16), 2) if words else []
    below = P(24) + len(lines) * P(16) + P(8)
    side = max(P(24), min(r.w - P(20), r.h - below - P(14)))
    s = pic(side) if callable(pic) else pic
    if s is not None:
        c.blit(s, (r.centerx - s.get_width() // 2, r.y + P(10) + (r.h - below - P(14) - s.get_height()) // 2))
    from .art import ellipsize
    t = text(P(15), ellipsize(name, ml.font(P(15)), r.w - P(16)), ml.CREAM)
    y = r.bottom - below + P(4)
    c.blit(t, (r.centerx - t.get_width() // 2, y))
    y += P(22)
    for line in lines:
        t = text(P(12), line, (190, 190, 198))
        c.blit(t, (r.centerx - t.get_width() // 2, y))
        y += P(16)


SPIN_FPS = 12      # the spinner's turns a second: it moves alone, the grid is drawn again only on a press


def working(flow) -> str:
    """What the spinner says while pictures are still on their way, or "" when everything is in."""
    if getattr(flow, "putting", None) is not None:
        return "Getting the full picture"
    if getattr(flow, "more_from", None) is not None:
        return "Loading more pictures"
    return "Still getting pictures" if getattr(flow, "busy", False) else ""


def _working(c, rect, words, ms=None) -> pygame.Rect:
    """A turning ring of dots and what's happening, in a small pill at the panel's top right, for as long as pictures are still
    being fetched: the grid stays usable under it. Returns where it is (the only part that changes between presses)."""
    if not words:
        return pygame.Rect(0, 0, 0, 0)
    label = text(P(14), words, ml.CREAM)
    d = P(20)
    w, h = P(10) + d + P(8) + label.get_width() + P(14), max(d, label.get_height()) + P(8)
    full = panel_rect(c)
    box = pygame.Rect(full.right - P(14) - w, full.y + P(26), w, h)      # (under the amber SD pill's corner, above the grid)
    pygame.draw.rect(c, (52, 54, 66), box, border_radius=h // 2)
    pygame.draw.rect(c, (96, 98, 112), box, 1, border_radius=h // 2)
    _dots(c, box.x + P(12) + d // 2, box.centery, d // 2 - max(1, P(2)), ms)
    c.blit(label, (box.x + P(12) + d + P(8), box.centery - label.get_height() // 2))
    return box


def _dots(c, cx: int, cy: int, r: int, ms=None, dot: int | None = None) -> None:
    """The turning ring of dots (`dot`: the head's radius)."""
    dots = 10
    step = int(((pygame.time.get_ticks() if ms is None else ms) / 1000) * SPIN_FPS) % dots
    import math
    for k in range(dots):
        age = (step - k) % dots                       # 0 = the head: brightest and largest
        a = 2 * math.pi * k / dots - math.pi / 2
        shade = max(70, 250 - age * 22)
        pygame.draw.circle(c, (shade, shade, min(255, shade + 6)), (round(cx + r * math.cos(a)), round(cy + r * math.sin(a))),
                           max(1, round((dot or P(3)) * (1.0 - age * 0.06))))


def top_row(chosen: int, count: int, top: int = 0, cols: int = COLS, rows: int = ROWS) -> int:
    """The first row shown so that the chosen tile is in view, moving as little as can be from `top`."""
    last = max(0, (count + cols - 1) // cols - rows)
    r = max(0, chosen) // cols
    top = min(top, r) if r < top else max(top, r - rows + 1)
    return max(0, min(top, last))


_PAGE: dict = {}       # "page": (what's on it, the whole page drawn without the chosen tile): _page


def _tile(c, t, pic, cap, on, tw, th) -> None:
    """A tile: its picture, and its caption under it (None: no caption, the picture in the middle; the large preview names it)."""
    pygame.draw.rect(c, ml.CREAM if on else ml.TILE, t, border_radius=P(12))
    if cap is None:
        c.blit(pic, (t.centerx - pic.get_width() // 2, t.centery - pic.get_height() // 2))
        return
    c.blit(pic, (t.centerx - pic.get_width() // 2, t.y + P(6) + (th - P(30) - pic.get_height()) // 2))
    size = next((n for n in (12, 11, 10, 9) if text(P(n), cap, ml.CREAM).get_width() <= tw - P(6)), 8)
    s = text(P(size), cap, (24, 24, 30) if on else (200, 200, 206))
    c.blit(s, (t.centerx - s.get_width() // 2, t.bottom - P(21)))


TILE_ASPECT = {"tall": 2 / 3, "frame_tall": 2 / 3, "wide": 3 / 2, "frame_wide": 3 / 2}   # width / height of a style's picture


def _layout(tiles, rect, top=0, cols=COLS, rows=ROWS, captions=True, aspect=1.0):
    """Where the tiles on this page go: ([(tile's rect, picture, caption, index)], tile w, tile h, scroll bar or None). A picture
    can be a function of the room it has: asked only when it shows; a short last row is centred when it all fits on one page."""
    gap = P(8)
    count = len(tiles)
    all_rows = (count + cols - 1) // cols
    scroll = all_rows > rows
    w = rect.w - (P(14) if scroll else 0)
    tw, th = (w - (cols - 1) * gap) // cols, (rect.h - (rows - 1) * gap) // rows
    if captions:
        room = min(tw - P(12), th - P(30))
    else:                                       # no caption: the picture as large as the tile lets its shape be (its longer side)
        w_in, h_in = tw - P(12), th - P(12)
        room = min(h_in, round(w_in / aspect)) if aspect < 1 else min(w_in, round(h_in * aspect))
    shown = []
    for k in range(cols * rows):
        i = top * cols + k
        if i >= count:
            break
        r, col = divmod(k, cols)
        x = rect.x + col * (tw + gap)
        if not scroll and r == all_rows - 1:                       # the last, short row: in the middle
            x += (cols - (count - r * cols)) * (tw + gap) // 2
        pic, cap = tiles[i]
        shown.append((pygame.Rect(x, rect.y + r * (th + gap), tw, th), pic(room) if callable(pic) else pic, cap if captions else None, i))
    bar = None
    if scroll:
        bx, bh = rect.right - P(6), rows * th + (rows - 1) * gap
        bar = ((bx, rect.y, P(5), bh), (bx, rect.y + bh * top // all_rows, P(5), max(P(10), bh * rows // all_rows)))
    return shown, tw, th, bar


def _grid(c, tiles, chosen, rect, top=0, cols=COLS, rows=ROWS):
    """Tiles (picture, caption) in a grid of `cols` x `rows` in `rect`, from row `top`, a bar at the right when there are more
    rows than show. Returns the room a picture has."""
    shown, tw, th, bar = _layout(tiles, rect, top, cols, rows)
    for t, pic, cap, i in shown:
        _tile(c, t, pic, cap, i == chosen, tw, th)
    _bar_right(c, bar)
    return min(tw - P(12), th - P(30))


def _bar_right(c, bar) -> None:
    if bar:
        pygame.draw.rect(c, (60, 62, 74), bar[0], border_radius=P(3))
        pygame.draw.rect(c, ml.CREAM, bar[1], border_radius=P(3))


def _page(c, flow, background, title, note, tiles, chosen, top, hints, pairs, captions=True, aspect=1.0) -> None:
    """The panel, its words and the grid are kept as one picture: a press draws that, then the chosen tile and the button hints
    (SP 5 g3: 12 tiles and the words drawn again were 17 ms a press). Made again when anything on it changes:
    a picture finished, a scroll, new tiles, other words."""
    rect = _content(c)
    shown, tw, th, bar = _layout(tiles, rect, top, captions=captions, aspect=aspect)
    key = (id(background), c.get_size(), title, note, top, bar,
           tuple((tuple(t), id(pic), cap) for t, pic, cap, _i in shown))
    kept = _PAGE.get("page")
    if kept is not None and kept[0] == key and all(a is b for a, b in zip(kept[2], (pic for _t, pic, _c, _i in shown))):
        c.blit(kept[1], (0, 0))
    else:
        _veil(c, flow, background, title, note)
        for t, pic, cap, i in shown:
            _tile(c, t, pic, cap, False, tw, th)
        _bar_right(c, bar)
        if kept is not None and kept[1].get_size() == c.get_size() and kept[1].get_masks() == c.get_masks():
            kept[1].blit(c, (0, 0))                  # (the same memory again: a new whole screen of it costs the SP more than the drawing)
            keep = kept[1]
        else:
            keep = c.copy()
        _PAGE["page"] = (key, keep, [pic for _t, pic, _c, _i in shown])
    for t, pic, cap, i in shown:
        if i == chosen:
            _tile(c, t, pic, cap, True, tw, th)
    hints(c, pairs)                 # (each frame: a mouse or a finger finds its buttons where they are drawn)


def _step(sel: int, a: str, tiles: int, cols: int = COLS, page: int = COLS * ROWS) -> int:
    """The D-pad on a grid: left / right one tile (round at the ends), up / down a row, L1 / R1 a page (both stop at the ends)."""
    if not tiles:
        return 0
    if a in ("left", "right"):
        return (sel + (1 if a == "right" else -1)) % tiles
    if a in ("up", "down"):
        to = sel + (cols if a == "down" else -cols)
        return to if 0 <= to < tiles else (tiles - 1 if a == "down" and sel // cols < (tiles - 1) // cols else sel)
    if a in ("l", "r"):
        return max(0, min(tiles - 1, sel + (page if a == "r" else -page)))
    return sel


def _nothing(c, flow) -> None:
    """No picture to offer: why, in the middle and large, and the button that helps (owner 12-22: the small line read as a failed scrape)."""
    if flow.needs:
        head, words, button = "No art for this port yet", flow.needs, "Open Accounts"
    else:
        why = flow.note if flow.note.startswith(("No new pictures:", "Only the art")) else "No box art or background art was found for it"
        head, words, button = "No art for this game yet", why, "Try again"
    lines = ml.wrap(words, ml.font(P(20)), P(470), 3)
    w, h = P(530), P(136) + len(lines) * P(27)
    x, y = (c.get_width() - w) // 2, P(100)
    c.blit(_card(w, h, 240), (x, y))
    t = text(P(27), head, ml.CREAM)
    c.blit(t, (x + (w - t.get_width()) // 2, y + P(18)))
    y += P(62)
    for line in lines:
        t = text(P(20), line, (212, 212, 218))
        c.blit(t, (x + (w - t.get_width()) // 2, y))
        y += P(27)
    ml.ask_button(c, pygame.Rect(c.get_width() // 2 - P(120), y + P(12), P(240), P(44)), button, True, False)



def _spinner(side):
    pic = pygame.Surface((side, side), pygame.SRCALPHA)
    m = side // 2
    pygame.draw.circle(pic, (60, 62, 74), (m, m - P(4)), int(side * 0.3))
    pygame.draw.arc(pic, ml.CREAM, (m - side // 4, m - P(4) - side // 4, side // 2, side // 2), 0.6, 4.6, P(4))
    return pic


def _plus(side):
    pic = pygame.Surface((side, side), pygame.SRCALPHA)
    m, arm, half = side // 2, int(side * 0.22), max(1, side // 28)
    pygame.draw.circle(pic, (60, 62, 74), (m, m), int(side * 0.4))
    pygame.draw.rect(pic, ml.CREAM, (m - arm, m - half, 2 * arm, 2 * half), border_radius=half)
    pygame.draw.rect(pic, ml.CREAM, (m - half, m - arm, 2 * half, 2 * arm), border_radius=half)
    return pic


def draw_styles(c, flow, background, hints) -> None:
    """Every style the game's pictures fill on one page, each shown with its first picture, on a panel over the wall (owner 12-24:
    all at once, no sideways row). A thin bar at the top while more art is on its way."""
    title = f"{getattr(flow.game, 'title', '')}  -  pick a style"
    n = len(flow.styles)
    note = flow.note or (f"{n} of {len(poster_look.SHAPES)} styles fit this game's art" if n else "")
    if flow.busy and n:                       # (the spinner says pictures are still coming: the note says what's there so far)
        note = f"{n} of {len(poster_look.SHAPES)} styles fit so far"
    elif flow.busy:
        note = note or "Getting art for this game..."
    if not n and not flow.busy:                # nothing to offer: said in the middle (_nothing)
        note = "CartShelf has nowhere to look for its art yet" if flow.needs else "Nothing to make a poster from yet"
    corner = ""
    if n:
        pics = flow.styles[min(flow.style_sel, n - 1)][1]       # (what the chosen one shows: "Fan-made ..." too)
        k = len(pics)
        corner = f"{pics[0][0]}  -  {f'the first of {k} pictures' if k != 1 else 'the only picture'} for this style"
    if n:
        return _styles_page(c, flow, background, title, note, corner, hints)
    rect = _veil(c, flow, background, _title(c, title, corner), note) or panel_rect(c)
    _working(c, rect, working(flow))
    if not n:
        if not flow.busy:
            _nothing(c, flow)
        hints(c, [("B", "Another game")] if flow.busy else [("A", "Open Accounts" if flow.needs else "Try again"), ("B", "Another game")])
        return


def _styles_page(c, flow, background, title, note, corner, hints) -> None:
    n = len(flow.styles)
    sel = min(flow.style_sel, n - 1)
    tiles = [(partial(lambda side, p, s: poster_look.preview(p, s, side), p=pics[0][1], s=shape), poster_look.SHAPE_NAMES.get(shape, ""))
             for shape, pics in flow.styles]
    _page(c, flow, background, _title(c, title), note, tiles, sel, 0, hints,
          [("D-pad", "Choose"), ("A", "This style")] + [("X", "Add account")] * (_no_account(flow) and not flow.busy) + [("B", "Another game")])
    _big(c, tiles[sel][0], tiles[sel][1], corner)
    _working(c, _content(c), working(flow))


def _corner(c, words) -> None:
    """More about the chosen tile (its caption says what it is), along the panel's bottom: the top right is where the amber
    "Saving to SD card" pill and the level card show (SP 5 g1, 640x480: the pill covered these words)."""
    if not words:
        return
    from .art import ellipsize
    full = panel_rect(c)
    s = text(P(13), ellipsize(words, ml.font(P(13)), full.w - 2 * P(16)), (200, 200, 206))
    c.blit(s, (full.x + P(16), full.bottom - P(8) - s.get_height()))


def _title(c, title, corner="") -> str:
    """The panel's title, cut off with "..." where the panel ends (a long game name, a small screen). (`corner`: no longer
    beside it, kept for callers.)"""
    from .art import ellipsize
    return ellipsize(title, ml.font(P(19)), panel_rect(c).w - 2 * P(16))


def draw_art(c, flow, background, hints) -> None:
    """The pictures that fill the chosen style, 12 at a time in the same grid, scrolling up and down; Load more is the last tile,
    only when there are more to look at."""
    n = len(flow.cands)
    more = flow.more_from is not None or can_load_more(flow)
    tiles_n = n + bool(more)
    sel = min(flow.sel, max(0, tiles_n - 1))
    if sel < n:
        what = flow.cands[sel][2]                 # where it is from, or what happens to it (the tile says what it is)
    elif more:
        what = "The next ones appear here" if flow.more_from is not None else f"The next best pictures for this {'cart' if flow.cart else 'style'}"
    else:
        what = ""
    title = _title(c, f"{getattr(flow.game, 'title', '')}  -  {poster_look.SHAPE_NAMES.get(flow.shape, '')}", what)
    note = "Getting the full picture..." if flow.putting is not None else \
        f"{n} picture{'s' if n != 1 else ''} fit{'' if n != 1 else 's'} this {'cart' if flow.cart else 'style'}{seen_of_all(flow)}"
    back = ("B", "Back" if flow.cart else "Other styles")
    if n or more:
        tiles = [(partial(lambda side, p: poster_look.preview(p, flow.shape, side), p=p), name) for name, p, _ in flow.cands]
        if more:
            coming = flow.more_from is not None
            tiles.append((_spinner if coming else _plus, "Getting more..." if coming else "Load more"))
        flow.top = top_row(sel, len(tiles), getattr(flow, "top", 0))
        pairs = [("B", "Not this one")] if flow.putting is not None else \
            [("D-pad", "Choose"), ("L1 R1", "A page"), ("A", "Load more" if sel >= n else "Put it on the cart" if flow.cart else "Put it on the wall"), back]
        _page(c, flow, background, title, note, tiles, sel, flow.top, hints, pairs, captions=False,   # (the preview names it)
              aspect=TILE_ASPECT.get(flow.shape, 1.0))
        pic, name = tiles[min(sel, len(tiles) - 1)]
        if pic in (_spinner, _plus):                  # (Load more: its sign, a little smaller than a picture)
            pic = partial(lambda side, f: f(side * 2 // 3), f=pic)
        _big(c, pic, name, what)
        _working(c, _content(c), working(flow))
        return
    rect = _veil(c, flow, background, title, note) or panel_rect(c)
    _working(c, rect, working(flow))
    if not n and not more:
        if flow.cart and not flow.busy:
            _nothing(c, flow)
        hints(c, [back] if flow.busy or not flow.cart else [("A", "Open Accounts" if flow.needs else "Try again"), back])
        return
