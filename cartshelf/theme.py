"""Colours of the background, the shelf and the menu highlight, kept in theme.json.

Colours are stored as hue (0-355), saturation and brightness (0-100), which
is what the Theme menu edits with left/right on a D-pad. A wallpaper picture
in <data_dir>/wallpapers/ still overrides the background colour.
"""
from __future__ import annotations

import colorsys
import copy
import json
import logging
import os
from .record import asdict, field, fields, record   # (not dataclasses: no exec() at import, 4b)
from pathlib import Path

from . import safe_fs

log = logging.getLogger(__name__)

# wood looks for the shelf: (hue, saturation, brightness) of the plank's top face
WOODS = {
    "oak": (27, 58, 62), "walnut": (24, 58, 40), "maple": (33, 42, 84),
    "ebony": (20, 22, 24), "white": (40, 5, 90), "slate": (215, 15, 42),
}
BAR_STYLES = {"charcoal": (220, 8, 16), "navy": (222, 45, 26), "plum": (300, 30, 24),
              "olive": (80, 30, 24)}
BAR_NAMES = [("system", "Match console"), ("bay_dark", "Bay dark"), ("bay_light", "Bay light"), ("charcoal", "Charcoal"), ("navy", "Navy"), ("plum", "Plum"), ("olive", "Olive"),
             ("custom", "Custom colour")]
SCENE_NAMES = [("shelf", "Shelf"), ("desk", "Desk"), ("wall", "House wall")]   # wall: wall_scene.py (owner, 2026-11-25)
DESK_STYLES = [("wood", "Wood"), ("metal", "Brushed metal"), ("blueprint", "Drafting table"), ("mat", "Cutting mat"),
               ("slate", "Slate board")]   # desk_styles.py (owner, 2026-11-25)
BAR_MODES = [("off", "Off"), ("carts", "Cart shelves"), ("all", "All shelves")]
WOOD_NAMES = [("oak", "Oak"), ("walnut", "Walnut"), ("maple", "Maple"), ("ebony", "Ebony"),
              ("white", "White paint"), ("slate", "Slate"), ("custom", "Custom colour")]


