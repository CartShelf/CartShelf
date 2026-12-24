"""Which part of a picture a poster style shows, keeping its title whole (owner 12-22). A picture without a title or
logo may be cropped more freely. There is never filler round a picture: one that would need it isn't offered for that style.

A picture fits a style when it fills the style's shape after, at most:
- cutting off a console banner completely (the grey "GAME BOY ADVANCE" strip down a GBA / DS box's left side; never half
  of it). A box that fits the shape with its banner is left whole;
- a crop that keeps every title / logo found (text_area.py) inside it: up to FREE (1.5x) mismatch when the picture has no
  text at all or its text sits in one place, but only SAFE (1.1x) when text_area is unsure (detail everywhere): unsure counts
  as text everywhere, as label_fit does for cart labels.
Otherwise the picture isn't offered for that style (poster_pick.fits). A poster already on a wall whose picture doesn't fit is
still drawn, cut the old way (poster_look._cover): nothing on a wall vanishes.

What a picture holds (its banner, where its text is) is worked out once on the poster thread or the picker, from a 72 px grey
copy, and kept: in memory and in <data>/posters/fit.json, by path, size and modified time.
"""
from __future__ import annotations

import json
import logging
import os
import threading
from pathlib import Path

import pygame

from . import safe_fs, text_area

log = logging.getLogger(__name__)

FREE = 1.5               # aspect mismatch a crop may take when the title is known to stay whole (or there is none)
SAFE = 1.1               # ...when text_area is unsure where the text is (as label_fit.SAFE_CROP_RATIO)
EXACT = 1.03             # this close counts as the shape itself: no crop
TOP_BIAS = 0.3           # with nothing to keep, a vertical crop keeps more of the top
FILE = "fit.json"

_lock = threading.RLock()
_known: dict = {}
_file: list = [None]     # <data>/posters/fit.json once the app says where data is (set_data)
_dirty = [False]
_saving = threading.Lock()  # one writer at a time: the poster thread and the style thread both save (two at once: one's
                            # temp file already moved by the other, "couldn't keep" logged although the file was written)


def set_data(data_dir) -> None:
    _file[0] = Path(data_dir) / "posters" / FILE if data_dir else None
    try:
        got = json.loads(_file[0].read_text("utf-8")) if _file[0] is not None and _file[0].is_file() else {}
    except (OSError, ValueError):
        got = {}
    with _lock:
        for k, v in got.items():
            if (not _passing(k) and os.path.exists(k.rsplit("|", 2)[0])      # (pictures gone since: not carried on)
                    and isinstance(v, dict) and v.get("v") == text_area.VERSION):   # (found by an older finder: looked at again)
                _known.setdefault(k, v)


def _passing(k: str) -> bool:
    """A picture fetched for the poster picker and not (yet) kept: gone when the picker closes, so not written down."""
    return "/posters/fetched/" in k.replace("\\", "/")


def save() -> None:
    """Write what was learnt (the app calls it when a poster is kept, and at exit); small, one line per picture."""
    if not _dirty[0] or _file[0] is None:
        return
    with _saving:
        try:
            _file[0].parent.mkdir(parents=True, exist_ok=True)
            with _lock:
                text = json.dumps({k: v for k, v in _known.items() if not _passing(k)}, separators=(",", ":"))
                _dirty[0] = False
            tmp = _file[0].with_suffix(".tmp")
            tmp.write_text(text, "utf-8")
            safe_fs.replace(tmp, _file[0])
        except OSError as exc:
            _dirty[0] = True
            log.warning("smart crop: couldn't keep %s: %s", _file[0], exc)


def _key(path) -> str:
    try:
        st = os.stat(path)
        return f"{path}|{st.st_size}|{int(st.st_mtime)}"
    except OSError:
        return str(path)


SYSTEM_OF: dict = {}     # picture path -> its game's system id (poster_look / poster_pick tell it): where banners are
KIND_OF: dict = {}       # picture path -> its kind ("sstitle": a title screen is mostly title: only a small crop)
TITLE_KINDS = ("sstitle",)
LOGO_KINDS = ("wheel", "screenmarquee", "marquee")   # a logo is all title: never cut into, on a disc only inside the circle


def banner(img: pygame.Surface, system_id: str = "") -> float:
    """The share of a box picture's width taken by a console banner down its left side, or 0: GBA / DS box art only (label_fit's
    STRIP_SYSTEMS and BOX_SHAPES: the banner is always the same share of the box). Looking for it in the picture was tried
    (12-22): the banner's silver and lettering look like the art beside it too often."""
    from . import label_fit
    share = label_fit.STRIP_SYSTEMS.get(system_id)
    if not share:
        return 0.0
    w, h = img.get_size()
    lo, hi = label_fit.BOX_SHAPES[system_id]
    return share if lo <= w / h <= hi else 0.0


def learn(path, img: pygame.Surface) -> dict:
    """{"b": banner share, "t": None | "unsure" | [x0, y0, x1, y1] (shares of the picture without its banner)}, kept."""
    k = _key(path)
    with _lock:
        got = _known.get(k)
    if got is not None:
        return got
    b = banner(img, SYSTEM_OF.get(str(path), ""))
    w, h = img.get_size()
    body = img.subsurface((round(w * b), 0, w - round(w * b), h)) if b else img
    t = text_area.find(body)
    got = {"b": b, "t": list(t) if isinstance(t, tuple) else t, "v": text_area.VERSION}
    kind = KIND_OF.get(str(path), "")
    if kind:
        got["k"] = kind
    with _lock:
        _known[k] = got
        _dirty[0] = True
    return got


