"""Download art's last source (owner 2026-12-24): one good picture from SteamGridDB, with the person's own key, for a cart that has no scan of its
real label, cart or disc. The best rated picture that fills this cart's label with its title whole (smart_crop.py), cut to it and kept as
altart/<system>/<rom>/best-<shape>-<...>.jpg. art.label_choice shows it before box art and never before a real scan or a picture the person
picked; on another cart shape it isn't used.

Gentle on the site: LOOK small previews at most and one full picture for a game, each game once. Without sgdb_art.py nothing is asked."""
from __future__ import annotations

import logging
from pathlib import Path

log = logging.getLogger(__name__)

BEST = "best-"
LOOK = 8                # small previews looked at for one game at most


def client(key: str, stopped):
    """For a whole run (it keeps the pause between two questions), None without a key or without SteamGridDB in this build."""
    if not key:
        return None
    try:
        from . import sgdb_art
    except ImportError:
        return None
    return sgdb_art.Client(key, stopped=stopped)


def best(asker, game, data_dir) -> bytes:
    """The picture cut to the label of the shape `game` has now, b"" when none fits. sgdb_art.Error when the site can't be asked."""
    import shutil
    from . import cart_pick, poster_pick, sgdb_art, small_pictures, smart_crop
    from .scraper import full_picture, image_ext
    shape = cart_pick.label_shape(game.system.media)
    kinds = poster_pick.fan_made_kinds(shape)
    folder = poster_pick.fetch_dir(data_dir, "best:" + game.key)          # (cleared at the next start too, if CartShelf ends here)
    chosen = None
    try:
        folder.mkdir(parents=True, exist_ok=True)
        for n, (kind, data, full) in enumerate(sgdb_art.Search(asker, sgdb_art.names_of(game)).batch(kinds), 1):
            data = small_pictures.small(data)
            ext, size = image_ext(data), small_pictures.size_of(data)
            if ext and size:
                path = folder / f"{n}{ext}"
                path.write_bytes(data)
                if poster_pick.fits(size, shape, str(path), kind=kind):
                    titled = (smart_crop.known(path) or {}).get("t") is not None
                    if titled or chosen is None:
                        chosen = (path, full)
                    if titled:                    # (best rated first: the first one with the game's title on it)
                        break
            if n >= LOOK:
                break
        if chosen is None or asker.stopped():
            return b""
        return cart_pick.cut(full_picture(chosen[1], chosen[0]), shape)
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def keep(labels_dir, game, data: bytes) -> bool:
    """Kept as the best one for this shape; False when it is the one that was there."""
    from . import cart_pick
    prefix = f"{BEST}{game.system.media}-"
    folder = cart_pick.folder(labels_dir, game)
    old = set(folder.glob(prefix + "*.jpg")) if folder.is_dir() else set()
    new = cart_pick.keep(labels_dir, game, data, prefix)
    for p in old - {new}:
        p.unlink(missing_ok=True)
    return new not in old


def label(game):
    """The best picture kept for the shape `game` has now, or None."""
    prefix = f"{BEST}{game.system.media}-"
    return next((p for k, p in game.choices if k == "alt" and Path(p).name.startswith(prefix)), None)
