"""What a run will do, before it does it: per-shelf counts, the space it needs AFTER trimming, the
time it takes, and whether it fits (step 3 of the guide). Plus the "keep the PC quick" gate.

Estimates are labelled as such in the window. Sizes: a picture = Profile.pic_mb, a video =
VideoSettings.mb (bitrate x loop length, +sound); +10 % spare. Time per item: a lookup + the
pause between requests, the download at DOWNLOAD_MBPS, and trimming (Profile.trim_s).
"""
from __future__ import annotations

import sys
import threading
import time
from dataclasses import dataclass, field

from cartshelf import scraper
from cartshelf.library import scan_system

from . import formatter
from .cards import systems_for

SPARE = 1.10
LOOKUP_S = 1.5           # one request + the pause after it
DOWNLOAD_MBPS = 2.0      # MB per second, assumed until the first files show the real speed
GROUPS = {               # step 1's shelf groups
    "retro": "Retro systems",
    "pcemu": "PC emulator systems (PS2, GameCube, Wii, Wii U, PS3, Xbox, Switch)",
    "ports": "Ports",
    "store": "PC store shelves: Epic, Minecraft, your own programs (this PC only)",
}
WIDE_MB, TALL_MB = 0.041, 0.063       # measured: JPEG q85 at 640x300 / 427x640 (2026-11-22)
PORT_COMPOSE_MB = 0.16                # the same at the handheld's sizes (Ports on a card) + a 512 px square (~60 KB)
COMPOSE_MB = 0.18                     # hero (1280 px, ~80 KB) + logo (800 px, ~100 KB), measured 2026-11-22
COVER_RAW_MB = {"small": 1.5, "pc": 15.0}   # an animated cover before converting: preview .webm / full file


def group_of(system_id: str) -> str:
    from cartshelf.systems import PC_EMU_SYSTEMS
    if system_id in ("epic", "minecraft", "riot") or system_id.startswith("custom"):
        return "store"
    if system_id == "ports":
        return "ports"
    if system_id in {s.id for s in PC_EMU_SYSTEMS}:
        return "pcemu"
    return "retro"


@dataclass
class Want:
    art: bool = True
    videos: bool = True
    tidy: bool = True                    # fit the pictures / videos already there
    covers: bool = True                  # animated SteamGridDB covers where there's no video
    shapes: bool = True                  # art for every label shape (owner: on by default)
    replace: bool = False
    groups: set = field(default_factory=lambda: {"retro", "pcemu", "ports", "store"})
    settings: formatter.VideoSettings = formatter.VideoSettings()


@dataclass
class Row:
    sid: str
    name: str
    games: int = 0
    new_pics: int = 0
    new_videos: int = 0
    tidy_videos: int = 0
    new_covers: int = 0                  # games that may get an animated cover (only where SteamGridDB has one)
    new_trailers: int = 0                # Ports that may get a Steam trailer clip (trailers.py; only where Steam has one)
    new_wide: int = 0                    # shape pictures a game's labels need (shapeart.plan_game)
    new_tall: int = 0
    new_compose: int = 0                 # games that may need hero + logo (logo over background)
    videos_possible: bool = False
    note: str = ""
    on: bool = True

    def mb(self, want: Want) -> float:
        if not self.on:
            return 0.0
        prof = want.settings.profile
        pics = self.new_pics * prof.pic_mb if want.art else 0
        vids = (self.new_videos + (self.tidy_videos if want.tidy else 0)) * want.settings.mb if want.videos else 0
        covers = self.new_covers * want.settings.mb if want.covers else 0
        vids += self.new_trailers * want.settings.mb if want.videos else 0
        hero_logo = PORT_COMPOSE_MB if self.sid == "ports" else COMPOSE_MB      # Ports: on a card only
        shape = (self.new_wide * WIDE_MB + self.new_tall * TALL_MB + self.new_compose * hero_logo) if want.shapes else 0
        return pics + vids + covers + shape

    def seconds(self, want: Want) -> float:
        if not self.on:
            return 0.0
        s = 0.0
        if want.art:
            s += self.new_pics * (LOOKUP_S + want.settings.profile.pic_mb / DOWNLOAD_MBPS)
        if want.videos:
            raw_mb = 4.0      # a ScreenScraper clip before trimming, about
            s += self.new_videos * (LOOKUP_S + raw_mb / DOWNLOAD_MBPS + want.settings.profile.trim_s)
            if want.tidy:
                s += self.tidy_videos * want.settings.profile.trim_s
            from .trailers import RAW_MB
            s += self.new_trailers * (3 * LOOKUP_S + RAW_MB / DOWNLOAD_MBPS + want.settings.profile.trim_s)
        if want.shapes:
            s += (self.new_wide + self.new_tall) * (2 * LOOKUP_S + 0.3 / DOWNLOAD_MBPS)
            s += self.new_compose * (3 * LOOKUP_S + 0.6 / DOWNLOAD_MBPS)
        if want.covers:
            raw = COVER_RAW_MB[want.settings.profile.name]
            s += self.new_covers * (2 * LOOKUP_S + raw / DOWNLOAD_MBPS + want.settings.profile.trim_s)
        return s