def known(path):
    with _lock:
        return _known.get(_key(path))


def put(path, info: dict) -> None:
    """What a picture holds, known from another file of the same picture (its small preview, or before it was moved): shares fit both."""
    with _lock:
        _known[_key(path)] = info
        _dirty[0] = True


def _window(aw, ah, t, box, limit):
    """The crop (x, y, w, h) of an aw x ah picture with aspect t that keeps `box` (pixels, or None) whole, within `limit`."""
    a = aw / ah
    m = max(a / t, t / a)
    if m <= EXACT:
        return (0, 0, aw, ah)
    if m > limit:
        return None
    if a > t:                                     # cut the sides
        ww = round(ah * t)
        lo, hi = (box[2] - ww, box[0]) if box else (0, aw - ww)
        lo, hi = max(0, lo), min(aw - ww, hi)
        if lo > hi:
            return None
        x = min(max((aw - ww) // 2, lo), hi)
        return (x, 0, ww, ah)
    hh = round(aw / t)                            # cut top and bottom
    lo, hi = (box[3] - hh, box[1]) if box else (0, ah - hh)
    lo, hi = max(0, lo), min(ah - hh, hi)
    if lo > hi:
        return None
    y = min(max(round((ah - hh) * TOP_BIAS), lo), hi)
    return (0, y, aw, hh)


ROUND_MOST = 2.0          # a record / disc may take a square out of a picture up to twice as long as wide (box art)


def plan(size, info: dict, t: float, round_: bool = False, hole: float = 0.0):
    """The part of a picture of `size` (w, h) to show at aspect t: (x, y, w, h) in its pixels, or None (it doesn't fit).
    `round_`: shown as a circle in that square (a record's label, a picture disc): see _round."""
    if round_:
        return _round(size, info, hole)
    return _plan(size, info, t)


def _round(size, info: dict, hole: float):
    """A square for a record or picture disc: a console banner always cut off, the square on the main art; of the squares that
    fit, the one nearest the middle that has the whole title / logo inside the circle and clear of the centre label `hole`. A
    picture whose logo can't sit whole in the circle isn't offered for it; one with no title found takes the middle square."""
    aw, ah = size
    b = round(aw * (info.get("b", 0) or 0))
    bw = aw - b
    side = min(bw, ah)
    if side <= 0 or max(bw, ah) / side > ROUND_MOST:
        return None
    text = info.get("t")
    strict = info.get("k") in TITLE_KINDS + LOGO_KINDS      # all title: it fits the circle whole, or this picture isn't offered
    if strict and text == text_area.UNSURE:
        return None
    box = None
    if isinstance(text, (list, tuple)):
        box = (b + text[0] * bw, text[1] * ah, b + text[2] * bw, text[3] * ah)
    room_x, room_y = bw - side, ah - side
    steps = 24
    best = None
    for k in range(steps + 1):
        f = 0.5 + (k + 1) // 2 * (1 if k % 2 else -1) / steps     # 0.5, then outward both ways
        if not 0.0 <= f <= 1.0:
            continue
        x, y = b + round(room_x * f), round(room_y * f)
        if best is None:
            best = (x, y)
        if box is None:
            break
        corners = [((cx - x) / side - 0.5, (cy - y) / side - 0.5) for cx in (box[0], box[2]) for cy in (box[1], box[3])]
        if any(dx * dx + dy * dy > 0.25 for dx, dy in corners):
            continue
        if hole:
            nx = min(max(min(c[0] for c in corners), 0.0), max(c[0] for c in corners))
            ny = min(max(min(c[1] for c in corners), 0.0), max(c[1] for c in corners))
            if nx * nx + ny * ny < hole * hole:
                continue
        return (x, y, side, side)
    if box is not None:                           # a title / logo that can't sit whole in the circle: not offered for it
        return None
    return (best[0], best[1], side, side)


def _plan(size, info: dict, t: float):
    aw, ah = size
    b = round(aw * info.get("b", 0) or 0)
    text = info.get("t")
    limit = EXACT if info.get("k") in LOGO_KINDS else SAFE if text == text_area.UNSURE or info.get("k") in TITLE_KINDS else FREE
    bw = aw - b
    box = None
    if isinstance(text, (list, tuple)):
        box = (b + round(text[0] * bw), round(text[1] * ah), b + round(text[2] * bw), round(text[3] * ah))
    whole = _window(aw, ah, t, None, EXACT)       # the whole picture, banner and all, when it is the shape already
    if whole is not None:
        return whole
    if b:                                         # with a banner: crop top / bottom only (the banner stays whole)...
        if aw / ah < t:
            got = _window(aw, ah, t, box, limit)
            if got is not None:
                return got
        inner = _window(bw, ah, t, None if box is None else (box[0] - b, box[1], box[2] - b, box[3]), limit)   # ...or cut it off
        return None if inner is None else (b + inner[0], inner[1], inner[2], inner[3])
    return _window(aw, ah, t, box, limit)
