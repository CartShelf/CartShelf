"""Choosing a poster's game and picture (owner 2026-12-21): the game is chosen on the shelf itself, only pictures that suit
the poster are offered, and more can be fetched for that one game, so the device never holds every picture of every game.

The Desk Editor's style picker (desk.Editor.styles) hands over here with the style chosen ("poster_game"):
  1. the shelf as always, with a banner: "Pick a game for your <style> poster". A = this game, B = back to the styles. The D-pad, L / R
     and L2 / R2 move as on any shelf; nothing else does anything (no game starts, no menu opens).
  2. that game's pictures that fit the style (`fits`: the crop loses at most a quarter), a big preview of the chosen one, and "Get more
     art": the pictures that suit the style for THAT game only (scraper.fetch_art, ScreenScraper then libretro), into a folder of
     its own. A = this one on the wall (back in the Desk Editor, held, to be placed); B = another game; X = Get more art.
Only the picture picked is kept (posters/<game>-<kind>.<ext> in the data folder); the other fetched ones go when the choice ends,
and a kept one goes once no poster on the wall uses it (`tidy`). Picture sizes come from the file's header (no picture is opened on
the frame); the previews are made on the poster thread (poster_look).
"""
from __future__ import annotations

import hashlib
import logging
import struct
from pathlib import Path

import pygame

from . import poster_look
from . import menu_look as ml
from .art import text
from .scale import px as P

log = logging.getLogger(__name__)

FIT = 1.34          # a picture fits a style when the crop keeps at least ~3/4 of it (aspect ratios at most this far apart)
SQUARE = 1.0
TARGET = {"square": SQUARE, "frame": SQUARE, "frame_tall": 0.69, "frame_wide": 1.47, "record": SQUARE, "picture_disc": SQUARE, "picture_disc_black": SQUARE, "sleeve": SQUARE, "tall": 2 / 3, "wide": 3 / 2}
# what Get more art asks for, per style (ScreenScraper media types; scraper.LIBRETRO_KINDS has libretro's)
POSTER_KINDS = ("box-2D", "fanart")   # what a poster may show: front box art, official background / character art. Never
# screenshots (a gameplay HUD looks wrong on a wall), title screens, logos / marquees, cart or disc pictures
OWN_KINDS = ("art", "")                 # the game's own pictures: its box art, or one whose type isn't known (kept as it was)
# what the game's fetch asks for, per style (ScreenScraper media types; scraper.LIBRETRO_KINDS has libretro's)
WANT = {shape: POSTER_KINDS for shape in ("", "square", "frame", "frame_tall", "frame_wide", "record", "picture_disc",
                                          "picture_disc_black", "sleeve", "tall", "wide")}
KIND_NAMES = {"box-2D": "Box art", "support-2D": "Cart / disc", "support-texture": "Label", "fanart": "Background art",
              "sstitle": "Title screen", "ss": "Screenshot", "wheel": "Logo", "screenmarquee": "Marquee", "box-3D": "3D box",
              "label": "Label", "cart": "Cart photo", "art": "Box art", "shape": "Cart art", "square": "Square art",
              "alt": "Other art", "icon": "Icon"}
EXTS = (".png", ".jpg", ".jpeg")
FOLDER = "posters"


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
    info = smart_crop.known(path)
    if info is None:
        if system:
            smart_crop.SYSTEM_OF.setdefault(str(path), system)
        if kind:
            smart_crop.KIND_OF.setdefault(str(path), kind)
        try:
            info = smart_crop.learn(str(path), pygame.image.load(str(path)))
        except (pygame.error, OSError, ValueError, MemoryError):
            return False
    from .poster_look import DISCS
    return smart_crop.plan(tuple(size), info, TARGET[shape], round_=shape in DISCS,
                           hole=0.18 if shape in ("picture_disc", "picture_disc_black") else 0.0) is not None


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
    return base in POSTER_KINDS or (own and base in OWN_KINDS)


def candidates(game, shape: str, data_dir) -> tuple[list, bool]:
    """(pictures, they fit): each (name, path, where) for this game — its own, kept ones, just fetched ones. Only the ones that fit the
    style (fits: as it is, or smart-cropped with its title whole); when none fit, none, and False."""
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
    system = game.key.split(":", 1)[0] if ":" in getattr(game, "key", "") else ""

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
            kind = p.stem[len(stem) + 1:]
            add(KIND_NAMES.get(kind.split("~", 1)[0], "Art"), p, "Kept for a poster", kind)
        got = fetch_dir(data_dir, game.key)
        for p in sorted(got.iterdir()) if got.is_dir() else ():
            add(KIND_NAMES.get(p.stem.split("~", 1)[0], "Art"), p, "Just fetched: kept only if you pick it", p.stem)
    good = [c for c in out if fits(c[3], shape, c[1], system, c[4])]
    return [c[:3] for c in good], bool(good)       # (none fit: none offered, owner 12-22: never filled round, never cut wrong)