@record
class Theme:
    preset: str = "classic"
    bg_mode: str = "system"         # "system": each system's own colour; "custom": one colour
    bg_hue: int = 230
    bg_sat: int = 35
    bg_val: int = 45
    bg_light: int = 50              # 0 = near black, 50 = the classic look, 100 = light
    bg_glow: bool = True
    shelf_wood: str = "oak"
    shelf_hue: int = 27
    shelf_sat: int = 58
    shelf_val: int = 62
    accent_mode: str = "system"     # "system": the shelf's colour, "custom": accent_*
    accent_hue: int = 32
    accent_sat: int = 76
    accent_val: int = 82
    scene: str = "shelf"            # "shelf": wall + wooden shelf, "desk": carts on a desktop, "wall": a painted house wall
    wall_paint: str = "cream"       # the house wall (wall_scene.PAINTS)
    wall_shelf: str = "sliding"     # the real shelf on the house wall: "sliding", "stationary", "off" = Stationary edgeless (wall_scene.MOTIONS; 0.9.18's "room" = edgeless too)
    desk_shelf: str = "off"         # the same on a desk; Stationary edgeless until chosen (owner 2026-11-28: the still shelf on desks too)
    desk_style: str = "wood"        # "wood" (desk_wood below) or one of desk_styles.STYLES
    desk_wood: str = "walnut"
    desk_hue: int = 24
    desk_sat: int = 58
    desk_val: int = 40
    bar_mode: str = "off"           # bottom bar: "off", "carts" (cartridge games), "all"
    bar_style: str = "charcoal"
    bar_hue: int = 220
    bar_sat: int = 8
    bar_val: int = 16
    # cart shell colours (see shells.py): {system id: {"colour": ..., "finish": ...}}
    cart_systems: dict = field(default_factory=dict)
    cart_games: dict = field(default_factory=dict)   # same, per game key
    console_systems: dict = field(default_factory=dict)   # console colours per system (console_colours.py)
    cart_shuffle: dict = field(default_factory=dict)      # the carts of all systems shuffled (cart_shuffle.py); {} = not
    shuffle_bar: dict = field(default_factory=dict)       # the bar before a shuffle of shapes switched it on (studio.bars_on); {} = it didn't
    done: list = field(default_factory=list)              # one-time changes already made to this file (load: PORTS_BLUE)
    custom_look: dict = field(default_factory=dict)       # the Custom look while a preset is picked, so Custom brings it back (2026-12-18)
    path: Path | None = field(default=None, repr=False, compare=False)

    # -- storage --------------------------------------------------------------

    @classmethod
    def load(cls, path: Path | str, handheld: bool = False) -> "Theme":
        """`handheld`: the SP's build. Its real shelf starts Off (SP bench 2026-11-26: too slow there); one the user chose stays.
        `path` may be text too (tools, tests): kept as a Path, which save() needs (SP install check 2026-12-02)."""
        path = Path(path)
        theme = cls(path=path)
        if handheld:
            theme.wall_shelf = "off"
        try:
            raw = safe_fs.read_json(path, keeps=True)
        except FileNotFoundError:
            theme.done = [PORTS_BLUE, LOOK_3D]        # nothing to take off: a blue picked from now on is the user's
            return theme
        except (OSError, ValueError) as exc:
            log.error("theme.json unreadable, using the default: %s", exc)
            theme.done = [LOOK_3D]                    # (window_light.first_3d must not write over the file by itself)
            return theme
        from . import old_paths
        raw, moved = old_paths.remap(raw, Path(path).parent)       # pictures saved in the folder of the old name (2026-11-30)
        names = {f.name for f in fields(cls)} - {"path"}
        for key, value in raw.items():
            if key in names:
                setattr(theme, key, value)
        # slot's bar art was replaced by CartShelf's own bay (2026-11-20)
        theme.bar_style = {"slot_dark": "bay_dark", "slot_light": "bay_light"}.get(theme.bar_style, theme.bar_style)
        changed = theme._ports_black()
        if moved:
            old_paths.said("theme.json", moved, old_paths.old_folder(Path(path).parent))
        if moved or changed:
            theme.save()
        return theme

    def _ports_black(self) -> bool:
        """Once per theme.json (owner 2026-12-02, "make it black"): the Ports carts' blue that first_run wrote into new installs
        goes, so they show as drawn (the Deck's black). Only that exact colour and finish, only once: a colour picked for Ports,
        then or later, stays (a later pick of the same blue too: this is marked done). True when it took the blue off."""
        if not isinstance(self.done, list):
            self.done = []
        if PORTS_BLUE in self.done:
            return False
        self.done.append(PORTS_BLUE)
        entry = (self.cart_systems or {}).get("ports")
        if not (isinstance(entry, dict) and entry.get("colour") == FIRST_RUN_BLUE and entry.get("finish") == "solid" and "hsv" not in entry):
            return False
        rest = {k: v for k, v in entry.items() if k not in ("colour", "finish")}
        systems = dict(self.cart_systems)
        if rest:
            systems["ports"] = rest
        else:
            systems.pop("ports")
        self.cart_systems = systems
        return True

    def save(self) -> None:
        if self.path is None:
            return
        data = asdict(self)
        data.pop("path")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
            safe_fs.replace(tmp, self.path)   # retried: Windows may hold it open
            safe_fs.save_worked(self.path)
        except OSError as exc:
            log.error("could not save theme: %s", exc)
            safe_fs.save_failed(self.path)

    def look(self) -> dict:
        """The fields a preset sets (everything but KEPT and the preset's name)."""
        return {f.name: copy.deepcopy(getattr(self, f.name)) for f in fields(Theme) if f.name not in KEPT and f.name != "preset"}

    def apply_preset(self, name: str) -> None:
        """Picking a preset. Leaving Custom first keeps the Custom look in custom_look; picking Custom again brings it back
        (SP 4 bug 2026-12-18: Custom > Classic wood > Custom had kept Classic wood's wall and shelf)."""
        if name == "custom":
            self.use_custom()
            return
        if self.preset == "custom":
            self.custom_look = self.look()
        base = Theme(**PRESETS.get(name, {}))
        for f in fields(Theme):
            if f.name not in KEPT:
                setattr(self, f.name, getattr(base, f.name))
        self.preset = name

    def use_custom(self) -> None:
        """Custom: the saved Custom look if there is one, else the look on screen now, to fine-tune."""
        if self.preset != "custom" and isinstance(self.custom_look, dict):
            names = {f.name for f in fields(Theme)} - set(KEPT) - {"preset"}
            for key, value in self.custom_look.items():
                if key in names:
                    setattr(self, key, copy.deepcopy(value))
        self.preset = "custom"

    # -- colours --------------------------------------------------------------

    def background(self, system_colour) -> tuple:
        """(top, bottom, glow) colours of the wall behind the shelf."""
        colour = system_colour if self.bg_mode == "system" else hsv(self.bg_hue, self.bg_sat, self.bg_val)
        l = max(0, min(100, self.bg_light)) / 100
        if l <= 0.5:   # darkening, reaching the classic shades at 0.5
            top_t, bottom_t = 0.95 - 0.5 * l, 1.0 - 0.16 * l
        else:          # brightening towards a light wall
            top_t, bottom_t = 0.70 - 1.2 * (l - 0.5), 0.92 - 1.0 * (l - 0.5)
        top = mix(colour, (14, 14, 20), top_t)
        bottom = mix(colour, (6, 6, 10), bottom_t)
        return top, bottom, mix(colour, (255, 255, 255), 0.25)

    def real_shelf(self) -> str:
        """The real shelf (wall_scene.py) in this scene: "off", "sliding" or "stationary"."""
        got = {"wall": self.wall_shelf, "desk": self.desk_shelf}.get(self.scene, "off") if isinstance(self.scene, str) else "off"
        return got if got in ("off", "sliding", "stationary") else "off"   # ("room": 0.9.18's 3D room, an edgeless shelf)

    def room(self) -> bool:
        """The 3D look (room.py) is how every scene is drawn (owner 2026-12-22: the look, not a
        setting); in 0.9.18 it was a choice of the house wall's Real shelf. The bottom bar asks this (bars._room)."""
        return True

    def wood(self) -> tuple:
        h, s, v = WOODS.get(self.shelf_wood, (self.shelf_hue, self.shelf_sat, self.shelf_val))
        return hsv(h, s, v)

    def desk(self) -> tuple:
        h, s, v = WOODS.get(self.desk_wood, (self.desk_hue, self.desk_sat, self.desk_val))
        return hsv(h, s, v * 0.8)   # a desktop reads darker than a shelf edge

    def bar(self) -> tuple:
        if self.bar_style.startswith(("slot_", "bay_")) or self.bar_style == "system":  # layered bars; fallback colour
            return hsv(*BAR_STYLES["charcoal"])
        return hsv(*BAR_STYLES.get(self.bar_style, (self.bar_hue, self.bar_sat, self.bar_val)))

    def accent(self, system_colour) -> tuple:
        if self.accent_mode == "custom":
            return hsv(self.accent_hue, self.accent_sat, self.accent_val)
        return system_colour


