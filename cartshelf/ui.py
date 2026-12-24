"""Draws one frame: wallpaper, wooden shelf, the media on it, and overlays.

Project B (scale.py, 2026-11-22): the layout numbers are the handheld's units (720 x 480); on-screen sizes and
positions go through P() (whole pixels) / pxf() (floats), so the PC can draw the same look at 1280 x 720. At
S == 1 they return the number unchanged. box_height / console_height return real pixels."""
from __future__ import annotations

import glob
import logging
import math
import threading
import time
from functools import cached_property

import pygame

from .art import (SHELF_SCALE, ArtCache, ellipsize, fast, font, later, media_size, mix, real_scale, set_cart_dirs, shade,
                  text, vgrad)
from . import safe_fs
from .config import PROJECT_ROOT, zoom_factor
from .consoles import base_h as base_console_h, ConsoleCache
from .shelf_fx import draw_media
from . import add_system, bin_drop, empty_shelf, frame_times, motion, pointer, scale, slot_door, studio_move, time_chip, wake
from .scale import Pen, px as P, pxf
from . import file_names, gpu_layers, hint_keys, ra_progress  # (here, not in the function: it runs for every cart every frame; SP frame profile 2026-11-28)
from .anim import ease_in_cubic, ease_out_cubic, kind_of, span
from .bars import top_h as bar_top_h
from .bars import (BAY_STYLES, CONSOLE_BARS, OLD_STYLES, ZOOM, bar_height, bar_layers, bowl_width, draw_bar_back,  # (here, not in the
                   draw_bar_front, fitted_width, slot_for)    # functions: they run several times a frame; SP render, 2026-12-06)
from . import desk_look, wall_scene   # (slot_show stays in its functions: PC only, never loaded on other builds)
from .shapes import bottom_of
from .profiles import NORMAL_LAYOUT
from .state import played_text

log = logging.getLogger(__name__)

FLOOR = 336          # where the media stand on the shelf
MAX_H, MAX_W = 224, 300
CONSOLE_H, CONSOLE_W = 210, 340
NEIGHBOUR = 0.62     # size of unselected media
HINT_LIFT = 22       # and this much more when the hints sit above the bar (owner 2026-11-22)
TEXT_LIFT = 18       # how far the title and game count move up while the bottom bar shows
WIDE_16_9 = 852      # canvas width (handheld units) of 16:9; canvases wider than this + 16 (Android phones) stretch
                     # the glow. The margin keeps 16:9 exact: the PC's 1280 px is 853 units after rounding
# desk stickers behind a menu page: their colours x this, before the menu's veil (owner, 2026-11-22: darker)
MENU_STICKER_DIM = (105, 105, 105, 255)
HOME_HINTS = (("A", "Open"), ("SELECT", "Hold: Random"), ("L", "Search"), ("R", "Sort"), ("START", "Menu"))     # (Random: owner, 2026-11-25)
HOME_COLOUR_HINTS = HOME_HINTS[:1] + (("Y", "Colours"),) + HOME_HINTS[1:]      # on a console that has some (owner, 2026-11-23)
TOAST_CARD, TOAST_OVER, TOAST_EDGE = (18, 19, 26, 235), (52, 55, 70, 255), (120, 124, 142, 255)     # a message's card; over a menu page
TOAST_HINTS = 330    # the hints' room at the left of their line (handheld units): a wider message sits a line higher
# owner 2026-11-22: "can the button prompts ... include the cart/badge studio?" (Y = Cart Editor)
# owner's tidy-up 4A (2026-11-22): short words, every important control
SHELF_HINTS = (("A", "Play"), ("B", "Back"), ("Y", "Edit"), ("SELECT", "Fav (hold: Random)"), ("L", "Search"),
               ("R", "Sort (hold: Show)"), ("START", "Menu"))   # items 5a + 10: hold R1 = shelf filters (owner)
# owner's pick "B" (2026-11-23): the shorter words, where the row would reach the clock or the battery
SHORT_HINTS = {"Fav (hold: Random)": "Fav / Random", "Sort (hold: Show)": "Sort / Show"}
SEARCH_HINTS = (("A", "Play"), ("B", "Back"), ("Y", "Edit"), ("SELECT", "Fav"),
                ("L / R", "Search again"))


def _program(app, game) -> bool:
    from .menus import program
    return program(app, game)


def console_height(aspect: float) -> float:
    return pxf(min(CONSOLE_H, CONSOLE_W / aspect))


def _since_boot() -> float:
    """Seconds by a clock that keeps counting while the handheld sleeps (CLOCK_BOOTTIME on Linux), else time.monotonic().
    time.monotonic() stops during a suspend: SP 1 (2026-12-20) slept 16 h at 41 % and woke still showing 41 % for up to 30 s
    while Knulli's LED was already red (0 %). By this clock a sleep counts, so the first frame after a wake reads it again."""
    if hasattr(time, "CLOCK_BOOTTIME"):
        try:
            return time.clock_gettime(time.CLOCK_BOOTTIME)
        except OSError:
            pass
    return time.monotonic()


def _battery() -> tuple:
    """(level 0-100 or None, charging) from the battery driver."""
    for path in glob.glob("/sys/class/power_supply/*/capacity"):
        try:
            with open(path) as f:
                level = max(0, min(100, int(f.read().strip())))
        except (OSError, ValueError):
            continue
        try:
            with open(path[:-len("capacity")] + "status") as f:
                charging = f.read().strip() in ("Charging", "Full")
        except OSError:
            charging = False
        return level, charging
    return None, False


def star(surf, centre, r, colour):
    cx, cy = centre
    pts = []
    for i in range(10):
        rad = r if i % 2 == 0 else r * 0.45
        ang = -math.pi / 2 + i * math.pi / 5
        pts.append((cx + rad * math.cos(ang), cy + rad * math.sin(ang)))
    if isinstance(surf, gpu_layers.Layers):
        gpu_layers.sketch(surf, (int(cx - r) - 1, int(cy - r) - 1, int(2 * r) + 3, int(2 * r) + 3),
                          lambda s, dx, dy: pygame.draw.polygon(s, colour, [(x + dx, y + dy) for x, y in pts]))
        return
    pygame.draw.polygon(surf, colour, pts)


def box_height(media: str, zoom: float = 1.0, real: bool = False) -> float:
    """The selected game's height on the shelf; `zoom` = Games size (config.ZOOMS); `real`: on a shelf of mixed shapes
    drawn at real-life sizes (Shelf.real, owner's pick 2026-11-23: a DS card smaller than a disc)."""
    w, _ = media_size(media, MAX_H)
    # art.SHELF_SCALE: a shape drawn smaller, true to life (PC: the GameCube mini-disc); 1.0 for the rest
    part = real_scale(media) if real else SHELF_SCALE.get(media, 1.0)
    return pxf((MAX_H if w <= MAX_W else MAX_H * MAX_W / w) * zoom * part)


def menus_main(app):
    """The START menu with its values read (Renderer.warm_menu_steps)."""
    from . import menus
    return menus.main_menu(app).load()



def _wall_now(app) -> list:
    """What's on the wall: while a poster's game, style or picture is chosen, the Desk Editor's placements as they are now (posters
    put up earlier in that edit are saved only when it closes: else they'd vanish behind the picker, SP 6 t6)."""
    pick = getattr(app, "poster_pick", None)
    if pick is not None and getattr(pick, "editor", None) is not None:
        return pick.editor.placements
    return getattr(app, "desk", None) or []

