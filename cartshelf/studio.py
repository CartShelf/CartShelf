"""The Cart Editor: restyle one game's cart or disc (2026-11-20; opened with Y on a shelf).
Called "Cart Editor" on screen since 2026-11-21 (owner: not "studio", so we don't copy slot's
name; the code keeps its studio names). Look = option A "workbench + tiles" (2026-11-21): the
cart lies tilted on the workbench at the left; a dark panel on the right holds the logo,
"Cart Editor", the game's name and 2 x 2 tiles (D-pad moves, A opens / changes):

  LABEL PRINTER  every picture found for the game (label scan, cart photo, box art) and a
                 plain printed label come out of a little printer; A sticks the chosen one
                 on: the old label peels off, the new one goes on and its backing peels away
  LABEL COLOUR   the printed label's colour (only while the printed label is on)
  SHELL COLOUR   a grid of named colours, the cart changes as you move
  FINISH         Matte / Glossy / Clear / Glitter (Left / Right)
  CART SHAPE     (Ports, Steam, Epic, Minecraft, the user's own programs; owner's pick "A", 2026-11-22) a
                 grid of every shell and disc with this game's art on it: A = this game, Y = its whole
                 shelf (shapes.py)

Discs have no shell: they get the label printer (and colour). Choices live in theme.json
(cart_games[key]: "label" = a picture's path or "text", "label_hue", "colour", "finish"),
read by art.label_choice / art.label_hue / shells.resolve. Everything is drawn in code:
nothing of slot's art is used.
"""
from __future__ import annotations

import math
import random
import time
from pathlib import Path
from types import SimpleNamespace

import pygame

from . import anim, logo, motion, shells, studio_move
from .scale import px as P
from . import pointer
from . import menu_look as ml
from .art import (MEDIA, label_box, base_h, plain_picture, plain_source, RINGS, WINDOWS, disc_label, ellipsize, fast, font, generated_label, image_label, label_choice, fit_spec, shape_pick, pick_applies,
                  label_hue, label_size, media_aspect, media_size, other_shape, render_media, template, text,
                  real_choice, whole_photo, without_photo, CART_PHOTOS)

# name, value (shells.py: "original" = the picture's own colours, "label" = from the art)
SHELL_COLOURS = [
    ("Auto", "original"), ("Match label", "label"), ("Game Boy White", "#e9e6df"),     # (was "From the label", owner 2026-12-02)
    ("Game Boy Grey", "#b9b8b2"), ("Game Boy Black", "#2a2a30"),
    ("Silver", "#9a9ca4"), ("Titanium", "#6e7078"), ("Smoke", "#4a4c54"),
    ("Clear Black", "#1c1c20"), ("Atomic Purple", "#6a48b8"),
    ("Pokemon Red", "#c8352e"), ("FireRed", "#e2582a"), ("Ruby", "#9e1f2c"),
    ("Berry", "#b02a4e"), ("Flame", "#e8792c"),
    ("Pokemon Yellow", "#f2c430"), ("Gold", "#c9a240"), ("Dandelion", "#e8b22a"),
    ("Lime", "#9ccc3c"), ("LeafGreen", "#6abf3c"),
    ("Emerald", "#2a9e5a"), ("Kiwi", "#7fb83c"), ("Teal", "#2a9a9a"),
    ("Glacier", "#7fc6d8"), ("Crystal", "#5aa7c9"),
    ("Sapphire", "#2a4ab0"), ("Indigo", "#3a3a9e"), ("Grape", "#7a3a9e"),
    ("Pink", "#e88ab0"), ("Coral", "#ef7f6a"),
]
LABEL_HUES = [("Auto", None)] + [(name, h) for name, h in (
    ("Red", 0.0), ("Orange", 0.07), ("Gold", 0.12), ("Lime", 0.22), ("Green", 0.33), ("Teal", 0.47),
    ("Sky", 0.55), ("Blue", 0.62), ("Indigo", 0.70), ("Purple", 0.78), ("Pink", 0.88))]
FINISH_ORDER = ["solid", "glossy", "clear", "glitter", "metal"]
KIND_NAMES = {"label": "Label scan", "cart": "Cart photo", "cover": "Cover", "art": "Box art", "alt": "Alt art", "shape": "Shape art", "square": "Square art", "icon": "Its icon", "compose": "Logo on art",
              "text": "Printed label", "more": "Load more"}



def _on_tv() -> bool:
    """An Android TV (a remote has no X: its X hints are left out, Android session 2026-11-25). Only asked where android/tv.py is loaded."""
    import sys
    tv = sys.modules.get("cartshelf.android.tv")
    return bool(tv is not None and tv.IS[0])

def is_photo_cart(game, choice) -> bool:
    """Is this choice a usable whole-cart photo (then there's no shell to colour)?"""
    kind, path = choice
    return kind == "cart" and whole_photo(path, 40, 40) is not None
COLS = 5             # colour chips per row
TILE_COLS = 2        # option tiles per row
PEEL = 1.4          # seconds: old label off (0-0.45), bare (-0.6), new label on (0.6-1.2)

MAT = (33, 74, 58)
# layout (owner's choice 2026-11-21, option A "workbench + tiles"): cart on the bench at the left,
# a dark panel at the right with the logo, "Cart Editor", tiles / label column / colour chips
PANEL_X, PANEL = 410, (16, 17, 24, 215)
PANEL_MID = (PANEL_X + 720) // 2
CART_X, CART_Y = 205, 220
HELP_Y, HELP_W, HELP_INK = 424, 340, (206, 200, 188)          # the help line on the bench: its last line's middle, its width


def _off(c) -> int:
    """How much wider than the handheld's 720 px the canvas is (PC build: 852): the panel keeps to
    the right edge and the cart stays centred in the space left of it (2026-11-22). Real pixels: the layout
    numbers here are the handheld's units, drawn through P() (project B, scale.py)."""
    return c.get_width() - P(720)
TILE_W, TILE_H = 136, 112
LOW_H, LOW_ICON = 76, 26                    # seven tiles
DIM_ICON, DIM_TEXT = (92, 95, 106), (112, 115, 126)
COLOURS = ("colour", "finish", "hsv")       # (hsv: the menu's sliders, menus.cart_colour_menu)
STYLE = ("label", "label_shape", "label_hue", "shape", "shuffled", "dealt", "shuffled_colour", *COLOURS)          # what Reset takes off a game
CHIP, CHIP_STEP = 17, 46


def label_choices(game) -> list:
    """The Cart Editor's label pictures for `game`: its own pictures (never logo.json, a hero or a logo alone), then
    "Logo on art" when it has both a hero and a logo, then the printed label."""
    from .library import PICTURE_KINDS
    out = [c for c in game.choices if c[0] in PICTURE_KINDS]
    if other_shape(game):      # a picture of the whole cart can't be another cart: only the cover in its window
        covers = {p: without_photo(game, p) for k, p in out if k == "cart"}
        out = [c if c[0] != "cart" else covers[c[1]] for c in out if c[0] != "cart" or covers[c[1]][0] == "cover"]
    real = real_choice(game)
    if real is not None:       # the real cart / disc picture for this very shape: first (2026-12-07)
        out.insert(0, real)
    hero = next((p for k, p in game.choices if k == "hero"), None)
    if hero is not None and any(k == "logoart" for k, _ in game.choices):
        out.append(("compose", hero))
    return out + [("text", None)]


def label_rect(media: str, w: int, h: int) -> pygame.Rect:
    t = template(media)
    fx, fy, fw, fh = t[1] if t else MEDIA.get(media, MEDIA["port"])[1]
    return label_box(fx, fy, fw, fh, w, h)


THUMBS = 24                         # label pictures held at the cart's size
UP_AGAIN = 0.4                      # s between two presses of Up on the Shell colour page's top row; less = it is held down
SOURCE_PIXELS = 4_000_000           # decoded covers held for the shape grid: so many pixels in all, at least one picture


