"""Posters' look (owner, 2026-11-25; workings in poster.py, placing in desk.py like the stickers): the user's own art on a
cream paper edge, flat on the wall or desk (no shadow behind it, owner), clean corners on the house wall, a red pin on a
desk. A rotating poster fades out, then in again with its next picture (each at its own shape). Pictures are opened once and kept (a few posters at most).
`STATE` is set by the app each frame: the pictures (`poster.Source`) and the scene (the mount follows it).
"""
from __future__ import annotations

import threading
import time

import pygame

from . import give_way, motion, poster, scale
from .scale import px as P

BASE = 120               # a poster's height at size 1.0, in the desk's 720 x 480 units
PAPER = (248, 248, 245)     # white poster paper (owner 12-21)
PIN, PIN_DARK, PIN_SHINE = (200, 50, 50), (120, 20, 20), (255, 170, 170)
EMPTY = (70, 66, 60)     # a poster whose picture is gone (the game was removed): a plain card until it's changed
KEPT = 24
OPENED_KEPT = 8          # opened pictures kept (each at most OPEN_MAX px)
OPEN_MAX = 420

STATE = {"source": poster.Source(), "scene": "desk", "on": True}     # "on": False on the handheld (app)
_made: dict = {}
_opened: dict = {}
PENDING = object()       # a picture only in the cloud, being fetched (art.later): a plain card for now, never kept


def set_state(source=None, scene=None, on=None, data_dir=None) -> None:
    if data_dir is not None:
        if STATE.get("data_dir") != data_dir:
            from . import smart_crop
            smart_crop.set_data(data_dir)            # (what earlier runs learnt about the pictures: fit.json)
        STATE["data_dir"] = data_dir
    if source is not None:
        STATE["source"] = source
    if scene is not None:
        STATE["scene"] = scene
    if on is not None:
        STATE["on"] = on


def mount() -> str:
    return "pin" if STATE["scene"] == "desk" else "tape"


def clear() -> None:
    with _lock:
        _made.clear()
        _opened.clear()
        _last.clear()
        _shadows.clear()
        _previews.clear()


def forget_previews() -> None:
    """The poster picker is done with a game: its previews and opened pictures go (the wall's posters stay made)."""
    with _lock:
        for path in {k[1] for k in _previews}:
            _opened.pop(path, None)
        for paper in _previews.values():
            _shadows.pop(id(paper), None)
        _previews.clear()


def _open(path):
    """The picture, None when it won't open, PENDING while it is fetched from the cloud (then asked again next time)."""
    if path not in _opened:
        from .art import later
        if later(path):                       # only in the cloud: read in the background; a frame never waits for it
            return PENDING
        try:
            img = pygame.image.load(str(path))
            if min(img.get_size()) < 8:
                img = None
            else:
                if img.get_bitsize() < 24:               # a palette / grey picture: smoothscale wants 24 or 32 bits
                    full = pygame.Surface(img.get_size(), pygame.SRCALPHA, 32)
                    full.blit(img, (0, 0))
                    img = full
                w, h = img.get_size()
                if max(w, h) > OPEN_MAX:                 # kept small: a poster is never drawn past this (and 640 px art is 1.6 MB)
                    k = OPEN_MAX / max(w, h)
                    img = pygame.transform.smoothscale(img, (max(1, round(w * k)), max(1, round(h * k))))
            with _lock:
                if len(_opened) >= OPENED_KEPT:
                    _opened.pop(next(iter(_opened)))
                _opened[path] = img
        except (pygame.error, OSError, ValueError, MemoryError):
            with _lock:
                _opened[path] = None
    return _opened[path]


SHAPES = ("", "square", "tall", "wide", "frame", "frame_tall", "frame_wide", "record", "picture_disc", "picture_disc_black", "sleeve")    # "" = the art's own shape (X in the editor steps through them)
SHAPE_NAMES = {"": "Own shape", "square": "Square", "tall": "Tall", "wide": "Wide", "frame": "Framed", "frame_tall": "Framed, tall", "frame_wide": "Framed, wide", "record": "Record", "picture_disc": "Picture disc", "picture_disc_black": "Picture disc, black", "sleeve": "Record sleeve"}
ASPECT = {"square": 1.0, "tall": 2 / 3, "wide": 3 / 2}     # width / height
TOP_BIAS = 0.3           # a crop keeps more of the top (titles are mostly there)
VINYL, GROOVE, SHEEN = (22, 22, 26), (40, 40, 46), (255, 255, 255)