PRESETS = {
    "classic": {},
    "midnight": {"bg_mode": "custom", "bg_hue": 230, "bg_sat": 45, "bg_val": 40, "bg_light": 35,
                 "shelf_wood": "ebony", "accent_mode": "custom", "accent_hue": 210, "accent_sat": 60,
                 "accent_val": 85},
    "arcade": {"bg_mode": "custom", "bg_hue": 285, "bg_sat": 70, "bg_val": 55, "bg_light": 50,
               "shelf_wood": "custom", "shelf_hue": 320, "shelf_sat": 70, "shelf_val": 70,
               "accent_mode": "custom", "accent_hue": 180, "accent_sat": 80, "accent_val": 85},
    "pastel": {"bg_mode": "custom", "bg_hue": 200, "bg_sat": 30, "bg_val": 85, "bg_light": 90,
               "shelf_wood": "white", "accent_mode": "custom", "accent_hue": 340, "accent_sat": 45,
               "accent_val": 85, "bg_glow": False},
    "mono": {"bg_mode": "custom", "bg_hue": 0, "bg_sat": 0, "bg_val": 50, "bg_light": 40,
             "shelf_wood": "slate", "accent_mode": "custom", "accent_hue": 0, "accent_sat": 0,
             "accent_val": 65},
    "desk": {"scene": "desk", "desk_wood": "walnut",              # (a new install's bar: first_run.THEME)
             "accent_mode": "custom", "accent_hue": 38, "accent_sat": 70, "accent_val": 85},
    "handheld": {"bg_mode": "custom", "bg_hue": 75, "bg_sat": 45, "bg_val": 55, "bg_light": 70,
                 "shelf_wood": "maple", "accent_mode": "custom", "accent_hue": 95, "accent_sat": 55,
                 "accent_val": 60},
}
# a preset keeps the cart and console colours, and the bottom bar with its colour (owner, 2026-11-25: picking a theme had switched it off)
PORTS_BLUE = "ports_black_2026_12_02"     # Theme.done: the built-in Ports blue was looked for (Theme._ports_black)
LOOK_3D = "look_3d_2026_12_22"            # Theme.done: this wall has had its window light for the 3D look (window_light.first_3d)
FIRST_RUN_BLUE = "#2f6fd8"
KEPT = ("path", "done", "custom_look", "cart_systems", "cart_games", "console_systems", "cart_shuffle", "shuffle_bar", "bar_mode", "bar_style", "bar_hue", "bar_sat", "bar_val")
PRESET_NAMES = [("classic", "Classic wood"), ("desk", "Desk"), ("midnight", "Midnight"), ("arcade", "Arcade"),
                ("pastel", "Pastel"), ("mono", "Mono"), ("handheld", "Pocket green"),
                ("custom", "Custom")]


def hsv(h, s, v) -> tuple:
    r, g, b = colorsys.hsv_to_rgb((h % 360) / 360, max(0, min(100, s)) / 100, max(0, min(100, v)) / 100)
    return int(r * 255), int(g * 255), int(b * 255)


def mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def shade(c, f):
    return tuple(max(0, min(255, int(v * f))) for v in c[:3])