class Renderer:
    def __init__(self, cfg, theme=None):
        from . import art as art_module
        from .theme import Theme
        self.cfg = cfg
        self.theme = theme or Theme()
        from . import scene as scene_module
        scene_module.follow(self.theme)          # the start-up / loading / Cart Editor backdrop shows this scene
        self.w, self.h = cfg.width, cfg.height
        set_cart_dirs(self.cart_dirs())
        art_module.REST[0] = lambda media: box_height(media, zoom_factor(self.cfg.games_zoom))
        self.art = ArtCache(theme=self.theme, cache_dir=cfg.data_dir / "cache" / "labels")
        # the two sizes a cart rests at on a shelf (shelf_fx.draw_media): selected, or a dimmed
        # neighbour; moving carts are drawn from them (ArtCache.get, 2026-11-21)
        self.art.rest_size = lambda media, dim, real=False: (
            box_height(media, zoom_factor(self.cfg.games_zoom), real) * (NEIGHBOUR if dim else 1.0))
        self.consoles = self.make_consoles()
        self._bg: dict = {}
        self._walls: dict = {}          # the background with its wall items on it, kept (_wall)
        self.wall_dy = 0         # the house wall's floor this much lower (real px): the upright phone's low shelf (compact_look sets it)
        self._wall_dy_made = 0   # ...the one the cached backgrounds were made for
        self._wallpapers = None   # names in the wallpapers folder, read once
        self._battery = (0.0, (None, False))
        self._bar_cache: dict = {}
        self._lift = 0
        self._looked = None      # (shelf, cart, games) look_ahead last asked for
        self.prefetch_ms = 0.0   # time spent getting carts ready this frame (perf.log)
        self._backdrop = None    # the screen behind an open menu, already dimmed
        self._backdrop_kept = None   # (background, what else made it, picture): the dimmed backdrop kept between menu openings
        self._panels: dict = {}
        self._panel_in_backdrop = None   # where the panel already is in _backdrop
        self._warmed: set = set()        # shelves drawn off-screen already (warm_shelf)
        self._scratch = None
        self._fits: dict = {}
        self._spaced: dict = {}          # shelf names in spaced capitals
        self._caps_cache: dict = {}      # menu text in spaced capitals
        self._studio_cart: dict = {}     # the studio's tilted cart
        self._level_glide = None         # (kind, from, to, start time): the level card's glide to its newest value
        self._level_parts: dict = {}     # the level card's fixed parts, and the last whole card (_level_card)

    # -- cached pieces ------------------------------------------------------

    def make_consoles(self):
        """The Systems page's pictures: the owner's own (if chosen; a system without one keeps
        CartShelf's), else CartShelf's code-drawn console icons (assets/consoles_drawn; owner 2026-11-21:
        they replaced the AI badges; 2026-11-22: one "CartShelf" set for every build, no _public folder),
        else a console drawn in code."""
        dirs = self.console_dirs()
        from .consoles import ICON_OF
        drawn, aliases, programs = dirs[-1:], dict(ICON_OF), None       # ICON_OF (shared icons, stand-ins): on every build
        from .profiles import PROFILES
        prof = PROFILES.get(getattr(self.cfg, "profile", "") or "")
        pc = prof is not None and prof.build == "pc"
        if pc:
            # the store launchers' own icons, read from the user's install at start-up (pc/icons.py, never
            # shipped); without one, our Deck-style drawing
            from .pc.custom import page_picture as programs      # the user's own programs there: their icons
            from .pc.icons import folder
            drawn = [folder(self.cfg.data_dir)] + drawn
            aliases.update({"steam": "ports", "epic": "ports", "minecraft": "ports", "riot": "ports"})
        from . import folder_look            # custom folders (folders.py): drawn in code, in their colour
        data_dir = self.cfg.data_dir
        cache = ConsoleCache([], dirs[:-1], drawn=drawn, aliases=aliases,
                             special=lambda sid: folder_look.picture(data_dir, sid, base_console_h())
                             or (programs is not None and programs(data_dir, sid, base_console_h()))
                             or (add_system.picture(sid, base_console_h()) if not pc else None))
        cache.colour = self._console_colour
        return cache

    def _console_colour(self, sid: str, pic: pygame.Surface) -> pygame.Surface:
        """CartShelf's drawn console in the colour the user chose for it (console_colours.py), else as it is."""
        if not getattr(self.theme, "console_systems", None):
            return pic
        from . import console_colours
        if not console_colours.follows(self.theme, sid):
            return pic
        rgb, finish = console_colours.chosen(self.theme, sid)
        return self.console_store.get(sid, pic, rgb, finish, lambda: console_colours.recolour(pic, sid, rgb, finish))

    @cached_property
    def console_store(self):
        from .console_store import Store          # the recoloured ones, kept on disk
        return Store(self.cfg.data_dir / "cache" / "consoles")

    def cart_dirs(self) -> list:
        """Where the blank cart pictures come from, first match wins (Interface > Cart pictures): the user's own photos in
        <data_dir>/carts with "Your own pictures" (stored "skraper", the default; owner, 2026-11-28: "there is already a skraper
        setting just name it your own pics"), then the built-in carts; "CartShelf" = the built-in carts only. A game's Skraper
        photo of its real cart still wins over both (art.CART_PHOTOS)."""
        from .config import PROJECT_ROOT
        own = [self.cfg.data_dir / "carts"] if self.cfg.cart_art != "cartshelf" else []
        return own + [PROJECT_ROOT / "assets" / "carts"]

    def console_dirs(self) -> list:
        """Where the Systems page's pictures come from, first match wins (Interface > Console
        pictures): <data_dir>/consoles when "own" is chosen, then the drawn console icons."""
        from .config import PROJECT_ROOT
        own = [self.cfg.data_dir / "consoles"] if self.cfg.console_art == "own" else []
        return own + [PROJECT_ROOT / "assets" / "consoles_drawn"]   # every build (owner 2026-11-22: "CartShelf" only)

    def reset_theme(self) -> None:
        """Redraw the background, shelf and bar after a theme change."""
        from . import scene as scene_module
        scene_module.follow(self.theme)
        self._warmed.clear()
        self._bg.clear()
        self._backdrop_kept = None       # (made from the old background: let both go)
        self._bar_cache = {}

    BG_MB = 45

    def _backdrop_made(self, app):
        """What the menu's backdrop is made of besides its background picture (the stickers and their look), to tell whether the kept one
        still fits; None = not kept (the phone's narrow screen draws its stickers its own way)."""
        stickers = ()
        if getattr(app, "desk", None) and self.theme.scene in ("desk", "wall"):
            if getattr(app, "build", "") == "android" and self.w * 2 < self.h * 3:
                return None
            from . import poster_look
            stickers = (tuple((p.sticker, p.x, p.y, getattr(p, "angle", 0), getattr(p, "size", 1.0)) for p in app.desk),
                        bool(poster_look.STATE["on"]))
        return (self.w, self.h, scale.S, self.theme.scene, stickers, MENU_STICKER_DIM)

    def _dim_backdrop(self, c, app, bg) -> None:
        """The START menu's still picture on c: the background, the stickers darker, the dimming veil."""
        c.blit(bg, (0, 0))
        if getattr(app, "desk", None) and self.theme.scene in ("desk", "wall"):   # stickers stay behind the menu,
            from . import desk_look                                     # darker (owner, 2026-11-22:
            layer = pygame.Surface((self.w, self.h), pygame.SRCALPHA)   # "stronger dimming", so the
            if getattr(app, "build", "") == "android" and self.w * 2 < self.h * 3:     # menu's text reads clearly)
                from .android import desk_touch
                desk_touch.draw_stickers(layer, app)
            else:
                desk_look.draw_stickers(layer, app.desk)
            # only where the stickers are: the rest of the layer is see-through (multiplied it stays so, blitted it changes
            # nothing). SP frame profile 2026-11-28: the whole-screen multiply was 19.5 ms of the menu's first frame
            spot = layer.get_bounding_rect()
            if spot.w and spot.h:
                layer.fill(MENU_STICKER_DIM, spot, special_flags=pygame.BLEND_RGBA_MULT)
                c.blit(layer, spot.topleft, spot)
        veil = pygame.Surface((self.w, self.h))
        veil.set_alpha(120)
        c.blit(veil, (0, 0))

    def warm_backdrop(self, app, rest) -> None:
        """Makes the START menu's dimmed backdrop while the screen rests (App.step: 1 s after the last press, nothing moving; the cart's bob and a status redraw don't count), so the menu's
        first frame finds it kept (beta speed fix 2026-12-06: making it was 66 ms of that frame on the RG SP, 149-158 ms in
        all). The same picture that frame would make (_dim_backdrop, on a copy of the canvas: same format); at most once
        per quiet spell (`rest`: the last press's time), and only when the kept one doesn't fit this background and these stickers."""
        if rest == getattr(self, "_warmed_rest", None) or app.menu is not None or app.mode not in ("home", "shelf"):
            return
        self._warmed_rest = rest
        bg = self.background(None if app.mode == "home" else app.shelf)
        if bg is not self._bg.get("_wall") and bg is not self._bg.get("_desk"):
            return     # only the one wall / desk every page shares: a background per shelf would be made again at each shelf's rest
        made = self._backdrop_made(app)
        kept = self._backdrop_kept
        if made is None or (kept is not None and kept[0] is bg and kept[1] == made):
            return
        pic = app.canvas.copy()
        self._dim_backdrop(pic, app, bg)
        self._backdrop_kept = (bg, made, pic)
        log.info("menu backdrop made at rest")     # (once per wall / desk and sticker change: count them in cartshelf.log)

    def background(self, shelf) -> pygame.Surface:
        if self.wall_dy != self._wall_dy_made:          # the phone turned (upright <-> sideways): the wall's lower part moves
            self._bg.clear()
            self._wall_dy_made = self.wall_dy
        key = shelf.id if shelf else "home"
        if getattr(self, "_bg_stale", False):     # a wallpaper that was only in the cloud is here now
            self._bg_stale = False
            self._bg.clear()
        if key in self._bg:
            return self._bg[key]
        surf = None
        if self._wallpapers is None:   # read the folder once, not per shelf
            try:
                self._wallpapers = {p.name for p in self.cfg.wallpapers_dir.iterdir()}
            except OSError:
                self._wallpapers = set()
        for name in (f"{key}.png", "default.png"):
            path = self.cfg.wallpapers_dir / name
            if name in self._wallpapers and safe_fs.is_file(path) and not later(path, done=lambda: setattr(self, "_bg_stale", True)):
                try:
                    img = pygame.image.load(str(path))
                    surf = pygame.transform.smoothscale(img, (self.w, self.h))
                    break
                except pygame.error:
                    pass
        if surf is None and self.theme.scene == "wall":
            from . import wall_scene
            surf = self._bg.get("_wall")  # one wall for every system, like the desk
            if surf is None:
                surf = wall_scene.wall(self.w, self.h, self.theme.wall_paint, with_brackets=False, dy=self.wall_dy)   # (the board draws them: wall_scene.board)
                surf = surf.convert() if pygame.display.get_surface() else surf
                self._bg["_wall"] = surf
            self._bg[key] = surf
            return surf
        if surf is None and self.theme.scene == "desk":
            from .scene import desk_surface
            surf = self._bg.get("_desk")  # one desk for every system, converted once
            if surf is None:
                from .desk_styles import STYLES
                ds = self.theme.desk_style                         # brushed metal, drafting table, ... (2026-11-25)
                style = STYLES.get(ds) if isinstance(ds, str) else None     # (a hand-edited theme.json: the wood desk)
                surf = (style[1](self.w, self.h, lamp=self.theme.bg_glow) if style else
                        desk_surface(self.w, self.h, self.theme.desk(), lamp=self.theme.bg_glow))
                surf = surf.convert() if pygame.display.get_surface() else surf
                self._bg["_desk"] = surf
            self._bg[key] = surf
            return surf
        if surf is None:
            top, bottom, glow_colour = self.theme.background(shelf.color if shelf else (90, 90, 100))
            surf = vgrad((self.w, self.h), top, bottom)
            if self.theme.bg_glow:
                glow = pygame.Surface((self.w, self.h), pygame.SRCALPHA)
                # wider than 16:9 (Android phones, flexible width 2026-11-22): the glow widens with the canvas;
                # up to 16:9 (the SP's 720, the PC's 1280) fx is exactly 1 and nothing moves
                fx = 1.0 if self.w <= P(WIDE_16_9 + 16) else self.w / P(WIDE_16_9)
                for i in range(14, 0, -1):
                    gw = P(40 * i + 60) if fx == 1 else int(round(P(40 * i + 60) * fx))
                    pygame.draw.ellipse(glow, (*glow_colour, 7),
                                        pygame.Rect(0, 0, gw, P(22 * i + 40))
                                        .move(self.w / 2 - (P(20 * i + 30) if fx == 1 else gw / 2),
                                              P(230) - P(11 * i + 20)))
                surf.blit(glow, (0, 0))
        self._bg[key] = surf.convert() if pygame.display.get_surface() else surf
        got = self._bg[key]
        if scale.S != 1:        # above 1x: at most BG_MB of per-shelf backgrounds (pc-speed-2026-11-22: 95 MB at 1.5)
            scale.trim(self._bg, 10 ** 9, self.BG_MB, keep={"_desk", "_wall", "home", key})
        return got

    def battery(self):
        """The battery's level, read every 30 s. The first read is made at once (the warm-up makes it, behind the start-up
        screen); later ones on a thread, the last level shown meanwhile (SP 4 2026-12-19: the /sys glob in the first frames).
        The 30 s count by _since_boot, which counts sleep: right after a wake the level is read again."""
        now = _since_boot()
        if now - self._battery[0] > 30:
            if self._battery[0] == 0.0:
                self._battery = (now, self._read_battery())
            else:
                self._battery = (now, self._battery[1])            # (no second thread while this one reads)
                threading.Thread(target=self._battery_later, args=(now,), name="battery", daemon=True).start()
        return self._battery[1][0]

    def _read_battery(self) -> tuple:
        if getattr(self.cfg, "profile", "") == "android":    # apps can't read /sys there; asked every 30 s too
            from .android import battery
            return battery.read()
        return _battery()

    def _battery_later(self, asked: float) -> None:
        try:
            got = self._read_battery()
        except Exception:  # noqa: BLE001 - the last level stays
            return
        if self._battery[0] == asked:
            self._battery = (asked, got)

    def charging(self) -> bool:
        self.battery()
        return self._battery[1][1]

    def clock_text(self) -> str:
        """"9:05", "21:40", "0:16" (24 h), "9:05 PM" (12 h): one leading zero dropped, never the hour's only digit
        (lstrip("0") made "00:16" ":16" from midnight to 1 am; owner's screenshot, 2026-11-26)."""
        words = time.strftime("%H:%M" if self.cfg.clock_24h else "%I:%M %p")
        return words[1:] if words[:1] == "0" and words[1:2].isdigit() else words

    def _name_alpha(self, app, shelf) -> float:
        """How visible the fading shelf name is now (0 when off or done)."""
        lab = app.shelf_label
        if self.cfg.shelf_name != "fade" or not lab or lab[0] != shelf.id or app.mode != "shelf":
            return 0.0
        from .anim import LABEL_TOTAL, label_alpha
        if not self.cfg.animations:                    # Animations Off: it shows, then goes when the fade would have ended
            return 1.0 if 0 <= app.t - lab[1] < LABEL_TOTAL else 0.0
        return label_alpha(app.t - lab[1])

    def _shelf_name(self, c, app, shelf, alpha: float, bar_top) -> None:
        """Slot-style system name (2026-11-19, owner's request from slot's carousel): small
        spaced capitals, centred just above the bottom bar, or on the dots' line when
        there is no bar; fades per anim.label_alpha."""
        key = shelf.title
        img = self._spaced.get(key)
        if img is None:
            img = self._spaced[key] = self._spaced_text(shelf.title.upper(), P(19), (240, 240, 244))
        y = (bar_top - P(12) if bar_top is not None else P(440)) - img.get_height() // 2
        x = int((self._middle[0] if self._middle else self.w / 2) - img.get_width() / 2)
        img.set_alpha(int(255 * alpha))
        c.blit(img, (x, y))

    def _spaced_text(self, words: str, size: int, colour) -> pygame.Surface:
        """Letter-spaced text with a soft shadow, as one picture."""
        f = font(size)                 # `size` in real pixels (callers use P)
        gap = P(3)
        glyphs = [f.render(ch, True, colour) for ch in words]
        shades = [f.render(ch, True, (0, 0, 0)) for ch in words]
        w = sum(g.get_width() for g in glyphs) + gap * max(0, len(glyphs) - 1) + P(2)
        h = f.get_height() + P(2)
        surf = pygame.Surface((w, h), pygame.SRCALPHA)
        x = 0
        for g, s in zip(glyphs, shades):
            s.set_alpha(130)
            surf.blit(s, (x + P(1), P(1)))
            surf.blit(g, (x, 0))
            x += g.get_width() + gap
        return surf

    LOOK_ZOOM = 0.6     # carts on the Look pages (Theme, Background, Shelf, Bar): smaller, so the wall / desk shows
    LOOK_ZOOM_S = 0.25  # seconds to shrink or grow back

    @staticmethod
    def _look_want(app) -> float:
        menu = app.menu
        return 1.0 if menu is None or not getattr(menu, "small_carts", False) or getattr(menu, "hold", None) is not None else 0.0

    def look_easing(self, app) -> bool:
        """The carts are still shrinking or growing back (redraw.live: drawn at full rate until they get there)."""
        return getattr(self, "_look_p", 1.0) != self._look_want(app)

    def look_zoom(self, app, base: float) -> float:
        """The carts' zoom: `base` (the Games / Systems size), or LOOK_ZOOM whatever that size is while a Look page
        with small_carts is open; eased over
        LOOK_ZOOM_S on the animation clock (owner 2026-12-16: "you can't even see the background")."""
        want = self._look_want(app)
        now = app.t
        p, last = getattr(self, "_look_p", 1.0), getattr(self, "_look_t", now)
        if not app.cfg.animations:
            p = want
        else:
            step = max(0.0, now - last) / self.LOOK_ZOOM_S
            p = min(want, p + step) if want > p else max(want, p - step)
        self._look_p, self._look_t = p, now     # (the size alone is a picture value; its clock is left out: redraw.IGNORE)
        e = p * p * (3 - 2 * p)                     # smoothstep: 0 = small, 1 = full size
        return self.LOOK_ZOOM + (base - self.LOOK_ZOOM) * e

    def _title_alpha(self, app) -> float:
        game = app.game
        if game is None:
            return 1.0
        if getattr(app, "switcher", None) is not None:
            return 0.0      # the quick switcher's own name is there: the shelf's title showed through it (manager, 2026-11-25)
        from .anim import ease_out_cubic, span
        fx = app.fx.get("insert", app.t, game.key)
        if fx:
            return 1 - ease_out_cubic(span(fx.progress(app.t), 0.0, 0.12))   # gone before the cart passes
        fx = app.fx.get("eject", app.t, game.key)
        if fx:   # back once the cart has nearly grown back to its place (it hovers over the title)
            return ease_out_cubic(span(fx.progress(app.t), 0.88, 1.0))
        return bin_drop.title(app)

    def _bar_slide(self, app, bar_shown: bool):
        """None when no insert / eject needs the bar; else how far below its place it is
        (0 = in place). A bar that is normally hidden slides up, and away again after."""
        game = app.game
        if app.mode != "shelf" or game is None or kind_of(game.system.media) == "box":
            return None
        fx = app.fx.get("insert", app.t, game.key) or app.fx.get("eject", app.t, game.key)
        if fx is None:
            return None
        if bar_shown:
            return 0
        p = fx.progress(app.t)
        out = (1 - ease_out_cubic(span(p, 0.0, 0.2))) if fx.kind == "insert" else ease_in_cubic(span(p, 0.8, 1.0))
        return int(bar_height(self.theme, self.bar_system(app)) * out)

    def forget_screen(self) -> None:
        """Drop every picture converted for the screen CartShelf had before a game (2026-11-21,
        owner: after exiting Sonic Mania "the black appeared around the game cart"; perf.log
        showed 50-95 ms frames with nothing to build). pygame.display.quit()/init() can give a
        screen of another pixel format; pictures converted for the old one then draw slowly or
        black. Everything is rebuilt for the new screen: the cart caches (art.clear in launch),
        and here the backgrounds, bars, texts, shadows, turned discs, panels and console pictures."""
        from . import art as art_module, bars, menu_look, shelf_fx, studio
        menu_look.clear()   # menu tiles / rows / icons
        self.__dict__.pop("_toast_cache", None)   # pop-up cards
        self.__dict__.pop("_chip_ssh", None)       # status chip / pill
        self.__dict__.pop("_pill_busy", None)
        self.__dict__.pop("_demo_pill", None)      # demo note
        self.__dict__.pop("_hint_rows", None)      # hint rows above the bar
        from . import battery_icon
        battery_icon.clear()                       # battery icons
        # (desk stickers are NOT cleared: plain SRCALPHA pictures stay valid across a new screen,
        #  and rebuilding them cost the RG SP slow frames after every game; see desk_look.warm)
        self.reset_theme()
        self._backdrop = None
        self._backdrop_kept = None
        self._panel_in_backdrop = None
        self._panels.clear()
        self._scratch = None
        self.art.clear(same=True)
        art_module._texts.clear()
        art_module._masks.clear()
        art_module._templates.clear()
        art_module._template_scaled.clear()
        shelf_fx._spun.clear()
        shelf_fx._shadows.clear()
        bars.forget()
        slot_door.clear()
        studio._mat_cache.clear()
        self.consoles = self.make_consoles()

    WARM_CONSOLES = 24      # this many consoles' pictures (shadows too) are made ahead (the others at their first visit)

    def warm_up(self, app, later: list | None = None) -> None:
        """Build the slow, drawn-once pieces (desk, wallpapers, shelf, bottom bars) at
        start-up instead of on the first frame that needs them: on the RG SP the desk
        took ~180 ms and the drawn bar ~340 ms (diagnostics, 2026-11-19).

        `later` (after a game; owner 2026-12-02, "exiting a game and returning to cartshelf still feels slow"): only what the
        first frame shows is built now (this page's background, the plank, this console's bar, the desk's placed stickers, the
        seals' places); the rest goes into `later` as small jobs, which App runs one per still frame (App._warm_tick). Each of
        them is only a head start: whatever isn't built yet is built when it is first needed, as before warm-ups existed."""
        from . import desk_look, loading_look, preload, sticker_place
        from .bars import warm_up
        shelf_mode = app.shelf is not None and app.mode == "shelf"
        ids = [s.system.id for s in app.shelves if s.system]
        jobs = []
        if later is not None:                  # the bottom bars first, on their own thread: the console in view, then the nearest
            from .bars import warm_ahead
            at = next((i for i, s in enumerate(app.shelves) if s is app.shelf), app.home_i) if shelf_mode else app.home_i
            near = sorted((i for i, s in enumerate(app.shelves) if s.system), key=lambda i: abs(i - at))
            warm_ahead(self.theme, self.w, [app.shelves[i].system.id for i in near])
        if shelf_mode:
            self.background(app.shelf)
            jobs.append(lambda: self.background(None))
        else:
            self.background(None)
        self.warm_board(app.shelf if shelf_mode else None)
        if later is not None:                  # a start with a screen (headless: tests, previews, nothing is shown)
            self.warm_first_frame(app, shelf_mode)

        # console photos: read once for their shapes (the Systems page sizes every console by them). Every shelf, also those
        # without a system (Favorites, Recently Played, New Games, All Games, folders): their drawings were made in the first
        # Systems-page frame, 190-230 ms on SP 4 (2026-12-19). On the shelf: one console a still frame.
        if shelf_mode:
            if later is not None:                # their files read and decoded on a thread first (SP 4 2026-12-19: 140-179 ms frames)
                self.consoles.preload([s.id for s in app.shelves])
            jobs += [preload.piece(lambda sid=s.id: self.consoles.aspect(sid), "consoles") for s in app.shelves]
        else:
            for s in app.shelves:
                self.consoles.aspect(s.id)
        from . import room                       # the consoles nearest the chosen one at their two sizes, their shadows too
        zoom = zoom_factor(self.cfg.systems_zoom)

        def console(sid, beside):
            h = console_height(self.consoles.aspect(sid)) * zoom
            room.warm_console(self.consoles, sid, h * NEIGHBOUR if beside else h, beside)

        near = sorted(range(len(app.shelves)), key=lambda i: abs(i - app.home_i))[:self.WARM_CONSOLES]
        jobs += [preload.piece(lambda sid=app.shelves[i].id, b=b: console(sid, b), "consoles") for i in near for b in (True, False)]
        if later is not None:
            jobs += [preload.piece(j, "titles") for j in self.warm_home_steps(app)]
        if "console_store" in self.__dict__:       # recoloured ones: kept for the next start / return
            jobs.append(preload.piece(lambda: self.console_store.write({s.id for s in app.shelves}), "consoles"))
        here = (app.shelf.system.id if shelf_mode and app.shelf.system else
                app.shelves[app.home_i].system.id if not shelf_mode and app.shelves and app.shelves[app.home_i].system else None)
        if later is None:
            warm_up(self, self.theme, self.w, ids)
        else:
            warm_up(self, self.theme, self.w, [here] if here else [])
            from .bars import warm_steps     # one console's bar in pieces: one piece per still frame (SP 4 2026-12-19)
            for sid in ids:
                if sid != here:
                    jobs += [preload.piece(j, "bars") for j in warm_steps(self, self.theme, self.w, sid)]
        desk_look.warm(getattr(app, "desk", None), every=later is None)   # (the placed ones now: the desk shows them)
        if later is None:
            jobs += [lambda: self.warm_menu(app), lambda: desk_look.warm(), lambda: loading_look.warm(app)]
        else:                              # small pieces, one per still frame (SP 4 2026-12-19: 140-300 ms each as one)
            jobs += ([preload.piece(j, "menu") for j in self.warm_menu_steps(app, later)] + [preload.piece(j, "desk") for j in desk_look.steps()]
                     + [preload.piece(j, "game's loading screen") for j in loading_look.steps(app)])
        sticker_place.warm()              # where the seals go: 10-130 ms at the first one on the SP (bench 2, 2026-11-23)
        self.art.stickers = lambda game: sticker_place.sides(app, game)
        if later is None:
            for job in jobs:
                job()
        else:
            later[:] = jobs

    def warm_home_steps(self, app) -> list:
        """The Systems page's own first-time pieces, one per still frame: its hint rows, each console's title, and the stand-in cart
        of each shape. SP 6, 0.9.18 t2: its first moving frame was 260 ms (32 new texts, two imports: app.START_IMPORTS), and the
        first rest on a console 46-80 ms more for its stand-in. The same pictures, only sooner."""
        page: list = []

        def scratch():                                         # (one for all: a new one for each title was a few ms more on the SP)
            if not page:
                page.append(pygame.Surface((self.w, self.h)))
            return page[0]

        def hints():
            app.console_colours_here()                         # (its import, if the start-imports thread hasn't yet)
            for row in (HOME_COLOUR_HINTS, HOME_HINTS):        # a console with colours to change, and one without
                self._hints(scratch(), row, record=False)

        def title(sid):
            at = next((i for i, s in enumerate(app.shelves) if s.id == sid), None)     # (a scan may have changed them since)
            if at is None:
                return
            here, middle = app.home_i, getattr(self, "_middle", None)      # (none before the first frame)
            try:
                app.home_i, self._middle = at, None
                self._home_title(scratch(), app)
            finally:
                app.home_i, self._middle = here, middle

        shapes = {g.system.media: g.system.short for s in app.shelves for g in s.games[:40] if g.system is not None}
        near = sorted(range(len(app.shelves)), key=lambda i: abs(i - app.home_i))
        return ([hints] + [lambda sid=app.shelves[i].id: title(sid) for i in near]
                + [lambda m=m, short=short: self.art.placeholder_base(m, short) for m, short in shapes.items()])

    def warm_first_frame(self, app, shelf_mode: bool) -> None:
        """What the first frame drew itself on SP 4 (2026-12-19, failfix5 + start-up frames): the fonts of the title, hints,
        clock and battery; the bottom line's edges (its imports and texts); the battery's first read (a /sys glob); the
        cart folders' carts.json (on a thread); on a shelf, the stand-in carts of the shapes in view (300-550 ms each when
        made in a shelf's first frame). The same pictures: each only fills its cache sooner."""
        from . import art as art_module
        art_module.warm_specs()
        for size in self.FIRST_SIZES:
            font(P(size))
        for size in (30, 34):                    # the title's own size (Text size above 100 %: it grows upwards)
            font(P(size), printed=True)
        self.battery()
        try:
            self._status_edges()
        except Exception:  # noqa: BLE001 - a head start only
            log.exception("bottom line edges not warmed")
        if shelf_mode and app.shelf is not None and app.shelf.games:
            games, i = app.shelf.games, max(0, min(len(app.shelf.games) - 1, app.index))
            for g in games[max(0, i - 8):i + 9]:
                if g.system is not None:
                    self.art.placeholder_base(g.system.media, g.system.short)

    # text sizes on the shelf and Systems page (title 34 / 30, line under it, hints 11 / 12 / 15, clock 22, battery 18...)
    FIRST_SIZES = (11, 12, 14, 15, 16, 17, 18, 20, 21, 22, 24, 26, 28, 30, 32, 34)

    def warm_board(self, shelf) -> None:
        """The house wall's / desk's real shelf, made before the first frame (the first frame shows it, so also after a game):
        a still one its whole band (room.band), a sliding one its board pieces and brackets. SP v5, 2026-12-03: the band was made in the first frame, 587 ms there with the label threads busy beside it; here
        it is made behind the start-up screen. The same pictures, only sooner: each is kept as the frames would have kept it."""
        from . import room, wall_scene
        motion = wall_scene.motion_of(self)
        if self.theme.scene not in ("wall", "desk"):
            room.plank(pygame.Surface((self.w, 1)), self.theme.wood())                # (its pieces are kept; nothing to see here)
        elif motion != "sliding":
            room.band(self.background(shelf), self.theme.wood(), ends=motion == "stationary")     # (ui's draw: the same background, no dy)
        else:
            wall_scene._pieces(self.w, self.theme.wood())
            wall_scene._bracket_layer(self.w, self.h)

    def warm_menu_steps(self, app, later: list) -> list:
        """warm_menu in pieces for App._warm_tick: whether Samba runs is looked up on a "menu-warm" thread (a START row's help
        runs pidof: SP 4 2026-12-19, a 300 ms still frame; samba_switch.look_ahead), then the menu is built and read here and
        one tile drawn per still frame, then the glide pictures. Waiting for the thread, a piece goes back to the end of `later`.
        (Building the whole menu on the thread was tried: its texts used fonts beside the main thread's, and pygame hung.)"""
        from . import menu_look
        state = {"sel": 0, "waits": 0}

        def look():
            try:
                from . import samba_switch
                if samba_switch.here(app):
                    samba_switch.look_ahead(app)
            except Exception:  # noqa: BLE001 - only a head start
                pass

        def start():
            state["thread"] = threading.Thread(target=look, name="menu-warm", daemon=True)
            state["thread"].start()

        def draw():
            if state["thread"].is_alive():
                state["waits"] += 1
                if state["waits"] < 600:
                    later.append(draw)          # (not looked up yet: again after the others)
                return
            if "menu" not in state:
                try:
                    state["menu"] = menus_main(app)
                except Exception:  # noqa: BLE001 - a menu value that can't be read must never stop start-up
                    state["menu"] = None
                later.insert(0, draw)
                return
            menu = state["menu"]
            if menu is None:
                return
            if state["sel"] < len(menu.items):
                if self._menu_scratch is None:
                    self._menu_scratch = pygame.Surface((self.w, self.h))
                menu.sel, menu.top = state["sel"], 0
                menu_look.draw(self._menu_scratch, menu)
                state["sel"] += 1
                later.insert(0, draw)           # the next tile on the next still frame
            else:
                if motion.on(app.cfg, "glide"):
                    menu_look.warm_glide(menu)
                state["menu"] = None            # let go of it, as warm_menu's own went with its call (pygame.quit hung on it)
                self._menu_scratch = None
        return [start, draw]

    _menu_scratch = None

    def warm_menu(self, app) -> None:
        """Draw the START menu's tile grid once off-screen, with each tile chosen in turn, so
        its tiles, icons, logo and texts are made before START is pressed (2026-11-21: the
        first START press was the slowest menu frame on the RG SP, 89 ms; PC 10.5 ms -> the
        same frame afterwards ~1 ms). Same look: it only fills menu_look's cache."""
        from . import menu_look, menus
        try:
            menu = menus.main_menu(app).load()
        except Exception:     # a menu value that can't be read must never stop start-up
            return
        scratch = pygame.Surface((self.w, self.h))
        for sel in range(len(menu.items)):
            menu.sel, menu.top = sel, 0
            menu_look.draw(scratch, menu)
        if motion.on(app.cfg, "glide"):
            menu_look.warm_glide(menu)

    def bar_system(self, app):
        return self._once("bar_system", lambda: self._bar_system(app))

    def _bar_system(self, app):
        """Which console's bar to show ("Match console"): the selected game's system,
        or on the Systems page the console being looked at."""
        if app.mode == "home":
            if not app.shelves:
                return None
            shelf = app.shelves[app.home_i]
            return shelf.system.id if shelf.system else None
        return self.bottom(app)[0]

    # -- the bottom follows the shape in view (owner, 2026-11-22) --------------------------------
    # A shelf whose games show different bottoms (a custom folder, Steam with carts and discs) keeps the
    # current bottom while the cursor moves or is held; after BOTTOM_REST s resting on a game with another
    # bottom, the slot's width eases to the new one and the colours cross-fade, over BOTTOM_EASE s with the
    # Up / Down ease. The slot stays open the whole time (no shrink and reopen). A shelf with one bottom
    # never changes it, so nothing differs there.
    BOTTOM_REST = 0.2
    BOTTOM_EASE = 0.15
    # Where the "bottom" motion is on (the PC build: Windows and Linux; owner 2026-12-23) it doesn't wait for the rest: it starts as the
    # shelf comes within BOTTOM_NEAR of the game (a held direction keeps further away: nothing changes until it is let go) and glides
    # over BOTTOM_GLIDE s, slow at both ends. Turned back on the way, it glides back from where it is.
    BOTTOM_NEAR = 0.6
    BOTTOM_GLIDE = 0.32

    def bottom(self, app):
        return self._once("bottom", lambda: self._bottom(app))

    def _bottom(self, app):
        """(the bottom shown, the bottom it is fading from or None, fade 0..1) for the shelf."""
        game = app.game
        if game is None:                 # an empty shelf (empty_shelf.py): its own system's
            system = getattr(app.shelf, "system", None)
            return (system.id if system is not None else None), None, 1.0
        want = bottom_of(self.theme, game)
        b = self.__dict__.setdefault("_bot", {"shelf": None, "shown": None})
        now = app.t
        shelf_id = app.shelf.id if app.shelf is not None else None
        if (b["shelf"] != shelf_id or b["shown"] is None or not self.cfg.animations
                or app.fx.get("insert", now) or app.fx.get("eject", now)):
            b.update(shelf=shelf_id, shown=want, want=want, since=now, frm=None, t0=now, cart_w=None)
            return want, None, 1.0
        if want != b["want"]:
            b["want"], b["since"] = want, now
        glide = bool(motion.on(self.cfg, "bottom"))
        took = self.BOTTOM_GLIDE if glide else self.BOTTOM_EASE
        near = abs(app.cam - app.index) <= self.BOTTOM_NEAR
        if glide and b["frm"] is not None and want == b["frm"] and near:             # turned back on the way
            left = max(0.0, took - (now - b["t0"]))
            b.update(frm=b["shown"], shown=want, t0=now - left, from_w=b.get("to_w") or b.get("from_w"))
        elif want != b["shown"] and (near and b["frm"] is None if glide else
                                     app.cam == float(app.index) and now - b["since"] >= self.BOTTOM_REST):
            slot = getattr(self, "_slot", None)
            b.update(frm=b["shown"], t0=now, shown=want,
                     from_w=self._entry_w(b["shown"], slot[0] if slot else None))
        if want != b["shown"]:              # held: the old bottom keeps the old cart's opening
            if b.get("cart_w") is None:
                b["cart_w"] = self._held_w if getattr(self, "_held_w", None) else None
        else:
            b["cart_w"] = None
        k = 1.0
        if b["frm"] is not None:
            p = min(1.0, max(0.0, now - b["t0"]) / took)
            k = p * p * (3 - 2 * p) if glide else ease_out_cubic(p)
            if k >= 1.0:
                b["frm"] = None
        return b["shown"], b["frm"], k

    def bar_cart_w(self, app):
        return self._once("bar_cart_w", lambda: self._bar_cart_w(app))

    def _bar_cart_w(self, app):
        """The opening's cart width: the selected cart's, or while the bottom holds (see bottom) the
        cart it was last fitted to."""
        ZOOM[0] = zoom_factor(self.cfg.games_zoom)     # a disc drive's well follows it below Normal (bars.bar_layers)
        if app.mode == "shelf" and app.game is not None:
            self.bottom(app)
            held = self._bot.get("cart_w")
            if held is not None:
                return held
        w = self._live_cart_w(app)
        if app.mode == "shelf":
            self._held_w = w
        return w

    SLOT_ZOOM_MAX = 1.15   # Large: at Largest a slot 1.3x wide reaches the bars' buttons / chevrons (manager's pick b, 2026-11-25)

    def _live_cart_w(self, app):
        """Width of the selected cart's picture on the shelf, so the bar's opening fits the
        cart actually going in (a Skraper cart photo is its own shape); None on the Systems
        page."""
        zoom = zoom_factor(self.cfg.games_zoom)
        ZOOM[0] = zoom
        if app.mode == "home" or app.game is None:
            return None
        zoom = min(zoom, self.SLOT_ZOOM_MAX)
        try:                                 # the slot follows the cart at every Games size (owner, 2026-11-25), up to Large
            real = getattr(app.shelf, "real", False)
            return self.art.get(app.game, box_height(app.game.system.media, zoom, real), real=real).get_width()
        except Exception:   # never let a picture stop the frame
            return None

    @staticmethod
    def _entry_w(sid, rect_w):
        """How wide a bottom's opening is: a disc drive's bowl has its own size (smaller below Normal), a cart slot the width given."""
        entry = CONSOLE_BARS.get(sid, {}).get("entry")
        return bowl_width(sid) if entry and entry[0] == "bowl" else rect_w

    def _fade_from(self, app):
        return self._once("fade_from", lambda: self._fade_from_now(app))

    def _fade_from_now(self, app):
        """(old bottom, fade 0..1, the old bottom's opening width now) while the bottom cross-fades to a
        new console's; else None. Both openings share one width that eases from the old size to the new."""
        if app.mode != "shelf":
            return None
        new, frm, k = self.bottom(app)
        if frm is None or k >= 1.0:
            return None
        slot = getattr(self, "_slot", None)
        start = self._bot.get("from_w")
        if slot:                          # the new one has a cart slot: already easing (slot_width)
            w = slot[0]
        else:                             # the new one is a disc drive: the old slot eases to its size
            end = self._entry_w(new, start)
            w = start + (end - start) * k if start and end else start
        return (frm, k, w, True) if motion.on(self.cfg, "bottom") else (frm, k, w)      # (True: bars.py mixes the two evenly)

    SLOT_SPEED = 18.0  # how quickly the opening slides to a new cart's width (per second); 9 until 2026-12-22
    SLOT_GLIDE = 11.0  # the same where the "bottom" motion is on

    def slot_width(self, app):
        """The bar's opening right now (owner, 2026-11-20: "an animation of it getting wider
        and shrinking to the size of the cart when you change it"): it eases from the last
        cart's width to the selected cart's, and snaps while a cart goes in or comes out.
        None when the bar has no cartridge opening for this system."""
        sid, cart_w = self.bar_system(app), self.bar_cart_w(app)
        style = OLD_STYLES.get(self.theme.bar_style, self.theme.bar_style)
        if style in BAY_STYLES:
            target = slot_for(cart_w) if cart_w else None
        elif style == "system" and sid in CONSOLE_BARS and CONSOLE_BARS[sid]["entry"][0] == "rect":
            target = fitted_width(sid, cart_w)
        else:
            target = None
        if target is None:
            self._slot = None
            self.slot_moving = False
            return None
        now = app.t
        shown, last = self._slot if getattr(self, "_slot", None) else (target, now)
        b = getattr(self, "_bot", None)
        fading = app.mode == "shelf" and b is not None and b.get("frm") is not None
        if app.fx.get("insert", now) or app.fx.get("eject", now):
            shown = target
        elif fading:                         # a new bottom: from the old width with the Up / Down ease
            _, _, k = self.bottom(app)
            start = b.get("from_w") or target
            b["to_w"] = target
            shown = start + (target - start) * k
        else:
            k = 1 - math.exp(-max(0.0, now - last) * (self.SLOT_GLIDE if motion.on(self.cfg, "bottom") else self.SLOT_SPEED))
            shown += (target - shown) * k
            if abs(target - shown) < 1:
                shown = target
        self._slot = (shown, now)
        self.slot_moving = shown != target
        return shown

    def prefetch(self, app) -> None:
        """While nothing moves, get the carts next to the selected one ready, one per
        frame, so scrolling onto them doesn't stop to read their labels. On the Systems
        page: the carts that will show when the console in view is opened. In the Cart Editor:
        its shape grid's pictures first."""
        if app.studio is not None and app.studio.game is not None:       # (the Console Editor has none)
            from . import studio
            t0 = time.perf_counter()
            if studio.ready_shapes(self, app.studio):
                self.prefetch_ms = (time.perf_counter() - t0) * 1000
                return
        if app.mode == "shelf":
            shelf, i = app.shelf, app.index
        elif app.shelves and app.home_cam == float(app.home_i):
            shelf = app.shelves[app.home_i]
            i = app.state.positions.get(shelf.id, 0)
        else:
            return
        if shelf is None or not shelf.games:
            return
        if app.mode == "home":   # the stand-in carts first (one shape per frame)
            t0 = time.perf_counter()
            for g in shelf.games[:40]:
                if self.art.placeholder_base(g.system.media, g.system.short):
                    self.prefetch_ms = (time.perf_counter() - t0) * 1000      # (perf.log names it; was "prefetch 0")
                    return
        n = len(shelf.games)
        i = max(0, min(n - 1, i))
        order = [i, i + 1, i - 1, i + 2, i - 2, i + 3, i - 3, i + 4, i + 5, i + 6, i - 4] if app.mode == "home" \
            else [i + d for d in (1, -1, 0, 2, -2, 3, -3, 4, -4, 5, -5, 6, 7, 8, -6)]   # 0: the selected
            # cart's own neighbour (dimmed) size, for when a press moves it aside
        real = getattr(shelf, "real", False)
        if real:        # small carts: more of them on the screen (shelf_fx.draw_media)
            order = order + [i + d for k in range(6, 12) for d in (k, -k) if i + d not in order]
        t0 = time.perf_counter()
        # the carts one press from being selected also get their selected size ready: on the
        # Systems page the one the shelf opens on, on a shelf the ones either side
        wanted = [j for j in order if 0 <= j < n]
        near = sum(1 for j in wanted[:1 if app.mode == "home" else 2])
        busy = self.art.prefetch([shelf.games[j] for j in wanted], selectable=near, real=real)
        if not busy and app.mode == "home" and shelf.id not in self._warmed:
            self.warm_shelf(app)
        elif not busy and app.mode == "shelf":
            # the shelves L / R would open, so switching is instant (2026-11-20)
            k = app.shelf_i
            for j in (k + 1, k - 1):
                if 0 <= j < len(app.shelves) and app.shelves[j].games:
                    other = app.shelves[j]
                    m = len(other.games)
                    at = max(0, min(m - 1, app.state.positions.get(other.id, 0)))
                    near = [other.games[x] for x in (at, at + 1, at - 1, at + 2, at - 2) if 0 <= x < m]
                    if self.art.prefetch(near, real=getattr(other, "real", False)):
                        break
        self.prefetch_ms = (time.perf_counter() - t0) * 1000

    LOOK_AHEAD = 6       # carts past the picked one whose labels are asked for while the shelf scrolls

    def look_ahead(self, app) -> None:
        """While the shelf scrolls, once a step: the coming carts' labels asked of the label threads before they come into view, those
        gone by no longer waited for (owner, 2026-12-22: art slow to appear while scrolling; only carts already on the screen were
        asked for, behind every one scrolled past)."""
        from . import art as art_module
        shelf, i = app.shelf, app.index
        self.art.scrolled = time.monotonic()
        if not art_module.AHEAD[0] or app.mode != "shelf" or shelf is None or not shelf.games or getattr(shelf, "real", False):
            return                       # (real-life sizes: many small carts on the screen at once, asked for as they show)
        at = (shelf.id, i, len(shelf.games))
        if at == self._looked:
            return
        self._looked = at
        d = 1 if i >= app.cam else -1
        n = len(shelf.games)
        near = [i, i + d, i + 2 * d, i - d, *(i + k * d for k in range(3, self.LOOK_AHEAD + 1)), i - 2 * d]
        rest = range(i + (self.LOOK_AHEAD + 1) * d, n if d > 0 else -1, d)
        self.art.look_ahead([shelf.games[j] for j in near if 0 <= j < n], [shelf.games[j] for j in rest])

    def warm_shelf(self, app) -> None:
        """Draw the shelf of the console in view once, off-screen, so opening it finds
        everything ready: carts at their sizes, text, background, bar. 2026-11-19: the
        first frame of a shelf still took 130-340 ms on the RG SP (perf.log) with no cart
        art drawn: it was these first-time pieces (6 smooth resizes, ~7 new texts, the
        background copy, wallpaper look-ups). Done once per console while resting on
        the Systems page."""
        from . import art as art_module
        shelf_id = app.shelves[app.home_i].id
        saved = (app.mode, app.shelf_i, app.cam, app.shelf_t, app.shelf_dir, self._lift,
                 self.art.focus, art_module.DRAFT[0], art_module.EXACT_LEFT[0])
        try:
            app.mode, app.shelf_i, app.shelf_t = "shelf", app.home_i, 1.0
            app.cam = float(app.index)
            self.art.focus = app.game.key if app.game else None
            art_module.DRAFT[0] = False
            art_module.EXACT_LEFT[0] = 99
            if self._scratch is None:
                self._scratch = pygame.Surface((self.w, self.h)).convert() \
                    if pygame.display.get_surface() else pygame.Surface((self.w, self.h))
            self._scene(self._scratch, app)
            self._warmed.add(shelf_id)
        finally:
            (app.mode, app.shelf_i, app.cam, app.shelf_t, app.shelf_dir, self._lift,
             self.art.focus, art_module.DRAFT[0], art_module.EXACT_LEFT[0]) = saved

    def bar_visible(self, app) -> bool:
        """The bottom bar: on every shelf, or only while a game that goes INTO the bay is selected:
        a cartridge (its slot) or a disc (its CD drive: owner, 2026-11-22, "the CD drive should
        always show on disc systems"; PS1, PC Engine CD, Dreamcast). The Deck too (owner 2026-12-11); a plain icon zooms instead.
        Never on the Systems page, whatever the setting (owner, 2026-11-23, every build)."""
        if app.mode == "home":
            return False
        if app.playing is not None:                      # PC: the game that runs is in the slot
            from . import slot_show
            if slot_show.chosen(app):
                return True
        mode = self.theme.bar_mode
        if mode == "all":
            return True
        if mode == "carts" and app.mode == "shelf" and app.game is not None:
            if kind_of(app.game.system.media) in ("cart", "disc"):
                return True
            # a shelf of mixed shapes keeps its bar over a box / Deck too: no bar popping in and out
            shelf = app.shelf
            return bool(shelf is not None and getattr(shelf, "shaped", False)
                        and any(kind_of(m) in ("cart", "disc") for m in getattr(shelf, "medias", ())))
        return False

    # -- frame --------------------------------------------------------------

    def draw(self, c: pygame.Surface, app) -> None:
        self._fm = {}        # this frame's bottom / bar values (_once): the same all frame, asked for ~12 times
        from .gpu_carts import GPU
        GPU.active = GPU.split_done = False   # only a plain shelf frame turns it on (_draw)
        try:
            self._draw(c, app)
        finally:
            self._fm = None

    def _once(self, name, make):
        """make() once per drawn frame (draw()); outside a frame every time."""
        m = getattr(self, "_fm", None)
        if m is None:
            return make()
        if name not in m:
            m[name] = make()
        return m[name]

    def _draw(self, c: pygame.Surface, app) -> None:
        """One frame. Behind a menu (not the theme editor, which previews changes live)
        the screen is kept as a still, dimmed picture: redrawing the shelf and a
        full-screen shade under it cost 40-45 ms a frame on the RG SP (perf.log)."""
        self.side_row = self._middle = None            # only _scene makes them; a menu, page or the upright look has none
        pointer.begin_frame(app)        # mouse / touch (pointer.py, PC only): this frame's clickable things
        device = getattr(getattr(app, "input", None), "last_device", "pad")
        hint_keys.TV[0] = getattr(getattr(app, "input", None), "tv", False)
        if device != hint_keys.DEVICE[0]:
            hint_keys.DEVICE[0] = device
            self._backdrop = None       # the menu's still picture holds its hints: redraw it
        from . import menu_look as _ml
        _ml.HINT_RESERVE[0] = self._status_reserve(app)    # (the bottom-right status keeps its room from the hints)
        ld = getattr(app, "loading", None)
        if ld:                          # a game is starting, or couldn't (loading_look.py): whole screen
            import time as _time
            from . import loading_look
            loading_look.draw(c, app, ld["game"], _time.monotonic() - ld["start"], ld.get("error"))
            return
        if getattr(app, "scanning", None) is not None:   # START > Rescan games' bar (scan_look.py)
            from .scan_look import draw as draw_scan
            draw_scan(c, app.scanning, wave=motion.on(app.cfg, "wave") == "full")
            self._overlays(c, app)
            return
        if getattr(app, "search", None) is not None:   # search has the whole screen (search.py)
            inp = getattr(app, "input", None)
            if getattr(inp, "remote", False) and inp.last_device == "touch":   # Android and a finger (owner's pick A)
                from .android import touch_search
                touch_search.draw(c, app)
            else:
                from .search import draw as draw_search
                draw_search(c, app.search)
            self._overlays(c, app)
            return
        if self._typing(app):                          # the on-screen keyboard: in its page's place, not over it (owner, 2026-11-23)
            self._backdrop = None                      # else _panel puts the keyboard into the menu's still picture
            self._keyboard_ground(c, app)
            self._overlays(c, app)
            return
        pick = getattr(app, "poster_pick", None)
        if pick is not None and pick.stage in ("style", "art") and app.menu is None:   # (Accounts can be open over it) a poster's style or picture (poster_pick.py), over the dimmed wall
            from . import desk_look, poster_pick
            back = self.background(None if app.mode == "home" else app.shelf)
            wall = _wall_now(app)
            layer = self._wall(back, wall) if wall else back      # (the kept picture of it: the picker keeps it dimmed too)
            (poster_pick.draw_styles if pick.stage == "style" else poster_pick.draw_art)(c, pick, layer, desk_look._hints)
            self._overlays(c, app)
            return
        if getattr(app, "desk_editor", None) is not None:   # the Desk Editor: the desk alone (desk_look)
            from . import desk_look
            back = self.background(None if app.mode == "home" else app.shelf)
            if app.desk_editor.field is not None:           # Android, upright
                from .android import desk_touch
                desk_touch.draw(self, c, app, app.desk_editor, back)
            elif getattr(app, "build", "") == "android" and getattr(getattr(app, "input", None), "last_device", "") == "touch":
                from .android import desk_touch
                desk_touch.draw_side(c, app, app.desk_editor, back)
            else:
                desk_look.draw_editor(c, app.desk_editor, back)
            self._overlays(c, app)
            return
        if getattr(app, "waking", None) is not None and wake.draw(self, c, app):       # the console, before its shelf
            self._overlays(c, app)
            return
        if getattr(app, "studio_move", None) is not None and studio_move.draw(self, c, app):   # the cart on its way there / back
            self._overlays(c, app)
            return
        if getattr(app, "studio", None) is not None:   # the cart studio has the whole screen
            if app.studio.game is None:                # the Console Editor (console_editor.py)
                from .console_editor import draw as draw_editor
                draw_editor(self, c, app, app.studio)
                self._overlays(c, app)
                return
            from .studio import draw as draw_studio
            draw_studio(self, c, app, app.studio)
            self._overlays(c, app)
            return
        self.art.focus = app.game.key if app.mode == "shelf" and app.game else None
        from . import art as art_module
        art_module.DRAFT[0] = bool(getattr(app, "carts_moving", app.animating)) and not app.menu   # see art.draft
        art_module.EXACT_LEFT[0] = 2
        still_menu = (app.menu is not None and not getattr(app.menu, "preview", False) and not getattr(app.menu, "panel", False)
                      and not app.entry and not app.wizard)
        if not still_menu:
            self._backdrop = None
        elif self._backdrop is not None:
            c.blit(self._backdrop, (0, 0))
            self._overlays(c, app)
            return
        if still_menu:
            # slot's menu sits on the darkened desk alone: no carts, no bar (2026-11-20)
            bg = self.background(None if app.mode == "home" else app.shelf)
            made = self._backdrop_made(app)
            kept = self._backdrop_kept
            if made is not None and kept is not None and kept[0] is bg and kept[1] == made:
                # the same backdrop as the last opening (SP perf.log 2026-11-27: every START menu's first frame drew 3.4 screens,
                # 81-94 ms against 45): the kept picture, word for word the one below would make
                c.blit(kept[2], (0, 0))
                self._backdrop = kept[2].copy()      # (its own copy: _panel paints the panel into _backdrop)
                self._panel_in_backdrop = None
                bin_drop.draw(c, app)               # (as the end of draw)
                self._overlays(c, app)
                return
            self._dim_backdrop(c, app, bg)
            self._backdrop = c.copy()
            self._panel_in_backdrop = None
            self._backdrop_kept = (bg, made, self._backdrop.copy()) if made is not None else None
        elif self.w * 2 < self.h * 3 and not NORMAL_LAYOUT[0]:   # (= compact_look.is_compact; the d-pad handhelds never)
            # narrower than 3:2 (Android: the Flip's cover screen, square / 4:3 handhelds): the owner's "cover B"
            # compact view replaces the shelf / Systems scene only (compact_look.py). Never true on the SP (exactly
            # 3:2), 16:9 or wider canvases; everything above (menus, search, studio...) and the overlays are unchanged.
            from . import compact_look
            compact_look.draw(self, c, app)
            self._demo_note(c, app)
        else:
            self.wall_dy = 0                   # the normal shelf: the house wall as drawn (compact_look moves it)
            from .gpu_carts import GPU         # turned carts on the GPU (gpu_carts.py): plain shelf frames only
            GPU.begin(app, self._plain(app))
            if self._on_layers(c, app):
                return
            self._scene(c, app)
            c = GPU.after(c)                   # (the clear layer above the GPU's carts, if this frame has any)
            self._demo_note(c, app)
            line = getattr(app, "ffmpeg_line", None)
            if line is not None and line.state is not None:
                line.draw(c, app)              # PC: "Video previews need FFmpeg ... Get it?" (pc/ffmpeg_line.py)
        bin_drop.draw(c, app)                  # in front of the shelf and the bar
        self._overlays(c, app)

    def _on_layers(self, c, app) -> bool:
        """The moving shelf / Systems page as a list of blits the graphics chip puts together (gpu_layers.py).
        False = nothing done: drawn on the canvas as always."""
        from .gpu_carts import GPU
        plain = GPU.active or app.mode == "home" and self._plain(app, True) and GPU.ready()
        if not plain and self._notice(app) and self._plain(app, True) and gpu_layers.wanted(app, c, GPU):
            GPU.begin(app, True)               # (a message or a level card: laid over the carts here)
            plain = GPU.active
        if not plain or not gpu_layers.wanted(app, c, GPU):
            return False
        layers = gpu_layers.Layers(c.get_size())
        try:
            self._scene(layers, app)
            self._demo_note(layers, app)
            bin_drop.draw(layers, app)
            layers.over_carts()
            self._overlays(layers, app)
        except Exception as exc:  # noqa: BLE001 - whatever it is: drawn on the canvas instead, where a real fault shows as always
            gpu_layers.refused(f"{type(exc).__name__}: {exc}")
            GPU.begin(app, self._plain(app))
            return False
        GPU.take(layers, c)
        return True

    def unseen(self, app) -> bool:
        """The shelf as it would be shown now, put together by the graphics chip under the canvas's own picture (preload.first_scroll).
        False: the chip didn't take it."""
        from . import art as art_module
        from .gpu_carts import GPU
        layers = gpu_layers.Layers(app.canvas.get_size())
        saved = self._lift, self.art.focus, art_module.DRAFT[0], art_module.EXACT_LEFT[0]
        self._fm = {}
        GPU.begin(app, True)
        try:
            self._scene(layers, app)
            GPU.take(layers, app.canvas)
            GPU.covered = True
            return GPU.present()
        finally:
            GPU.covered = GPU.active = GPU.split_done = False
            GPU.layers, GPU.jobs = None, []
            self._fm = None
            self._lift, self.art.focus, art_module.DRAFT[0], art_module.EXACT_LEFT[0] = saved

    def _plain(self, app, notices: bool = False) -> bool:
        """Nothing but the shelf (or the Systems page) on this frame; `notices`: a message or a level card may be there."""
        return (app.menu is None and not app.entry and not app.wizard and not getattr(app, "whats_new", None)
                and getattr(app, "jump_tab", None) is None and not self._over_shelf(app, notices) and not self._shade_over(app))

    def _over_shelf(self, app, notices: bool = False) -> bool:
        """Something that may be drawn over the carts after them (toast, level card, a game going to the bin, the PC's
        extras): the turned carts stay on the CPU that frame (gpu_carts decal mode draws them last). `notices`: without the toast
        and the level card, which a frame put together by the chip lays over them (gpu_layers.Layers.over_carts)."""
        if getattr(app, "back", None) is not None or getattr(app, "build", "") == "pc" or bin_drop.now(app) is not None:
            return True
        return not notices and self._notice(app)

    @staticmethod
    def _notice(app) -> bool:
        """A message or a level card is up."""
        if app.toast:
            return True
        levels = getattr(app, "levels", None)
        for lv in (getattr(levels, "latest", None) if levels is not None else None, getattr(app, "level_popup", None)):
            if lv:
                from .osd import alpha             # (only once a level was changed: osd stays out of the start-up imports)
                if alpha(lv, time.monotonic()) > 0:
                    return True
        return False

    @staticmethod
    def _shade_over(app) -> bool:
        """Something darkens or covers the finished frame (App.render, after this one's drawing): the idle spotlight, the
        screensaver, the quick switcher, the filter picker, a lock, MENU's controls, the picture kept over the shelf after a
        game (_held: two carts stood alone on the dark until the eject), the start-up logo (opening). The GPU's carts come last, so
        they stood there bright and uncovered (the spotlight, 2026-12-22): the CPU draws them on the canvas meanwhile."""
        if any(getattr(app, k, None) for k in ("lamp", "switcher", "filter_pick", "lock_shown", "code_entry", "combo_entry",
                                               "kiosk_screen", "_held", "opening")) or getattr(getattr(app, "saver", None), "active", False):
            return True
        held = getattr(app, "menu_held", None)
        return held is not None and held.stage(time.monotonic()) == "overlay"

    @staticmethod
    def _typing(app) -> bool:
        """The pad's / remote's / mouse's keyboard is up (a finger's has its own page: android/touch_entry.py)."""
        inp = getattr(app, "input", None)
        return bool(app.entry) and not (getattr(inp, "remote", False) and inp.last_device == "touch")

    def _keyboard_ground(self, c, app) -> None:
        """The kiosk cards' dark ground, and the page that is typed for."""
        c.fill((2, 2, 4))
        names, menu = [], app.menu
        while menu is not None and len(names) < 2:
            names.insert(0, menu.title)
            menu = menu.parent
        if names:
            t = text(P(15), ellipsize("  >  ".join(names), font(P(15)), c.get_width() - P(40)), (150, 152, 160))
            c.blit(t, (c.get_width() // 2 - t.get_width() // 2, P(20) - t.get_height() // 2))

    def _overlays(self, c, app) -> None:
        frame_times.cut("page")                    # (frame_times: what this frame drew since the last cut)
        info = getattr(getattr(app, "remote", None), "latest", None) or {}
        top = not self._status_low(app)            # what the level card (top right since 2026-12-18) shares the corner with
        self._status_top = ("busy" if info.get("busy") else "ssh" if info.get("ssh") else "") if top else ""
        low_job = self._about_page(app)            # a page with the game's window top right: the art pill goes bottom right
        if app.job and not low_job:
            self._job(c, app.job.progress, bench=self._status_bench(app))
        if app.menu and not self._typing(app) and not app.wizard:   # button setup first: a first start opens both (welcome
            self._menu(c, app)                                         # page + setup), and the setup gets the presses (RG35XX SP 12-15)
        if app.job and low_job:
            self._job(c, app.job.progress, right=self.w - P(16) - self._status_width(info))
        if app.entry:
            inp = getattr(app, "input", None)
            if getattr(inp, "remote", False) and inp.last_device == "touch":   # Android and a finger
                from .android import touch_entry
                touch_entry.draw(c, app)
            else:
                self._keyboard(c, app)
        if getattr(app, "whats_new", None) is not None:
            from . import whats_new
            whats_new.draw(c, app)                 # the "New in X" card after an update (it waits while a menu is open)
        if app.toast:
            self._toast(c, app)
        shown = [lv for lv in (app.levels.latest if getattr(app, "levels", None) else None,
                               getattr(app, "level_popup", None)) if lv]
        self._remote_status(c, app)                # (first: the level card goes beside the >_ chip, over the amber pill)
        if shown:
            self._level_popup(c, max(shown, key=lambda lv: lv[2]))   # the newest change
        frame_times.cut("overlays")

    def _level_popup(self, c, latest) -> None:
        """Volume / brightness / night light, shown when the device's keys change a level
        (osd.py) or MENU + L/R changes the night light. The card of the owner's option C (2026-11-21; it used to be slot's dark
        strip across the top), top right since 2026-12-18 (centred, it covered the page title at 640 wide)."""
        from .osd import alpha
        a = alpha(latest, time.monotonic())
        if a <= 0:
            return
        kind, target = latest[0], max(0, min(100, latest[1]))
        card = self._level_card(kind, self._level_value(kind, target, time.monotonic()))
        # top right (owner, 2026-12-18: centred, it covered the page title on the 640-wide RG35XX SP; the in-game bar is top right
        # too). Never lower than the header: moved down it covered the START tiles (SP 5, 2026-12-18). With the >_ chip: a little
        # smaller, beside it. With the amber "don't power off" pill (too wide to share the corner): over it while the card shows.
        right = self.w - P(14)
        if self._status_top == "ssh":
            card = pygame.transform.smoothscale(card, (card.get_width() * 9 // 10, card.get_height() * 9 // 10))
            right = self.w - P(16) - self._status_chip().get_width() - P(8)
        at = (right - card.get_width(), P(14))
        if self._status_top == "busy":            # (the card's own ground lets a little through: the pill must not show under it)
            under = pygame.Surface(card.get_size(), pygame.SRCALPHA)
            pygame.draw.rect(under, (18, 19, 26), under.get_rect(), border_radius=P(14))
            under.set_alpha(int(255 * a))
            c.blit(under, at)
        card.set_alpha(int(255 * a))
        c.blit(card, at)

    # -- SSH connected / SD card busy (owner 2026-11-22: "I want to know when I am safe to
    #    reboot"; chose option B: top right on every screen). Data: app.remote.latest
    #    (remote_status.py, the features session): {"ssh": n, "busy": bool, "why": ...}.
    STATUS_AMBER = (240, 168, 48)
    _status_top = ""          # "busy" / "ssh": what shows top right with the level card (_level_popup)

    @staticmethod
    def _status_low(app) -> bool:
        """Screens whose top right is taken (Cart Editor header, search box) show
        the status bottom right instead, where they have room."""
        return any(getattr(app, k, None) is not None for k in ("studio", "search")) or Renderer._about_page(app)

    @staticmethod
    def _about_page(app) -> bool:
        """A page with the game's / console's small window top right (game_pages.py): the status goes to the bottom right, on the
        hints' line (SP 4 2026-12-19: the amber pill covered the window)."""
        menu = getattr(app, "menu", None)
        return menu is not None and getattr(menu, "about", None) is not None and getattr(app, "entry", None) is None

    def _status_where(self, app) -> str:
        info = getattr(getattr(app, "remote", None), "latest", None) or {}
        if info.get("busy") and not self._status_low(app):
            return "top-busy"
        return ""

    def _status_bench(self, app):
        """The Cart Editor: the status' right edge, beside its panel at the top of the bench (else None). Bottom right it covered the
        Whole shelf row's buttons (owner 2026-12-24), and saving is just what the editor does."""
        st = getattr(app, "studio", None)
        if st is None or getattr(st, "game", None) is None:          # (the Console Editor has no game: bottom right as before)
            return None
        from . import studio
        return self.w - P(720) + P(studio.PANEL_X) - P(12)

    def _status_reserve(self, app) -> int:
        """How much of the hint row's right end the bottom-right status takes (search, Cart Editor): ml.hints stays clear of it."""
        info = getattr(getattr(app, "remote", None), "latest", None) or {}
        if not self._status_low(app) or self._status_bench(app) is not None or not (info.get("ssh") or info.get("busy")):
            return 0
        w = P(16) + P(12)
        if info.get("ssh"):
            w += self._status_chip().get_width() + P(8)
        if info.get("busy"):
            w += self._status_pill(True).get_width()
        return w

    def _hint_strip(self, c, items, mid, record) -> None:
        """_hints for a frame the graphics chip puts together: the row as one picture, kept while its line stays the same."""
        from .art import TEXT_SCALE
        y = (P(462) if mid is None else mid) - P(20)
        key = ("hints", tuple(items), hint_keys.DEVICE[0], mid, TEXT_SCALE[0], self.w, scale.S, self._status_edges(1.0))
        kept = self.__dict__.setdefault("_hint_strips", {})
        got = kept.get(key)
        if got is None:
            pic = pygame.Surface((self.w, P(40)), pygame.SRCALPHA)
            page = pygame.Surface((self.w, self.h), pygame.SRCALPHA)     # (drawn at its own place, so nothing in _hints changes)
            self._hints(page, items, mid, record=False)
            pic.blit(page, (0, -y), special_flags=pygame.BLEND_RGBA_ADD)
            if len(kept) > 8:
                kept.clear()
            got = kept[key] = (pic, (self._fm or {}).get("status_k"))
        c.blit(got[0], (0, y))
        if got[1] is not None and self._fm is not None:
            self._fm["status_k"] = got[1]

    def _remote_status(self, c, app) -> None:
        remote = getattr(app, "remote", None)
        info = getattr(remote, "latest", None) or {}
        ssh, busy = bool(info.get("ssh")), bool(info.get("busy"))
        if not (ssh or busy):
            return
        low = self._status_low(app)
        y = (self.h - P(8) - P(26) if self._about_page(app) else self.h - P(18) - P(26)) if low else P(16)
        x = self.w - P(16)
        bench = self._status_bench(app)
        if bench is not None:
            x, y = bench, P(14)
        beside = None if low else add_system.extra_left(self, c.get_width(), getattr(app, "menu", None))
        if beside is not None:                 # a page with a system's picture top right (This system, Shelves): the status
            x, low = beside - P(8), True       # sits left of it, short (SP 4 2026-12-19: the long pill covered the picture)
        limit = 0 if self._status_low(app) else self._status_limit(c, app)   # what the top row must stay right of
        chip = self._status_chip() if ssh else None
        if busy and not low and x - (chip.get_width() + P(8) if chip else 0) - self._status_pill(False).get_width() < limit:
            low = True                         # the long words would reach the side panel / a page's title (SP 4, Largest)
        under = False
        if busy and chip is not None and x - chip.get_width() - P(8) - self._status_pill(low).get_width() < limit:
            under = True                       # (640 at Largest beside the side panel: the >_ chip goes under the pill)
        if chip is not None:
            if under:
                c.blit(chip, (x - chip.get_width(), y + P(30)))
            else:
                x -= chip.get_width()
                c.blit(chip, (x, y + P(2)))
                x -= P(8)
        if busy:
            pill = self._status_pill(low)
            x -= pill.get_width()
            c.blit(pill, (x, y))

    def _status_limit(self, c, app) -> int:
        """The left limit of the top-right status: the right edge of This game / This system's side panel, or of the keyboard
        page's centred title (SP 4 2026-12-19, Largest: the long pill lapped over both)."""
        menu = getattr(app, "menu", None)
        if self._typing(app):
            names = []
            while menu is not None and len(names) < 2:
                names.insert(0, menu.title)
                menu = menu.parent
            if names:
                tw = min(font(P(15)).size("  >  ".join(names))[0], c.get_width() - P(40))
                return c.get_width() // 2 + tw // 2 + P(8)
            return 0
        if menu is not None and getattr(menu, "panel", False):
            from .ingame import screen
            return screen.PANEL_W + 2 + P(8)
        return 0

    def _status_chip(self) -> pygame.Surface:
        """SSH connected: a small grey terminal chip, >_ in a rounded box (quiet)."""
        chip = getattr(self, "_chip_ssh", None)
        if chip is None:
            grey = (150, 152, 160)
            chip = pygame.Surface(scale.size(34, 22), pygame.SRCALPHA)
            pen = Pen(chip)                    # drawn in the handheld's units (project B)
            pen.rect((18, 19, 26, 210), (0, 0, 34, 22), border_radius=6)
            pen.rect(grey, (0, 0, 34, 22), 1, border_radius=6)
            pen.lines(grey, False, [(9, 7), (14, 11), (9, 15)], 2)
            pen.line(grey, (17, 15), (24, 15), 2)
            self._chip_ssh = chip
        return chip

    def _status_pill(self, low: bool = False) -> pygame.Surface:
        """SD card busy: an amber pill with an SD-card icon, obvious at a glance. `low` (bottom right, beside a screen's hints:
        search, Cart Editor): the short words, so the hints keep their room (2026-12-18, SP 4: the long pill covered SELECT
        Close on search at Largest; at 640 even at Medium)."""
        from .art import TEXT_SCALE
        key = (low, TEXT_SCALE[0])
        cache = self.__dict__.setdefault("_pill_busy", {})
        pill = cache.get(key)
        if pill is None:
            ink = (40, 28, 10)
            words = text(P(15), "Don't power off" if low else "Saving to SD card - don't power off", ink)
            pill = pygame.Surface((words.get_width() + P(44), P(26)), pygame.SRCALPHA)
            pygame.draw.rect(pill, self.STATUS_AMBER, pill.get_rect(), border_radius=P(13))
            pen = Pen(pill)
            x, y = 12, 5
            pen.polygon(ink, [(x, y + 3), (x + 3, y), (x + 12, y), (x + 12, y + 15), (x, y + 15)])
            for k in range(3):
                pen.rect(self.STATUS_AMBER, (x + 4 + k * 3, y + 2, 2, 4))
            pill.blit(words, (P(32), P(13) - words.get_height() // 2))
            cache[key] = pill
        return pill

    LEVEL_NAMES = {"volume": "Volume", "brightness": "Brightness", "warmth": "Night light"}
    # The glide to each new value takes the same time, whatever the frame rate (SP level plan, step d; owner 2026-11-24:
    # "the slider animation still stutters on several presses in a row"). It used to close 14x the frame's time of the
    # gap each frame: uneven when frames are uneven, and a new press mid-way started a slower curve.
    LEVEL_GLIDE = 0.2

    def _level_value(self, kind: str, target: int, now: float) -> float:
        """The value the card shows now: on its way from where it was to `target`, LEVEL_GLIDE seconds for each new one."""
        g = self._level_glide
        if g is None or g[0] != kind:
            g = (kind, target, target, now)                       # a new card: at once
        elif g[2] != target:
            g = (kind, self._glide_at(g, now), target, now)       # a new value: from where it is now
        self._level_glide = g
        return self._glide_at(g, now)

    def _glide_at(self, g, now: float) -> float:
        u = (now - g[3]) / self.LEVEL_GLIDE
        return g[2] if u >= 1 else g[1] + (g[2] - g[1]) * ease_out_cubic(max(0.0, u))

    def level_moving(self, now: float) -> bool:
        """The card's value is still gliding (the app draws at full speed meanwhile)."""
        g = self._level_glide
        return g is not None and g[1] != g[2] and now - g[3] < self.LEVEL_GLIDE

    def _level_card(self, kind: str, value: float) -> pygame.Surface:
        """The card for this value (on its way it isn't whole): the last one again when nothing changed; else its fixed parts
        (made once per kind) with the blocks and the percentage. The SP built all of it every frame while the card was up."""
        value = round(max(0.0, min(100.0, float(value))), 1)
        key = (kind, value, scale.S, scale.ART)
        last = self._level_parts.get("last")
        if last is not None and last[0] == key:
            return last[1]
        whole = int(round(value))
        base_key = (kind, kind == "volume" and whole == 0, scale.S, scale.ART)
        base = self._level_parts.get(base_key)
        if base is None:
            base = self._level_parts[base_key] = self._level_base(kind, whole)
        card = base.copy()
        self._level_blocks(card, value)
        self._level_parts["last"] = (key, card)
        return card

    def _level_base(self, kind: str, value: int) -> pygame.Surface:
        """Owner's choice 2026-11-21 (option C, replacing slot's dark strip): a card centred at
        the top in the menu look: a coloured chip with the icon (blue speaker, yellow sun,
        orange moon), the level's name, 16 blocks that light up in cream, and the percentage.
        This is the card without the blocks and the percentage (`value` only says whether the sound is off)."""
        import math
        from . import menu_look as ml
        w, h = 400, 48                          # handheld units: drawn through a Pen (project B)
        card = pygame.Surface(scale.size(w, h), pygame.SRCALPHA)
        pen = Pen(card)
        pen.rect((18, 19, 26, 236), (0, 0, w, h), border_radius=14)
        chip_col = {"volume": ml.colour(3), "brightness": ml.colour(1)}.get(kind, (236, 140, 50))
        chip = pygame.Rect(10, 10, 28, 28)
        pen.rect(chip_col, chip, border_radius=8)
        cx, cy, ink = chip.centerx, chip.centery, ml.INK
        if kind == "volume":
            pen.rect(ink, (cx - 8, cy - 4, 5, 8))
            pen.polygon(ink, [(cx - 4, cy - 4), (cx + 3, cy - 9), (cx + 3, cy + 9), (cx - 4, cy + 4)])
            if value == 0:     # muted: a small cross instead of the sound wave
                pen.line(ink, (cx + 5, cy - 3), (cx + 10, cy + 3), 2)
                pen.line(ink, (cx + 10, cy - 3), (cx + 5, cy + 3), 2)
            else:
                pen.arc(ink, (cx, cy - 7, 12, 14), -1.0, 1.0, 2)
        elif kind == "brightness":
            pen.circle(ink, (cx, cy), 5)
            for j in range(8):
                ang = j * math.pi / 4
                pen.line(ink, (cx + 8 * math.cos(ang), cy + 8 * math.sin(ang)),
                         (cx + 11 * math.cos(ang), cy + 11 * math.sin(ang)), 2)
        else:   # night light: a crescent moon
            pen.circle(ink, (cx, cy), 9)
            pen.circle(chip_col, (cx + 5, cy - 4), 8)
        hh = card.get_height()
        name = text(P(16), self.LEVEL_NAMES.get(kind, kind.capitalize()), ml.GREY)
        card.blit(name, (P(48), hh // 2 - name.get_height() // 2))
        return card

    @staticmethod
    def _level_blocks(card: pygame.Surface, value: float) -> None:
        """The 16 blocks and the percentage, on the card's fixed parts. The block the level ends in is lit from the left as far
        as the level reaches, while the card glides and at rest (owner's pick, 2026-11-30: "Part-lit"; 55 % = 8 blocks and 4/5
        of the ninth). It used to light whole blocks only, rounded."""
        from . import menu_look as ml
        pen, h, hh = Pen(card), 48, card.get_height()
        blocks, bw, gap, x0 = 16, 9, 3, 150
        reach = blocks * max(0.0, min(100.0, value)) / 100
        lit = int(reach)
        for j in range(blocks):
            pen.rect(ml.CREAM if j < lit else ml.LINE, (x0 + j * (bw + gap), h // 2 - 9, bw, 18), border_radius=3)
        part = round(bw * (reach - lit))
        if lit < blocks and part >= 1:
            pen.rect(ml.CREAM, (x0 + lit * (bw + gap), h // 2 - 9, part, 18), border_radius=min(3, part // 2))
        pct = text(P(17), f"{int(round(value))}%", ml.CREAM)
        card.blit(pct, (card.get_width() - P(14) - pct.get_width(), hh // 2 - pct.get_height() // 2))

    VIDEO_FOOT = 175   # a darker fade under the text at the bottom (0-255 at the very bottom)
    VIDEO_FOOT_TOP = 330   # where that fade starts (just under the shelf)

    def _video_backdrop(self, c, player) -> None:
        """Video snaps behind the shelf (video.py, 2026-11-22). ffmpeg sends full-screen frames
        already blurred and darkened (video.DIM); the foot fade is added once per new frame, so a
        frame is one plain copy (the Python blur + full-screen blends cost ~58 ms on the SP)."""
        frame = player.frame()
        if frame is None:
            return
        # a darker fade up from the bottom under the title, hints, clock and battery (UI design
        # session, 2026-11-22: a bright video, e.g. a white sky, washed that text out)
        foot = getattr(self, "_video_foot", None)
        if foot is None or foot.get_width() != self.w:
            top = P(self.VIDEO_FOOT_TOP)
            foot = self._video_foot = pygame.Surface((self.w, self.h - top), pygame.SRCALPHA)
            for y in range(self.h - top):
                k = min(1.0, y / ((self.h - top) * 0.6))
                pygame.draw.line(foot, (0, 0, 0, int(self.VIDEO_FOOT * k)), (0, y), (self.w, y))
        done = getattr(self, "_video_done", None)
        if done is None or done[0] is not player or done[1] != player.seq:
            img = frame if frame.get_size() == (self.w, self.h) else pygame.transform.scale(frame, (self.w, self.h))
            img = img.copy()
            img.blit(foot, (0, P(self.VIDEO_FOOT_TOP)))
            done = self._video_done = (player, player.seq, img)
        img = done[2]
        alpha = player.alpha(time.monotonic())
        if alpha < 255:          # fading in (0.35 s): the only frames that blend
            img.set_alpha(alpha)
            c.blit(img, (0, 0))
            img.set_alpha(None)
        else:
            c.blit(img, (0, 0))

    def _wall(self, back: pygame.Surface, placements) -> pygame.Surface:
        """The background with its stickers, posters and window light already on it, kept: one opaque blit a frame instead of a
        shadow and an alpha blit per wall item (SP 6, 0.9.18 t1: 4 posters + 3 stickers were +3.6 ms a moving frame). Made again
        only when the wall changes: a placement, a poster made on its thread (poster_look.MADE), posters or the window turned on or
        off, the canvas scale. A rotating poster's crossfade is drawn live (it changes every frame)."""
        from . import poster_look, window_light
        if poster_look.STATE["on"] and poster_look.fading(placements):
            c = back.copy()
            desk_look.draw_stickers(c, placements)
            return c
        key = (id(back), back.get_size(), scale.S, bool(poster_look.STATE["on"]), bool(window_light.ON[0]), poster_look.MADE[0],
               tuple((p.sticker, p.x, p.y, getattr(p, "angle", 0), getattr(p, "size", 1.0),
                      getattr(p, "shape", ""), getattr(p, "art", "")) for p in placements))
        got = self._walls.get(key)
        if got is not None and got[0] is back:         # (the very background it was made on: an id can come back after a clear)
            return got[1]
        kept = back.copy()
        desk_look.draw_stickers(kept, placements)
        self._walls.pop(key, None)
        if len(self._walls) >= 2:                      # this shelf's and the one it's sliding from (each a whole screen)
            self._walls.pop(next(iter(self._walls)))
        self._walls[key] = (back, kept)
        return kept

    def _scene(self, c: pygame.Surface, app) -> None:
        shelf = app.shelf
        home = app.mode == "home"
        fade = 0.0
        frame: dict = {}
        player = getattr(app, "video", None) if not home else None
        behind = player is not None and getattr(player, "behind", False)
        if not (behind and player.frame() is not None and player.alpha(time.monotonic()) >= 255):
            back = self.background(None if home else shelf)                # (a full video covers it)
            wall = _wall_now(app)
            if wall and self.theme.scene in ("desk", "wall"):   # stickers (desk_look.py): desk or house wall
                back = self._wall(back, wall)
            c.blit(back, (0, 0))
        if behind:
            self._video_backdrop(c, player)
        if app.wizard:
            self._wizard(c, app)
            return
        if shelf is None:
            self._empty(c, app)
        else:
            ease = 1 - (1 - app.shelf_t) ** 3
            off = int((1 - ease) * app.shelf_dir * P(120))
            # the theme editor sits on the right: move the shelf aside to keep it in view
            aside = -P(175) if app.menu is not None and getattr(app.menu, "preview", False) and getattr(app.menu, "hold", None) is None else 0
            off += aside
            # the shelf (room.py): one blit, before the bottom bar (it reaches behind it). A sliding one: its carousel draws the board, so
            # the Systems page has the one board (owner 2026-11-26, a second piece past the "+" bay); an empty shelf's: both ends in view
            from . import room
            motion, back = wall_scene.motion_of(self), self.background(None if home else shelf)
            if self.theme.scene not in ("wall", "desk"):
                room.plank(c, self.theme.wood())
            elif motion != "sliding" or not shelf.games and not home:
                band, y = room.band(back, self.theme.wood(), ends=motion != "off")
                c.blit(band, (0, y))
            frame_times.cut("background")
            bar = self.bar_visible(app)
            # an insert / eject uses the bar's cartridge entry: show it, sliding in if hidden
            slide = self._bar_slide(app, bar)
            self._lift = P(TEXT_LIFT) if (bar or slide is not None) else 0   # keep text clear of the bar
            # owner 2026-11-22 (option A): with the bar showing, the hints sit in a row just above it,
            # so the title moves up a little more to make room
            if bar and self.cfg.show_hints:
                self._lift += P(HINT_LIFT)
            self.bar_top = self.h - bar_height(self.theme, self.bar_system(app)) - bar_top_h(self.theme) + (slide or 0) \
                if bar or slide is not None else self.h                      # (the 3D look's sliding board stays behind the bar)
            hint_mid = (self.h - bar_height(self.theme, self.bar_system(app)) - bar_top_h(self.theme) - P(12)) if bar else None
            show_hints = not self._finger_row(app, c, bar, slide, bar_height) and self.cfg.show_hints
            if not (bar or slide is not None):
                self.slot_moving = False   # no bar on screen: nothing to slide (keeps idle frames slow)
            if bar or slide is not None:
                draw_bar_back(c, self.theme, slide or 0, self.bar_system(app), self.bar_cart_w(app),
                              self.slot_width(app), fade_from=self._fade_from(app), door=slot_door.state(app, self.theme, self.bar_system(app)), renderer=self)
            frame_times.cut("bar_back")
            if home:
                self._consoles(c, app, aside)
                frame_times.cut("covers")
                self._home_title(c, app)
                if show_hints:
                    self._hints(c, HOME_COLOUR_HINTS if app.console_colours_here() else HOME_HINTS, hint_mid)
            else:
                frame = self._media(c, app, shelf, off)
                from .gpu_carts import GPU
                c = GPU.after(c)               # turned carts on the GPU: what follows goes on the layer above them
                frame_times.cut("covers")
                fade = frame.get("fade", 0.0)
                name_alpha = self._name_alpha(app, shelf)
                # the title steps aside while a game goes in or comes out
                above_bar = bar or slide is not None
                # above the bar the name takes the line under the title: that line (which also
                # names the system) fades out meanwhile and back after
                self._title(c, app, shelf, off, ease * self._title_alpha(app), narrow=bool(aside),
                            sub_alpha=1 - name_alpha if above_bar else 1.0)
                if name_alpha > 0:
                    bar_top = self.h - bar_height(self.theme, self.bar_system(app)) + (slide or 0)                         if above_bar else None
                    self._shelf_name(c, app, shelf, name_alpha, bar_top)
                hints = SEARCH_HINTS if shelf.id == "search" else SHELF_HINTS
                if shelf is getattr(app, "store_shelf", None):          # "Get more ports" (port_store_ui)
                    from . import port_store_ui
                    hints = port_store_ui.hints(app)
                    port_store_ui.header(self, c, app, shelf)
                if app.game is not None and _program(app, app.game):       # PC: a program is opened, not played
                    hints = (("A", "Open"), *hints[1:])
                if app.playing is not None:
                    from . import slot_show
                    if slot_show.chosen(app):
                        hints = slot_show.hints(hints)
                if not shelf.games and empty_shelf.shows(app, shelf):
                    empty_shelf.draw(self, c, app, shelf, off)
                    hints = empty_shelf.hints(app)
                if getattr(app, "poster_pick", None) is not None:          # choosing a poster's game (poster_pick.py)
                    from . import poster_pick
                    hints = poster_pick.hints(app)
                    poster_pick.draw_banner(c, app.poster_pick, hints[1][1] == "All games")
                chip = slide is None and time_chip.shown(app)
                if chip:
                    time_chip.draw(c, app, self._middle[0] if self._middle else self.w / 2, hint_mid if bar else P(time_chip.Y))
                if not bar and slide is None:   # the bar (even sliding in) takes their place
                    if name_alpha <= 0 and not chip and shelf is not getattr(app, "store_shelf", None):   # (the store's game-files line there)
                        self._dots(c, app)
                    if show_hints:
                        self._hints(c, hints)
                elif bar and show_hints and not chip:
                    # above the bar (slide is 0, not None, while a cart goes in / out of a bar that
                    # always shows: the doors play then); the fading shelf name borrows the line
                    self._bar_hints(c, app, hints, hint_mid, slide is None and name_alpha <= 0)
        frame_times.cut("text")
        bar = shelf is not None and not app.wizard and self.bar_visible(app)
        slide = self._bar_slide(app, bar) if shelf is not None and not app.wizard else None
        self._header(c, app, None if home else shelf, status=not bar and slide is None)
        frame_times.cut("top_bar")
        if bar or slide is not None:
            draw_bar_front(c, self, self.theme, self.battery(), self.charging(), slide or 0,
                           closed=frame.get("closed", False), flash=frame.get("flash", 0.0),
                           system_id=self.bar_system(app), quiet=frame.get("quiet", False),
                           cart_w=self.bar_cart_w(app), slot_w=getattr(self, "_slot", None) and self._slot[0],
                           fade_from=self._fade_from(app), door=slot_door.state(app, self.theme, self.bar_system(app)),
                           doors=slot_door.wanted(app, self.theme))
            if app.playing is not None:
                from . import slot_show
                slot_show.light(self, c, app)
        frame_times.cut("bar_front")
        if fade > 0:  # launching a game: everything goes to black
            from .gpu_carts import GPU
            GPU.fade(fade)                        # (the GPU's carts, drawn after this canvas, darken with it)
            if isinstance(c, gpu_layers.Layers):
                c.shade(int(255 * min(1.0, fade)))
                return
            veil = pygame.Surface((self.w, self.h))
            veil.fill((0, 0, 0))
            veil.set_alpha(int(255 * min(1.0, fade)))
            c.blit(veil, (0, 0))
        frame_times.cut("fade")

    def _finger_row(self, app, c, bar, slide, bar_height) -> bool:
        """Android + a finger: the buttons at the bottom right are there instead of the hints (android/side_row.py; the
        pointer draws them). Makes them for this frame."""
        self.side_row = None
        if not pointer.ACTIVE[0] or not pointer.Pointer._touch(app):
            return False
        from .android import side_row
        if not side_row.wanted(app, c):
            return False
        top = self.h - bar_height(self.theme, self.bar_system(app)) if bar or slide is not None else None
        row = side_row.Row(app, c, top)
        if app.pointer._carousel(app) and app.pending is None and (bar or slide is None):
            self.side_row = row
        self._middle = row.title
        self._lift = P(TEXT_LIFT) if bar or slide is not None else 0      # no hints above the bar to keep clear of
        return True

    def _carousel(self, c, n, cam, off, widest, get, key, rests):
        """Draw n consoles around cam; get(i, scale, dim) returns each surface; key(i): what it is, rests(i): the heights
        it rests at, chosen and beside (their shadows, room.py)."""
        s2 = widest * NEIGHBOUR + P(14)
        s1 = widest * 0.5 + widest * NEIGHBOUR * 0.5 + P(22)
        cx = self.w / 2 + off
        items = []
        for i in range(max(0, int(cam) - 5), min(n, int(cam) + 6)):
            d = i - cam
            ad = abs(d)
            near = min(ad, 1.0)
            x = cx + math.copysign(s1 * near + s2 * max(ad - 1, 0), d)
            if x < -widest or x > self.w + widest:
                continue
            scale = 1 - (1 - NEIGHBOUR) * near
            items.append((ad, x, get(i, scale, ad > 0.5), 16 * (1 - near), i))
        if self.theme.real_shelf() != "off" and n:                  # the real shelf: the sliding board; which consoles show between its ends
            items = wall_scene.carousel(self, c, n, cam, cx, s2, get, items)
        from . import room                                          # soft shadows, foot lines and reflections
        room.consoles(c, self.consoles, items, key, rests, still=getattr(self, "_look_p", 1.0) in (0.0, 1.0))
        for ad, x, surf, lift, i in sorted(items, key=lambda t: -t[0]):
            w, h = surf.get_size()
            pic = pointer.squeezed(surf, "item", i)                 # Android: under a finger
            c.blit(pic, (x - w / 2, P(FLOOR) - h - pxf(lift)) if pic is surf else
                   (x - pic.get_width() / 2, P(FLOOR) - h / 2 - pic.get_height() / 2 - pxf(lift)))
            pointer.hit((x - w / 2, P(FLOOR) - h - pxf(lift), w, h), "item", i)

    def _media(self, c, app, shelf, off):
        """The shelf's games, with animations (shelf_fx.py). Returns frame info (fade, bar)."""
        return draw_media(self, c, app, shelf, off)

    def _consoles(self, c, app, aside=0):
        shelves = app.shelves
        aspects = {s.id: self.consoles.aspect(s.id) for s in shelves}
        zoom = zoom_factor(self.cfg.systems_zoom)   # Systems size (X on this page)
        zoom = self.look_zoom(app, zoom)             # smaller on the Look pages
        widest = max(console_height(a) * a for a in aspects.values()) * zoom

        still = getattr(self, "_look_p", 1.0) in (0.0, 1.0)      # (else the whole page changes size: no height is a resting one)

        def get(i, scale, dim):
            sid = shelves[i].id
            h = console_height(aspects[sid]) * zoom
            return self.consoles.get(sid, h * scale, dim=dim, rest=(h * NEIGHBOUR if dim else h) if still else None)

        def rests(i):
            h = console_height(aspects[shelves[i].id]) * zoom
            return room.console_rests((h, h * NEIGHBOUR))

        from . import room
        self._carousel(c, len(shelves), app.home_cam, aside, widest, get, lambda i: shelves[i].id, rests)

    def _centered(self, c, words, size, y, colour, alpha=255, shadow=True, mid=None):
        """`mid`: (centre, width) when something else needs room on the line."""
        from .art import text
        words = ellipsize(words, font(size), mid[1] if mid else self.w - P(60))    # size and y: real pixels
        img = text(size, words, colour)
        x = mid[0] - img.get_width() / 2 if mid else (self.w - img.get_width()) / 2
        if shadow:
            gpu_layers.faint(c, text(size, words, (0, 0, 0)), (x + P(1), y + P(2)), int(140 * alpha / 255))
        if alpha < 255:
            gpu_layers.faint(c, img, (x, y), alpha)
        else:
            c.blit(img, (x, y))

    def _home_title(self, c, app):
        shelf = app.shelves[app.home_i]
        mid = self._middle
        self._centered(c, shelf.title, P(34), P(376) - self._lift, (250, 248, 240), mid=mid)
        n = len(shelf.games)
        sub = add_system.subtitle(app, shelf)          # the "+" bay says what it's for
        self._centered(c, sub or f"{n} game{'s' if n != 1 else ''}", P(20), P(412) - self._lift, (200, 198, 190),
                       shadow=False, mid=mid)

    def _title(self, c, app, shelf, off, ease, narrow=False, sub_alpha=1.0):
        """`narrow`: an editor panel covers the right, so fit the text to the left of it."""
        game = app.game
        if not game:
            return
        width, centre = (P(300), P(165)) if narrow else (self.w - P(60), self.w / 2)
        if narrow:
            off = 0
        elif self._middle is not None:
            centre, width = self._middle
        self._title_lines(c, app, shelf, off, ease, narrow, sub_alpha, game, width, centre)

    def _title_lines(self, c, app, shelf, off, ease, narrow, sub_alpha, game, width, centre):
        """The game's title and the line under it (system, position, time played)."""
        cached_text = text                   # (art.text: imported at the top)
        size = P(30) if narrow else P(34)
        words = ellipsize(game.title, font(size), width)
        img = cached_text(size, words, (250, 248, 240))
        shadow = cached_text(size, words, (0, 0, 0))
        x = centre - img.get_width() / 2 + off
        grow = img.get_height() - cached_text(size, words, (250, 248, 240), printed=True).get_height()   # Text size above 100 %: grows upwards (0 at 100 %)
        for s, dx, dy in ((shadow, P(1), P(2)), (img, 0, 0)):
            gpu_layers.faint(c, s, (x + dx, P(376) - self._lift + dy - int(grow * 0.8)), int(255 * ease) if s is img else int(140 * ease))

        sub = f"{file_names.name(game) if file_names.shown(app, game) else game.system.name}   {app.index + 1} / {len(shelf.games)}"
        if getattr(game, "store", None):         # a port from the private store, not on this handheld yet (port_store_ui)
            from . import port_store_ui
            sub = port_store_ui.sub_line(app, game)
        # owner's tidy-up 1A (2026-11-22): everything on this one line: system + count · play time · achievements
        played = played_text(time_chip.total(app, game.key))
        p = ra_progress.progress_for(game.key)
        trophies = None
        if p and p[1]:
            earned, total, award = p
            trophies = award.capitalize() if award in ("mastered", "completed", "beaten") and earned >= total                 else f"{earned}/{total} achievements"
        if played:   # never played: no time (owner, item 3: the time only)
            sub += f"   ·   {played[:-len(' played')] if trophies else played}"
        if trophies:
            sub += f"   ·   {trophies}"
        sf = font(P(20))
        simg = cached_text(P(20), ellipsize(sub, sf, width), (200, 198, 190))
        fav = app.state.is_favorite(game.key)
        total = simg.get_width() + (P(24) if fav else 0)
        sx = centre - total / 2 + off
        if fav:
            star(c, (sx + P(8), P(412) - self._lift + int(grow * 0.2)
                     + (simg.get_height() - cached_text(P(20), ellipsize(sub, sf, width), (200, 198, 190), printed=True).get_height()) // 2), P(9), (246, 196, 72))
            sx += P(24)
        gpu_layers.faint(c, simg, (sx, P(404) - self._lift + int(grow * 0.2)), int(255 * ease * sub_alpha))

    def _header(self, c, app, shelf, status=True):
        """A shelf's title top left. Clock and battery are always at the bottom (owner's
        request, 2026-11-19), and since 2026-11-21 (owner chose layout B: "I dont like it
        jumping from left to right") the clock is always bottom LEFT and the battery bottom
        right, in the bar or on the hints' line, with the hints centred between them.
        The Systems page shows no "Systems" title (removed 2026-11-21, owner's request)."""
        from .art import text
        if shelf:
            if self.cfg.shelf_name == "top":
                c.blit(text(P(32), shelf.title, (255, 255, 255)), (P(24), P(18)))
                count = f"{len(shelf.games)} game{'s' if len(shelf.games) != 1 else ''}"
                c.blit(text(P(18), count, (190, 190, 196)), (P(26), P(46)))
        # (the Systems page has no title: owner, 2026-11-21, "remove the word systems")
        if status:
            self._status_bottom(c)

    STATUS_X = 24          # the clock's left edge; the battery ends this far from the right

    def _status_bottom(self, c) -> None:
        """The clock bottom left, the battery bottom right, on the hints' line (layout B)."""
        from .art import text
        mid = P(462)
        sk = self._status_k()
        cs, bs = round(P(22) * sk), round(P(18) * sk)
        clock = text(cs, self.clock_text(), (240, 240, 244), True)
        self._shadowed(c, cs, self.clock_text(), (P(self.STATUS_X), mid - clock.get_height() // 2), printed=True)
        level = self.battery()
        if level is None:
            return
        txt = text(bs, f"{level}%", (230, 230, 234), True)
        x = self.w - P(self.STATUS_X) - txt.get_width()
        if self._middle is not None:                   # a finger's buttons are there: beside the clock
            x = P(self.STATUS_X) + clock.get_width() + P(60)
        self._shadowed(c, bs, f"{level}%", (x, mid - txt.get_height() // 2), (230, 230, 234), printed=True)
        # owner 2026-11-22: four segments, the lightning bolt inside while charging (battery_icon.py)
        from .battery_icon import icon as battery_icon
        bat = battery_icon(level, self.charging())
        c.blit(bat, (x - P(8) - bat.get_width(), mid - bat.get_height() // 2))

    def _status_k(self) -> float:
        """The bottom clock's and battery's Text size this frame: the hints pick it (_hints: at Large / Largest the hints keep
        at least Medium's size first, SP 5 2026-12-18; the clock and battery grow with what is left); else the Text size."""
        from .art import TEXT_SCALE
        m = getattr(self, "_fm", None)
        return (m or {}).get("status_k", TEXT_SCALE[0])

    def _status_edges(self, sk: float | None = None) -> tuple:
        """(left, right) of the bottom line's free part: between the clock and the battery at their widest, so the hints
        never change as the minutes or the charge do. `sk`: their Text size (None = this frame's)."""
        from .art import text
        from .battery_icon import icon as battery_icon
        sk = self._status_k() if sk is None else sk
        clock = "00:00" + "".join(ch for ch in self.clock_text() if not (ch.isdigit() or ch == ":"))
        left = P(self.STATUS_X) + text(round(P(22) * sk), clock, (240, 240, 244), True).get_width() + P(8)
        right = self.w - P(self.STATUS_X)
        if self.battery() is not None:
            right -= text(round(P(18) * sk), "100%", (230, 230, 234), True).get_width() + P(8) + battery_icon(100, False).get_width() + P(8)
        return left, right

    def _shadowed(self, c, size, words, at, colour=(240, 240, 244), printed=False) -> None:
        """Text with a soft dark shadow, so it reads on light backgrounds too."""
        from .art import text
        gpu_layers.faint(c, text(size, words, (0, 0, 0), printed), (at[0] + P(1), at[1] + P(2)), 150)
        c.blit(text(size, words, colour, printed), at)

    def _dots(self, c, app):
        n = add_system.dot_count(app)
        if n < 2:
            return
        shelves = app.shelves[:n]
        gap = P(16)
        if self._middle is not None:
            gap = min(gap, self._middle[1] / n)
        x = (self._middle[0] if self._middle else self.w / 2) - (n - 1) * gap / 2
        x0, m, moving, p = x, self.dots_move, False, 1.0
        if m is not None:              # the marker stretches from the old shelf to the new (motion.py)
            p = m.part(app.t)
            moving = p < 1 and m.new == app.shelf_i and m.ids == tuple(s.id for s in shelves)
            if not moving:
                self.dots_move = None

        def draw(c, dx, dy):
            x = x0 + dx
            for i, s in enumerate(shelves):
                if i == app.shelf_i and not moving:
                    pygame.draw.rect(c, s.color, (x - P(9), P(436) + dy, P(18), P(8)), border_radius=P(4))
                    pygame.draw.rect(c, (255, 255, 255), (x - P(9), P(436) + dy, P(18), P(8)), P(1), border_radius=P(4))
                else:
                    pygame.draw.circle(c, (120, 120, 128), (int(x), P(440) + dy), P(3))
                x += gap
            if moving:
                left, right = motion.ends(p, x0 + m.old * gap, x0 + m.new * gap, P(9))
                rect = (left + dx, P(436) + dy, right - left, P(8))
                pygame.draw.rect(c, mix(app.shelves[m.old].color, app.shelves[m.new].color, p), rect, border_radius=P(4))
                pygame.draw.rect(c, (255, 255, 255), rect, P(1), border_radius=P(4))
        gpu_layers.sketch(c, (int(x0) - P(24), P(432), int(n * gap) + P(48), P(16)), draw,
                          key=None if moving else ("dots", scale.S, x0, gap, app.shelf_i, tuple(s.color for s in shelves)))

    HINT_OPEN = 0.25        # s: the hints open from the middle when they come back

    def _bar_hint_row(self, items) -> pygame.Surface:
        """The whole hint row as one picture (30 px high, centred on y 15), cached per hints and
        device, so it can be split (doors) or scaled (opening)."""
        key = (tuple(items), hint_keys.DEVICE[0])
        cache = self.__dict__.setdefault("_hint_rows", {})
        got = cache.get(key)
        if got is None:
            row = pygame.Surface((self.w, P(30)), pygame.SRCALPHA)
            boxes = self._hints(row, items, P(15), record=False)
            if len(cache) > 8:
                cache.clear()
            got = cache[key] = (row, boxes)
        return got

    def _bar_hints(self, c, app, items, mid, shown: bool) -> None:
        """The hints above the console bar, animated (owner 2026-11-22, both approved from previews):
        - a cart going in: the row parts like doors, its halves sliding to the screen edges and
          fading, so the cart drops through into the slot; coming back out, they slide together;
        - coming back after the shelf name has faded: the row opens from the middle (HINT_OPEN)."""
        from .anim import ease_out_cubic, span
        row, boxes = self._bar_hint_row(items)
        y = mid - P(15)
        game = app.game
        fx_in = app.fx.get("insert", app.t, game.key) if game else None
        fx_out = app.fx.get("eject", app.t, game.key) if game else None
        self.hints_moving = False
        if fx_in or fx_out:
            if fx_in:
                q = fx_in.progress(app.t)
                parted, alpha = span(q, 0.0, 0.28), 1 - span(q, 0.30, 0.50)
            else:
                k = span(fx_out.progress(app.t), 0.72, 0.98)
                parted, alpha = 1 - k, k
            self._hint_state = "doors"
            if alpha <= 0:
                return
            half = self.w // 2
            off = int(P(330) * ease_out_cubic(parted))
            for x0, dx in ((0, -off), (half, off)):
                piece = row.subsurface((x0, 0, half, row.get_height())).copy()
                piece.set_alpha(int(255 * alpha))
                c.blit(piece, (x0 + dx, y))
            return
        if not shown:
            self._hint_state = "hidden"
            return
        if getattr(self, "_hint_state", "shown") == "hidden":   # back after the shelf name
            self._hint_since = app.t
        self._hint_state = "shown"
        q = (app.t - getattr(self, "_hint_since", -9.0)) / self.HINT_OPEN
        if q >= 1:
            c.blit(row, (0, y))
            for rect, key in boxes:                 # buttons for the mouse / touch (pointer.py)
                pointer.hit(rect.move(0, y), "hint", key)
            return
        self.hints_moving = True            # keep frames coming while it opens (App.animating)
        e = ease_out_cubic(max(0.0, q))
        w = max(1, int(self.w * (0.25 + 0.75 * e)))
        grown = pygame.transform.smoothscale(row, (w, row.get_height()))
        grown.set_alpha(int(255 * min(1.0, q * 1.6)))
        c.blit(grown, ((self.w - w) // 2, y))

    def _hints(self, c, items, mid=None, record=True):
        """Key hints centred on the bottom line, between the clock and the battery (layout B,
        2026-11-21); the gaps shrink if a long set would reach either of them. Keys 12 px /
        words 15 px since 2026-11-22, so six hints fit (owner: "make the button icons smaller").
        Text size (2026-12-18): the row grows with it only as far as its line has room (`k`, down to the letters as drawn),
        so a Large / Largest row never runs into the clock or the battery; then the shorter words as before."""
        from . import art as _art
        if isinstance(c, gpu_layers.Layers):
            self._hint_strip(c, items, mid, record)
            return []
        items = hint_keys.shown(items)
        status = mid is None                    # the clock and the battery are on this line too
        mid = P(462) if mid is None else mid    # the bottom line, or just above the console bar (real px)
        def made(size, words, k):
            parts = []
            for key, label in items:
                kimg = text(P(round(size * k)), hint_keys.name(key), (20, 20, 24), True)   # keyboard: the real key's name
                parts.append((kimg, max(P(round(18 * k)), kimg.get_width() + P(10)),
                              text(P(round(15 * k)), words.get(label, label), (215, 215, 220), True)))
            return parts, sum(kw + P(5) + limg.get_width() for _, kw, limg in parts)

        top = _art.TEXT_SCALE[0]
        left, right = self._status_edges(top) if status else (P(10), self.w - P(10))
        room = self.w - 2 * P(150)               # clear of the clock (left) and battery (right)

        def placed(size, words, k):
            """(size, parts, body, gap, x, fits) for these words at Text size `k`."""
            parts, body = made(size, words, k)
            if status and words and len(parts) > 1:     # the shorter words: spread between the clock and battery, as Medium
                gap = max(P(3), min(P(14), (right - left - body) // (len(parts) - 1)))      # has always drawn them
                wide = body + gap * (len(parts) - 1)
                x = max(left, min((self.w - wide) // 2, right - wide))
                return size, parts, body, gap, x, x >= left and x + wide <= right
            gap = P(14) if len(parts) < 2 else max(P(5), min(P(14), (room - body) // (len(parts) - 1)))
            x = (self.w - body - gap * (len(parts) - 1)) // 2
            if status and len(parts) > 1 and (x < left or x + body + gap * (len(parts) - 1) > right):
                gap = max(P(3), min(P(14), (right - left - body) // (len(parts) - 1)))   # tighter, between the clock and battery
                x = max(left, min((self.w - body - gap * (len(parts) - 1)) // 2, right - body - gap * (len(parts) - 1)))
            fits = not status or (x >= left and x + body + gap * (max(1, len(parts)) - 1) <= right)
            return size, parts, body, gap, x, fits

        def layout(k):
            """Today's rules at Text size `k`: the full words; where the row would reach the clock or the battery, the
            shorter words (SHORT_HINTS, owner's pick "B" 2026-11-23)."""
            parts, body = made(12, {}, k)
            gap = P(14) if len(parts) < 2 else max(P(5), min(P(14), (room - body) // (len(parts) - 1)))
            x = (self.w - body - gap * (len(parts) - 1)) // 2
            if status and any(label in SHORT_HINTS for _, label in items):
                if x < left or x + body + gap * (len(parts) - 1) > right:         # it would reach them: shorter words
                    return placed(11, SHORT_HINTS, k)
            fits = not status or (x >= left and x + body + gap * (max(1, len(parts)) - 1) <= right)
            return 12, parts, body, gap, x, fits                                 # (the full words: never squeezed, as before)

        k = top
        sk = top                                 # the clock's and battery's size on this line (_status_k)
        if top <= 1.0:                           # Small / Medium: exactly as drawn before
            size, parts, body, gap, x, fits = layout(k)
        else:                                    # Large / Largest (owner's pick A, 2026-12-18): the row grows only as far as its
            steps = [top]                        # line has room, with the words Medium shows on this screen
            while steps[-1] > 0.8:
                steps.append(max(0.8, round(steps[-1] - 0.05, 2)))
            left, right = self._status_edges(1.0) if status else (left, right)
            short = layout(1.0)[0] == 11         # Medium already needs the shorter words here (a 640 screen's shelf)
            fits = False
            if status:                           # the hints at Medium's size or more come first (SP 5: at 640 they got tiny
                for sk in [s for s in steps if s >= 1.0]:      # beside a Largest clock): the clock / battery grow with what is left
                    left, right = self._status_edges(sk)
                    for k in [s for s in steps if s >= 1.0]:
                        size, parts, body, gap, x, fits = placed(11, SHORT_HINTS, k) if short else placed(12, {}, k)
                        if fits:
                            break
                    if fits:
                        break
            if not fits and status:              # not even Medium's row fits beside a Medium clock (a 640 game shelf):
                sk, k = 1.0, 1.0                 # the whole line exactly as Medium draws it, never smaller (SP 5 2026-12-18)
                left, right = self._status_edges(1.0)
                size, parts, body, gap, x, fits = layout(1.0)
                fits = True
            if not fits:
                for k in steps:
                    if k < 1.0 and not short:    # the full words fit at Medium: never smaller than that
                        break
                    size, parts, body, gap, x, fits = placed(11, SHORT_HINTS, k) if short else placed(12, {}, k)
                    if fits:
                        break
            if not fits:
                k = 1.0
                size, parts, body, gap, x, fits = layout(k)
        if status and getattr(self, "_fm", None) is not None:
            self._fm["status_k"] = sk
        boxes = []
        h, pad = P(round(18 * k)), P(round(10 * k))
        for (key, _), (kimg, kw, limg) in zip(items, parts):
            hint_keys.key(c, x, mid, key, P(round(size * k)), (20, 20, 24), (225, 225, 230), h, pad, h, printed=True)
            c.blit(limg, (x + kw + P(5), mid - limg.get_height() // 2))
            boxes.append((pygame.Rect(x, mid - P(12), kw + P(5) + limg.get_width(), P(24)), key))
            x += kw + P(5) + limg.get_width() + gap
        if record:                                 # each hint is a button for the mouse / touch (pointer.py)
            for rect, key in boxes:
                pointer.hit(rect, "hint", key)
        return boxes

    def _panel(self, c, w, h, preview=False):
        """A menu panel. `preview`: no dimming and kept to the right, so theme
        changes can be seen on the shelf behind it."""
        # (the dimming is part of the menu backdrop, see draw); w x h in the handheld's units
        rect = pygame.Rect(0, 0, P(w), P(h))
        rect.center = (self.w // 2, self.h // 2)
        if preview:
            rect.right = self.w - P(10)
        if not preview and self._backdrop is not None and self._panel_in_backdrop == tuple(rect):
            return rect   # already part of the still backdrop
        panel = self._panels.get(rect.size)
        if panel is None:
            panel = pygame.Surface(rect.size, pygame.SRCALPHA)
            pygame.draw.rect(panel, (26, 26, 32, 240), panel.get_rect(), border_radius=P(16))
            pygame.draw.rect(panel, (255, 255, 255, 40), panel.get_rect(), P(1), border_radius=P(16))
            panel = self._panels[rect.size] = fast(panel)
        c.blit(panel, rect)
        if not preview and self._backdrop is not None:
            # put it into the backdrop too, so later frames only draw the rows
            # (the panel's own see-through blend over the screen was the costly part)
            self._backdrop.blit(panel, rect)
            self._panel_in_backdrop = tuple(rect)
        return rect

    # -- the START menu, slot style (owner's settings.mp4, studied 2026-11-20) -------------
    MENU_CY = 213          # every list is centred on this line
    MENU_GREY = (150, 150, 150)
    MENU_WHITE = (245, 245, 245)

    def _caps(self, words: str, size: int, colour) -> pygame.Surface:
        """Spaced capitals (cached), like slot's menu text."""
        key = (words, size, colour)
        img = self._caps_cache.get(key)
        if img is None:
            img = self._caps_cache[key] = self._spaced_text(str(words).upper(), size, colour)
            if len(self._caps_cache) > 400:
                self._caps_cache.clear()
        return img

    def _menu_slot(self, c, app):
        """slot's settings look: no panel, no title; big spaced capitals straight on the
        darkened desk. The chosen row is white with a white pointer, the rest grey.
        Lists of submenus sit as a block left of centre; lists of settings run the
        width of the screen with the value at the right ("< ON >" when chosen). Lists
        are centred on one line; key hints at the bottom."""
        menu = app.menu
        n = len(menu.items)
        valued = any(i.kind in ("choice", "toggle", "slider", "text", "info") for i in menu.items)
        pitch, visible = (52, 7) if n <= 7 else (44, 8)
        if menu.sel < menu.top:
            menu.top = menu.sel
        elif menu.sel >= menu.top + visible:
            menu.top = menu.sel - visible + 1
        rows = min(n, visible)
        y0 = self.MENU_CY - (rows - 1) * pitch / 2
        size = 25 if valued else 27
        x_label = 70 if valued else 268
        right = self.w - 34
        for k in range(rows):
            i = menu.top + k
            item = menu.items[i]
            sel = i == menu.sel
            cy = int(y0 + k * pitch)
            colour = self.MENU_WHITE if sel else self.MENU_GREY
            label = self._caps(ellipsize(item.label, font(size), 400 if valued else 420), size, colour)
            c.blit(label, (x_label, cy - label.get_height() // 2))
            if sel:   # slot's pointer: a white triangle left of the row
                px = x_label - 24
                pygame.draw.polygon(c, self.MENU_WHITE, [(px, cy - 9), (px, cy + 9), (px + 12, cy)])
            if valued:
                self._menu_value_slot(c, item, sel, right, cy)
        if menu.top > 0:          # more above / below
            pygame.draw.polygon(c, self.MENU_GREY, [(self.w // 2 - 7, 30), (self.w // 2 + 7, 30), (self.w // 2, 22)])
        if menu.top + rows < n:
            yb = int(y0 + (rows - 1) * pitch) + 18   # just under the last row, clear of the help line
            pygame.draw.polygon(c, self.MENU_GREY, [(self.w // 2 - 7, yb), (self.w // 2 + 7, yb), (self.w // 2, yb + 8)])

        item = menu.items[menu.sel] if menu.items else None
        if item and item.help:
            hf = self._t(15, item.help, self.w - 120, (130, 130, 134))
            c.blit(hf, ((self.w - hf.get_width()) // 2, 408))
        kind = item.kind if item else ""
        second = {"submenu": ("A", "OPEN"), "choice": ("<>", "CHANGE"), "toggle": ("<>", "CHANGE"),
                   "slider": ("<>", "CHANGE"), "action": ("A", "SELECT"), "text": ("A", "TYPE")}.get(kind)
        self._hint_row(c, [("B", "BACK")] + ([second] if second else []), 438)

    def _hint_row(self, c, hints, y) -> None:
        """slot's hints: white keycaps with a dark letter, then a small spaced word."""
        parts = []
        for key, word in hints:
            img = self._caps(word, 13, (225, 225, 228))
            parts.append((key, img, (30 if key == "<>" else 15) + 5 + img.get_width()))
        total = sum(p[2] for p in parts) + 22 * (len(parts) - 1)
        x = (self.w - total) // 2
        for key, img, width in parts:
            if key == "<>":
                for dx, d in ((0, -1), (15, 1)):
                    pygame.draw.rect(c, (235, 235, 238), (x + dx, y - 7, 13, 14), border_radius=2)
                    mx = x + dx + 6
                    pts = [(mx - 3, y), (mx + 2, y - 4), (mx + 2, y + 4)] if d < 0 else \
                          [(mx + 3, y), (mx - 2, y - 4), (mx - 2, y + 4)]
                    pygame.draw.polygon(c, (20, 20, 22), pts)
                kx = x + 30
            else:
                pygame.draw.rect(c, (235, 235, 238), (x, y - 7, 13, 14), border_radius=2)
                letter = text(11, key, (20, 20, 22))
                c.blit(letter, (x + 7 - letter.get_width() // 2, y - letter.get_height() // 2))
                kx = x + 15
            c.blit(img, (kx + 5, y - img.get_height() // 2))
            x += width + 22

    def _menu_value_slot(self, c, item, sel, right, cy) -> None:
        colour = self.MENU_WHITE if sel else self.MENU_GREY
        arrows = sel and item.kind in ("choice", "toggle", "slider")
        end = right - (16 if arrows else 0)
        if item.kind == "slider":
            v = int(item.value or 0)
            unit = getattr(item, "unit", "%")
            num = self._caps(f"{v}{unit}", 21, colour)
            c.blit(num, (end - num.get_width(), cy - num.get_height() // 2))
            bar = pygame.Rect(end - num.get_width() - 14 - 130, cy - 2, 130, 4)
            pygame.draw.rect(c, (70, 66, 64), bar)
            span_ = max(1, item.hi - item.lo)
            pygame.draw.rect(c, colour, (bar.x, bar.y, int(bar.w * (v - item.lo) / span_), bar.h))
            swatch = getattr(item, "swatch", None)
            if swatch:
                pygame.draw.rect(c, swatch(), (bar.x - 26, cy - 8, 16, 16), border_radius=3)
            left = bar.x - (30 if swatch else 4)
        else:
            if item.kind == "toggle":
                words = "ON" if item.value else "OFF"
            elif item.kind == "submenu":
                words = ""
            else:
                words = ellipsize(item.shown(), font(21), 250)
            if not words:
                if item.kind == "submenu":   # a submenu inside a settings list: a small chevron
                    pygame.draw.polygon(c, colour, [(right - 8, cy - 7), (right - 8, cy + 7), (right, cy)])
                return
            img = self._caps(words, 21, colour)
            c.blit(img, (end - img.get_width(), cy - img.get_height() // 2))
            left = end - img.get_width()
        if arrows:   # slot's < value > around the chosen setting
            ax = left - 14
            pygame.draw.polygon(c, colour, [(ax + 7, cy - 6), (ax + 7, cy + 6), (ax, cy)])
            pygame.draw.polygon(c, colour, [(right - 7, cy - 6), (right - 7, cy + 6), (right, cy)])

    def _menu(self, c, app):
        menu = app.menu
        from . import menus
        menus.steady(menu)
        inp = getattr(app, "input", None)
        if getattr(inp, "remote", False) and inp.last_device == "touch":   # Android and a finger (owner's pick 1)
            from .android import mobile_menu
            mobile_menu.draw(c, app)
            return
        if getattr(menu, "card", False):                # PC: a right click on a cart
            from . import game_card
            game_card.draw(c, app)
            return
        if not getattr(menu, "preview", False):
            # owner's choice 2026-11-21: tiles + shelf lines (menu_look.py); _menu_slot is the
            # old slot-style look, kept but no longer used
            from . import menu_look
            menu_look.draw(c, menu)
            # (imported only for their own pages: the first START menu of a run paid for loading both, ~8 ms on a PC)
            if getattr(menu, "ra_page", False):
                from . import ra_menus
                ra_menus.draw_extra(c, menu)   # the RetroAchievements page's status card
            if getattr(menu, "ml_page", False):
                from . import moonlight_menus
                moonlight_menus.draw_extra(c, menu)   # the Moonlight page's status card
            add_system.draw_extra(self, c, menu)   # Add a system: the chosen one's console (else nothing)
            return
        row, visible = P(40), 8
        n = len(menu.items)
        # keep the selection inside the visible window
        if menu.sel < menu.top:
            menu.top = menu.sel
        elif menu.sel >= menu.top + visible:
            menu.top = menu.sel - visible + 1
        rows = min(n, visible)
        preview = getattr(menu, "preview", False)
        rect = self._panel(c, 390 if preview else 600, 112 + 40 * rows, preview)
        pointer.hit(rect, "panel")
        label_w = P(170) if preview else P(300)
        accent = self.theme.accent(app.shelf.color if app.shelf and app.mode == "shelf"
                                   else (210, 140, 50))

        # title bar with breadcrumb
        crumbs, m = [], menu
        while m:
            crumbs.append(m.title)
            m = m.parent
        title = " > ".join(reversed(crumbs[:2]))
        c.blit(self._t(P(24), title, rect.w - P(48), (255, 255, 255)), (rect.x + P(24), rect.y + P(16)))
        pygame.draw.line(c, (70, 70, 80), (rect.x + P(16), rect.y + P(50)), (rect.right - P(16), rect.y + P(50)), P(1))

        f, vf = font(P(21)), font(P(20))
        for i in range(menu.top, min(n, menu.top + visible)):
            item = menu.items[i]
            y = rect.y + P(58) + (i - menu.top) * row
            sel = i == menu.sel
            pointer.hit((rect.x + P(12), y, rect.w - P(24), row - P(4)), "row", i)
            if sel:
                pygame.draw.rect(c, accent, (rect.x + P(12), y, rect.w - P(24), row - P(4)), border_radius=P(9))
            dim = item.kind == "info"
            label_col = (200, 200, 208) if dim and not sel else (255, 255, 255)
            c.blit(self._t(P(21), item.label, label_w - P(10), label_col), (rect.x + P(26), y + P(9)))
            self._menu_value(c, item, pygame.Rect(rect.x + label_w, y, rect.w - label_w - P(26), row - P(4)), sel, vf)

        if n > visible:  # scrollbar
            track = pygame.Rect(rect.right - P(8), rect.y + P(58), P(3), row * visible - P(4))
            pygame.draw.rect(c, (70, 70, 80), track, border_radius=P(2))
            h = max(P(16), track.h * visible // n)
            y = track.y + (track.h - h) * menu.top // max(1, n - visible)
            pygame.draw.rect(c, (200, 200, 210), (track.x, y, P(3), h), border_radius=P(2))

        item = menu.items[menu.sel] if menu.items else None
        help_text = item.help if item and item.help else {
            "choice": "LEFT / RIGHT to change", "toggle": "A to switch on or off",
            "slider": "LEFT / RIGHT to adjust", "text": "A to type",
            "submenu": "A to open", "action": "A to select", "info": ""}.get(item.kind if item else "", "")
        c.blit(self._t(P(17), help_text, rect.w - P(48), (175, 175, 185)), (rect.x + P(24), rect.bottom - P(44)))
        nav = "B back   START close" if menu.parent else "B / START close"
        c.blit(self._t(P(17), nav, 10 ** 6, (130, 130, 140)), (rect.x + P(24), rect.bottom - P(24)))

    def _t(self, size: int, words: str, max_w: int, colour) -> pygame.Surface:
        """Menu text, shortened to fit `max_w` and kept once drawn: rendering every row's
        text each frame was part of the 40-80 ms menu frames on the RG SP."""
        key = (size, words, max_w)
        short = self._fits.get(key)
        if short is None:
            short = self._fits[key] = ellipsize(str(words), font(size), max_w)
            if len(self._fits) > 600:
                self._fits.clear()
        return text(size, short, colour)

    def _menu_value(self, c, item, box, sel, f):
        """The right-hand side of a menu row."""
        right = box.right
        mid = box.y + box.h // 2
        light = (255, 255, 255) if sel else (215, 215, 222)
        if item.kind == "slider":
            v = int(item.value or 0)
            unit = getattr(item, "unit", "%")
            bar_w = max(P(40), min(P(150), box.w - P(80)))
            bar = pygame.Rect(right - bar_w - P(50), mid - P(4), bar_w, P(8))
            pygame.draw.rect(c, (60, 60, 70) if not sel else (0, 0, 0, 90), bar, border_radius=P(4))
            pygame.draw.rect(c, light, (bar.x, bar.y, int(bar.w * (v - item.lo) / max(1, item.hi - item.lo)),
                                        bar.h), border_radius=P(4))
            swatch = getattr(item, "swatch", None)
            if swatch:  # the colour this slider is making
                chip = pygame.Rect(bar.x - P(24), mid - P(8), P(16), P(16))
                pygame.draw.rect(c, swatch(), chip, border_radius=P(4))
                pygame.draw.rect(c, (255, 255, 255), chip, P(1), border_radius=P(4))
            txt = self._t(P(20), f"{v}{unit}", 10 ** 6, light)
            c.blit(txt, (right - txt.get_width(), mid - txt.get_height() // 2))
        elif item.kind == "toggle":
            on = bool(item.value)
            pill = pygame.Rect(right - P(48), mid - P(12), P(48), P(24))
            pygame.draw.rect(c, (90, 190, 120) if on else (85, 85, 95), pill, border_radius=P(12))
            pygame.draw.circle(c, (255, 255, 255), (pill.right - P(12) if on else pill.x + P(12), mid), P(9))
        elif item.kind == "choice":
            txt = self._t(P(20), item.shown(), box.w - P(50), light)
            x = right - txt.get_width() - P(18)
            c.blit(txt, (x, mid - txt.get_height() // 2))
            for ax, d in ((x - P(14), -1), (right - P(6), 1)):
                pygame.draw.polygon(c, light, [(ax, mid - P(6)), (ax, mid + P(6)), (ax + P(8) * d, mid)]
                                    if d > 0 else [(ax + P(8), mid - P(6)), (ax + P(8), mid + P(6)), (ax, mid)])
        elif item.kind == "submenu":
            pygame.draw.polygon(c, light, [(right - P(12), mid - P(7)), (right - P(12), mid + P(7)), (right - P(4), mid)])
        elif item.kind in ("text", "info"):
            txt = self._t(P(20), item.shown(), box.w, light if sel else (180, 180, 190))
            c.blit(txt, (right - txt.get_width(), mid - txt.get_height() // 2))

    def _keyboard(self, c, app):
        from .keyboard import LAYER_NAMES
        e = app.entry
        rect = self._panel(c, 680, 400)
        c.blit(text(P(24), e.title, (255, 255, 255)), (rect.x + P(24), rect.y + P(16)))     # (remembered: art.text)
        field = pygame.Rect(rect.x + P(24), rect.y + P(50), rect.w - P(48), P(44))
        pygame.draw.rect(c, (12, 12, 16), field, border_radius=P(8))
        pygame.draw.rect(c, (90, 90, 100), field, P(1), border_radius=P(8))
        f = font(P(26))
        typed = e.shown()
        while typed and f.size(typed)[0] > field.w - P(30):
            typed = typed[1:]
        img = f.render(typed, True, (255, 255, 255))
        c.blit(img, (field.x + P(12), field.y + P(11)))
        from .redraw import caret_on
        if caret_on(app) == 0:                     # (the frame's one clock reading, redraw.caret_on)
            cx = field.x + P(14) + img.get_width()
            pygame.draw.line(c, (255, 255, 255), (cx, field.y + P(10)), (cx, field.bottom - P(10)), P(2))

        rows = e.rows
        top = rect.y + P(112)
        boxes = []
        for r, keys in enumerate(rows):
            boxes.append([])
            special = r == len(rows) - 1
            kw = P(104) if special else P(54)
            gap = P(8)
            total = len(keys) * kw + (len(keys) - 1) * gap
            x = rect.centerx - total / 2
            y = top + r * P(50)
            for col, key in enumerate(keys):
                box = pygame.Rect(int(x), y, kw, P(42))
                boxes[-1].append(box)
                selected = r == e.row and col == e.col
                colour = (230, 230, 236) if selected else (58, 58, 68)
                pygame.draw.rect(c, colour, box, border_radius=P(8))
                label = LAYER_NAMES[(e.layer + 1) % len(LAYER_NAMES)] if key == "aA#" else key
                kimg = text(P(22), label, (20, 20, 24) if selected else (240, 240, 245))     # remembered, not drawn each frame
                c.blit(kimg, (box.centerx - kimg.get_width() / 2, box.centery - kimg.get_height() / 2))
                x += kw + gap
        pointer.keys(boxes, "entry-key")
        if pointer.ACTIVE[0]:
            self._keyboard_hints(c, rect)
        else:                       # the handheld: no mouse, the line of words as ever
            hint = "A type   B delete   Y shift   X space   START done   SELECT cancel"
            himg = text(P(17), hint, (170, 170, 180))
            c.blit(himg, (rect.centerx - himg.get_width() / 2, rect.bottom - P(30)))

    KEYBOARD_HINTS = (("A", "Type"), ("B", "Delete"), ("Y", "Shift"), ("X", "Space"), ("START", "Done"), ("SELECT", "Cancel"))

    def _keyboard_hints(self, c, rect) -> None:
        """The on-screen keyboard's bottom line as key hints, each one a button for the mouse (owner's pick A, 2026-11-30, inner-menus
        review item 32: the line of words couldn't be clicked, so a mouse could cancel only with a right click). Always the controller's
        badges: a real keyboard has keys of its own here (Enter done, Esc cancel), and "Enter Type" would be wrong."""
        was = hint_keys.DEVICE[0]
        hint_keys.DEVICE[0] = "pad"
        try:
            self._hints(c, list(self.KEYBOARD_HINTS), mid=rect.bottom - P(21))
        finally:
            hint_keys.DEVICE[0] = was

    def _status_width(self, info) -> int:
        """How far the bottom-right >_ chip and amber pill reach in from the right edge (0: neither shows), with a gap."""
        w = 0
        if info.get("ssh"):
            w += self._status_chip().get_width() + P(8)
        if info.get("busy"):
            w += self._status_pill().get_width() + P(8)
        return w

    def _job(self, c, p, right=None, bench=None):
        """The art download's pill: top right, or with `right` (a page with the game's window, SP 4 2026-12-19) bottom right on the
        hints' line, left of the status badges; above them when there is no room beside them. `bench`: the Cart Editor's edge beside its
        panel, under the status pill's place (top right it covered the game's name, SP 4 2026-12-24)."""
        label = f"Art {p.done}/{p.total}"
        img = text(P(16), label, (255, 255, 255))
        w = img.get_width() + P(110)
        if bench is not None:
            rect = pygame.Rect(bench - w, P(14) + P(26) + P(8), w, P(26))
        elif right is None:
            rect = pygame.Rect(self.w - w - P(16), P(54), w, P(26))
        elif right - w >= P(330):                  # (the hints keep the left part of the line)
            rect = pygame.Rect(right - w, self.h - P(8) - P(26), w, P(26))
        else:
            rect = pygame.Rect(self.w - w - P(16), self.h - P(8) - P(26) - P(32), w, P(26))
        done = int(P(76) * p.done / p.total) if p.total else 0
        bar = pygame.Rect(rect.x + img.get_width() + P(22), rect.y + P(10), P(76), P(6))

        def ground(on, dx, dy):
            pill = pygame.Surface(rect.size, pygame.SRCALPHA)
            pygame.draw.rect(pill, (0, 0, 0, 170), pill.get_rect(), border_radius=P(13))
            on.blit(pill, rect.move(dx, dy))

        def so_far(on, dx, dy):
            at = bar.move(dx, dy)
            pygame.draw.rect(on, (80, 80, 90), at, border_radius=P(3))
            if p.total:
                pygame.draw.rect(on, (120, 200, 140), (at.x, at.y, done, at.h), border_radius=P(3))
        # (sketch: drawn straight onto the canvas it kept the graphics chip off the moving shelf for as long as art was downloading:
        # 24 ms a frame, not 18, SP 6 2026-12-23)
        gpu_layers.sketch(c, rect, ground, key=("job", rect.size, scale.S))
        c.blit(img, (rect.x + P(12), rect.y + P(5)))
        gpu_layers.sketch(c, bar, so_far, key=("job bar", bar.size, done, bool(p.total)))

    dots_move = None         # the shelf marker on its way (motion.py)
    side_row = None          # a finger's buttons on a wide screen, this frame's (_finger_row)
    _middle = None           # (centre, width) of the title beside them
    TOAST_AT = (16, 14)

    def _demo_words(self, app) -> str:
        if getattr(self.cfg, "demo", False):
            return "Demo - games can't be played"
        if getattr(app, "build", "") == "pc" and self.cfg.demo_games is True:          # PC: a shelf of made-up games is in view
            from .pc import demo_games
            return demo_games.PILL if demo_games.shelf_of(app) is not None else ""
        return ""

    def _demo_note(self, c, app) -> None:
        """Windows demo only (config `demo`, set by the .exe; owner 2026-11-22: "a note in the top left
        of the demo build letting them know nothing is playable"): a small dark pill with an amber
        dot, top left of the Systems page and the shelves (menus / editors have their own title
        there)."""
        said = self._demo_words(app)
        if not said:
            return
        note = getattr(self, "_demo_pill", None)
        if note is None:
            from . import menu_look as ml
            words = text(P(14), said, ml.CREAM)
            note = pygame.Surface((words.get_width() + P(38), P(26)), pygame.SRCALPHA)
            pygame.draw.rect(note, (18, 19, 26, 210), note.get_rect(), border_radius=P(13))
            pygame.draw.circle(note, self.STATUS_AMBER, (P(14), P(13)), P(5))
            note.blit(words, (P(26), P(13) - words.get_height() // 2))
            self._demo_pill = note
        c.blit(note, (P(self.TOAST_AT[0]), P(self.TOAST_AT[1])))    # the pop-up's top-left corner, clear of the carts at every size

    def _toast(self, c, app):
        """A pop-up message (App.notify) as a small card at the top left, in the menu look
        (owner's choice 2026-11-21, option A; it used to be a black pill in the middle that
        covered the top of the chosen cart). A coloured bar on the left like a menu row;
        "Label: value" messages (e.g. "Sort: Release year") show the label in grey and the
        value in a coloured pill; others are plain cream text. Fades out over the last 0.3 s.
        Over a menu page: a lighter card with an outline, at the bottom right on the hints' line (owner's pick B,
        2026-11-23: it lay on the logo and the heading)."""
        words, until = app.toast
        left = until - time.monotonic()
        if getattr(app, "menu", None) is not None and getattr(getattr(app, "input", None), "remote", False):
            from .android import touch_toast              # a finger's menu (Android): beside its title (owner's pick A)
            if touch_toast.draw(c, app, self._toast_part):
                return
        over = self._toast_over_menu(app)
        card = self._toast_card(words, over)
        full = card.get_width()
        m = getattr(app, "toast_in", None)
        if m is not None and m.words == words:
            t = motion.now()
            w = motion.toast_width(m, card.get_width(), P(22), t)
            if m.running(t):
                card = self._toast_part(card, w, TOAST_OVER if over else TOAST_CARD)
        card.set_alpha(int(255 * max(0.0, min(1.0, left / 0.3))))
        x, y = P(self.TOAST_AT[0]), P(self.TOAST_AT[1])
        if self._demo_words(app):
            y += P(34)                   # under the demo note
        if over:
            from . import menu_look as ml
            x = c.get_width() - P(24) - max(full, card.get_width())
            y = P(ml.HINT_Y if full <= c.get_width() - P(TOAST_HINTS) else ml.HELP_Y) - card.get_height() // 2     # (long: over the help line)
        c.blit(card, (x, y))

    @staticmethod
    def _toast_over_menu(app) -> bool:
        """A menu page covers the screen (not the theme editor beside the shelf; a finger's menu on Android has its own place)."""
        menu, inp = app.menu, getattr(app, "input", None)
        if menu is None or getattr(menu, "preview", False) or app.entry:
            return False
        return not (getattr(inp, "remote", False) and inp.last_device == "touch")

    @staticmethod
    def _toast_part(card, w: int, fill=(18, 19, 26, 235)) -> pygame.Surface:
        """The card as far as it has come out (or still wider, after a longer message), its end round all the way."""
        h, full = card.get_height(), card.get_width()
        card.set_alpha(255)
        part = pygame.Surface((w, h), pygame.SRCALPHA)
        part.fill(fill)
        inner = min(w, full) if w <= full else full - P(12)
        part.fill((0, 0, 0, 0), (0, 0, inner, h))
        part.blit(card, (0, 0), (0, 0, inner, h), special_flags=pygame.BLEND_RGBA_ADD)   # (onto nothing: a plain copy)
        end = pygame.Surface((w, h), pygame.SRCALPHA)
        pygame.draw.rect(end, (255, 255, 255, 255), end.get_rect(), border_radius=P(12))
        part.blit(end, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        return part

    def _toast_card(self, words: str, over: bool = False) -> pygame.Surface:
        from . import menu_look as ml
        cache = self.__dict__.setdefault("_toast_cache", {})
        key = (words, over)
        card = cache.get(key)
        if card is not None:
            return card
        h, accent = P(40), ml.colour(3)
        label, value = words.split(": ", 1) if ": " in words else ("", words)
        f = font(P(17))
        room = self.w - 2 * P(self.TOAST_AT[0]) - P(50)
        lab = f.render(label, True, ml.GREY) if label else None
        if lab is not None:
            room -= lab.get_width() + P(12) + P(24)
        val = f.render(ellipsize(value, f, room), True, ml.INK if label else ml.CREAM)
        w = P(22) + (lab.get_width() + P(12) if lab else 0) + val.get_width() + (P(24) if lab else 0) + P(14)
        card = pygame.Surface((w, h), pygame.SRCALPHA)
        pygame.draw.rect(card, TOAST_OVER if over else TOAST_CARD, card.get_rect(), border_radius=P(12))
        if over:
            pygame.draw.rect(card, TOAST_EDGE, card.get_rect(), max(1, P(1)), border_radius=P(12))
        pygame.draw.rect(card, accent, (P(8), P(10), P(5), h - P(20)), border_radius=P(2))
        x = P(22)
        if lab is not None:
            card.blit(lab, (x, h // 2 - lab.get_height() // 2))
            x += lab.get_width() + P(12)
            pill = pygame.Rect(x, P(7), val.get_width() + P(24), h - P(14))
            pygame.draw.rect(card, accent, pill, border_radius=P(13))
            card.blit(val, (pill.x + P(12), h // 2 - val.get_height() // 2))
        else:
            card.blit(val, (x, h // 2 - val.get_height() // 2))
        if len(cache) > 20:
            cache.clear()
        cache[key] = card
        return card

    def _empty(self, c, app):
        rect = self._panel(c, 560, 170)
        lines = ("No games found", f"Put ROMs in {app.cfg.roms_dir}/<system>/",
                 "then choose Rescan games from the START menu.")
        for i, line in enumerate(lines):
            f = font(P(28) if i == 0 else P(19))
            img = f.render(ellipsize(line, f, rect.w - P(40)), True, (255, 255, 255))
            c.blit(img, (rect.centerx - img.get_width() / 2, rect.y + P(30) + i * P(42)))

    def _wizard(self, c, app):
        """Button setup's card: "Press (A)" with the button's own little symbol, and a small handheld face with that
        button lit and the ones already set in green (owner, 2026-12-15: "I want little button symbols")."""
        wz = app.wizard
        from . import button_symbols as bs, wizard_hold
        action, label, optional = wz.steps[wz.step]
        hint = wizard_hold.extra_line(app, wz, optional)   # "Hold START to cancel.": a handheld says it in the step's line,
        extra = bs.PAD_H + 4                                # else a line under the bar (owner, 2026-12-06)
        rect = self._panel(c, 520, (262 if wizard_hold.can_cancel(app, wz) else 230) + extra)
        c.blit(font(P(22)).render("Button setup", True, (200, 200, 210)), (rect.x + P(26), rect.y + P(20)))
        c.blit(font(P(18)).render(f"{wz.step + 1} / {len(wz.steps)}", True, (160, 160, 170)),
               (rect.right - P(70), rect.y + P(22)))
        press = font(P(46)).render("Press", True, (255, 255, 255))
        mid = rect.y + P(80) + press.get_height() // 2
        size = 40
        scratch = pygame.Surface((P(size * 5), P(size) + 2), pygame.SRCALPHA)
        bw = bs.badge(scratch, 0, P(size) // 2, action, size)
        x = rect.centerx - (press.get_width() + P(14) + bw) // 2
        c.blit(press, (x, mid - press.get_height() // 2))
        bs.badge(c, x + press.get_width() + P(14), mid, action, size)
        flash = None
        if wz.last_set is not None:
            flash = (wz.last_set[0], time.monotonic() - wz.last_set[1])
        bs.pad(c, rect.centerx - P(bs.PAD_W) // 2, rect.y + P(132), action, set(wz.map.values()), flash)
        y = rect.y + extra
        note = wizard_hold.note(app, wz, optional)
        small = font(P(18)).render(note, True, (180, 180, 190))
        c.blit(small, (rect.centerx - small.get_width() / 2, y + P(160)))
        if optional:
            left = max(0.0, wz.deadline - time.monotonic())
            pygame.draw.rect(c, (90, 90, 100), (rect.x + P(40), y + P(196), rect.w - P(80), P(6)),
                             border_radius=P(3))
            pygame.draw.rect(c, (200, 200, 210),
                             (rect.x + P(40), y + P(196), int((rect.w - P(80)) * left / wz.SKIP_AFTER), P(6)),
                             border_radius=P(3))
        if hint:                                     # info text, a line of its own (not a row)
            line = font(P(18)).render(wizard_hold.HINT, True, (180, 180, 190))
            c.blit(line, (rect.centerx - line.get_width() / 2, y + P(218)))
