"""Any cart shape for games that have no cart of their own (owner, 2026-11-22: picked "A", carts AND discs):
Ports, Steam, Epic, Minecraft and the user's own shelves (pc/custom.py) show on the Deck-style shell by
default; in the Cart Editor's "Cart shape" grid a game can take any shell CartShelf draws (a SNES cart for a
Steam game, a PS1 disc for a port...), for itself (A) or for its whole shelf (Y).

Stored in theme.json next to the cart colours: cart_games[key]["shape"] / cart_systems[system id]["shape"]
= an art.MEDIA name. The game's own choice wins, then its shelf's, then its system's media (Deck). A stored
shape CartShelf no longer draws falls back to the default.

How it's shown: `apply` gives each such game a copy of its System whose `media` is the shape (made once per
system and shape, the original kept as `_base`), so every piece of drawing code (carts, discs, labels fitted
to the shape's label area, insert / eject animations, video snaps, the bottom bay) just follows
`game.system.media`. The system's id, name and launching are unchanged. App.build_shelves calls it, so a
rescan keeps every choice. Consoles' own games (NES, SNES, ...) never change shape.
"""
from __future__ import annotations

from .bars import CONSOLE_BARS  # (here, not in shape_console: it runs for every cart every frame; SP frame profile 2026-11-28)
from .systems import MOONLIGHT_SYSTEM, PC_EMU_SYSTEMS, SYSTEMS

FLEXIBLE = {"ports", "steam", "epic", "minecraft", "riot"}
NAMES = {"port": "Deck (default)", "snes": "SNES", "sfc": "Super Famicom / PAL SNES", "nes": "NES", "n64": "N64", "md": "Genesis",
         "sms": "Master System", "gb": "Game Boy", "gbc": "Game Boy Color", "gba": "GBA", "nds": "DS",
         "hucard": "HuCard", "pico8": "PICO-8", "disc": "PS1 disc", "cd": "CD", "umd": "UMD", "floppy": "Floppy",
         # the PC build's newer consoles (cart session, 2026-11-22; their art.MEDIA entries: PC/Lite session)
         "switchcard": "Switch game card", "dvd": "DVD / Blu-ray disc", "gcdisc": "GameCube mini-disc",
         "n3dscard": "3DS game card", "pcb": "Arcade board", "atari": "Atari cart", "neogeo": "Neo Geo cart", "s32x": "32X cart", "ngpc": "NGPC cart", "lynx": "Lynx card", "wsc": "WonderSwan cart", "vb": "Virtual Boy cart"}
ORDER = ("port", "snes", "sfc", "nes", "n64", "md", "sms", "gb", "gbc", "gba", "nds", "hucard", "pico8", "switchcard",
         "disc", "cd", "dvd", "gcdisc", "umd", "floppy")


PLAIN = "plain"             # no cart at all: a program's own icon on the shelf (owner, 2026-11-23; pc/custom.py). Programs only
NOT_OFFERED = ("stream", PLAIN)   # owner, 2026-11-22: the stream stick is Moonlight's own shelf shape only. The arcade board (pcb,
                                  # owner's pick A) is offered since the arcade shelves came (fbneo / mame, 2026-11-30)


def offered(media: str) -> bool:
    """Owner, 2026-11-22: carts and discs only, no game cases (the *case shapes are being removed), and not Moonlight's
    stream stick."""
    return not media.endswith("case") and media not in NOT_OFFERED

_clones: dict = {}


def flexible(system_id: str) -> bool:
    """A system whose games may take any shape: Ports, the PC store shelves, the user's own shelves."""
    return system_id in FLEXIBLE or str(system_id).startswith("user-")


def choices_for(system, build: str = "", keep=()) -> list:
    """`choices` for a game of this system."""
    return choices(PLAIN) if base_of(system).media == PLAIN else choices(build, keep)


def choices(build: str = "", keep=()) -> list:
    """(media, name) for every cart and disc CartShelf draws: the Deck first, carts, discs, then any newer
    shape in the order art.MEDIA has them. Never a game case (owner, 2026-11-22). `build` "lite" (the handheld): only the shapes
    of consoles it plays (owner, 2026-11-23) and those in `keep` (one picked before stays)."""
    from .art import MEDIA
    if build == "lite":
        from .systems import for_build
        plays = {s.media for s in for_build("lite")} | {"port", *keep}
        if "snes" in plays:
            plays.add("sfc")                 # the SNES's other shell (region_shape)
        return [(m, n) for m, n in choices() if m in plays]
    if build == PLAIN:          # a program: its plain icon first, then every cart and disc (its Deck is no default)
        return [(PLAIN, "Plain icon (default)")] + [(m, "Deck" if m == "port" else n) for m, n in choices()]
    known = [m for m in ORDER if m in MEDIA]
    newer = [m for m in MEDIA if m not in ORDER and offered(m)]
    return [(m, NAMES.get(m, m.replace("_", " ").title())) for m in known + newer]


