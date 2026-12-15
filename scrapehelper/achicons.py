"""Achievement pictures for a port, from Steam's public image server (2026-12-01, owner: "steam icons if it doesn't
take up too much room").

Each DIFFERENT earned picture of the game is fetched once (Buckshot uses one picture for all 16), shrunk to 64x64
and saved as JPEG in the port's folder on the card: roms/ports/<port>/achievements/<first 12 of the hash>.jpg
(measured 2026-12-01: Buckshot 2.4 KB, Papers, Please 30 KB). The grey "locked" look is made by CartShelf when it
draws, so grey pictures are never fetched. A picture already on the card is never fetched again.
LICENCE: the pictures are the game maker's art, fetched by the user for their own card (private use, like scraped
art); they are never shipped with CartShelf or put in the repo.
`get(url, headers, timeout) -> (status, body)` is injectable; the default is sgdb.http_get.
"""
from __future__ import annotations

import io
import logging
import os
import re
import tempfile
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import pygame  # noqa: E402 - image load / save / scale need no pygame.init()

from cartshelf import one_pixel  # noqa: E402,F401 - the guard round pygame's smoothscale (tests/test_one_pixel.py)
from cartshelf import safe_fs  # noqa: E402

from . import sgdb  # noqa: E402

log = logging.getLogger(__name__)

URL = "https://cdn.cloudflare.steamstatic.com/steamcommunity/public/images/apps/{appid}/{name}"
SIZE = 64
ICON_NAME = re.compile(r"[0-9a-f]{40}\.(jpg|png)")      # Steam's icon names: a sha1 + extension; nothing else
MAX_BYTES = 2 * 1024 * 1024


def file_name(icon: str) -> str:
    """The card's file name for a Steam icon name ("" when the name isn't Steam's usual shape)."""
    icon = (icon or "").lower()
    return icon[:12] + ".jpg" if ICON_NAME.fullmatch(icon) else ""


def _shrink(body: bytes) -> bytes:
    """Any picture -> a 64x64 JPEG (pygame, which the Helper already carries)."""
    pic = pygame.image.load(io.BytesIO(body), "icon.jpg")
    flat = pygame.Surface(pic.get_size(), 0, 24)    # any depth / palette -> 24-bit (no window needed)
    flat.fill((26, 26, 32))                          # see-through parts land on the badge plate's colour
    flat.blit(pic, (0, 0))
    pic = flat if flat.get_size() == (SIZE, SIZE) else pygame.transform.smoothscale(flat, (SIZE, SIZE))
    fd, tmp = tempfile.mkstemp(suffix=".jpg")
    os.close(fd)
    try:
        pygame.image.save(pic, tmp)
        return Path(tmp).read_bytes()
    finally:
        os.unlink(tmp)


def fetch(appid, rows: list, folder, get=None, timeout: float = 20) -> dict:
    """Puts each different earned picture in `folder`. Returns {api: card file name} for every row whose picture is
    there afterwards (new or already there). Rows: steamstats.schema()["list"]. A picture that fails is skipped
    (the page draws a tile instead); the rest go on."""
    aid = str(appid).strip()
    if not aid.isdigit():
        raise ValueError("a Steam app id is a number")
    get = get or sgdb.http_get
    folder = Path(folder)
    done: dict = {}
    names: dict = {}
    for r in rows:
        name = file_name(r.get("icon", ""))
        if name:
            names.setdefault(r["icon"].lower(), name)
            done[r["api"]] = name
    have = set()
    for icon, name in names.items():
        target = folder / name
        if target.is_file() and target.stat().st_size > 0:
            have.add(name)
            continue
        try:
            status, body = get(URL.format(appid=aid, name=icon), {"User-Agent": sgdb.USER_AGENT}, timeout=timeout)
            if status != 200 or not body or len(body) > MAX_BYTES:
                raise ValueError(f"answer {status}, {len(body or b'')} bytes")
            jpg = _shrink(body)
        except Exception as exc:                   # one bad picture never stops the copy
            log.info("achievement picture %s not fetched: %s", name, exc)
            continue
        folder.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".icon-", suffix=".tmp", dir=str(folder))
        with os.fdopen(fd, "wb") as f:
            f.write(jpg)
        safe_fs.replace(tmp, target)
        have.add(name)
    return {api: name for api, name in done.items() if name in have}
