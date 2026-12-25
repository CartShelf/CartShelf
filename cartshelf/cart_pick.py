"""This game > Download art > Choose a picture (owner 2026-12-24): the poster picker's search for ONE game, for its cart. The same pictures
(front boxes, SteamGridDB's when there is a key), only those that fill this cart's label with their title whole (smart_crop.py), best first,
Load more at the end of the row. The one picked is cut to the label and kept as altart/<system>/<rom>/picked-<...>.jpg, chosen as the Cart Editor
would choose it: the game's other pictures stay, and the Label page goes back to them. The rest of the search is deleted, as for a poster."""
from __future__ import annotations

import hashlib
import io
import logging
from pathlib import Path

import pygame

from . import one_pixel  # noqa: F401 - the guard round pygame's smoothscale
from . import poster_look, poster_pick

log = logging.getLogger(__name__)

SIDE = 640              # pixels: the kept picture's longer side at most (a cart's label is never drawn larger)
PICKED = "picked-"


def label_shape(media: str) -> str:
    """The picker's style for this cart's label: a disc is looked at as a picture disc, any other label by its width and height."""
    from .art import BASE_H, DISC_MEDIA, label_size
    if media in DISC_MEDIA:
        return "picture_disc"
    name = f"cart-{media}"
    if name not in poster_pick.TARGET:
        w, h = label_size(media, BASE_H)
        poster_pick.TARGET[name] = poster_look.ASPECT[name] = w / h
        poster_look.SHAPE_NAMES[name] = "Pick a picture for its cart"
    return name


def start(app, game) -> None:
    flow = poster_pick.Flow(None, label_shape(game.system.media), app.mode)
    flow.cart, flow.game, flow.stage = True, game, "art"
    app.menu = None
    app.poster_pick = flow
    poster_pick._get_more(app, flow)


def cut(path, shape: str) -> bytes:
    """The part of the picture its preview showed, as a JPEG. Blocks: a thread's work."""
    from . import smart_crop
    img = pygame.image.load(str(path))
    if img.get_bitsize() < 24:                          # (smoothscale wants 24 or 32 bits)
        img = img.convert(24)
    disc = shape in poster_look.DISCS
    at = smart_crop.plan(img.get_size(), smart_crop.learn(str(path), img), poster_pick.TARGET[shape], round_=disc, hole=0.18 if disc else 0.0)
    if at is not None:
        img = img.subsurface(at)
    k = min(1.0, SIDE / max(img.get_size()))
    img = pygame.transform.smoothscale(img, (max(1, round(img.get_width() * k)), max(1, round(img.get_height() * k))))
    flat = pygame.Surface(img.get_size(), 0, 24)
    flat.blit(img, (0, 0))
    out = io.BytesIO()
    pygame.image.save(flat, out, "x.jpg")
    return out.getvalue()


def folder(labels_dir, game) -> Path:
    from .scraper import rom_stem
    return Path(labels_dir).parent / "altart" / game.system.id / rom_stem(game.path)


def keep(labels_dir, game, data: bytes, prefix: str = PICKED) -> Path:
    """The picture among the game's own. One picked here before stays until the new one is in use (tidy)."""
    from . import safe_fs
    to = folder(labels_dir, game)
    to.mkdir(parents=True, exist_ok=True)
    target = to / f"{prefix}{hashlib.sha1(data).hexdigest()[:12]}.jpg"
    tmp = target.with_name(target.name + ".part")
    tmp.write_bytes(data)
    safe_fs.replace(tmp, target)
    return target


def use(app, game, target: Path) -> None:
    """On the cart from now on, as picked on the Cart Editor's Label page: at once (the game knows the file), the rescan after it only
    keeps the library file right."""
    old = [p for p in target.parent.glob(PICKED + "*") if p != target]          # (one picked here at a time)
    game.choices = (*(c for c in game.choices if c[1] not in old and c[1] != target), ("alt", target))
    theme = app.theme
    if theme.cart_games is None:
        theme.cart_games = {}
    theme.cart_games[game.key] = {**theme.cart_games.get(game.key, {}), "label": str(target), "label_shape": game.system.media}
    theme.save()
    for p in old:
        try:
            p.unlink()
        except OSError:
            pass
    app.renderer.art.forget(game.key)
    app._art_rescan = True
    app.notify(f"New art for {game.title}", 4)


def menu(app, game):
    """This game > Download art."""
    from .art_menus import _port_help, start_art
    from .menus import Item, Menu
    busy = app.job is not None and not app.job.progress.finished and not getattr(app.job, "auto", False)
    key = bool(getattr(app.accounts, "sgdb_key", ""))
    return Menu("Download art", [
        Item("Best picture", close=True, action=lambda: start_art(app, [game], True, one=game),
             help="Busy with another download: this one replaces it." if busy else
             _port_help(game) or f"Looks {game.title} up again over Wi-Fi and puts the new picture on its cart."),
        Item("Choose a picture", action=lambda: start(app, game),
             help="Shows the pictures that fit this cart. Only the one you pick is kept." if key else
             "Shows the boxes that fit this cart. For many more, add a SteamGridDB key in Accounts."),
    ])