def deal(keys: list, fixed: dict, pool: list, rng) -> dict:
    """{key: shape} for the keys (a shelf's games in A-Z order) not in `fixed` ({key: the shape it keeps}): shapes dealt
    from a shuffled bag of `pool`, refilled when it runs short, so every shape comes up before most come up again, and
    never the same shape as the game before or after it when the pool has another."""
    bag, out, last = [], {}, None
    for i, key in enumerate(keys):
        if key in fixed:
            last = fixed[key]
            continue
        after = fixed.get(keys[i + 1]) if i + 1 < len(keys) else None
        for avoid in ({last, after}, {last}, set()):
            if not any(m not in avoid for m in pool):
                continue                       # too few shapes for that: one wish less
            if not any(m not in avoid for m in bag):
                bag += rng.sample(pool, len(pool))
            last = out[key] = bag.pop(next(j for j, m in enumerate(bag) if m not in avoid))
            break
    return out


def base_of(system):
    return getattr(system, "_base", system)


def stored(theme, game_key: str, system_id: str):
    """(this game's shape or None, its shelf's shape or None), only ones CartShelf can draw."""
    from .art import MEDIA
    own = ((theme.cart_games or {}).get(game_key) or {}).get("shape")
    shelf = ((theme.cart_systems or {}).get(system_id) or {}).get("shape")
    return (own if own in MEDIA else None), (shelf if shelf in MEDIA else None)


def real_shape(game):
    """With "Your own pictures" on (art.CART_PHOTOS): the shape of the real cart / disc picture this game has,
    cartphotos/<system>/<id>/shape-<media>.png (library.SHAPE_CART; owner 2026-12-07: Ocarina of Time (PC) as a real N64
    cart, the GameCube ports as GameCube discs); the first in ORDER when it has several. Else None."""
    from .art import CART_PHOTOS, MEDIA
    from .library import SHAPE_CART, SHAPE_CART_PREFIX
    if not CART_PHOTOS["on"]:
        return None
    base = base_of(game.system).media
    found = {str(p).replace("\\", "/").rsplit("/", 1)[-1].rsplit(".", 1)[0].casefold()[len(SHAPE_CART_PREFIX):]
             for k, p in game.__dict__.get("_choices0", game.choices) if k == SHAPE_CART and p}
    found = [m for m in found if m in MEDIA and m != base and offered(m)]
    return min(found, key=lambda m: (ORDER.index(m) if m in ORDER else len(ORDER), m)) if found else None


def auto_shape(theme, game) -> str:
    """The shape a game has without a pick of its own: its real picture's (real_shape), else its shelf's, else its own."""
    base = base_of(game.system)
    return real_shape(game) or stored(theme, game.key, base.id)[1] or base.media


def shape_for(theme, game) -> str:
    base = base_of(game.system)
    if theme is None or not flexible(base.id):
        return base.media
    own, shelf = stored(theme, game.key, base.id)
    if own and ((theme.cart_games or {}).get(game.key) or {}).get("shuffled"):
        own = real_shape(game) or own                  # a real picture's shape wins over a shuffled one, not over a pick
    media = own or real_shape(game) or shelf or base.media
    return "port" if media == PLAIN and not game.label else media      # a program without any picture: its name on the Deck


def shape_console(media: str):
    """The console whose own shape `media` is, for its bottom bar (a console with a drawn bar first:
    "disc" -> psx, "cd" -> pcenginecd, "port" -> ports, "switchcard" -> switch, "stream" -> moonlight, which is
    added at runtime via systems.EXTRA so it's searched here too); None if none."""
    every = [s for s in list(SYSTEMS) + list(PC_EMU_SYSTEMS) + [MOONLIGHT_SYSTEM] if s.media == media]
    with_bar = [s.id for s in every if s.id in CONSOLE_BARS]
    return (with_bar or [s.id for s in every] or [_NO_SYSTEM.get(media)])[0]


# Shapes that no system has as its own (a region's look of another system's cart): that system's console.
_NO_SYSTEM = {"sfc": "snes"}     # Super Famicom / PAL SNES (0.9.17, shapes.region_shape)


def bottom_choices(pc: bool = False) -> list:
    """("", "Match shape") then every console with its own bottom bar (Cart Editor > Bottom); `pc`: the PC
    build's consoles too (PS2, GameCube, Wii, Wii U, PS3, Switch, Xbox: cart session 2031ec5 / 8e33adb)."""
    from .bars import CONSOLE_BARS
    from .systems import PC_EMU_SYSTEMS, SYSTEMS
    every = list(SYSTEMS) + (list(PC_EMU_SYSTEMS) if pc else [])
    return [("", "Match shape")] + [(s.id, s.name) for s in every if s.id in CONSOLE_BARS]