def keep(data_dir, key: str, path: str) -> str:
    """The picture picked, as the poster's `art` (relative to the data folder): a just-fetched one moves to posters/ (the rest of that
    fetch goes in `drop_fetched`); the user's own art stays where it is and is named as it is."""
    p = Path(path)
    got = fetch_dir(data_dir, key)
    if got in p.parents:
        base = folder(data_dir)
        to = base / f"{_safe(key)}-{p.stem}{p.suffix.lower()}"
        try:
            base.mkdir(parents=True, exist_ok=True)
            import shutil                     # (not at the top: start-up imports, test_lean_start_imports)
            shutil.move(str(p), str(to))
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


def tidy(data_dir, placements) -> None:
    """Kept pictures no poster uses any more (removed, or changed to another picture): gone. Only files in posters/ itself."""
    base = folder(data_dir)
    if not base.is_dir():
        return
    clear_fetched(data_dir)
    used = {Path(getattr(p, "art", "") or "").name for p in placements if str(getattr(p, "art", "")).startswith(FOLDER + "/")}
    for p in base.iterdir():
        if p.is_file() and p.suffix.lower() in EXTS and p.name not in used:
            try:
                p.unlink()
            except OSError:
                pass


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
        self.job = None                    # the game's art fetch (scraper.ArtFetch)
        self.looking = None                # the thread working out which styles the pictures fill
        self.note = ""
        self._gen = 0

    @property
    def busy(self) -> bool:
        return (self.job is not None and not self.job.finished) or (self.looking is not None and self.looking.is_alive())


def start(app) -> None:
    """The editor's Poster tile: to the shelf to pick the game."""
    editor = app.desk_editor
    flow = Flow(editor, editor.want, app.mode)
    if app.mode != "shelf" or app.game is None:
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
    flow._gen += 1                          # (a survey still running is ignored when it ends)
    if flow.job is not None:
        flow.job.cancel()
        flow.job = None


def _back_to_editor(app, flow, picking: bool) -> None:
    app.poster_pick = None
    _stop(flow)
    if flow.game is not None and app.cfg.data_dir:
        drop_fetched(app.cfg.data_dir, flow.game.key)
    if flow.was_mode == "home":
        app.mode = "home"
    flow.editor.picking = picking
    flow.editor.want = None
    app.desk_editor = flow.editor


def had_any(game, data_dir) -> bool:
    """The game has some picture (that fits this style or not)."""
    return bool(getattr(game, "label", None)) or bool(getattr(game, "choices", ()))


def survey(game, data_dir, shapes=None) -> list:
    """[(shape, pictures that fill it)] for every style some picture of the game fills (opens each picture once: a thread's work)."""
    out = []
    for shape in (poster_look.SHAPES if shapes is None else shapes):
        got, ok = candidates(game, shape, data_dir)
        if ok:
            out.append((shape, got))
    from . import smart_crop
    smart_crop.save()                        # (once, when every style has been looked at)
    return out


def _look(app, flow) -> None:
    """Which styles the game's pictures fill, worked out on a thread of its own (pictures opened and looked at: never on a frame)."""
    import threading
    flow._gen += 1
    gen, game, data_dir = flow._gen, flow.game, app.cfg.data_dir

    def work():
        try:
            got = survey(game, data_dir)
        except Exception:                    # (a broken picture: no styles from it, the picker stays usable)
            log.exception("poster styles not worked out")
            got = []
        if gen != flow._gen:
            return
        was = flow.styles[flow.style_sel][0] if flow.styles and flow.style_sel < len(flow.styles) else None
        flow.styles = got
        flow.style_sel = next((i for i, (s, _) in enumerate(got) if s == was), 0)
        if flow.stage == "art":
            flow.cands = dict(got).get(flow.shape, flow.cands)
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
    flow.note = "Getting more art for this game..."
    dest = fetch_dir(app.cfg.data_dir, flow.game.key)
    try:
        flow.job = scraper.fetch_art(app, flow.game, ALL_KINDS, dest)
    except Exception as exc:                 # (no network stack, no accounts: what's on the SD card only)
        log.warning("poster art fetch not started: %s", exc)
        flow.job, flow.note = None, "Only the art on your SD card (no fetch)"