class Studio:
    def __init__(self, app, game):
        self.app, self.game = app, game
        self.shelf_only = False   # opened from START > This game > "... cart shape": the grid sets the whole shelf
        self.deal_colours = False # Shuffle: "Colours too"
        self.deal_bars = True     # Shuffle, with the bottom bar Off: "Bottom bars too"
        self._up_at = 0.0         # when Up was last pressed on the Shell colour page's top row
        self._bar = None          # the Bottom bar page (cart_bar.py), once it was opened
        self.ask_sel = 0          # the row chosen on the "Every Steam game as ...?" / "Shuffle ...?" page
        self.row = None           # the Shell colour page's Whole shelf row: the button chosen there, None = on the chips (shelf_colours.py)
        self.row_ask = None       # ... its "Them too?" question: what it asks about
        self.pick = None          # the shell colour picked with A, (name, value, finish or None): what the Whole shelf row offers
        self.rng = random.Random()
        self.theme = app.theme
        self.kind = anim.kind_of(game.system.media)
        self.page = "list"
        self.sel = 0
        self.grid = 0
        self.printer = 0
        self.peel = None          # (start, old choice, new choice) while a label goes on
        self.paint = None         # the new shell colour rising (motion.Paint)
        self.thumbs: dict = {}    # choice -> label picture (printer)
        self.version = 0          # bumps when the cart changes (redraw caches)
        self.reset_at = 0.0       # when Reset or Undo was pressed last
        self.undo = None          # this game's entry before Reset (its tile is Undo then), until something else of its style changes
        self._find_style()
        self._sources: dict = {}                                      # (file, its time, its size) -> the decoded picture (source)
        self.small = None                                             # the Label page's small pictures, made on a thread (label_thumbs.py)
        self.search = None                                            # more labels being looked for (label_search.py), while the Label page is open
        self.lite = motion.build(app.cfg) == "lite"                   # the handheld: its own shape grid (_draw_shapes)
        self._kept = {game.system.media}                              # a shape picked before is offered as long as the editor is open
        self._find_shape()

    def _find_style(self) -> None:
        """Every page stands on what the game has now."""
        game = self.game
        self._find_label()
        self.untry()
        colour = self.kept_colour()
        self.grid = next((i for i, (_, v) in enumerate(SHELL_COLOURS) if v == colour), 0)
        self.group = 0            # the Shell colour page's: 0 = any colour, 1 = its console's (cart_console.py)
        self._find_group(colour)
        on = self.shell_items()[self.grid]
        self.pick = on if self.is_kept(on) else ("Its colour", colour, self.finish())      # (one from the menu's sliders has no chip)
        hue = label_hue(self.theme, game)
        self.hue_sel = next((i for i, (_, h) in enumerate(LABEL_HUES) if h == hue), 0)

    def kept_colour(self) -> str:
        """The shell colour this cart has now (saved, not one only tried), as the chips name it: its own, the shuffle's, else its
        shelf's."""
        from . import cart_console, cart_shuffle
        own = self._own()
        colour = own.get("colour", "default")
        if colour != "default":
            return colour
        if cart_console.dealt(own):                                      # Shuffle's: opens on it
            return cart_console.dealt(own)[0]
        if cart_shuffle.of(self.theme, self.game) is not None:           # all systems shuffled: the same
            return shells.resolve(self.theme, self.game, saved=True)[0]
        got = (self.theme.cart_systems or {}).get(self.game.system.id, {}).get("colour", "original")
        return "original" if got == "default" else got

    def is_kept(self, item) -> bool:
        """This chip (name, value, finish or None) is the colour the cart has now."""
        return item[1] == self.kept_colour() and (item[2] is None or item[1] == "console"
                                                       or item[2] == shells.resolve(self.theme, self.game, saved=True)[1])

    def _find_label(self) -> None:
        """The Label page's pictures and the one in use, for the shape the game has now."""
        self.choices = label_choices(self.game)
        current = label_choice(self.theme, self.game)
        self.printer = next((i for i, c in enumerate(self.choices) if c == current), len(self.choices) - 1)

    def shape_choices(self) -> list:
        """The grid's (media, name)."""
        from . import shapes
        return shapes.choices_for(self.game.system, "lite" if self.lite else "", self._kept)

    def source(self, path):
        """A picture file as it is, only to be read: the shapes' tiles show the same one or two (decoding it was two thirds of each tile's time)."""
        try:
            st = Path(path).stat()
        except OSError:
            return pygame.image.load(str(path))
        key = (str(path), st.st_mtime_ns, st.st_size)
        if key not in self._sources:
            self._sources[key] = pygame.image.load(str(path))
            while len(self._sources) > 1 and sum(s.get_width() * s.get_height() for s in self._sources.values()) > SOURCE_PIXELS:
                self._sources.pop(next(iter(self._sources)))
        return self._sources[key]

    def _find_shape(self) -> None:
        media = [m for m, _ in self.shape_choices()]
        self.shape_sel = media.index(self.game.system.media) if self.game.system.media in media else 0

    def _move_shape(self, a: str) -> bool:
        """A step on the handheld's grid: left / right one shape and round the ends, up / down a row and round, L / R a page."""
        n, at = len(self.shape_choices()), self.shape_sel
        rows = -(-n // LITE_COLS)
        if a in ("left", "right"):
            to = (at + (1 if a == "right" else -1)) % n
        elif a in ("up", "down"):
            row, col = divmod(at, LITE_COLS)
            to = min(n - 1, (row + (1 if a == "down" else -1)) % rows * LITE_COLS + col)
        else:
            row, col = divmod(at, LITE_COLS)
            to = min(n - 1, max(0, min(rows - 1, row + (LITE_ROWS if a == "r" else -LITE_ROWS))) * LITE_COLS + col)
        moved, self.shape_sel = to != at, to
        return moved

    def _find_group(self, colour) -> None:
        """Opens on the group that has the colour in use: the console's if it is one of its presets in its finish."""
        items = self.console_items()
        if not items or colour in ("default", "original"):
            return
        i = next((k for k, (_, v, f) in enumerate(items) if v == colour and (f is None or f == self.finish())), None)
        if i is not None:
            self.group, self.grid = 1, i

    def console_items(self) -> list:
        """The Shell colour page's second group, [] = none for this cart."""
        from . import cart_console
        return cart_console.items(self.theme, self.game.system) if cart_console.offered(self.theme, self.game.system) else []

    def shell_items(self) -> list:
        """[(name, colour value, finish or None)] of the group shown."""
        if self.group:
            items = self.console_items()
            if items:
                return items
            self.group, self.grid = 0, 0
        return [(n, v, None) for n, v in SHELL_COLOURS]

    def shell_name(self) -> str:
        items = self.shell_items()
        return items[min(self.grid, len(items) - 1)][0]

    def switch_group(self) -> None:
        if not self.console_items():
            return
        self.try_colour(None)
        self.group = 1 - self.group
        self.grid = next((i for i, item in enumerate(self.shell_items()) if self.is_kept(item)), 0)
        self.app.sounds.play("change")

    # -- what's stored --------------------------------------------------------

    def _own(self) -> dict:
        return (self.theme.cart_games or {}).get(self.game.key, {})

    def _set(self, **values) -> None:
        th = self.theme
        self.untry()
        if not values or any(k in STYLE for k in values):                 # (no values: the shelf's shape or a shuffle)
            self.undo = None
        if "colour" in values or "finish" in values:
            from . import cart_shuffle
            cart_shuffle.picked(th, self.game.key)
        if th.cart_games is None:
            th.cart_games = {}
        own = dict(th.cart_games.get(self.game.key, {}))
        if "colour" in values:
            own.pop("shuffled_colour", None)          # picked now: its own (shelf_colours.SHUFFLED)
        for k, v in values.items():
            if v is None:
                own.pop(k, None)
            else:
                own[k] = v
        if own:
            th.cart_games[self.game.key] = own
        else:
            th.cart_games.pop(self.game.key, None)
        self._saved()

    def _saved(self) -> None:
        self.theme.save()
        self.app.renderer.art.forget(self.game.key)
        self.app.renderer._warmed.clear()
        self.version += 1

    # -- Reset (owner, 2026-11-24): at once, and the tile is Undo as long as the editor is open -------------------------

    def _takes(self) -> tuple:
        """What Reset takes off: not a colour that doesn't show (the shuffle of all systems went over it and keeps it for "Back to before")."""
        from . import cart_shuffle
        hidden = self.game.key in cart_shuffle.over(self.theme) and cart_shuffle.of(self.theme, self.game) is not None
        return tuple(k for k in STYLE if not (hidden and k in COLOURS))

    def styled(self) -> bool:
        """This game's look isn't its system's default ("Default" picked is none)."""
        def plain(entry):
            return {k: v for k, v in entry.items() if v not in (None, False, "default")}
        own = self._own()
        return plain(own) != plain(self._default(own))

    def _pins(self) -> dict:
        """What this game needs of its own to look as its system draws it while its shelf has another colour, finish or
        shape (owner 2026-12-21: Reset = "the default style ... its system shape ... and default color of that system")."""
        from . import shapes
        th, key = self.theme, self.game.key
        games, systems = th.cart_games, th.cart_systems
        try:
            th.cart_games = {k: v for k, v in (games or {}).items() if k != key}
            shelf = shells.resolve(th, self.game), shapes.auto_shape(th, self.game)
            th.cart_systems = {}
            bare = shells.resolve(th, self.game), shapes.auto_shape(th, self.game)
        finally:
            th.cart_games, th.cart_systems = games, systems
        pins = {}
        if shelf[1] != bare[1]:
            pins["shape"] = bare[1]
        if shelf[0] != bare[0]:
            pins["colour"], pins["finish"] = "original", "solid"
        return pins

    def _default(self, was: dict) -> dict:
        """Its entry after Reset: what Reset doesn't take, plus the pins to its system's own look."""
        takes = self._takes()
        return {**{k: v for k, v in was.items() if k not in takes}, **{k: v for k, v in self._pins().items() if k in takes}}

    def reset(self) -> None:
        """Its label, colours, finish and shape as its system draws them, also when its shelf has a colour or shape of its own
        (2026-12-21; a shuffle of this game goes too). Its bottom bar stays, and the shuffle of all systems (cart_shuffle)."""
        was = dict(self._own())
        self._style(self._default(was))
        self.undo = was

    def undo_reset(self) -> None:
        was, now = self.undo, self._own()
        if now == self._default(was):
            self._style(was)
        else:                                      # (its bottom bar was changed since)
            takes = self._takes()
            self._style({**{k: v for k, v in now.items() if k not in takes}, **{k: v for k, v in was.items() if k in takes}})
        self.undo = None

    def _style(self, own: dict) -> None:
        media, old = self.game.system.media, None
        if motion.on(self.app.cfg, "paint"):
            old = self.app.renderer.art._base(self.game)
        games = dict(self.theme.cart_games or {})
        games.pop(self.game.key, None)
        if own:
            games[self.game.key] = own
        self.theme.cart_games = games
        self.reset_at = time.monotonic()
        self._saved()
        self._shape_changed(False)
        self._find_style()
        self._find_shape()
        self.peel = None
        self.paint = motion.Paint(motion.PAINT, motion.now(), old=old) if old is not None and self.game.system.media == media else None
        opts = self.options()
        self.sel = opts.index("reset") if "reset" in opts else min(self.sel, len(opts) - 1)          # (another shape has other tiles)

    def options(self) -> list:
        from . import shapes
        self.kind = anim.kind_of(self.game.system.media)     # a shape can turn a cart into a disc
        if self.game.system.media == shapes.PLAIN:
            return ["shape", "reset"]        # a plain icon: no label, colour or bottom of its own
        opts = ["printer"]
        current = label_choice(self.theme, self.game)
        if current[0] == "text":
            opts.append("label_colour")
        if self.kind == "cart" and not self._photo(current):   # a photo has no shell to colour
            opts += ["shell", "finish"]
        if self.may_change():
            opts.append("shape")
        tile = self.bar_tile()               # next to the shape (owner, 2026-11-22)
        return opts + ([tile] if tile else []) + ["reset"]

    def show(self, option: str) -> None:
        """The cursor on that tile, if it has it (a photo, a disc or a plain icon has no shell)."""
        opts = self.options()
        if option in opts:
            self.sel = opts.index(option)

    def may_change(self) -> bool:
        """Ports, Steam ...: this game may have any shape, and any console's bottom."""
        from . import shapes
        return shapes.flexible(shapes.base_of(self.game.system).id)

    def bar_tile(self) -> str:
        """The tile of this game's bottom bar (owner, 2026-11-24): "bar" = its page (cart_bar.py), "bottom" = only whose it is (that bar takes no
        colour), "" = none (the bar is off in Look, or never shows under this game; a program's plain icon has none)."""
        from . import console_colours, shapes
        if self.theme.bar_mode == "off" or self.game.system.media == shapes.PLAIN:
            return ""
        if self.theme.bar_mode == "carts" and self.kind not in ("cart", "disc") and not (
                self.app.game is self.game and self.app.renderer.bar_visible(self.app)):
            return ""                        # a Deck on a shelf of Decks
        if console_colours.drawn_body(shapes.bottom_of(self.theme, self.game)) is not None:
            return "bar"
        return "bottom" if self.may_change() else ""

    def bar(self):
        """The Bottom bar page of the console whose bar the game has now (cart_bar.Page)."""
        from . import cart_bar, shapes
        sid = shapes.bottom_of(self.theme, self.game)
        if self._bar is None or self._bar.sid != sid:
            was, self._bar = self._bar, cart_bar.Page(self, sid)
            if was is not None:                       # another console was chosen on it
                self._bar.focus = was.focus
        return self._bar

    def own_bottom(self) -> str:
        return self._own().get("bottom", "")

    @property
    def pc(self) -> bool:
        """The PC build: the Bottom page lists its consoles too."""
        from .menus import pc_build
        return pc_build(self.app)

    def bottom_sel(self) -> int:
        from . import shapes
        own = self._own().get("bottom", "")
        ids = [sid for sid, _ in shapes.bottom_choices(self.pc)]
        return ids.index(own) if own in ids else 0

    def set_bottom(self, sid: str) -> None:
        """This game's bottom bar: "" = Match shape (its shape's console), else that console's. Stored in
        cart_games with the shape."""
        self._set(bottom=sid or None)

    @property
    def on_home_shelf(self) -> bool:
        """The Editor was opened on the game's own shelf (Steam ...), not on All Games, Favorites, Recently Played, a
        folder or Search: only there the whole shelf's shape can be set (owner, 2026-11-22)."""
        from . import shapes
        app = self.app
        return app.mode == "shelf" and app.shelf.id == shapes.base_of(self.game.system).id

    def shelf_games(self) -> tuple:
        """(this shelf's games that follow its shape or were only shuffled, its games with a shape picked for them);
        never the hidden ones."""
        from . import shapes
        base = shapes.base_of(self.game.system)
        hidden = set(self.app.state.hidden)
        games = [g for g in self.app.library.get(base.id, []) if g.key not in hidden]
        own = [g for g in games if shapes.stored(self.theme, g.key, base.id)[0] and not self._shuffled(g)]
        return [g for g in games if g not in own], own

    def _shuffled(self, g) -> bool:
        """Its shape came from Shuffle, not from a pick (cart_games[key]["shuffled"])."""
        return bool(((self.theme.cart_games or {}).get(g.key) or {}).get("shuffled"))

    def can_shuffle(self) -> bool:
        """X on the shape grid (owner, 2026-11-23: "an option to randomize all cart shapes"): on the shelf's own page
        only; not on the handheld until its speed test has passed (the same switch as the real-life sizes)."""
        from .app import real_sizes_on
        return self.on_home_shelf and real_sizes_on(self.app.cfg)

    def shuffle_choices(self) -> list:
        """The rows of the "Shuffle the shapes of every Steam game?" page: (what, words)."""
        follow, own = self.shelf_games()
        again = " again" if any(self._shuffled(g) for g in follow) else ""
        rows = [("colours", f"Colours too: {'On' if self.deal_colours else 'Off'}")]
        if self.theme.bar_mode == "off":           # (owner, 2026-11-25: else the bars of the new shapes show already)
            rows.append(("bars", f"Bottom bars too: {'On' if self.deal_bars else 'Off'}"))
        rows.append(("all", f"Shuffle all {len(follow) + len(own)}{again}"))
        if own and follow:
            rows.append(("follow", f"Only the {len(follow)} that follow{'s' if len(follow) == 1 else ''} the shelf"))
        return rows + [("cancel", "Cancel")]

    def open_shuffle(self) -> None:
        """Its page, on "Shuffle all"."""
        self.page, self.deal_bars = "shuffle", True
        self.ask_sel = next(i for i, (what, _) in enumerate(self.shuffle_choices()) if what == "all")

    def bars_on(self) -> bool:
        """Shuffle with "Bottom bars too": the bar is Off until now: Cart shelves, each console's own colour. What it was is kept (bars_back)."""
        th = self.theme
        if th.bar_mode != "off" or not self.deal_bars:
            return False
        th.shuffle_bar = {"mode": th.bar_mode, "style": th.bar_style}
        th.bar_mode, th.bar_style = "carts", "system"
        th.save()
        self.app.renderer.reset_theme()
        return True

    def bars_back(self) -> None:
        """No game has a shuffled shape any more: the bar as it was before, unless it was changed meanwhile."""
        th = self.theme
        if not th.shuffle_bar or any(isinstance(e, dict) and e.get("shuffled") for e in (th.cart_games or {}).values()):
            return
        was, th.shuffle_bar = th.shuffle_bar, {}
        if isinstance(was, dict) and (th.bar_mode, th.bar_style) == ("carts", "system") and was.get("mode") == "off" and isinstance(was.get("style"), str):
            th.bar_mode, th.bar_style = was["mode"], was["style"]
            self.app.renderer.reset_theme()
        th.save()

    def shuffle_shelf(self, change_own: bool) -> int:
        """Every game of the shelf gets a shape of its own, dealt so that neighbours differ in A-Z order, and keeps it
        (theme.json) until the next shuffle or one shape for the shelf. `change_own`: the picked ones too."""
        from . import shapes, sorting
        base = shapes.base_of(self.game.system)
        follow, own = self.shelf_games()
        az = sorting.sort_games(follow + own, "az")
        fixed = {} if change_own else {g.key: shapes.stored(self.theme, g.key, base.id)[0] for g in own}
        dealt = shapes.deal([g.key for g in az], fixed, [m for m, _ in shapes.choices("lite" if self.lite else "")], self.rng)   # (never the plain icon)
        games = dict(self.theme.cart_games or {})
        from . import cart_console
        colours = cart_console.deal([(g.key, shapes.shape_console(dealt[g.key]) if dealt[g.key] not in cart_console.NONE else None)
                                     for g in az if g.key in dealt], self.rng) if self.deal_colours else {}
        for key, media in dealt.items():
            entry = {**games.get(key, {}), "shape": media, "shuffled": True}
            entry.pop(cart_console.DEALT, None)
            if key in colours:
                entry[cart_console.DEALT] = colours[key]
            games[key] = entry
        self.theme.cart_games = games
        self._set()                                # saves the theme once
        self._shape_changed(True)
        return len(dealt)

    def shelf_choices(self) -> list:
        """The rows of the "Every Steam game as ...?" page: (what, words). Owner, 2026-11-22: ask every time."""
        follow, own = self.shelf_games()
        rows = [("all", f"Change all {len(follow) + len(own)}")]
        if own and follow:
            rows.append(("follow", f"Only the {len(follow)} that follow{'s' if len(follow) == 1 else ''} the shelf"))
        return rows + [("cancel", "Cancel")]

    def set_shape(self, media: str) -> None:
        """Cart shape of this game (A on the grid); a game that matches its shelf stores nothing of its own."""
        from . import shapes
        auto = shapes.auto_shape(self.theme, self.game)   # its shelf's, or its real picture's (2026-12-07: the Deck then is a pick)
        self._set(shape=None if media == auto else media, shuffled=None, dealt=None)     # a pick, not a shuffle, from now on
        self._shape_changed(False)

    def set_shelf_shape(self, media: str, change_own: bool) -> None:
        """Cart shape of the whole shelf: cart_systems[id]["shape"] (none = the Deck). `change_own`: its games with a
        shape picked for them follow it too (owner, 2026-11-22: no undo); else they keep theirs. Shuffled ones always
        follow it."""
        from . import shapes
        base = shapes.base_of(self.game.system)
        th = self.theme
        follow, own = self.shelf_games()
        change = [g for g in follow if self._shuffled(g)] + (own if change_own else [])
        systems = dict(th.cart_systems or {})
        entry = dict(systems.pop(base.id, {}))
        entry.pop("shape", None)
        if media != base.media:
            entry["shape"] = media
        if entry:
            systems[base.id] = entry
        th.cart_systems = systems
        games = dict(th.cart_games or {})
        for g in change:
            rest = {k: v for k, v in games.pop(g.key, {}).items() if k not in ("shape", "shuffled", "dealt")}
            if rest:
                games[g.key] = rest
        th.cart_games = games
        self._set()                                # saves the theme once
        self._shape_changed(True)

    def _shape_changed(self, everything: bool) -> None:
        self.bars_back()
        self.app.apply_shapes(everything=everything)
        self.kind = anim.kind_of(self.game.system.media)
        self.thumbs.clear()                       # labels are made at the shape's label size
        self.__dict__.pop("_photo_ok", None)
        self._find_label()                        # (2026-12-07: a real cart photo for the new shape is offered at once)
        self.version += 1

    def _photo(self, choice) -> bool:
        cache = self.__dict__.setdefault("_photo_ok", {})
        if choice not in cache:
            cache[choice] = is_photo_cart(self.game, choice)
        return cache[choice]

    def finish(self) -> str:
        from .shells import resolve
        return resolve(self.theme, self.game)[1]

    @property
    def busy(self) -> bool:
        return self.peel is not None and time.monotonic() - self.peel[0] < PEEL

    # -- buttons ---------------------------------------------------------------

    def action(self, a: str) -> None:
        snd = self.app.sounds.play
        if self.busy:
            return
        if self.page == "list":
            opts = self.options()
            self.sel = min(self.sel, len(opts) - 1)
            # 2 x 2 tiles (owner's choice 2026-11-21): left / right one tile, up / down one row
            step = {"left": -1, "right": 1, "up": -TILE_COLS, "down": TILE_COLS}.get(a)
            if step is not None:
                nxt = self.sel + step
                if a in ("left", "right"):
                    nxt %= len(opts)
                if 0 <= nxt < len(opts) and nxt != self.sel:
                    self.sel = nxt
                    snd("move")
            elif a == "a":
                if opts[self.sel] == "finish":
                    self._cycle_finish(1)
                    snd("change")
                elif opts[self.sel] == "reset":
                    if self.undo is not None:
                        self.undo_reset()
                        snd("select")
                    elif self.styled():
                        self.reset()
                        snd("select")
                else:
                    self.page = opts[self.sel]
                    self._bar = None
                    self.row = self.row_ask = None            # (the Shell colour page opens on its chips)
                    snd("select")
            elif a in ("b", "y", "start"):
                to_page = a == "b" and getattr(self.app, "studio_back", None) is not None
                if not to_page:                             # (behind a page nothing flies home)
                    studio_move.closing(self.app, self)
                self.app.close_studio(back=to_page)
                snd("back")
        elif self.page == "printer":
            if a in ("up", "down"):
                self.printer = (self.printer + (1 if a == "down" else -1)) % len(self.choices)
                snd("move")
            elif a == "a":
                old = label_choice(self.theme, self.game)
                new = self.choices[self.printer]
                if self.search is not None and self.search.press(new, old):
                    snd("select")
                elif new != old:
                    # a picture pick belongs to this shape (art.pick_applies); printed / "Logo on art" fit any shape
                    shaped = new[0] not in ("text", "compose")
                    self._set(label="text" if new[0] == "text" else str(new[1]),
                              label_shape=self.game.system.media if shaped else None)
                    if not (self._photo(old) or self._photo(new)):   # a photo has no sticker to peel
                        self.peel, self.paint = (time.monotonic(), old, new), None
                    snd("select")
            elif a == "b":
                self.page = "list"
                snd("back")
        elif self.page == "shape":
            n = len(self.shape_choices())
            if self.lite and a in ("left", "right", "up", "down", "l", "r"):
                if self._move_shape(a):
                    snd("move")
                return
            step = {"left": -1, "right": 1, "up": -SHAPE_COLS, "down": SHAPE_COLS}.get(a)
            if step:
                nxt = self.shape_sel + step
                if 0 <= nxt < n:
                    self.shape_sel = nxt
                    snd("move")
            elif (a == "y" or (a == "a" and self.shelf_only)) and self.on_home_shelf:
                self.page, self.ask_sel = "shelf_shape", 0      # asks first (owner, 2026-11-22)
                snd("select")
            elif a == "x" and self.can_shuffle():
                self.open_shuffle()
                self.deal_colours = False                         # off each time (owner, 2026-11-23)
                snd("select")
            elif a == "a":
                self.set_shape(self.shape_choices()[self.shape_sel][0])
                snd("select")
            elif a == "b":
                if self.shelf_only:
                    self.app.close_studio()
                self.page = "list"
                snd("back")
        elif self.page in ("shelf_shape", "shuffle"):
            from . import shapes
            rows = self.shelf_choices() if self.page == "shelf_shape" else self.shuffle_choices()
            if a in ("up", "down"):
                self.ask_sel = (self.ask_sel + (1 if a == "down" else -1)) % len(rows)
                snd("move")
            elif self.page == "shuffle" and rows[self.ask_sel][0] == "colours" and a in ("a", "left", "right"):
                self.deal_colours = not self.deal_colours
                snd("toggle")
            elif self.page == "shuffle" and rows[self.ask_sel][0] == "bars" and a in ("a", "left", "right"):
                self.deal_bars = not self.deal_bars
                snd("toggle")
            elif a == "a" and self.page == "shuffle" and rows[self.ask_sel][0] != "cancel":
                n = self.shuffle_shelf(rows[self.ask_sel][0] == "all")
                bars = n > 0 and self.bars_on()
                note = (f"{n} {shapes.base_of(self.game.system).name} game{'s' if n != 1 else ''} shuffled"
                        + (", bottom bars on (Look > Theme)" if bars else ""))
                from . import shuffle_prep       # the dealt shells made now, behind "Shuffling..." (owner's pick A, 2026-12-02)
                shelf = getattr(self.app, "shelf", None)
                shuffle_prep.prepare(self.app, list(shelf.games) if shelf is not None else [], note, 4 if bars else 2.2)
                self._find_shape()
                self.page = "shape"
                snd("select")
            elif a == "a" and rows[self.ask_sel][0] != "cancel":
                media, name = self.shape_choices()[self.shape_sel]
                follow, own = self.shelf_games()
                what = rows[self.ask_sel][0]
                self.set_shelf_shape(media, change_own=what == "all")
                n = len(follow) + (len(own) if what == "all" else 0)
                self.app.notify(f"{n} {shapes.base_of(self.game.system).name} game{'s' if n != 1 else ''}: {name}")
                self.page = "shape"
                snd("select")
            elif a in ("a", "b"):
                self.page = "shape"
                snd("back")
        elif self.page == "bottom":
            from . import shapes
            opts = shapes.bottom_choices(self.pc)
            if a in ("up", "down"):
                self.bottom_i = (getattr(self, "bottom_i", self.bottom_sel()) + (1 if a == "down" else -1)) % len(opts)
                snd("move")
            elif a == "a":
                self.set_bottom(opts[getattr(self, "bottom_i", self.bottom_sel())][0])
                snd("select")
            elif a == "b":
                self.page = "bar" if self._bar is not None and self.bar_tile() == "bar" else "list"      # it was opened from there
                self.__dict__.pop("bottom_i", None)
                snd("back")
        elif self.page in ("bar", "bar_custom"):
            self.bar().action(a)
        elif self.page in ("shell", "label_colour"):
            cur = self.grid if self.page == "shell" else self.hue_sel
            from . import shelf_colours
            if self.page == "shell" and (self.row is not None or self.row_ask is not None) and shelf_colours.here(self):
                shelf_colours.action(self, a)                 # the Whole shelf row has its own keys
                return
            if (a == "down" and self.page == "shell" and cur + COLS >= len(self.shell_items()) and shelf_colours.here(self)
                    and not getattr(self.app.pointer, "wheeling", False)):
                self.to_row(min(cur % COLS, len(shelf_colours.choices(self)) - 1))   # Down from the last chip row: the row
                snd("move")
                return
            if a in ("l", "r") and self.page == "shell":
                self.switch_group()
                return
            if a == "x" and self.page == "shell":
                from . import cart_shuffle
                self.try_colour(None)
                cart_shuffle.from_editor(self)
                return
            step = {"left": -1, "right": 1, "up": -COLS, "down": COLS}.get(a)
            # a TV's remote has no L / R (owner, 2026-11-24); not from a mouse's wheel
            if a == "up" and cur < COLS and self.page == "shell" and self.console_items() and not getattr(self.app.pointer, "wheeling", False):
                now = time.monotonic()
                if now - self._up_at > UP_AGAIN:                                                # (Up held down: once)
                    self.switch_group()
                self._up_at = now
            elif step and self.page == "shell":
                self.move_colour(cur + step)
            elif step:
                self.pick_colour(cur + step)
            elif a == "a" and self.page == "shell" and not self.is_kept(self.shell_items()[self.grid]):
                self.pick_colour(self.grid)
            elif a == "a" and self.page == "shell" and shelf_colours.here(self):      # picked already: on to the whole shelf
                self.pick = self.shell_items()[self.grid]
                self.to_row(0)
                snd("move")
            elif a in ("b", "a"):
                self.try_colour(None)                          # (one only looked at is not kept)
                self.page = "list"
                snd("back")

    def to_row(self, button: int) -> None:
        """Onto the Whole shelf row, which offers the picked colour: the cart shows that one again."""
        self.try_colour(None)
        self.row = button

    def move_colour(self, nxt: int) -> None:
        """The pad on another shell colour: the cart shows it, nothing is saved until A (owner 2026-12-24: the way down to the Whole
        shelf row picked every colour it passed)."""
        items = self.shell_items()
        if self.busy or not 0 <= nxt < len(items):
            return
        self.grid, self.row, self.row_ask = nxt, None, None
        self.try_colour(items[nxt])
        self.app.sounds.play("move")

    def _colour_values(self, item) -> dict:
        """What picking this chip stores: a preset in its own plastic; Match my console and Auto without a finish."""
        _, value, finish = item
        return {"colour": value, "finish": finish} if finish is not None or self.group else {"colour": value}

    def try_colour(self, item) -> None:
        """The cart shows this chip's colour without keeping it; None (or the one it has): its own again."""
        if item is not None and self.is_kept(item):
            item = None
        if item is None and self.game.key not in shells.TRIED:
            return

        def change() -> None:
            self.untry()
            if item is not None:
                own = {k: v for k, v in self._own().items() if k not in (*COLOURS, "dealt", "shuffled_colour")}
                if "finish" in self._own():
                    own["finish"] = self._own()["finish"]
                own.update(self._colour_values(item))
                shells.TRIED[self.game.key] = {k: v for k, v in own.items() if v is not None}
            self.app.renderer.art.forget(self.game.key)
            self.version += 1
        self._painted(change)

    def untry(self) -> None:
        shells.TRIED.clear()

    def pick_colour(self, nxt: int) -> None:
        """The shell / label colour at this place of the page's grid is picked and saved (A on it, a finger's tap; on the Label
        colour page each step)."""
        items = self.shell_items() if self.page == "shell" else LABEL_HUES
        if self.busy or not 0 <= nxt < len(items):
            return
        if self.page == "shell":
            self.grid, self.row, self.row_ask = nxt, None, None
            self.pick = items[nxt]
            self._repaint(**self._colour_values(items[nxt]))
        else:
            self.hue_sel = nxt
            self._set(label_hue=items[nxt][1])
        self.app.sounds.play("select" if self.page == "shell" else "move")

    def _cycle_finish(self, d: int) -> None:
        cur = self.finish()
        i = FINISH_ORDER.index(cur) if cur in FINISH_ORDER else 0
        self._repaint(finish=FINISH_ORDER[(i + d) % len(FINISH_ORDER)])

    def _repaint(self, **values) -> None:
        """A new shell colour or finish: saved at once."""
        self._painted(lambda: self._set(**values))

    def _painted(self, change) -> None:
        """The cart's new paint rises over it as it shows now (motion.py, #13)."""
        old = None
        if motion.on(self.app.cfg, "paint"):
            p = self.paint
            shown = p.shown if p is not None and p.running(motion.now()) else None
            old = shown or self.app.renderer.art._base(self.game)
        change()
        self.paint = motion.Paint(motion.PAINT, motion.now(), old=old) if old is not None else None

    # -- pictures ----------------------------------------------------------------

    def label_picture(self, choice) -> pygame.Surface:
        """A choice's label at the cart's label size (cached)."""
        surf = self.thumbs.get((choice, self.hue_sel))
        if surf is None:
            while len(self.thumbs) >= THUMBS:                    # (the search can bring hundreds; the column keeps its own small ones)
                self.thumbs.pop(next(iter(self.thumbs)))
            surf = self.thumbs[(choice, self.hue_sel)] = self.make_label(choice)
        return surf

    def make_label(self, choice) -> pygame.Surface:
        """... made, on any thread."""
        kind, path = choice
        media = self.game.system.media
        lw, lh = label_size(media)
        if self._photo(choice):          # show the whole cart in the printer
            return whole_photo(path, *media_size(media, base_h(media)))
        if kind == "more":
            from .poster_pick import _plus
            surf = pygame.Surface((lw, lh), pygame.SRCALPHA)
            plus = _plus(min(lw, lh))
            surf.blit(plus, plus.get_rect(center=(lw // 2, lh // 2)))
            return surf
        if kind == "text":
            maker = disc_label if media in RINGS or media in WINDOWS else generated_label
            return maker(self.game.title, self.game.system.short, lw, lh, label_hue(self.theme, self.game))
        cart_label = fit_spec(self.game, kind, path, media)
        if kind == "cart":
            t = template(media)
            cart_label = t[1] if t else MEDIA.get(media, MEDIA["port"])[1]
        return image_label(path, lw, lh, self.game.system.id, cart_label) or \
            generated_label(self.game.title, self.game.system.short, lw, lh)

    def cart_with(self, choice, bare: bool = False) -> pygame.Surface:
        """The cart at full size with this label (or with an empty label recess)."""
        media = self.game.system.media
        shell = self.app.renderer.art._shell(self.game, None)
        if bare:
            lw, lh = label_size(media)
            empty = pygame.Surface((lw, lh), pygame.SRCALPHA)
            empty.fill((26, 26, 30, 255))
            pygame.draw.rect(empty, (12, 12, 14, 255), empty.get_rect(), 3)
            return render_media(media, empty, "", self.game.system.short, shell=shell)
        return render_media(media, self.label_picture(choice), self.game.title, self.game.system.short,
                            shell=shell, label_hue_=label_hue(self.theme, self.game))


# -- drawing ------------------------------------------------------------------------

_mat_cache: dict = {}


def mat(w: int, h: int, panel: bool = False, style: str = "walnut") -> pygame.Surface:
    """The studio's backdrop, made once: CartShelf's code-drawn desk wood (scene.backdrop; owner
    2026-11-21: replaced the AI workbench picture; `style` = Interface > Backdrop), darkened a little
    so the list stays readable, with the Cart Editor's dark panel on the right (owner's choice
    2026-11-21, option A). A plain green mat is the fallback."""
    from . import scene
    key = (w, h, panel, scene.look())                  # `style`: the old Backdrop setting, ignored (owner 2026-11-26)
    surf = _mat_cache.get(key)
    if surf is None:
        try:
            surf = scene.editor_backdrop(w, h).copy()
            surf = surf.convert() if pygame.display.get_surface() else surf
            surf.fill((150, 140, 136), special_flags=pygame.BLEND_RGB_MULT)
            if panel:
                shade = pygame.Surface((w, h), pygame.SRCALPHA)
                shade.fill(PANEL, (P(PANEL_X) + w - P(720), 0, P(720) - P(PANEL_X), h))
                surf.blit(shade, (0, 0))
            _mat_cache[key] = surf
            return surf
        except (pygame.error, OSError, ValueError):
            surf = None
    if surf is None:
        surf = pygame.Surface((w, h))
        surf.fill(MAT)
        for k in range(0, w, P(24)):
            pygame.draw.line(surf, (44, 92, 74) if k % P(120) else (58, 112, 90), (k, 0), (k, h))
        for k in range(0, h, P(24)):
            pygame.draw.line(surf, (44, 92, 74) if k % P(120) else (58, 112, 90), (0, k), (w, k))
        shade = pygame.Surface((w, h), pygame.SRCALPHA)
        for i in range(12):   # a soft darker edge
            pygame.draw.rect(shade, (0, 0, 0, 10), (P(i * 6), P(i * 6), w - P(i * 12), h - P(i * 12)), P(6))
        surf.blit(shade, (0, 0))
        _mat_cache[key] = surf
    return surf


def draw(r, c, app, st: Studio, cart: bool = True) -> None:
    if getattr(app, "build", "") == "android":
        from .android import cart_touch
        if cart_touch.wanted(app, st):           # under a finger
            cart_touch.draw(r, c, app, st, cart)
            return
    w, h = r.w, r.h
    c.blit(mat(w, h, panel=True, style=getattr(app.cfg, "backdrop", "walnut")), (0, 0))
    game = st.game
    media = game.system.media
    now = time.monotonic()

    if cart:
        _draw_cart(r, c, st, media, now)
    _header(c, game.title)
    page = st.page
    if page == "list":
        _draw_list(r, c, st)
    elif page == "printer":
        _draw_printer(r, c, st)
    elif page == "shape":
        _draw_shapes(r, c, st)
    elif page == "shelf_shape":
        _draw_shelf_shape(r, c, st)
    elif page == "shuffle":
        _draw_shuffle(r, c, st)
    elif page == "bottom":
        _draw_bottoms(r, c, st)
    elif page in ("bar", "bar_custom"):
        from . import cart_bar
        cart_bar.draw(r, c, app, st, P(PANEL_X) + _off(c), P(720 - PANEL_X))
        return
    else:
        _draw_grid(r, c, st)

    opts = st.options()
    chosen = opts[min(st.sel, len(opts) - 1)]
    if page == "shape":
        from . import shapes
        every = f"All {shapes.base_of(game.system).short}"
        ml.hints(c, [("B", "Back")] + ([("A", every)] if st.shelf_only else
                                      [("A", "Use it")] + ([("Y", every)] if st.on_home_shelf else []))
                 + ([("X", "Shuffle")] if st.can_shuffle() and not _on_tv() else []))
        return
    if page in ("shelf_shape", "shuffle"):
        ml.hints(c, [("B", "Back"), ("A", "OK")])
        return
    if page == "shell" and (st.row is not None or st.row_ask is not None):
        from . import shelf_colours
        ml.hints(c, shelf_colours.hints(st))
        return
    if page == "shell":
        from . import shelf_colours
        kept = st.is_kept(st.shell_items()[min(st.grid, len(st.shell_items()) - 1)])
        done = ("A", "Pick") if not kept else ("A", "Whole shelf") if shelf_colours.here(st) else ("A", "Done")
    else:
        done = ("A", "Done")
    second = {"list": ("A", "Change" if chosen == "finish" else "Open"),
              "printer": ("A", "Load more" if st.choices[min(st.printer, len(st.choices) - 1)][0] == "more" else "Print"),
              "bottom": ("A", "Use it")}.get(page, done)
    if page == "list" and chosen == "reset":
        second = None if dimmed(st, chosen) else ("A", tile_name(st, chosen))
    from . import cart_shuffle
    ml.hints(c, [("B", "Back")] + ([second] if second else []) + ([("X", "Shuffle all systems")] if page == "shell" and cart_shuffle.ON[0] and not _on_tv() else []))


def _draw_cart(r, c, st: Studio, media: str, now: float) -> None:
    cart = cart_picture(r, st, media, now)
    c.blit(cart, (P(CART_X) + _off(c) // 2 - cart.get_width() // 2, P(CART_Y) - cart.get_height() // 2))


def cart_picture(r, st: Studio, media: str, now: float, grow: float = 1.0) -> pygame.Surface:
    """The cart as it lies on the workbench now (`grow`: larger, under a finger)."""
    game = st.game
    # the cart, tilted on the workbench (redrawn only when it changes)
    key = (game.key, st.version, st.hue_sel, grow)
    peel_p = None
    if st.peel is not None:
        peel_p = (now - st.peel[0]) / PEEL
        if peel_p >= 1:
            st.peel = None
            peel_p = None
    painted = _paint_frame(st, r.art._base(game)) if st.paint is not None else None
    if painted is not None:
        cart = _tilt(painted, media, grow)
    elif peel_p is None:
        cart = r._studio_cart.get(key)
        if cart is None:
            r._studio_cart = {key: _tilt(r.art._base(game), media, grow)}
            cart = r._studio_cart[key]
    else:
        cart = _tilt(_peel_frame(st, peel_p), media, grow)
    return cart


def _tilt(surf: pygame.Surface, media: str, grow: float = 1.0) -> pygame.Surface:
    return pygame.transform.rotozoom(surf, 7, tilt_scale(surf, media) * grow)


def tilt_scale(surf: pygame.Surface, media: str) -> float:
    target_h = P(210) if media not in ("disc", "cd") else P(250)
    k = target_h / surf.get_height()
    if surf.get_width() * k > P(330):
        k = P(330) / surf.get_width()
    return k


def _paint_frame(st: Studio, new: pygame.Surface):
    """The cart with its new paint risen part of the way, a thin bright edge on top of it; None = done. Only what the
    paint changes is different (the edge too), so the label stays as it is."""
    m = st.paint
    t = motion.now()
    if m.new is None and m.old.get_size() == new.get_size():
        m.new, m.edge = new, _paint_edge(m.old, new)
    if m.edge is None or not m.running(t):
        st.paint = None
        return None
    W, H = new.get_size()
    y = H - int(round(H * anim.ease_in_out(m.part(t))))
    below = pygame.Rect(0, y, W, H - y)
    frame = m.old.copy()
    frame.fill((0, 0, 0, 0), below)
    frame.blit(m.new, below, below)
    if 0 < y < H:
        line = pygame.Rect(0, y, W, max(2, H // 90))
        frame.blit(m.edge, line, line)
    m.shown = frame
    return frame


def _paint_edge(old: pygame.Surface, new: pygame.Surface):
    """`new`, brighter, only where it differs from `old`; None when nothing does."""
    differs = pygame.mask.from_threshold(new, (0, 0, 0, 0), (6, 6, 6, 255), old)      # the same within 6
    differs.invert()
    if not differs.count():
        return None
    bright = new.copy()
    bright.fill((90, 90, 90, 0), special_flags=pygame.BLEND_RGBA_ADD)
    return differs.to_surface(setsurface=bright, unsetcolor=(0, 0, 0, 0))


def _peel_frame(st: Studio, p: float) -> pygame.Surface:
    """The cart mid-peel: the old label comes off left to right, then the new one goes on
    with its backing paper peeling away just ahead of it."""
    _, old, new = st.peel
    media = st.game.system.media
    if not hasattr(st, "_peel_pics") or st._peel_pics[0] != (old, new):
        st._peel_pics = ((old, new), st.cart_with(old), st.cart_with(None, bare=True), st.cart_with(new))
    _, old_cart, bare, new_cart = st._peel_pics
    W, H = old_cart.get_size()
    rect = label_rect(media, W, H)
    frame = bare.copy()
    curl = (250, 248, 240)
    if p < 0.45:                          # the old label peels off, left to right
        x = rect.x + int(rect.w * anim.ease_in_out(p / 0.45))
        frame = old_cart.copy()
        frame.blit(bare, (rect.x, rect.y), pygame.Rect(rect.x, rect.y, x - rect.x, rect.h))
        if 0 < x - rect.x < rect.w:
            pygame.draw.rect(frame, curl, (x - P(6), rect.y - P(2), P(10), rect.h + P(4)), border_radius=P(4))
    elif p >= 0.6:                        # the new label goes on, its backing peeling away
        q = min(1.0, (p - 0.6) / 0.6)
        x = rect.x + int(rect.w * anim.ease_in_out(q))
        frame.blit(new_cart, (rect.x, rect.y), pygame.Rect(rect.x, rect.y, x - rect.x, rect.h))
        if x < rect.right:                # the backing still covers the rest
            backing = pygame.Surface((rect.right - x, rect.h))
            backing.fill((236, 232, 222))
            mark = text(P(11), "CARTSHELF", (205, 198, 186), printed=True)
            for yy in range(P(4), rect.h, P(16)):
                for xx in range(-((yy // P(16)) % 2) * P(30), backing.get_width(), P(72)):
                    backing.blit(mark, (xx, yy))
            frame.blit(backing, (x, rect.y))
            pygame.draw.rect(frame, curl, (x - P(3), rect.y - P(2), P(8), rect.h + P(4)), border_radius=P(4))
    return frame


NAMES = {"printer": "Label", "label_colour": "Label colour", "shell": "Shell colour", "finish": "Finish",
         "shape": "Cart shape", "bottom": "Bottom", "bar": "Bottom bar", "reset": "Reset"}
ICONS = {"printer": "art", "label_colour": "interface", "shell": "colour", "finish": "favorite", "shape": "game",
         "bottom": "display", "bar": "display", "reset": "rescan"}
HELP = {"printer": "Pick the picture printed on this cart's label.",
        "label_colour": "The colour of the printed label.",
        "shell": "Paint the cart. A picks a colour.",
        "finish": "Matte, glossy, clear, glitter or metallic plastic. A changes it.",
        "shape": "Any cart or disc for this game, or for its whole shelf.",
        "bottom": "The bottom bar under this game: its shape's console, or any other.",
        "bar": "The colour of the bar under this game, and of every game with that bar.",
        "reset": "Its label, colours, finish and shape as its system draws them. The bottom bar stays."}
SHAPE_COLS, SHAPE_W, SHAPE_H, SHAPE_GAP = 4, 66, 64, 6
# the handheld's shape grid (owner's B, 2026-11-23: four columns were "too tiny to see"): big, the chosen one's name on top, a bar for what follows
LITE_COLS, LITE_ROWS, LITE_W, LITE_H, LITE_GAP, LITE_NAME = 2, 3, 128, 78, 12, 14


def _program(game) -> bool:
    from . import shapes
    return game is not None and shapes.base_of(game.system).media == shapes.PLAIN


def help_for(st: "Studio", option: str) -> str:
    if option == "shape" and not st.on_home_shelf:      # a mixed shelf: only this game's shape can be set
        return f"Any cart or disc for this {'program' if _program(st.game) else 'game'}."
    return HELP.get(option, "")


def _header(c, title: str) -> None:
    from . import scale
    mark = ml._keep(("editor-logo", scale.S), lambda: logo.draw(0.26))
    px = P(PANEL_X) + _off(c)
    c.blit(mark, (px + P(14), P(14)))
    t = text(P(22), "Cart Editor", ml.CREAM)
    c.blit(t, (px + P(110), P(30) - t.get_height() // 2))
    sub = text(P(15), ellipsize(title, font(P(15)), P(720 - PANEL_X - 124)), ml.GREY)
    c.blit(sub, (px + P(110), P(54) - sub.get_height() // 2))


def _centre(c, words, size, colour, y) -> None:
    """`size` and `y` in real pixels (callers convert with P)."""
    t = text(size, words, colour)
    c.blit(t, (P(PANEL_MID) + _off(c) - t.get_width() // 2, y - t.get_height() // 2))


def _sub(st: Studio, o: str) -> str:
    """What a tile is set to, under its name."""
    if o == "printer":
        cur = label_choice(st.theme, st.game)
        i = next((k for k, ch in enumerate(st.choices) if ch == cur), len(st.choices) - 1)
        return f"{KIND_NAMES.get(st.choices[i][0], '')} {i + 1} / {len(st.choices)}"
    if o == "label_colour":
        return LABEL_HUES[st.hue_sel][0]
    if o == "shell":
        return st.shell_name()
    if o == "finish":
        return dict(shells.FINISHES).get(st.finish(), "Matte")
    if o == "shape":
        from . import shapes
        return dict(shapes.choices_for(st.game.system)).get(st.game.system.media, st.game.system.media)
    if o == "reset":
        return "My style back" if st.undo is not None else "Back to default" if st.styled() else "Already default"
    if o == "bar":
        from . import console_colours as cc, shapes
        name = cc.name_of(st.theme, shapes.bottom_of(st.theme, st.game))
        return {cc.DRAWN: "As drawn", cc.CUSTOM: "Custom"}.get(name, name)
    return ""


def tile_name(st: Studio, o: str) -> str:
    return "Undo" if o == "reset" and st.undo is not None else NAMES[o]


def dimmed(st: Studio, o: str) -> bool:
    """Reset with nothing to reset."""
    return o == "reset" and st.undo is None and not st.styled()


def _tile(o: str, i: int, chosen: bool, sub: str, name: str, dim: bool = False, low: bool = False) -> pygame.Surface:
    from . import scale

    def make():
        tw, th = P(TILE_W), P(LOW_H if low else TILE_H)
        s = pygame.Surface((tw, th), pygame.SRCALPHA)
        full = chosen and not dim
        pygame.draw.rect(s, ml.CREAM if full else ml.TILE, s.get_rect(), border_radius=P(14))
        if chosen and dim:
            pygame.draw.rect(s, ml.GREY, s.get_rect(), P(2), border_radius=P(14))
        ink, under = DIM_TEXT if dim else ml.INK if full else ml.CREAM, DIM_TEXT if dim else (90, 92, 100) if full else ml.GREY
        ic = ml.icon(ICONS[o], DIM_ICON if dim else ml.colour(i))
        if low:                                            # seven tiles: the icon beside the words
            x = P(42)
            ic = pygame.transform.smoothscale(ic, (round(ic.get_width() * P(LOW_ICON) / ic.get_height()), P(LOW_ICON)))
            s.blit(ic, ic.get_rect(center=(P(23), th // 2)))
            for words, size, y in ((name, 14, -P(9)), (sub, 12, P(9))):
                t = font(P(size)).render(ellipsize(words, font(P(size)), tw - x - P(5)), True, ink if size == 14 else under)
                s.blit(t, t.get_rect(midleft=(x, th // 2 + y)))
            return fast(s)
        s.blit(ic, ((tw - ic.get_width()) // 2, P(12)))
        t = font(P(16)).render(name, True, ink)
        s.blit(t, ((tw - t.get_width()) // 2, P(70) - t.get_height() // 2))
        u = font(P(13)).render(ellipsize(sub, font(P(13)), tw - P(12)), True, under)
        s.blit(u, ((tw - u.get_width()) // 2, P(90) - u.get_height() // 2))
        return fast(s)
    return ml._keep(("editor-tile", o, i, chosen, sub, name, dim, low, scale.S), make)


def _draw_list(r, c, st: Studio) -> None:
    opts = st.options()
    st.sel = min(st.sel, len(opts) - 1)
    rows = (len(opts) + TILE_COLS - 1) // TILE_COLS
    low = rows > 3                                          # a shape-changing game with a printed label: seven
    high = P(LOW_H if low else TILE_H)
    for i, o in enumerate(opts):
        x = P(PANEL_X) + _off(c) + P(16) + (i % TILE_COLS) * (P(TILE_W) + P(10))
        y = P(84) + (i // TILE_COLS) * (high + P(12))
        c.blit(_tile(o, i, i == st.sel, _sub(st, o), tile_name(st, o), dimmed(st, o), low), (x, y))
        pointer.hit((x, y, P(TILE_W), high), "pick", (i, st.sel, TILE_COLS))   # mouse / touch
    lines = help_lines(st, opts[st.sel])                    # on the bench, over the keys (owner's pick 3, 2026-11-24): under three rows is no room
    for j, ln in enumerate(lines):
        t = text(P(15), ln, HELP_INK)
        c.blit(t, (P(CART_X) + _off(c) // 2 - t.get_width() // 2, P(HELP_Y) - (len(lines) - 1 - j) * P(18) - t.get_height() // 2))


def help_lines(st: "Studio", option: str) -> list:
    return ml.wrap(help_for(st, option), font(P(15)), P(HELP_W))


def shape_picture(r, st: Studio, media: str, height: int) -> pygame.Surface:
    """This game drawn as `media`, its label fitted to that shape's label area (the Cart shape grid)."""
    from . import shapes
    game = st.game
    base = shapes.base_of(game.system)
    if media == shapes.PLAIN:
        got = plain_source(st.game, st.game.label)
        bare = plain_picture(got, *media_size(media, height or 260)) if got else None
        if bare is not None:
            return bare
    lw, lh = label_size(media)
    own = (st.theme.cart_games or {}).get(game.key) or {}
    real = real_choice(game, media)             # its real cart / disc picture for this shape: as the shelf will show it
    picked = bool(own.get("label")) and pick_applies(own, game, media)
    if real is not None and (own.get("label") == str(real[1]) if picked else CART_PHOTOS["on"]):
        kind, path = real
        if kind == "cart":
            whole = whole_photo(path, *media_size(media, height or base_h(media)))
            if whole is not None:
                return whole
            t = template(media)                 # a backdrop: its label cut onto our cart (art.ArtCache._base)
            label = image_label(path, lw, lh, base.id, t[1] if t else MEDIA.get(media, MEDIA["port"])[1], load=st.source)
        else:                                   # a disc: printed on our disc
            label = image_label(path, lw, lh, base.id, fit_spec(game, kind, path, media), load=st.source)
        if label is not None:
            return render_media(media, label, game.title, base.short, height)
    kind, path = label_choice(st.theme, game)
    if own.get("label") and not pick_applies(own, game, media):     # picked for another shape: as the shelf shows it
        kind, path = label_choice(SimpleNamespace(cart_games={}), game)
    if kind != "text" and not (own.get("label") and pick_applies(own, game, media)):
        kind, path = shapes.best_choice(game, media) or (kind, path)   # as the shelf will show it
        kind, path = shape_pick(game, (kind, path), media)
    if kind == "cart":
        kind, path = without_photo(game)      # the tiles are drawn carts: its other picture, or its cover
    label = None
    if kind != "text" and path:      # fitted exactly as on the shelf (art.ArtCache._fit)
        label = image_label(path, lw, lh, base.id, None if kind == "cart" else fit_spec(game, kind, path, media), load=st.source)
    if label is None:
        maker = disc_label if media in RINGS or media in WINDOWS else generated_label
        label = maker(game.title, base.short, lw, lh, label_hue(st.theme, game))
    return render_media(media, label, game.title, base.short, height)


def _lite_shown(st: Studio) -> tuple:
    """The handheld's grid: (its first row on screen, how many rows there are)."""
    total = -(-len(st.shape_choices()) // LITE_COLS)
    return min(max(0, st.shape_sel // LITE_COLS - LITE_ROWS // 2), max(0, total - LITE_ROWS)), total


def ready_shapes(r, st: Studio) -> bool:
    """While nothing moves, one more picture of the handheld's shape grid (SP bench, 2026-11-24: the first look at it took 340 ms, a new row 145): the six
    it opens on while its tile is chosen, then the rows beside the ones on screen. False: nothing left to do."""
    if not st.lite or st.busy or st.paint is not None:
        return False
    opts = st.options()
    if st.page != "shape" and not (st.page == "list" and opts[min(st.sel, len(opts) - 1)] == "shape"):
        return False
    first, total = _lite_shown(st)
    rows = list(range(first, min(total, first + LITE_ROWS)))
    if st.page == "shape":
        rows += [k for k in (first + LITE_ROWS, first - 1) if 0 <= k < total]
    choices = st.shape_choices()
    for k in rows:
        for media, _ in choices[k * LITE_COLS:(k + 1) * LITE_COLS]:
            if not ml.kept(_thumb_key(st, media, *_lite_size())):
                _shape_thumb(r, st, media, *_lite_size())
                return True
    return False


def _lite_size() -> tuple:
    return P(LITE_W) - P(12), P(LITE_H) - P(12)


def _thumb_key(st: Studio, media: str, w: int, h: int) -> tuple:
    return ("shape-thumb", st.game.key, media, st.version, st.hue_sel, w, h)


def _shape_thumb(r, st: Studio, media: str, w: int, h: int) -> pygame.Surface:
    """The shape's picture for a tile, kept."""
    def make():
        pic = shape_picture(r, st, media, h)
        if pic.get_width() > w:
            pic = pygame.transform.smoothscale(pic, (w, max(1, int(pic.get_height() * w / pic.get_width()))))
        return fast(pic)
    return ml._keep(_thumb_key(st, media, w, h), make)


def _draw_shapes_lite(r, c, st: Studio) -> None:
    opts = st.shape_choices()
    now = st.game.system.media
    sw, sh, sg, row_h = P(LITE_W), P(LITE_H), P(LITE_GAP), P(LITE_H + LITE_NAME + 13)
    wide = LITE_COLS * sw + (LITE_COLS - 1) * sg
    x0 = P(PANEL_X) + _off(c) + (P(720 - PANEL_X) - wide - P(16)) // 2
    mid, top = P(PANEL_MID) + _off(c), P(112)
    media, name = opts[st.shape_sel]
    tag = text(P(13), "in use", ml.INK) if media == now else None
    extra = P(24) + tag.get_width() if tag is not None else 0
    head = text(P(22), ellipsize(name, font(P(22)), P(720 - PANEL_X - 24) - extra), ml.CREAM)
    x = mid - (head.get_width() + extra) // 2
    c.blit(head, (x, P(92) - head.get_height() // 2))
    if tag is not None:
        pill = pygame.Rect(x + head.get_width() + P(10), P(82), tag.get_width() + P(14), P(20))
        pygame.draw.rect(c, ml.colour(2), pill, border_radius=P(10))
        c.blit(tag, tag.get_rect(center=pill.center))
    first, total = _lite_shown(st)
    for i in range(first * LITE_COLS, min(len(opts), (first + LITE_ROWS) * LITE_COLS)):
        media, name = opts[i]
        row, col = divmod(i, LITE_COLS)
        x, y, chosen = x0 + col * (sw + sg), top + (row - first) * row_h, i == st.shape_sel
        pygame.draw.rect(c, ml.CREAM if chosen else ml.TILE, (x, y, sw, sh), border_radius=P(10))
        pointer.hit((x, y, sw, sh), "pick", (i, st.shape_sel, LITE_COLS))
        pic = _shape_thumb(r, st, media, *_lite_size())
        c.blit(pic, (x + (sw - pic.get_width()) // 2, y + (sh - pic.get_height()) // 2))
        t = text(P(LITE_NAME), ellipsize(name, font(P(LITE_NAME)), sw + sg - P(2)), ml.CREAM if chosen or media == now else ml.DIM)
        c.blit(t, (x + (sw - t.get_width()) // 2, y + sh + P(2)))
        if media == now:
            pygame.draw.line(c, ml.colour(2), (x + P(12), y + sh + P(LITE_NAME + 6)), (x + sw - P(12), y + sh + P(LITE_NAME + 6)), P(2))
    if total <= LITE_ROWS:
        return
    bar = pygame.Rect(x0 + wide + P(10), top, P(5), LITE_ROWS * row_h - P(6))
    pygame.draw.rect(c, ml.TILE, bar, border_radius=P(3))
    pygame.draw.rect(c, ml.CREAM, (bar.x, top + bar.h * first // total, bar.w, -(-bar.h * LITE_ROWS // total)), border_radius=P(3))
    more = len(opts) - (first + LITE_ROWS) * LITE_COLS
    if more > 0:
        y, t = top + LITE_ROWS * row_h, text(P(13), f"{more} more below", ml.GREY)
        c.blit(t, (mid - t.get_width() // 2 + P(8), y))
        x = mid - t.get_width() // 2 - P(4)
        pygame.draw.polygon(c, ml.GREY, [(x - P(6), y + P(5)), (x + P(6), y + P(5)), (x, y + P(12))])


def _draw_shapes(r, c, st: Studio) -> None:
    """Every shell and disc with this game's art; the chosen one in cream, the one in use underlined."""
    if st.lite:
        _draw_shapes_lite(r, c, st)
        return
    opts = st.shape_choices()
    sw, sh, sg = P(SHAPE_W), P(SHAPE_H), P(SHAPE_GAP)
    px = P(PANEL_X) + _off(c) + (P(720 - PANEL_X) - (SHAPE_COLS * sw + (SHAPE_COLS - 1) * sg)) // 2
    row_h = sh + P(18)
    rows_shown = max(1, (P(440) - P(84)) // row_h)
    first_row = max(0, st.shape_sel // SHAPE_COLS - rows_shown + 1)
    for i, (media, name) in enumerate(opts):
        row, col = divmod(i, SHAPE_COLS)
        if not first_row <= row < first_row + rows_shown:
            continue
        x, y = px + col * (sw + sg), P(84) + (row - first_row) * row_h
        chosen, used = i == st.shape_sel, media == st.game.system.media
        pygame.draw.rect(c, ml.CREAM if chosen else ml.TILE, (x, y, sw, sh), border_radius=P(8))
        pointer.hit((x, y, sw, sh), "pick", (i, st.shape_sel, SHAPE_COLS))
        pic = _shape_thumb(r, st, media, sw - P(8), sh - P(10))
        c.blit(pic, (x + (sw - pic.get_width()) // 2, y + (sh - pic.get_height()) // 2))
        t = text(P(11), ellipsize(name, font(P(11)), sw + sg - P(2)), ml.CREAM if chosen or used else ml.DIM)
        c.blit(t, (x + (sw - t.get_width()) // 2, y + sh + P(2)))
        if used:
            pygame.draw.line(c, ml.colour(2), (x + P(10), y + sh + P(15)), (x + sw - P(10), y + sh + P(15)), P(2))


def _draw_shelf_shape(r, c, st: Studio) -> None:
    """"Every Steam game as Game Boy Color?": the new shape, who changes, and the rows (Studio.shelf_choices)."""
    from . import shapes
    media, name = st.shape_choices()[st.shape_sel]
    follow, own = st.shelf_games()
    _centre(c, f"Every {shapes.base_of(st.game.system).name} game", P(16), ml.CREAM, P(92))
    _centre(c, f"as {name}?", P(16), ml.CREAM, P(114))

    def make():
        pic = shape_picture(r, st, media, P(90))
        if pic.get_width() > P(150):
            pic = pygame.transform.smoothscale(
                pic, (P(150), max(1, int(pic.get_height() * P(150) / pic.get_width()))))
        return fast(pic)
    pic = ml._keep(("shelf-shape", st.game.key, media, st.version, st.hue_sel, P(90)), make)
    c.blit(pic, (P(PANEL_MID) + _off(c) - pic.get_width() // 2, P(180) - pic.get_height() // 2))
    if own:
        _centre(c, f"{len(follow)} follow{'s' if len(follow) == 1 else ''} the shelf,", P(12), ml.DIM, P(244))
        _centre(c, f"{len(own)} with a shape of {'its' if len(own) == 1 else 'their'} own", P(12), ml.DIM, P(260))
    _draw_ask_rows(c, st, st.shelf_choices(), P(282))


def _draw_shuffle(r, c, st: Studio) -> None:
    """"Shuffle the shapes of every Steam game?": who changes, the rows (Studio.shuffle_choices), what it keeps."""
    from . import shapes
    follow, own = st.shelf_games()
    _centre(c, "Shuffle the shapes of every", P(16), ml.CREAM, P(100))
    _centre(c, f"{shapes.base_of(st.game.system).name} game?", P(16), ml.CREAM, P(122))
    if own:
        _centre(c, f"{len(follow)} follow{'s' if len(follow) == 1 else ''} the shelf,", P(12), ml.DIM, P(156))
        _centre(c, f"{len(own)} with a shape you picked", P(12), ml.DIM, P(172))
    rows = st.shuffle_choices()
    top = 204 if len(rows) < 5 else 190
    _draw_ask_rows(c, st, rows, P(top))
    for k, words in enumerate(("They keep their new shapes until you", "shuffle again. One shape for the whole",
                               "shelf (the grid) puts them back.")):
        _centre(c, words, P(12), ml.DIM, max(P(352), P(top + 42 * len(rows) + 14)) + k * P(18))


def _draw_ask_rows(c, st: Studio, rows: list, top: int) -> None:
    x, w, h = P(PANEL_X + 20) + _off(c), P(720 - PANEL_X - 40), P(34)
    for i, (_, words) in enumerate(rows):
        y, sel = top + i * P(42), i == st.ask_sel
        pygame.draw.rect(c, ml.CREAM if sel else ml.TILE, (x, y, w, h), border_radius=P(8))
        pointer.hit((x, y, w, h), "pick", (i, st.ask_sel, 1))
        _centre(c, words, P(14), ml.TILE if sel else ml.CREAM, y + h // 2)


def bottom_preview(theme, sid: str, width: int) -> pygame.Surface:
    """The middle of a console's bottom bar (its slot or drive), `width` px wide, for the Bottom page."""
    from . import bars
    layers = bars._console_layers(sid if sid in bars.CONSOLE_BARS else "bay_dark", None, P(720))
    front = layers["front"]
    part = front.subsurface(pygame.Rect(front.get_width() // 2 - P(150), 0, P(300), front.get_height())).copy()
    return pygame.transform.smoothscale(part, (width, max(1, int(part.get_height() * width / P(300)))))


def _draw_bottoms(r, c, st: Studio) -> None:
    """Match shape, then every console's bottom, in a column: name over a piece of its bar; the chosen one
    framed in cream, the one in use underlined."""
    from . import shapes
    opts = shapes.bottom_choices(st.pc)
    sel = getattr(st, "bottom_i", st.bottom_sel())
    used = st.bottom_sel()
    _centre(c, "Bottom", P(18), ml.CREAM, P(92))
    pw = P(720 - PANEL_X - 60)
    gap = int(P(58) * pw / P(300)) + P(30)
    for i, (sid, name) in enumerate(opts):
        y = P(196) + (i - sel) * gap
        if y < P(112) or y > P(400):
            continue
        shown = sid or shapes.shape_console(st.game.system.media) or "bay_dark"
        pic = ml._keep(("bottom-thumb", shown, pw), lambda shown=shown: fast(bottom_preview(st.theme, shown, pw)))
        x = P(PANEL_MID) + _off(c) - pw // 2
        if i == sel:
            pygame.draw.rect(c, ml.CREAM, (x - P(5), y - P(5), pw + P(10), pic.get_height() + P(26)), P(2),
                             border_radius=P(6))
        pygame.draw.rect(c, (12, 12, 16), (x, y, pw, pic.get_height()))   # behind the slot's opening
        pointer.hit((x, y, pw, pic.get_height() + P(18)), "pick", (i, sel, 1))
        c.blit(pic, (x, y))
        label = name if sid else f"Match shape ({dict(opts).get(shown, 'plain bay')})"
        t = text(P(13), ellipsize(label, font(P(13)), pw), ml.CREAM if i in (sel, used) else ml.DIM)
        c.blit(t, (P(PANEL_MID) + _off(c) - t.get_width() // 2, y + pic.get_height() + P(2)))
        if i == used and i != sel:
            pygame.draw.line(c, ml.colour(2), (x + P(30), y + pic.get_height() + P(18)),
                             (x + pw - P(30), y + pic.get_height() + P(18)), P(2))


def _draw_printer(r, c, st: Studio) -> None:
    """Every picture for the label, in a column; the chosen one framed in cream."""
    _centre(c, "Label", P(18), ml.CREAM, P(92))
    looking = st.search.words if st.search is not None else ""
    if looking:                                             # a turning ring beside it while more are looked for
        from .poster_pick import _dots
        words = text(P(12), looking, ml.GREY)
        x = P(720) + _off(c) - P(12) - words.get_width()
        c.blit(words, (x, P(92) - words.get_height() // 2))
        _dots(c, x - P(14), P(92), P(7))
    n = len(st.choices)

    def name_of(choice):
        return (st.search.names.get(choice[1]) if st.search is not None else None) or KIND_NAMES.get(choice[0], "")
    lw, lh = label_size(st.game.system.media)
    k = min(P(200) / lw, P(84) / lh)
    tw, th = int(lw * k), int(lh * k)
    gap = th + P(34)

    def key_of(i):     # the costly part (the picture loaded and scaled); dimmed or not is a cheap copy of it
        return ("editor-thumb", st.game.key, st.choices[i], st.hue_sel, tw, th)
    # one new thumbnail a frame, the chosen one (or the nearest) first; the rest wait a frame or two as plain cards (owner 2026-12-03,
    # SP: one frame building every visible one from its full-size picture took 19 s)
    shown = [i for i in range(n) if P(106) <= P(214) + (i - st.printer) * gap - th // 2 <= P(420) - th]
    from . import label_thumbs, poster_look
    new = None
    if poster_look.BACKGROUND:                              # (the app on a screen: on a thread, the frame only takes what is done)
        if st.small is None:
            st.small = label_thumbs.Thumbs(st)
        st.small.adopt(ml._cache)
        near = sorted(range(max(0, st.printer - label_thumbs.BESIDE), min(n, st.printer + label_thumbs.BESIDE + 1)), key=lambda i: abs(i - st.printer))
        st.small.want([(key_of(i), st.choices[i], tw, th) for i in near if not ml.kept(key_of(i))])
    else:
        new = next((i for i in sorted(shown, key=lambda i: abs(i - st.printer)) if not ml.kept(key_of(i))), None)
    for i in shown:
        y = P(214) + (i - st.printer) * gap - th // 2
        sel = i == st.printer
        if i != new and not ml.kept(key_of(i)):
            x = P(PANEL_MID) + _off(c) - tw // 2
            pygame.draw.rect(c, (40, 40, 46), (x, y, tw, th), border_radius=P(4))
            pointer.hit((x, y, tw, th + P(18)), "pick", (i, st.printer, 1))
            _centre(c, name_of(st.choices[i]), P(13), ml.DIM, y + th + P(14))
            continue

        def make(i=i):
            return label_thumbs.small(st.label_picture(st.choices[i]), tw, th)

        def dim(i=i):
            return label_thumbs.dimmed(ml._keep(key_of(i), make))
        pic = ml._keep(key_of(i), make) if sel else ml._keep(key_of(i) + ("dim",), dim)
        x = P(PANEL_MID) + _off(c) - pic.get_width() // 2
        if sel:
            pygame.draw.rect(c, ml.CREAM, (x - P(5), y - P(5), pic.get_width() + P(10), pic.get_height() + P(10)),
                             border_radius=P(6))
        c.blit(pic, (x, y))
        pointer.hit((x, y, pic.get_width(), pic.get_height() + P(18)), "pick", (i, st.printer, 1))
        _centre(c, name_of(st.choices[i]), P(13), ml.CREAM if sel else ml.DIM,
                y + pic.get_height() + P(14))


def _chip(c, x, y, rgb, value, chosen) -> None:
    """A rounded colour chip; a little colour wheel for "Match label", AUTO for the cart's own."""
    chip = P(CHIP)
    rect = pygame.Rect(x - chip, y - chip, 2 * chip, 2 * chip)
    if rgb:
        pygame.draw.rect(c, rgb, rect, border_radius=P(8))
    elif value == "label":
        from .art import hue_colour
        for k in range(12):
            a0 = k * math.pi / 6
            pygame.draw.polygon(c, hue_colour(k / 12, 0.7, 0.9),
                                [(x, y), (x + chip * math.cos(a0), y + chip * math.sin(a0)),
                                 (x + chip * math.cos(a0 + math.pi / 6), y + chip * math.sin(a0 + math.pi / 6))])
    else:
        pygame.draw.rect(c, (44, 46, 58), rect, border_radius=P(8))
        tag = text(P(10), "AUTO", ml.CREAM)
        c.blit(tag, (x - tag.get_width() // 2, y - tag.get_height() // 2))
    if value != "label" and max(rgb or (44, 46, 58)) < 100:       # (black on the dark panel: an edge, or it can't be seen)
        pygame.draw.rect(c, (112, 115, 130), rect, max(1, P(3) // 2), border_radius=P(8))
    if chosen:
        pygame.draw.rect(c, ml.CREAM, rect.inflate(P(10), P(10)), P(3), border_radius=P(12))


def _picked(c, x, y) -> None:
    """The colour the cart has: a small cream badge with a tick on the chip's corner, seen on any colour (the ring is only where you are)."""
    r = P(8)
    x, y = x + P(CHIP) - P(3), y - P(CHIP) + P(3)
    pygame.draw.circle(c, PANEL[:3], (x, y), r + P(2))
    pygame.draw.circle(c, ml.CREAM, (x, y), r)
    pygame.draw.lines(c, ml.INK, False, [(x - P(4), y), (x - P(1), y + P(3)), (x + P(4), y - P(3))], max(2, P(2)))


def _mark(c, x, y, value, rgb) -> None:
    """A clear preset's light, or the little console of Match my console."""
    chip = P(CHIP)
    if value == "console":
        light = rgb is not None and sum(rgb) > 380
        ink = ml.INK if light else ml.CREAM
        w, h = P(16), P(9)
        pygame.draw.rect(c, ink, (x - w // 2, y - h // 2, w, h), border_radius=P(3))
        pygame.draw.rect(c, rgb or (44, 46, 58), (x - P(4), y - P(3), P(8), P(6)), border_radius=P(1))
        return
    q = int(chip * 0.62)
    pygame.draw.line(c, (255, 255, 255), (x - q, y - q + P(6)), (x - q + P(6), y - q), max(1, P(2)))
    pygame.draw.line(c, (255, 255, 255), (x - q, y - q + P(11)), (x - q + P(11), y - q), max(1, P(2)))


def _draw_grid(r, c, st: Studio) -> None:
    shell = st.page == "shell"
    items = st.shell_items() if shell else LABEL_HUES
    cur = min(st.grid, len(items) - 1) if shell else st.hue_sel
    on_row = shell and (st.row is not None or st.row_ask is not None)     # (down there no chip has the ring, only the picked one its tick)
    if shell and st.console_items():
        from . import hint_keys
        names = ("Shell colours", "Console colours")
        lr = "Up" if hint_keys.DEVICE[0] == "remote" else f"{hint_keys.name('L')} / {hint_keys.name('R')}"
        t = f"{names[st.group]}  ({lr}: {names[1 - st.group]})"
        _centre(c, t, P(16), ml.CREAM, P(92))
        mid = P(PANEL_MID) + _off(c)
        pointer.hit((mid - P(120), P(76), P(240), P(32)), "press", st.switch_group)
    else:
        _centre(c, "Shell colour" if shell else "Label colour", P(18), ml.CREAM, P(92))
    from .art import hue_colour
    from .shells import parse_hex
    step = P(CHIP_STEP)
    x0 = P(PANEL_MID) + _off(c) - (COLS - 1) * step // 2
    y0 = P(130)
    ticks = []
    for i, (name, value, *finish) in enumerate(items):
        x, y = x0 + (i % COLS) * step, y0 + (i // COLS) * step
        if shell and value == "console":
            from . import cart_console
            got = cart_console.matched(st.theme, st.game.system)
            rgb, value = (got[0] if got else None), "console"
        elif shell:
            rgb = parse_hex(value) if value and value.startswith("#") else None
        else:
            rgb = hue_colour(value, 0.6, 0.8) if value is not None else None
        _chip(c, x, y, rgb, value, i == cur and not on_row)
        if shell and (finish == ["clear"] or value == "console"):
            _mark(c, x, y, value, rgb)
        if shell and st.is_kept(items[i]):
            ticks.append((x, y))
        pointer.hit((x - P(CHIP), y - P(CHIP), 2 * P(CHIP), 2 * P(CHIP)), "pick", (i, cur, COLS))
    rows = (len(items) + COLS - 1) // COLS
    for at in ticks[:1]:
        _picked(c, *at)
    _centre(c, st.pick[0] if on_row and st.pick else items[cur][0], P(17), ml.CREAM, y0 + rows * step - P(6))
    from . import shelf_colours
    if shell and shelf_colours.here(st):
        shelf_colours.draw(c, st, y0 + rows * step + P(6))