def bottom_of(theme, game):
    """Which console's bottom bar shows under `game` (owner, 2026-11-22: "the bottom follows the SHAPE";
    Cart Editor > Bottom can pick any console's instead, stored per game with the shape). A game in its
    own shape keeps its own system's bar (Dreamcast stays Dreamcast); a shaped game, or one whose system
    has no bar of its own (Steam's Deck), gets its shape's console's."""
    own = ((theme.cart_games or {}).get(game.key) or {}).get("bottom") if theme is not None else None
    if own in CONSOLE_BARS:
        return own
    system = game.system
    if system.media == base_of(system).media and system.id in CONSOLE_BARS:
        return system.id
    return shape_console(system.media) or system.id


def system_in(base, media: str):
    """The System to draw `base`'s games as `media` (itself for its own media)."""
    if media == base.media:
        return base
    key = (base.id, base.name, base.color, media)
    clone = _clones.get(key)
    if clone is None:
        from .record import replace
        clone = replace(base, media=media)
        clone.__dict__["_base"] = base     # not a field: compare / repr / caches ignore it
        _clones[key] = clone
    return clone


_sizes: dict = {}
# Sizes kept on disk between starts (SP perf.log 2026-11-27: a main-thread stall of up to 7.6 s on the Ports shelf, picture_size opening
# 138 new shape pictures on the card at once): <data>/cache/picture_sizes.json, {path: [modified ns, bytes, w, h]}. A file whose time or
# length changed is read again. Saved by a background timer, never by the frame.
_DISK = {"file": None, "sizes": {}, "dirty": False, "timer": None}
SAVE_AFTER = 2.0
_SAVING = __import__("threading").Lock()     # one save at a time (the timer's, save_now's)