def count(card, want: Want, accounts, has_sgdb_key: bool) -> list:
    """One Row per shelf that has games on this place (scans the folders: run it off the UI thread)."""
    from .covers import link_games
    rows = []
    covers_on = want.covers and has_sgdb_key
    shapes_on = want.shapes and has_sgdb_key
    theme = None
    if shapes_on:
        from .tidy import load_theme
        theme = load_theme(card)
    from .clips import Clips
    from cartshelf.library import rom_stem
    own = Clips(card.data / "videos")
    for system in systems_for(card):
        grp = group_of(system.id)
        if grp not in want.groups:
            continue
        games = scan_system(system, card.roms, card.data / "labels")
        if system.id == "ports":     # CartShelf's / PortMaster's own launchers aren't games
            from .jobs import NOT_GAMES
            games = [g for g in games if not NOT_GAMES.match(g.path.name)]
        if not games:
            continue
        row = Row(system.id, system.name, len(games))
        if system.id == "ports":
            have = {p.stem for p in (card.data / "cartphotos" / "ports").glob("*.png")}
            row.new_pics = 0 if not has_sgdb_key else sum(
                1 for g in games if want.replace or g.path.stem not in have)
            row.note = ("videos: Steam trailers (your own clips win)" if has_sgdb_key
                        else "carts need your SteamGridDB key; videos: Steam trailers")
            row.tidy_videos = sum(1 for g in games if g.video)
            if want.videos:          # trailers.py: where there's no clip, or only the helper's animated cover
                from .covers import load_record, preview_rel
                covers_made = load_record(card.data / "videos")
                row.new_trailers = sum(1 for g in games if not own.own(rel := preview_rel(g)) and (
                    want.replace or not g.video or (rel in covers_made and own.is_made(rel))))
        else:
            row.new_pics = sum(1 for g in games
                               if want.replace or not scraper.existing_label(card.data / "labels", g))
            row.videos_possible = accounts.ss_ready and system.id in scraper.SS_SYSTEMS
            row.new_videos = sum(1 for g in games if (want.replace or not g.video)
                                 and not own.own(f"{system.id}/{rom_stem(g.path)}.mp4")) if row.videos_possible else 0
            row.tidy_videos = sum(1 for g in games if g.video)
            if not row.videos_possible:
                row.note = "videos need ScreenScraper"
        if shapes_on:
            _count_shapes(row, theme, games, card)
        no_video = sum(1 for g in games if not g.video)
        if covers_on and not row.videos_possible:
            row.new_covers = no_video if not want.replace else len(games)
            if row.new_trailers:     # Ports: a cover only where Steam has no trailer, not known before the run
                row.new_covers = 0
            row.note = "animated covers where SteamGridDB has one"
        rows.append(row)
    if "store" in want.groups:
        by_shelf: dict = {}
        for g in link_games(card):
            by_shelf.setdefault(g.system, []).append(g)
        for system, games in by_shelf.items():
            row = Row(system.id, system.name, len(games))
            row.new_covers = sum(1 for g in games if not g.video) if covers_on else 0
            from .boxart import LINK_ART, LINK_SYSTEMS, link_art_rel
            if system.id in LINK_SYSTEMS and has_sgdb_key:          # Epic: covers where it has no art
                row.new_pics = sum(1 for g in games if not g.choices and (want.replace or not any(
                    (card.data / LINK_ART / (link_art_rel(g) + e)).is_file() for e in (".png", ".jpg"))))
            row.note = ("animated covers where SteamGridDB has one" if covers_on
                        else "needs your SteamGridDB key")
            if shapes_on:
                _count_shapes(row, theme, games, card)
            rows.append(row)
        if shapes_on:                   # Steam: only logo + background where Steam's cache has no hero + logo
            from .covers import steam_games
            sg = steam_games(card)
            if sg:
                row = Row("steam", "Steam", len(sg))
                _count_shapes(row, theme, sg, card)
                row.note = "logo + background where Steam has none"
                if row.new_compose:
                    rows.append(row)
    return rows