def poll(app) -> None:
    """Each frame while it's open: a finished fetch has its pictures looked at (on the thread) and the styles grow."""
    flow = getattr(app, "poster_pick", None)
    if flow is None or flow.job is None or not flow.job.finished:
        return
    job, flow.job = flow.job, None
    n = len(getattr(job, "found", {}) or {})
    said = getattr(job, "message", "") or ""
    if n:
        flow.note = f"Fetched for this game only: {n} more picture{'s' if n != 1 else ''}"
    elif not said or said.startswith("No pictures found"):   # (the fetch's own words name nothing new, not nothing at all)
        flow.note = "No new pictures found for this game: the ones on your SD card"
    elif said.startswith("network error"):                   # (the whole reason, with the site's address, is in the log)
        flow.note = "No new pictures: no answer from the internet"
    else:
        flow.note = f"No new pictures: {said}"
    _look(app, flow)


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


def _put(app, flow, path) -> None:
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
    if flow is None:
        return False
    if flow.stage == "game":
        if a in ("left", "right", "up", "down", "l", "r", "l2", "r2"):
            return False                                   # the shelf moves as always
        if a == "a" and app.game is not None:
            _open_styles(app, flow, app.game)
        elif a == "b":
            _back_to_editor(app, flow, picking=flow.editor.rotating)
        return True
    if flow.stage == "style":
        n = len(flow.styles)
        if a in ("left", "right") and n:
            flow.style_sel = (flow.style_sel + (1 if a == "right" else -1)) % n
        elif a == "a" and n:
            flow.shape, pics = flow.styles[flow.style_sel]
            if len(pics) == 1:                             # one picture fits: no picture step (owner 12-22, one press fewer)
                _put(app, flow, pics[0][1])
            else:
                flow.stage, flow.cands, flow.fit, flow.sel = "art", list(pics), True, 0
        elif a == "x" and not n:                         # nothing fits: the fetch once more (Wi-Fi back, a sign-in added)
            _get_more(app, flow)
        elif a == "b":
            _stop(flow)
            drop_fetched(app.cfg.data_dir, flow.game.key)
            flow.stage, flow.game, flow.styles, flow.note = "game", None, [], ""
        return True
    n = len(flow.cands)
    if a in ("left", "right") and n:
        flow.sel = (flow.sel + (1 if a == "right" else -1)) % n
    elif a == "a" and n:
        _put(app, flow, flow.cands[flow.sel][1])
    elif a == "b":
        flow.stage = "style"                               # back to the styles (the fetch kept)
    return True


# -- drawing ----------------------------------------------------------------------------------------------------------------------

def _card(w, h, alpha=232):
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    pygame.draw.rect(s, (18, 19, 26, alpha), s.get_rect(), border_radius=P(14))
    return s