def use_disk_cache(file) -> None:
    """At start (App): where the sizes are kept; what is there is read once. A missing or damaged file is an empty cache."""
    import json
    from pathlib import Path
    _DISK.update(file=Path(file) if file else None, sizes={}, dirty=False)
    if not file:
        return
    try:
        got = json.loads(Path(file).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if isinstance(got, dict):
        _DISK["sizes"] = {k: v for k, v in got.items() if isinstance(k, str) and isinstance(v, list) and len(v) == 4
                          and all(isinstance(n, int) for n in v)}


def save_disk_cache() -> None:
    """Write the kept sizes (the timer's thread, or a test). Never raises."""
    import json
    from . import safe_fs
    with _SAVING:
        _DISK["timer"] = None
        file = _DISK["file"]
        if file is None or not _DISK["dirty"] or not file.parent.parent.is_dir():   # (the data folder is gone: a test's, after it ended)
            return
        _DISK["dirty"] = False
        try:
            file.parent.mkdir(exist_ok=True)
            tmp = file.with_name(file.name + ".part")
            tmp.write_text(json.dumps(dict(_DISK["sizes"])), encoding="utf-8")
            safe_fs.replace(tmp, file)
        except OSError:
            _DISK["dirty"] = True


def save_now() -> None:
    """The timer's save, now, and no timer left (App end, a test's end: the timer used to write into a data folder being removed).
    Waits for a save under way. Never raises."""
    t = _DISK["timer"]
    if t is not None:
        t.cancel()
    save_disk_cache()


def _keep_on_disk(path, st, size) -> None:
    if _DISK["file"] is None or size is None:
        return
    _DISK["sizes"][str(path)] = [st.st_mtime_ns, st.st_size, int(size[0]), int(size[1])]
    _DISK["dirty"] = True
    if _DISK["timer"] is None:
        import threading
        t = _DISK["timer"] = threading.Timer(SAVE_AFTER, save_disk_cache)
        t.daemon = True
        t.start()


def picture_size(path):
    """(width, height) of a PNG / JPEG from its header (no decoding: a whole Steam shelf stays quick);
    other files are opened with pygame. None if unreadable. Cached by path + modified time."""
    import os
    import struct
    try:
        st = os.stat(path)
    except OSError:
        return None
    key = (str(path), st.st_mtime_ns)
    if key in _sizes:
        return _sizes[key]
    kept = _DISK["sizes"].get(str(path))
    if kept is not None and kept[0] == st.st_mtime_ns and kept[1] == st.st_size:
        _sizes[key] = (kept[2], kept[3])            # (known from an earlier start: the file isn't opened)
        return _sizes[key]
    from .art import later
    if later(path):                       # only in the cloud: fetched in the background, its size known next time (not cached)
        return None
    size = None
    try:
        with open(path, "rb") as f:
            head = f.read(26)
            if head[:8] == bytes.fromhex("89504e470d0a1a0a"):        # PNG
                size = struct.unpack(">II", head[16:24])
            elif head[:2] == bytes.fromhex("ffd8"):                  # JPEG
                f.seek(2)
                while True:
                    marker = f.read(2)
                    if len(marker) < 2 or marker[0] != 0xFF:
                        break
                    if marker[1] in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                        f.read(3)
                        h, w = struct.unpack(">HH", f.read(4))
                        size = (w, h)
                        break
                    seg = struct.unpack(">H", f.read(2))[0]
                    f.seek(seg - 2, 1)
        if size is None:
            import pygame
            size = pygame.image.load(str(path)).get_size()
    except Exception:  # noqa: BLE001 - an odd picture only loses its place in the order
        size = None
    _sizes[key] = size if size and size[0] > 0 and size[1] > 0 else None
    _keep_on_disk(path, st, _sizes[key])
    return _sizes[key]


def best_choice(game, media: str):
    """Of the game's pictures (its original order), the one whose shape best matches `media`'s label area
    (e.g. a Steam game's wide header for a SNES cart, its tall cover for a DS card). None: keep the order."""
    import math
    from .art import BASE_H, label_size
    pics = [(k, p) for k, p in game.__dict__.get("_choices0", game.choices) if p and k not in ("cart", "logo", "hero", "logoart", "square", "raw", "shapecart")]   # art.shape_pick has those (shapecart: art.shape_cart)
    if len(pics) < 2:
        return None
    lw, lh = label_size(media, BASE_H)      # (its shape: the same at every Games size)
    want = math.log(lw / lh)
    scored = []
    for i, (kind, path) in enumerate(pics):
        size = picture_size(path)
        if size:
            scored.append((abs(math.log(size[0] / size[1]) - want), i, (kind, path)))
    return min(scored)[2] if scored else None


def _pictures_for(theme, g, media: str, shaped: bool) -> None:
    """A shaped game shows its best-fitting picture first (never a picture of the whole cart), unless the user picked a
    label (Cart Editor); back on its own shape, its original order returns."""
    d = g.__dict__
    if "_choices0" not in d:
        d["_choices0"], d["_label0"] = tuple(g.choices), (g.label_kind, g.label)
    picked = ((theme.cart_games or {}).get(g.key) or {}).get("label") if theme is not None else None
    best = best_choice(g, media) if shaped and not picked else None
    if best is None:
        g.choices = d["_choices0"]
        g.label_kind, g.label = d["_label0"]
        return
    g.choices = (best,) + tuple(c for c in d["_choices0"] if c != best)
    g.label_kind, g.label = best


# SNES games sold in Europe / Australia and Japan came in the other shell (owner 2026-12-21, 0.9.17 3D carts: SNES "US and
# PAL / Super Famicom", shown automatically, no new menu). Read from the file name's region tags (No-Intro "(Europe)",
# GoodTools "(E)") and Knulli's "sfc" folder; a US tag anywhere keeps the US cart ("(USA, Europe)").
_US = {"usa", "u", "us", "america", "canada", "ue", "ju", "uj"}
_PAL_JP = {"europe", "e", "eu", "pal", "japan", "j", "jp", "jpn", "germany", "g", "france", "f", "spain", "s", "italy", "i",
           "uk", "australia", "a", "netherlands", "sweden", "scandinavia", "denmark", "finland", "norway", "portugal",
           "greece", "hong kong", "asia"}
_TAG = __import__("re").compile(r"\(([^()]*)\)")


def region_shape(game) -> str | None:
    """"sfc" for a SNES game whose region is Europe / Japan (or that sits in the sfc folder), else None (the US cart)."""
    path = getattr(game, "path", None)
    if path is None:
        return None
    words = set()
    for tag in _TAG.findall(path.name):
        words.update(w.strip().casefold() for w in tag.split(","))
    if words & _US:
        return None
    if words & _PAL_JP or path.parent.name.casefold() == "sfc":
        return "sfc"
    return None


def apply(theme, library: dict) -> int:
    """Give every game on a flexible shelf the System for its chosen shape (and, shaped, its best-fitting
    picture first); the number that changed. SNES games from Europe / Japan get the Super Famicom shell (region_shape)."""
    changed = 0
    for games in library.values():
        for g in games:
            base = base_of(g.system)
            if base.id == "snes":
                target = system_in(base, region_shape(g) or base.media)
                if g.system is not target:
                    g.system = target
                    changed += 1
                continue
            if not flexible(base.id):
                continue
            media = shape_for(theme, g)
            target = system_in(base, media)
            if g.system is target and "_choices0" not in g.__dict__:
                continue                          # never shaped: nothing to do (the usual case)
            before = (g.system, g.label)
            g.system = target
            _pictures_for(theme, g, media, media != base.media)
            if (g.system, g.label) != before:
                changed += 1
    return changed