_making = threading.local()   # the picture being made on this thread (_make): its path, for smart_crop


def _cover(img, w: int, h: int, round_: bool = False, hole: float = 0.0) -> pygame.Surface:
    """The picture filling w x h. Smart crop first (smart_crop.py, owner 12-22): the part that fills the shape with its title whole
    and a console banner cut off completely, or the whole picture when it is the shape. A picture that doesn't fit that way
    (the picker no longer offers it for this style; one already on a wall) is cut as before: scaled to cover, centred across,
    a little top-biased down. Never a blurred or plain fill round it (owner 12-22)."""
    aw, ah = img.get_size()
    out = pygame.Surface((w, h), pygame.SRCALPHA)
    path = getattr(_making, "path", None)
    if path is not None:
        from . import smart_crop
        try:
            r = smart_crop.plan((aw, ah), smart_crop.learn(path, img), w / h, round_=round_, hole=hole)
        except (pygame.error, ValueError, ZeroDivisionError):
            r = None
        if r is not None:
            out.blit(pygame.transform.smoothscale(img.subsurface(r), (w, h)), (0, 0))
            return out
    k = max(w / aw, h / ah)
    sw, sh = max(w, round(aw * k)), max(h, round(ah * k))
    big = pygame.transform.smoothscale(img, (sw, sh))
    out.blit(big, (-((sw - w) // 2), -round((sh - h) * TOP_BIAS)))
    return out


def _pin(paper, edge) -> None:
    pw = paper.get_width()
    r = max(3, P(4))
    x, y = pw // 2, edge + r + 1
    pygame.draw.circle(paper, PIN_DARK, (x, y), r + 1)
    pygame.draw.circle(paper, PIN, (x, y), r)
    pygame.draw.circle(paper, PIN_SHINE, (x - r // 3, y - r // 3), max(1, r // 3))


def _circle(img: pygame.Surface, d: int, hole: float = 0.0) -> pygame.Surface:
    """The picture cut to a d-wide circle (edges smoothed by drawing at twice the size); `hole`: the centre label's radius as a
    share of d, which the smart crop keeps the title clear of."""
    big = _cover(img, 2 * d, 2 * d, round_=True, hole=hole)
    mask = pygame.Surface((2 * d, 2 * d), pygame.SRCALPHA)
    pygame.draw.circle(mask, (255, 255, 255, 255), (d, d), d)
    big.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
    return pygame.transform.smoothscale(big, (d, d))


def _label_colour(img) -> tuple:
    """The picture disc's centre label: the art's strongest common colour (an 8 x 8 shrink, the most colourful of its
    pixels that are neither near-white nor near-black), a little darker so the label reads as printed paper. Black if none."""
    if img is None:
        return (18, 18, 20)
    small = pygame.transform.smoothscale(img, (8, 8))
    best, score = None, 0.0
    for y in range(8):
        for x in range(8):
            r, g, b = small.get_at((x, y))[:3]
            hi, lo = max(r, g, b), min(r, g, b)
            if hi < 50 or lo > 215:
                continue
            sat = (hi - lo) / hi
            if sat * hi > score:
                best, score = (r, g, b), sat * hi
    if best is None or score < 40:
        return (18, 18, 20)
    return tuple(round(c * 0.82) for c in best)


DISCS = ("record", "picture_disc", "picture_disc_black")    # the picture disc's label: the art's colour, or black (owner 12-21)


def _record(img, h: int, picture_disc: bool, black: bool = False) -> pygame.Surface:
    """A vinyl record on the wall: black grooved disc with the art as its centre label, or (picture disc) the art over the whole
    disc under the grooves' sheen, around a solid label in the art's colour. The spindle hole is cut out (the wall shows through). Drawn at twice the size, then halved."""
    d = 2 * h
    r = d // 2
    s = pygame.Surface((d, d), pygame.SRCALPHA)
    pygame.draw.circle(s, VINYL, (r, r), r)
    if picture_disc and img is not None:
        s.blit(_circle(img, d - 2 * max(2, d // 40), 0.18), (max(2, d // 40), max(2, d // 40)))
    rings = pygame.Surface((d, d), pygame.SRCALPHA)
    label = round(r * 0.36)
    for k in range(round(r * 0.40), r - max(2, d // 60), max(2, d // 90)):      # the grooves
        pygame.draw.circle(rings, GROOVE + ((26 if picture_disc else 120),), (r, r), k, 1)
    s.blit(rings, (0, 0))
    sheen = pygame.Surface((d, d), pygame.SRCALPHA)               # two soft light wedges across the grooves
    import math
    for base in (math.radians(35), math.radians(215)):
        for i in range(12):
            a0, a1 = base - 0.32 + i * 0.05, base - 0.27 + i * 0.05
            alpha = round((70 if picture_disc else 46) * (1 - abs(i - 5.5) / 6))
            pts = [(r, r)] + [(r + r * math.cos(a0 + (a1 - a0) * t / 4), r - r * math.sin(a0 + (a1 - a0) * t / 4)) for t in range(5)]
            pygame.draw.polygon(sheen, SHEEN + (alpha,), pts)
    hole = pygame.Surface((d, d), pygame.SRCALPHA)
    pygame.draw.circle(hole, (255, 255, 255, 255), (r, r), r - 1)
    pygame.draw.circle(hole, (0, 0, 0, 0), (r, r), round(r * 0.40))
    sheen.blit(hole, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)        # (no sheen on the label)
    s.blit(sheen, (0, 0))
    if picture_disc:                                                   # a solid label, in the art's own colour (owner 12-21)
        pygame.draw.circle(s, _label_colour(None if black else img), (r, r), label)
        pygame.draw.circle(s, (255, 255, 255, 70), (r, r), round(label * 0.78), max(1, d // 220))
        pygame.draw.circle(s, (0, 0, 0, 90), (r, r), label, max(1, d // 200))
    else:
        if img is not None:
            s.blit(_circle(img, 2 * label), (r - label, r - label))
        else:
            pygame.draw.circle(s, EMPTY, (r, r), label)
        pygame.draw.circle(s, (0, 0, 0, 90), (r, r), label, max(1, d // 200))
    pygame.draw.circle(s, (0, 0, 0, 0), (r, r), max(3, d // 46))           # the spindle hole
    pygame.draw.circle(s, (60, 60, 66), (r, r), r, max(1, d // 160))       # the rim
    return pygame.transform.smoothscale(s, (h, h))


def _sleeve(img, h: int) -> pygame.Surface:
    """A record sleeve (the art, square, a thin white edge) with the record half out to the right, its label the art again."""
    rec = _record(img, round(h * 0.94), False)
    w = h + rec.get_width() // 2
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    s.blit(rec, (w - rec.get_width(), (h - rec.get_height()) // 2))
    edge = max(1, round(h * 0.02))
    sleeve = pygame.Surface((h, h), pygame.SRCALPHA)
    sleeve.fill(PAPER)
    if img is not None:
        sleeve.blit(_cover(img, h - 2 * edge, h - 2 * edge), (edge, edge))
    else:
        sleeve.fill(EMPTY, sleeve.get_rect().inflate(-2 * edge, -2 * edge))
    for i in range(max(2, h // 18)):                    # the opening's soft shade on the record
        pygame.draw.line(s, (0, 0, 0, 70 - i * 70 // max(2, h // 18)), (h + i, 0), (h + i, h - 1))
    s.blit(sleeve, (0, 0))
    return s


GLASS = True             # framed: a soft glare across the glass
FRAME = (24, 24, 28)


FRAMES = {"frame": 1.0, "frame_tall": 0.8, "frame_wide": 1.3}     # framed: square (the record print), tall, wide (owner 12-21)


def _frame(img, h: int, aspect: float = 1.0) -> pygame.Surface:
    """Framed like a record print (the owner's photo, 12-21): a thin black frame, a wide white mat, the art in the middle (square, or
    tall / wide for art of that shape), and (GLASS) a soft glare across the glass. `h` is the frame's height."""
    w = round(h * aspect)
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    bar = max(2, round(h * 0.035))
    s.fill(FRAME)
    pygame.draw.rect(s, (52, 52, 58), s.get_rect(), max(1, bar // 3))           # the frame's lit outer edge
    mat = s.get_rect().inflate(-2 * bar, -2 * bar)
    s.fill(PAPER, mat)
    pygame.draw.line(s, (196, 196, 192), mat.topleft, mat.topright, max(1, bar // 2))      # the frame's shade on the mat
    pygame.draw.line(s, (214, 214, 210), mat.topleft, mat.bottomleft, max(1, bar // 3))
    margin = round(h * 0.18)                                       # the mat, the same width all round
    aw, ah = w - 2 * margin, h - 2 * margin
    at = (margin, margin)
    pygame.draw.rect(s, (205, 205, 200), (at[0] - 1, at[1] - 1, aw + 2, ah + 2), 1)    # the mat's cut bevel
    if img is not None:
        s.blit(_cover(img, aw, ah), at)
    else:
        s.fill(EMPTY, (*at, aw, ah))
    if GLASS:
        glare = pygame.Surface((w, h), pygame.SRCALPHA)
        for i, (x0, wide, alpha) in enumerate(((0.08, 0.24, 58), (0.40, 0.09, 40))):
            pts = [(w * x0, h), (w * (x0 + wide), h), (w * (x0 + wide) + h * 0.55, 0), (w * x0 + h * 0.55, 0)]
            pygame.draw.polygon(glare, (255, 255, 255, alpha), pts)
        cut = pygame.Surface((w, h), pygame.SRCALPHA)
        cut.fill((255, 255, 255, 255), mat)
        glare.blit(cut, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
        s.blit(glare, (0, 0))
    return s


def _paper(img, h: int, mount_: str, shape: str = "") -> pygame.Surface:
    h = int(h)
    if shape in FRAMES:
        return _frame(img, round(h * 1.15), FRAMES[shape])
    if shape == "sleeve":
        return _sleeve(img, h)
    if shape in DISCS:
        return _record(img, round(h * 1.1), shape != "record", black=shape == "picture_disc_black")
    edge = max(1, round(h * 0.02))      # a thin white bezel (owner 12-21: thinner, less like a sticker)
    if shape in ASPECT:
        a = ASPECT[shape]
        if a > 1:                                      # wide: as long as a tall one is high
            w, h = round(h * 1.15), round(h * 1.15 / a)
        else:
            w = round(h * a)
        paper = pygame.Surface((w, h), pygame.SRCALPHA)
        paper.fill(PAPER)
        inner = paper.get_rect().inflate(-2 * edge, -2 * edge)
        if img is None:
            paper.fill(EMPTY, inner)
        else:
            paper.blit(_cover(img, inner.w, inner.h), inner.topleft)
    elif img is None:
        w = round(h * 0.7)
        paper = pygame.Surface((w, h), pygame.SRCALPHA)
        paper.fill(PAPER)
        paper.fill(EMPTY, paper.get_rect().inflate(-2 * edge, -2 * edge))
    else:
        aw, ah = img.get_size()
        ih = max(4, h - 2 * edge)
        iw = max(4, round(aw * ih / ah))
        pic = pygame.transform.smoothscale(img, (iw, ih))
        paper = pygame.Surface((iw + 2 * edge, ih + 2 * edge), pygame.SRCALPHA)
        paper.fill(PAPER)
        paper.blit(pic, (edge, edge))
    if mount_ == "pin":
        _pin(paper, edge)                              # (on the wall: clean corners, nothing over them)
    return paper


def picture(path, angle: float, size: float, mount_: str | None = None, shape: str = "", wait: bool = True) -> pygame.Surface:
    """One poster as drawn: its picture (or a plain card) on paper, turned to `angle` (degrees, + = clockwise like the stickers).
    wait=False with BACKGROUND on (the app): a poster not made yet is made on the poster thread; meanwhile the last one made for that
    picture and style (another turn or size), else a plain card of about its size. Nothing heavy on the frame (SP: opening a 640 px
    box art ~0.1 s, a picture disc ~50 ms)."""
    mount_ = mount_ or mount()
    h = max(8, P(BASE * size))
    key = (path, h, mount_, round(angle), scale.S, shape)
    got = _made.get(key)
    if got is not None:
        return got
    if not wait and BACKGROUND:
        _ask(key)
        return _last.get((path, mount_, shape)) or _card(h, shape)
    return _make(key)


def _make(key) -> pygame.Surface:
    path, h, mount_, angle, _s, shape = key
    img = _open(path) if path is not None else None
    _making.path = str(path) if path is not None else None
    try:
        paper = _paper(None if img is PENDING else img, h, mount_, shape)
    finally:
        _making.path = None
    made = pygame.transform.rotozoom(paper, -angle, 1.0) if angle else paper
    if img is PENDING:
        return made                       # (not kept: the real picture comes once it's here)
    if BACKGROUND:
        _shadow(made)                     # before anyone else can have it: a picture read here while the frame draws it is an
    with _lock:                           # error in pygame ("Surfaces must not be locked during blit")
        if len(_made) >= KEPT:
            _made.pop(next(iter(_made)))
        _made[key] = made
        _last[(path, mount_, shape)] = made
        MADE[0] += 1                      # (a wall picture kept with the old card is drawn again: ui.Renderer._wall)
    return made


PREVIEW = object()       # marks a preview's key in _asked
PREVIEWS = 40            # the poster picker's previews kept (two rows of tiles and the big ones; not in _made: the wall's stay there)
_previews: dict = {}


def preview(path, shape: str, side: int) -> pygame.Surface:
    """A picture in a style, filling side x side, for the poster picker: made whole on the poster thread (opened, cut, scaled); until
    then the same one at a smaller size, else a plain card. Nothing is scaled on the frame."""
    key = (PREVIEW, path, side, scale.S, shape)
    got = _previews.get(key)
    if got is not None:
        return got
    if not BACKGROUND:
        return _make_preview(key)
    _ask(key)
    with _lock:
        small = next((s for k, s in _previews.items() if k[1] == path and k[4] == shape and k[2] < side), None)
    if small is not None:
        return small
    card = _card(side, shape)
    most = max(card.get_size())
    return card if most <= side else _card(max(8, side * side // most), shape)


def _make_preview(key) -> pygame.Surface:
    _mark, path, side, _s, shape = key
    img = _open(path)
    pic = None if img is PENDING else img
    _making.path = str(path)
    try:
        paper = _paper(pic, side, "tape", shape)
        most = max(paper.get_size())
        if most != side:                  # (a style's frame or sleeve is larger than its height says, a wide picture wider)
            paper = _paper(pic, max(8, side * side // most), "tape", shape)
    finally:
        _making.path = None
    w, h = paper.get_size()
    if max(w, h) > side:                  # (rounding)
        k = side / max(w, h)
        paper = pygame.transform.smoothscale(paper, (max(1, int(w * k)), max(1, int(h * k))))
    if img is not PENDING:                # (not kept: the real picture comes once it's here)
        if BACKGROUND:
            _shadow(paper)                # (before anyone else can have it, as in _make)
        with _lock:
            while len(_previews) >= PREVIEWS:
                _previews.pop(next(iter(_previews)))
            _previews[key] = paper
    return paper


BACKGROUND = False       # the app turns it on: posters are made on their own thread (tests make them at once)
_lock = threading.RLock()
MADE = [0]               # counts posters made: the kept wall picture (ui.Renderer._wall) is redrawn when it changes
_last: dict = {}         # (path, mount, style) -> the last poster made for it: shown while another turn / size is made
_asked: dict = {}        # key -> True: waiting for the poster thread
_cards: dict = {}
_wake = threading.Event()
_worker = None


def _card(h: int, shape: str) -> pygame.Surface:
    """A plain card of about the poster's size while it's made."""
    k = (h, shape)
    if k not in _cards:
        w = {"square": h, "tall": round(h * 2 / 3), "wide": round(h * 1.15), "frame": round(h * 1.15), "frame_tall": round(h * 1.15 * 0.8),
             "frame_wide": round(h * 1.15 * 1.3), "record": round(h * 1.1),
             "picture_disc": round(h * 1.1), "picture_disc_black": round(h * 1.1), "sleeve": round(h * 1.5)}.get(shape, round(h * 0.7))
        hh = round(h * 1.15 / 1.5) if shape == "wide" else round(h * 1.15) if shape in FRAMES else round(h * 1.1) if shape in (
            "record", "picture_disc", "picture_disc_black") else h
        c = pygame.Surface((w, hh), pygame.SRCALPHA)
        if shape in DISCS:
            pygame.draw.circle(c, VINYL, (w // 2, hh // 2), min(w, hh) // 2)
        else:
            c.fill(FRAME if shape in FRAMES else PAPER)
            c.fill(EMPTY, c.get_rect().inflate(-2 * max(1, h // 30), -2 * max(1, h // 30)))
        _cards[k] = c
    return _cards[k]


def _ask(key) -> None:
    global _worker
    with _lock:
        if key in _asked:
            return
        _asked[key] = True
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_work, name="posters", daemon=True)
            _worker.start()
    _wake.set()


START_AFTER_S = 0.4      # the poster thread starts work this long after the first frame (it took CPU and the GIL from it)
_gate: list = [None]


def after_first_frame(shown) -> None:
    """The app's first-frame Event: until it is set (and START_AFTER_S more), posters show their plain cards and the thread
    waits, so the first frame isn't shared with picture decoding (SP 6 0.9.18 t1: first frame 234 ms with 4 posters, 81 without)."""
    _gate[0] = shown


def _work() -> None:
    shown = _gate[0]
    if shown is not None and not shown.is_set():
        shown.wait(10.0)
        time.sleep(START_AFTER_S)
    while True:
        _wake.wait(5.0)
        _wake.clear()
        while True:
            with _lock:
                key = next(reversed(_asked), None)    # the newest first (a poster turned three steps: its last turn)
            if key is None:
                break
            try:
                with give_way.working():
                    _make_preview(key) if key[0] is PREVIEW else _make(key)
                from . import smart_crop
                smart_crop.save()                     # (only when something new was learnt)
            except Exception:  # noqa: BLE001 - a bad picture never stops the posters
                pass
            with _lock:
                _asked.pop(key, None)


def making() -> bool:
    """Posters are being made on their thread: the app keeps drawing until they're up."""
    return bool(_asked)


def art_path(art: str):
    """A poster's own chosen picture (desk.Placement.art): kept relative to the data folder."""
    if not art:
        return None
    from pathlib import Path
    p = Path(art)
    return str(p if p.is_absolute() or STATE.get("data_dir") is None else Path(STATE["data_dir"]) / p)


def now_and_before(name: str, art: str = ""):
    """What a poster shows now: ((path now, path before or None, fade 0..1)); a missing picture = (None, None, 1). A chosen picture
    (`art`) wins over the game's own."""
    if art:
        return (art_path(art), None, 1.0)
    got = STATE["source"].path(name, motion.now())
    return got if got is not None else (None, None, 1.0)


def placed(name: str, angle: float, size: float = 1.0, shape: str = "", art: str = "") -> pygame.Surface:
    """The poster as it is now (for hit-testing and the editor's ring)."""
    return picture(now_and_before(name, art)[0], angle, size, shape=shape, wait=False)


def _system_of(name, *paths) -> None:
    """Tell smart_crop which system a poster's pictures are for (a GBA / DS box's banner is found by its system)."""
    key = poster.game_key(name)
    if key and ":" in key:
        from . import smart_crop
        for p in paths:
            if p is not None:
                smart_crop.SYSTEM_OF.setdefault(str(p), key.split(":", 1)[0])


def draw_one(c, name: str, x: float, y: float, angle: float = 0.0, size: float = 1.0, shape: str = "", art: str = "") -> pygame.Surface:
    """A poster centred at (x, y) on the canvas, with a light shadow like the stickers'."""
    now, before, f = now_and_before(name, art)
    _system_of(name, now, before)
    if before is not None and f < 0.5:                # first the whole old poster fades out (paper, tape / pin, picture)...
        s = picture(before, angle, size, shape=shape, wait=False)
        alpha = round(255 * (1 - 2 * f))
    else:                                             # ...then the new one fades in at its own shape: never the two mixed
        s = picture(now, angle, size, shape=shape, wait=False)
        alpha = 255 if before is None else round(255 * (2 * f - 1))
    if alpha < 255:
        s.set_alpha(alpha)
    at = (int(x) - s.get_width() // 2, int(y) - s.get_height() // 2)
    if SHADOW and alpha == 255:
        c.blit(_shadow(s), (at[0] + P(2), at[1] + P(3)))
    c.blit(s, at)
    if alpha < 255:
        s.set_alpha(255)                              # (None would drop its see-through corners: black boxes after)
    return s


SHADOW = True            # a light shadow like the stickers' (owner 12-21)
_shadows: dict = {}


def _shadow(s):
    got = _shadows.get(id(s))
    if got is None or got[0] is not s:
        if len(_shadows) >= 2 * KEPT:
            _shadows.clear()
        dark = pygame.mask.from_surface(s, 60).to_surface(setcolor=(0, 0, 0, 55), unsetcolor=(0, 0, 0, 0))
        got = _shadows[id(s)] = (s, dark)
    return got[1]


def fading(placements) -> bool:
    """A rotating poster is crossfading: the app draws at full speed until it's done."""
    names = [getattr(p, "sticker", "") for p in placements or ()]
    return STATE["source"].fading(names, motion.now())


def tile(name: str, side: int) -> pygame.Surface:
    """The picker's tile picture for a poster: its picture fitted in a side x side square (rotating: the first picture)."""
    path = now_and_before(name)[0] if not poster.is_rotating(name) else \
        (STATE["source"].art[STATE["source"].shuffled[0]] if STATE["source"].shuffled else None)
    key = ("tile", path, side, poster.is_rotating(name), scale.S)
    if key not in _made:
        img = _open(path) if path is not None else None
        pending = img is PENDING
        img = None if pending else img
        out = pygame.Surface((side, side), pygame.SRCALPHA)
        if img is not None:
            k = min(side / img.get_width(), side / img.get_height())
            pic = pygame.transform.smoothscale(img, (max(1, round(img.get_width() * k)), max(1, round(img.get_height() * k))))
            out.blit(pic, ((side - pic.get_width()) // 2, (side - pic.get_height()) // 2))
        else:
            pygame.draw.rect(out, EMPTY, out.get_rect(), border_radius=max(2, side // 10))
        if poster.is_rotating(name):          # two little arrows round: "changes on its own"
            r = side // 5
            cx, cy = side - r - 2, side - r - 2
            pygame.draw.circle(out, (18, 19, 26), (cx, cy), r + 2)
            pygame.draw.arc(out, (240, 236, 226), (cx - r + 2, cy - r + 2, 2 * r - 4, 2 * r - 4), 0.3, 2.8, max(2, r // 4))
            pygame.draw.arc(out, (240, 236, 226), (cx - r + 2, cy - r + 2, 2 * r - 4, 2 * r - 4), 3.4, 5.9, max(2, r // 4))
        if pending:
            return out
        _made[key] = out
    return _made[key]


def style_tile(shape: str, side: int) -> pygame.Surface:
    """The style picker's tile (owner 12-21): that style with one of the user's own pictures (a plain one when there are none), made on
    the poster thread like a poster on the wall."""
    src = STATE["source"]
    path = src.art[src.shuffled[0]] if src.shuffled else None
    s = picture(path, 0, side / P(BASE) * 0.82, "tape", shape, wait=False)
    k = min(1.0, side / s.get_width(), side / s.get_height())
    if k >= 1.0:
        return s
    key = ("style", id(s), side)
    got = _cards.get(key)
    if got is None or got[0] is not s:
        got = _cards[key] = (s, pygame.transform.smoothscale(s, (max(1, round(s.get_width() * k)), max(1, round(s.get_height() * k)))))
    return got[1]