def _count_shapes(row, theme, games, card) -> None:
    """How many wide / tall pictures (and hero + logo pairs) this shelf's games need (picture headers only)."""
    from .shapeart import plan_game
    for g in games:
        try:
            job = plan_game(theme, g, card)
        except Exception:        # an unreadable picture: no estimate for it
            continue
        if job:
            row.new_wide += "wide" in job[3]
            row.new_tall += "tall" in job[3]
            row.new_compose += bool(job[5])


@dataclass
class Totals:
    mb: float
    need_mb: float
    free_mb: float
    seconds: float

    @property
    def fits(self) -> bool:
        return self.need_mb <= self.free_mb


def totals(rows: list, want: Want, free_bytes: int) -> Totals:
    mb = sum(r.mb(want) for r in rows)
    return Totals(mb, mb * SPARE, free_bytes / 1e6, sum(r.seconds(want) for r in rows))


def nice_time(seconds: float) -> str:
    if seconds < 90:
        return "about a minute"
    minutes = round(seconds / 60)
    if minutes < 90:
        return f"about {minutes} minutes"
    return f"about {minutes / 60:.1f} hours"


def nice_mb(mb: float) -> str:
    return f"{mb / 1000:.1f} GB" if mb >= 1000 else f"{mb:.0f} MB"


# -- keeping the PC quick ---------------------------------------------------------------------

class Gate:
    """Called before every request / clip. Waits while CartShelf is running (the owner plays
    on this PC), checking every CHECK_S, and lowers this process's priority once. Asked through CartShelf's own
    named mutex (cartshelf/pc/running.py): no process is listed or opened (manager, 2026-11-25)."""

    CHECK_S = 10.0

    def __init__(self, cancelled=lambda: False, on_wait=lambda busy: None, running=None):
        self.cancelled = cancelled
        self.on_wait = on_wait
        self.running = running or self._running
        self._last = 0.0
        self._busy = False
        self._lock = threading.Lock()
        _below_normal()

    @staticmethod
    def _running() -> bool:
        """Windows couldn't say: downloads go on (as before), so a hiccup never stops a run for good."""
        from cartshelf.pc import running
        return running.is_running() is True

    def __call__(self):
        with self._lock:
            while not self.cancelled():
                now = time.monotonic()
                if now - self._last >= self.CHECK_S or self._busy:
                    self._last = now
                    self._busy = self.running()
                if not self._busy:
                    self.on_wait(False)
                    return
                self.on_wait(True)
                time.sleep(self.CHECK_S)


def _below_normal():
    if sys.platform == "win32":
        try:
            import ctypes
            k = ctypes.windll.kernel32
            k.SetPriorityClass(k.GetCurrentProcess(), formatter.BELOW_NORMAL)
        except Exception:
            pass