def draw_banner(c, flow) -> None:
    """Over the shelf: what to do now."""
    w, h = P(430), P(46)
    at = ((c.get_width() - w) // 2, P(10))
    c.blit(_card(w, h), at)
    icon = poster_look.style_tile("frame", P(34))
    c.blit(icon, (at[0] + P(10), at[1] + (h - icon.get_height()) // 2))
    t = text(P(17), "Pick a game for a poster", ml.CREAM)
    c.blit(t, (at[0] + P(56), at[1] + P(5)))
    t = text(P(12), "A: this game   B: back to the wall   Up / Down: another system", (176, 176, 184))
    c.blit(t, (at[0] + P(56), at[1] + P(26)))


_fitted: dict = {}


def _preview(path, shape, side):
    """A picture in the style, fitted in side x side (made on the poster thread; the fitted copy kept, not made each frame)."""
    k0 = side / P(poster_look.BASE)
    s = poster_look.picture(path, 0, k0, "tape", shape, wait=False)
    big = max(s.get_width(), s.get_height())
    if 8 < big < side * 0.85:                  # a style drawn smaller than its scale says (framed: the mat): asked again to fill side
        s = poster_look.picture(path, 0, round(k0 * side / big, 2), "tape", shape, wait=False)
    k = min(1.0, side / s.get_width(), side / s.get_height())
    if k >= 1.0:
        return s
    key = (id(s), side)
    got = _fitted.get(key)
    if got is None or got[0] is not s:
        if len(_fitted) > 40:
            _fitted.clear()
        got = _fitted[key] = (s, pygame.transform.smoothscale(s, (max(1, round(s.get_width() * k)), max(1, round(s.get_height() * k)))))
    return got[1]


def _veil(c, background, title, note):
    c.blit(background, (0, 0))
    veil = pygame.Surface(c.get_size(), pygame.SRCALPHA)
    veil.fill((10, 10, 14, 150))
    c.blit(veil, (0, 0))
    head = pygame.Rect(P(40), P(22), c.get_width() - P(80), P(60))
    c.blit(_card(head.w, head.h, 235), head.topleft)
    c.blit(text(P(19), title, ml.CREAM), (head.x + P(16), head.y + P(9)))
    c.blit(text(P(13), note, (176, 176, 184)), (head.x + P(16), head.y + P(35)))


def _big(c, pic) -> None:
    W = c.get_width()
    at = (W // 2 - pic.get_width() // 2, P(180) - pic.get_height() // 2)
    c.blit(poster_look._shadow(pic), (at[0] + P(2), at[1] + P(3)))
    c.blit(pic, at)


def _row(c, tiles, chosen, tile, shown, bottom):
    """A panel of tiles (picture, caption) round the chosen one; its rect."""
    gap = P(8)
    count = len(tiles)
    first = max(0, min(count - shown, chosen - shown // 2))
    k_n = min(shown, count)
    w, h = k_n * (tile + gap) + gap, tile + 2 * gap + P(18)
    panel = _card(w, h, 230)
    for k in range(k_n):
        i = first + k
        r = pygame.Rect(gap + k * (tile + gap), gap, tile, tile)
        pygame.draw.rect(panel, ml.CREAM if i == chosen else ml.TILE, r, border_radius=P(12))
        pic, cap = tiles[i]
        panel.blit(pic, (r.centerx - pic.get_width() // 2, r.centery - pic.get_height() // 2))
        s = text(P(11), cap, ml.CREAM if i == chosen else (170, 170, 176))
        panel.blit(s, (r.centerx - s.get_width() // 2, r.bottom + P(3)))
    at = ((c.get_width() - w) // 2, c.get_height() - h - bottom)
    c.blit(panel, at)
    return pygame.Rect(at, (w, h))


def _spinner(side):
    pic = pygame.Surface((side, side), pygame.SRCALPHA)
    m = side // 2
    pygame.draw.circle(pic, (60, 62, 74), (m, m - P(4)), int(side * 0.3))
    pygame.draw.arc(pic, ml.CREAM, (m - side // 4, m - P(4) - side // 4, side // 2, side // 2), 0.6, 4.6, P(4))
    return pic


def draw_styles(c, flow, background, hints) -> None:
    """The styles the game's pictures fill, each shown with its first picture, over the dimmed wall (owner 12-22)."""
    title = f"{getattr(flow.game, 'title', '')}  -  pick a style"
    n = len(flow.styles)
    note = flow.note or ("Getting more art for this game..." if flow.busy else "")
    if not n and not flow.busy:                # nothing to offer: say so, and what can be done
        note = "No box art or background art for this game yet: X tries getting some again"
    elif not note:
        note = "Styles this game's art fills"
    _veil(c, background, title, note)
    tile = P(76)
    tiles = [(_preview(pics[0][1], shape, tile - P(10)), poster_look.SHAPE_NAMES.get(shape, "")) for shape, pics in flow.styles]
    if flow.busy:
        tiles.append((_spinner(tile - P(10)), "Getting art..."))
    if n:
        shape, pics = flow.styles[min(flow.style_sel, n - 1)]
        _big(c, _preview(pics[0][1], shape, P(150)))
    if tiles:
        r = _row(c, tiles, min(flow.style_sel, n - 1) if n else -1, tile, 7, P(52))
        line = f"{n} of {len(poster_look.SHAPES)} styles fit this game's art"
        if n:
            k = len(flow.styles[min(flow.style_sel, n - 1)][1])
            line += f"   ({k} picture{'s' if k != 1 else ''} for this one)"
        s = text(P(13), line, (200, 200, 206))
        c.blit(s, (c.get_width() // 2 - s.get_width() // 2, r.bottom + P(4)))
    hints(c, [("< >", "Choose"), ("A", "This style"), ("B", "Another game")] if n else
          [("X", "Get art again"), ("B", "Another game")] if not flow.busy else [("B", "Another game")])


def draw_art(c, flow, background, hints) -> None:
    """The pictures that fill the chosen style, over the dimmed wall."""
    n = len(flow.cands)
    _veil(c, background, f"{getattr(flow.game, 'title', '')}  -  {poster_look.SHAPE_NAMES.get(flow.shape, '')}",
          f"{n} pictures fit this style")
    if not n:
        hints(c, [("B", "Other styles")])
        return
    sel = min(flow.sel, n - 1)
    _big(c, _preview(flow.cands[sel][1], flow.shape, P(150)))
    tile = P(104)
    r = _row(c, [(_preview(p, flow.shape, tile - P(16)), name) for name, p, _ in flow.cands], sel, tile, 5, P(52))
    s = text(P(13), flow.cands[sel][2], (200, 200, 206))
    c.blit(s, (c.get_width() // 2 - s.get_width() // 2, r.bottom + P(4)))
    hints(c, [("< >", "Choose"), ("A", "Put it on the wall"), ("B", "Other styles")])
