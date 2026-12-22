"""Store and download cards are never a game's real cart (owner 2026-12-22, SP 5 photo: a port drawn as a white download card
with a hanging hole, ScreenScraper's "cartridge" picture of a download-only game).

Told by the picture, never by a game's name: a tall card (taller than 1.35 x its width) with a light, plain frame at its top
(where the hanging hole is) and down both sides. Real cart and disc scans are not like that: discs are round, most carts are
wider than tall, and the tall game cards are dark plastic with their label on it.

is_store_card() checks one downloaded picture (the scraper skips it and tries the next picture or kind); sweep() finds the
ones saved before this check, once, on a thread, and moves them aside (never deletes them) so the game gets its box art."""
from __future__ import annotations

import io
import logging
import shutil
from pathlib import Path

log = logging.getLogger(__name__)

TALL = 1.35            # height / width of a card at least
LIGHT = 200            # each colour channel at least: the card's light frame
FRAME_SHARE = 0.75     # of the frame's samples light
SWEPT = "store-cards-swept-1"     # <data>/cache/: the saved pictures were checked once (new ones are checked as they come)
ASIDE = "store-cards"             # <data>/cache/store-cards/: the cards moved aside, as they were


def _surface(picture):
    import pygame
    if isinstance(picture, (bytes, bytearray)):
        return pygame.image.load(io.BytesIO(picture), "x.png" if picture[:4] == b"\x89PNG" else "x.jpg")
    return pygame.image.load(str(picture))


def _light_share(surf, xs, ys) -> float | None:
    """The share of light pixels among the opaque ones at the points xs x ys; None when too few are opaque."""
    light = total = 0
    for y in ys:
        for x in xs:
            r, g, b, a = surf.get_at((x, y))
            if a < 200:                      # (see-through: no alpha reads 255)
                continue
            total += 1
            light += min(r, g, b) >= LIGHT
    return light / total if total >= len(xs) * len(ys) // 3 else None


def header_size(data: bytes):
    """(width, height) from a PNG / JPEG header, without decoding; None when it isn't one."""
    import struct
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24 and data[12:16] == b"IHDR":
        return struct.unpack(">II", data[16:24])
    if data[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(data):
            if data[i] != 0xFF:
                return None
            marker = data[i + 1]
            if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                i += 2
                continue
            length = struct.unpack(">H", data[i + 2:i + 4])[0]
            if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                h, w = struct.unpack(">HH", data[i + 5:i + 9])
                return w, h
            i += 2 + length
    return None


def is_store_card(picture) -> bool:
    """Whether `picture` (bytes, or a file's path) is a store / download card rather than a real cart or disc. Bytes that are
    not a tall PNG / JPEG are not opened at all."""
    if isinstance(picture, (bytes, bytearray)):
        size = header_size(bytes(picture[:65536]))
        if size is None or size[1] < size[0] * TALL:
            return False
    try:
        surf = _surface(picture)
    except Exception:          # (not a picture pygame reads: not a card either)
        return False
    w, h = surf.get_size()
    if w < 16 or h < w * TALL:
        return False
    steps = 16
    top_ys = [int(h * (0.03 + 0.15 * i / (steps - 1))) for i in range(steps)]
    across = [int(w * (0.05 + 0.9 * i / (steps - 1))) for i in range(steps)]
    side_ys = [int(h * (0.2 + 0.6 * i / (steps - 1))) for i in range(steps)]
    shares = [_light_share(surf, across, top_ys),
              _light_share(surf, [int(w * f) for f in (0.02, 0.035, 0.05)], side_ys),
              _light_share(surf, [int(w * f) for f in (0.95, 0.965, 0.98)], side_ys)]
    return all(s is not None and s >= FRAME_SHARE for s in shares)


def _candidates(cart_dir: Path, system_id: str, stem: str):
    """A game's own saved cart pictures: cartphotos/<system>/<rom>.png|jpg and cartphotos/<system>/<rom>/shape-*."""
    from .library import SHAPE_CART_PREFIX
    folder = cart_dir / system_id
    for ext in (".png", ".jpg", ".jpeg"):
        yield folder / (stem + ext)
    try:
        yield from (f for f in (folder / stem).iterdir() if f.name.casefold().startswith(SHAPE_CART_PREFIX))
    except OSError:
        pass


def sweep(data_dir: Path, games, picked=()) -> list:
    """Once: the game keys whose saved cart picture is a store card, each moved to <data>/cache/store-cards/ (same folders).
    `games`: (key, system id, rom stem); `picked`: paths the user picked in the Cart Editor, never moved. Only tall pictures are
    opened (their size is read from the header)."""
    from . import shapes
    marker = data_dir / "cache" / SWEPT
    if marker.exists():
        return []
    cart_dir = data_dir / "cartphotos"
    keep = {str(Path(p)) for p in picked if p}
    moved = []
    for key, system_id, stem in games:
        for path in _candidates(cart_dir, system_id, stem):
            if str(path) in keep or not path.is_file():
                continue
            size = shapes.picture_size(path)
            if not size or size[1] < size[0] * TALL or not is_store_card(path):
                continue
            target = data_dir / "cache" / ASIDE / path.relative_to(cart_dir)
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(path), str(target))
            except OSError as exc:
                log.warning("store card not moved aside (%s): %s", path.name, exc)
                continue
            log.info("store card moved aside for %s: %s", key, path.name)
            moved.append(key)
    try:
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text("1")
    except OSError:
        pass
    return list(dict.fromkeys(moved))
