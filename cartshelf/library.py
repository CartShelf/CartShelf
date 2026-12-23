"""Finds games in the ROM folders.

Names and art come from Knulli's gamelist.xml when it has them (scraped in
EmulationStation), otherwise from the file name.

Where a game's label art comes from, best first (`Game.label_kind`):
  "label"  a flat label in <data_dir>/labels/<system>/<rom name>.png|.jpg
           (CartShelf's Download art, Skraper, or your own)
  "cart"   a photo of the cart: <data_dir>/cartphotos/<system>/ (Download art), or
           gamelist.xml's <cartridge> (Knulli's own scraper); cropped to its label
  "art"    box art: <data_dir>/boxart/<system>/ (Download art), then gamelist.xml's
           <image>/<thumbnail> (box art or a screenshot)
  "label"  for PICO-8 with nothing else: the .p8.png game file is its own cart
  "shape"  the Scrape Helper's picture for another label shape (2026-11-22, "art for every label shape"):
           <data_dir>/shapes/<system>/<id>/wide.jpg | tall.jpg; art.label_choice / shapes.best_choice pick it
           when the main picture is far off the cart's label
  "icon"   a program's own icon (PC build only, pc/custom.py): always shown whole
  "alt"    alternative label art, last: <data_dir>/altart/<system>/<rom name>/* (the PC's Scrape Helper,
           already cut to the label's shape); only picked in Cart Studio
  "square" shapes/<system>/<id>/square.jpg: a square picture with its title (checked by the helper); a fallback
  "hero"   shapes/<system>/<id>/hero.jpg (or Steam's library_hero): background art without a title
  "logoart" shapes/<system>/<id>/logo.png (or Steam's logo.png): the transparent logo; with a hero, CartShelf draws
           the logo over the hero ("compose", label_fit.compose) for shapes no picture fits. Neither is a label alone.
  "logo"   not a picture: shapes/<system>/<id>/logo.json, where the logo is on the main picture (label_fit.LogoBox)
  "shapecart" cartphotos/<system>/<id>/shape-<media>.png|.jpg: a photo of the real cart for the `media` shape, the whole
           cart when the game is shown as that shape (owner, 2026-12-07: Ocarina of Time (PC) as a real N64 cart;
           art.shape_cart). Not a label, and not one of the extra Deck carts in that folder.
<id> =the ROM name, or for a link game (Steam, Epic, programs) the key after "<shelf>:" with characters Windows can't
use in names as "_" (_BAD; the Scrape Helper's covers.preview_rel).
"""
from __future__ import annotations

import logging
import os
import re
from .record import record   # (not dataclasses: no exec() at import, 4b)
from pathlib import Path

from . import arcade_names, safe_fs
from .systems import SYSTEMS, System

log = logging.getLogger(__name__)

PICTURE_KINDS = ("label", "cart", "art", "shape", "square", "alt", "icon")   # kinds that can be a label on their own
SHAPE_NAMES = {"hero": "hero", "herobox": "hero", "logo": "logoart", "square": "square"}   # herobox: logo_label.py  # shapes/ file name -> kind (else "shape")
SHAPE_CART, SHAPE_CART_PREFIX = "shapecart", "shape-"   # cartphotos/<system>/<id>/shape-<media>.png (see the docstring)
_BAD = re.compile(r'[<>:"/\\|?*\x00-\x1f]')   # the Scrape Helper's covers._BAD (same as pc.video_path)

SKIP_DIRS = {"images", "videos", "manuals", "media", "downloaded_images",
             "downloaded_videos", "bios", "saves", "states", "portmaster"}
MAX_DEPTH = 2
# folders that ARE one game (ES-DE's "directories interpreted as files", checked in its user guide 2026-11-22):
# PS3 discs kept as a folder renamed "<name>.ps3", passed to RPCS3 as the ROM. PC build only (no ps3 on the handheld).
DIR_GAMES = {"ps3": (".ps3",), "dos": (".pc", ".dos")}      # (dos: Knulli's game folders, 2026-11-30)
# systems whose game file sits in a folder of the game's own, named after the game (ScummVM: "Broken Sword/sword1.scummvm"):
# without a gamelist name, the title is that folder's name, not the file's
FOLDER_TITLES = {"scummvm"}
VIDEO_EXTS = (".mp4", ".mkv", ".webm", ".avi")
OWN_VIDEO_EXTS = (".mkv", ".webm", ".avi", ".mp4")   # our own videos/: the Scrape Helper only writes .mp4, so the user's clip wins
_TAGS = re.compile(r"\s*[\(\[][^\)\]]*[\)\]]")


@record
class Game:
    system: System
    path: Path
    title: str
    label: Path | None
    key: str
    label_kind: str = "label"
    # every picture found for this game, best first: ((kind, path), ...). The studio's label
    # printer offers them (and a plain printed label); `label` / `label_kind` = the first.
    choices: tuple = ()
    year: int | None = None   # release year from gamelist.xml <releasedate> (Sort > Release year)
    video: Path | None = None  # a video snap (video.py plays it on the shelf, 2026-11-22)
    # gamelist.xml <sortname> (ES-DE's), "" = the title; sorting.title_key (2026-11-28). NOT a field (no annotation): Game's fields and the
    # handheld's library.json format stay as they are; library_cache keeps it as an extra key when there is one.
    sort_name = ""

    # Written out (not record's generic one): made thousands of times at every start, and this is as fast as dataclasses' was
    # (4b). tests/test_record.py checks it against the fields above.
    def __init__(self, system, path, title, label, key, label_kind="label", choices=(), year=None, video=None):
        self.system = system
        self.path = path
        self.title = title
        self.label = label
        self.key = key
        self.label_kind = label_kind
        self.choices = choices
        self.year = year
        self.video = video


@record
class LinkGame(Game):
    """A game started by opening a link instead of a ROM (PC build: Steam, Epic, Minecraft;
    2026-11-22). A subclass, so Game's fields (and library_cache's file format) stay as they are
    on the handheld. `path` = the install folder; launcher.plan opens `uri`."""
    uri: str = ""

    def __init__(self, system, path, title, label, key, label_kind="label", choices=(), year=None, video=None, uri=""):
        Game.__init__(self, system, path, title, label, key, label_kind, choices, year, video)
        self.uri = uri


CART_TAGS = ("cartridge",)

# PC build only (pc/esde.py, 2026-11-22): the user's ES-DE folders, read as extra sources (pc.setup fills
# them). Empty on the handheld, where none of this runs.
EXTRA_MEDIA: list = []       # ES-DE downloaded_media roots: <root>/<folder>/<type>/<rom stem>.png|.jpg
EXTRA_GAMELISTS: list = []   # ES-DE gamelists roots: <root>/<folder>/gamelist.xml (paths relative to the ROMs)
# Arcade titles (arcade_names.py): a names list already on the user's machine, read live and never copied (PC build: ES-DE's
# resources/MAME, set by pc.setup): (mamenames.xml, mamebioses.xml, mamedevices.xml). None on the handheld: there the
# shipped table, the hand-typed titles and gamelist.xml give the titles.
ARCADE_LISTS: list = []
# Other firmwares (game_places.py, 2026-12-21): () -> game_places.Places, called once per scan; None = only roms_dir's own
# folders, exactly as always (the Knulli SP, the PC, Android). game_places.install sets it for the PortMaster build.
FINDER = None
ESDE_MEDIA = (("label", "labels"), ("cart", "cartphotos"), ("cart", "physicalmedia"),
              ("art", "covers"), ("art", "box2dfront"))  # gamelist.xml elements holding a photo of the physical cart


def rom_stem(path: Path) -> str:
    name = path.name
    if name.lower().endswith(".p8.png"):
        return name[:-7]
    return path.stem


def clean_title(stem: str) -> str:
    title = _TAGS.sub("", stem).replace("_", " ").strip()
    return title or stem


def _accepts(system: System, path: Path) -> bool:
    name = path.name.lower()
    if system.id == "pico8" and name.endswith(".png"):
        return name.endswith(".p8.png")
    if system.id == "ports" and name.startswith(("cartshelf", "retroshelf")):  # OLD-NAME: launchers from before the rename too
        # CartShelf's own launchers (CartShelf.sh, CartShelf Diagnostics.sh; RetroShelf.sh before the rename): starting
        # CartShelf from inside itself does nothing useful (2026-11-20, owner's report);
        # diagnostics are in START > System Information. Knulli's menu still lists them.
        return False
    return path.suffix.lower() in system.extensions


# Windows: a file only in the cloud (OneDrive and the like): opening it would download it (FILE_ATTRIBUTE_OFFLINE,
# RECALL_ON_OPEN, RECALL_ON_DATA_ACCESS). Its name is listed like any other; nothing in it is read here (manager, 2026-11-25).
CLOUD_ONLY = 0x1000 | 0x40000 | 0x400000


def cloud_only(path) -> bool:
    """The file is only in the cloud: its attributes, read without opening it (never a download). False elsewhere."""
    try:
        return bool(getattr(os.stat(path, follow_symlinks=False), "st_file_attributes", 0) & CLOUD_ONLY)
    except (OSError, ValueError):
        return False


def _walk(folder: Path, recursive: bool, depth: int = MAX_DEPTH, dir_exts: tuple = (), _seen: set | None = None):
    """Every file below `folder`. Links and junctions are followed (roms/gc -> D:/Games/GC is often on purpose), but a
    folder reached twice (a link back up: a loop) is walked once, and MAX_DEPTH still caps it (manager, 2026-11-25)."""
    _seen = set() if _seen is None else _seen
    try:
        real = os.path.normcase(os.path.realpath(folder))
    except (OSError, ValueError):
        real = None
    if real is not None:
        if real in _seen:
            return
        _seen.add(real)
    try:
        entries = list(os.scandir(folder))
    except OSError as exc:
        if not isinstance(exc, FileNotFoundError):
            safe_fs.warn(os.path.join(str(folder), "."), exc)
        return
    for entry in entries:
        if entry.name.startswith("."):
            continue
        try:
            if entry.is_dir():
                if dir_exts and entry.name.lower().endswith(dir_exts):
                    yield Path(entry.path)    # a game kept as a folder (DIR_GAMES): one entry, not walked into
                elif recursive and depth > 0 and entry.name.lower() not in SKIP_DIRS:
                    yield from _walk(Path(entry.path), recursive, depth - 1, dir_exts, _seen)
            elif entry.is_file():
                yield Path(entry.path)
        except OSError as exc:
            safe_fs.warn(entry.path, exc)
            continue


class Listing:
    """Each folder listed ONCE per scan, then names looked up in memory (2026-11-21, owner:
    "speed up the library scan"). The scan used to ask the card about every possible picture
    of every game (~13 checks a game, ~5,000 for 400 games: 1.66 s of start-up on the RG SP's
    exFAT card). Names match ignoring case, like exFAT; the real name is returned. A folder
    that can't be listed counts as empty, with one warning (safe_fs.warn), like before."""

    def __init__(self):
        self._dirs: dict = {}

    def names(self, folder) -> dict:
        """casefolded name -> (real name, is a folder) for one folder's entries."""
        key = os.path.normcase(os.path.normpath(str(folder)))
        got = self._dirs.get(key)
        if got is None:
            got = {}
            try:
                for e in list(os.scandir(folder)):
                    try:
                        is_dir = e.is_dir()
                    except OSError as exc:
                        safe_fs.warn(e.path, exc)
                        continue
                    got[e.name.casefold()] = (e.name, is_dir)
            except (FileNotFoundError, NotADirectoryError):
                pass
            except OSError as exc:
                safe_fs.warn(os.path.join(str(folder), "."), exc)
            self._dirs[key] = got
        return got

    def file(self, path) -> Path | None:
        """The file at path (any case), or None."""
        path = Path(path)
        hit = self.names(path.parent).get(path.name.casefold())
        return path.parent / hit[0] if hit and not hit[1] else None

    def first(self, folder: Path, stem: str, exts) -> Path | None:
        names = self.names(folder)
        for ext in exts:
            hit = names.get((stem + ext).casefold())
            if hit and not hit[1]:
                return folder / hit[0]
        return None

    def pictures(self, folder: Path, exts=(".png", ".jpg")) -> list:
        """A folder's pictures in name order ([] if there is no such folder)."""
        hit = self.names(folder.parent).get(folder.name.casefold())
        if not hit or not hit[1]:
            return []
        folder = folder.parent / hit[0]
        return sorted((folder / real for real, is_dir in self.names(folder).values()
                       if not is_dir and os.path.splitext(real)[1].lower() in exts),
                      key=lambda p: p.name.casefold())


def _gamelist(folder: Path, listing: Listing | None = None, file: Path | None = None) -> dict:
    """Map normalised ROM path -> (name, image, cart photo, hidden, year, video, sort name); paths / year may be None, sort name "".
    `file`: a gamelist kept elsewhere (ES-DE's), read leniently like ES-DE does."""
    import xml.etree.ElementTree as ET   # here, not at the top: a start from the saved library reads no gamelist (lean imports, 2026-12-05: ~23 ms on the SP)
    path = (listing or Listing()).file(file or folder / "gamelist.xml")
    if path is None:
        return {}
    if cloud_only(path):                     # (reading it would download it: the file names are the titles meanwhile)
        log.info("%s is only in the cloud: not read", path)
        return {}
    try:
        root = _lenient(path) if file is not None else ET.parse(path).getroot()
    except (ET.ParseError, OSError) as exc:
        log.warning("%s unreadable: %s", path, exc)
        return {}
    out = {}
    for node in root.iter("game"):
        rel = node.findtext("path")
        if not rel:
            continue
        image = node.findtext("image") or node.findtext("thumbnail")
        cart = next((node.findtext(t) for t in CART_TAGS if node.findtext(t)), None)
        video = node.findtext("video")
        out[os.path.normcase(os.path.normpath(folder / rel))] = (
            (node.findtext("name") or "").strip(),
            Path(os.path.normpath(folder / image)) if image else None,
            Path(os.path.normpath(folder / cart)) if cart else None,
            (node.findtext("hidden") or "").strip().lower() == "true",
            _year(node.findtext("releasedate")),
            Path(os.path.normpath(folder / video)) if video else None,
            (node.findtext("sortname") or "").strip(),
        )
    return out


def _lenient(path: Path):
    """ES-DE's gamelists: <alternativeEmulator> and <gameList> both at the top, so one wrapper root."""
    import xml.etree.ElementTree as ET   # (see _gamelist)
    text = path.read_text(encoding="utf-8", errors="replace")
    text = re.sub(r"<\?xml[^>]*\?>", "", text)
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    return ET.fromstring(f"<root>{text}</root>")


def _year(text) -> int | None:
    """gamelist.xml's <releasedate> is "19910823T000000"; keep a plausible year only."""
    digits = (text or "").strip()[:4]
    return int(digits) if digits.isdigit() and 1950 <= int(digits) <= 2100 else None


def _m3u_members(files) -> set:
    """Discs listed in .m3u playlists, so multi-disc games show once."""
    members = set()
    for f in files:
        if f.suffix.lower() != ".m3u" or cloud_only(f):      # (a playlist only in the cloud isn't downloaded to be read)
            continue
        try:
            for line in f.read_text(encoding="utf-8", errors="ignore").splitlines():
                line = line.strip()
                if line and not line.startswith("#"):
                    members.add(os.path.normcase(os.path.normpath(f.parent / line)))
        except OSError as exc:
            safe_fs.warn(f, exc)
    return members


def _own_folders(system: System, roms_dir: Path) -> list:
    """(folder, key prefix) for roms_dir/<id> and the system's other folder names: keys from the main folder stay
    "<system>:<file>" so saved favorites keep working."""
    return [(roms_dir / name, f"{system.id}:" if name == system.id else f"{system.id}:{name}/")
            for name in (system.id, *system.folders)]


def scan_system(system: System, roms_dir: Path, labels_dir: Path, listing: Listing | None = None, folders=None,
                breathe=None) -> list:
    """One system's games. `folders`: [(folder, key prefix)] to walk instead of roms_dir's own (game_places.Folders). `breathe`: called
    between games (background_work.Breather, for a scan beside the running screen)."""
    listing = listing or Listing()
    games, seen = [], set()
    for folder, prefix in (_own_folders(system, roms_dir) if folders is None else folders):
        if not safe_fs.is_dir(folder):
            continue
        try:
            found = _scan_folder(system, folder, labels_dir, prefix, listing, breathe)
        except OSError as exc:   # never let one damaged folder stop the start-up
            safe_fs.warn(os.path.join(str(folder), "."), exc)
            continue
        for game in found:
            norm = os.path.normcase(os.path.normpath(game.path))
            if norm not in seen:  # one folder can be a link to another
                seen.add(norm)
                games.append(game)
    from .sorting import title_key
    games.sort(key=title_key)
    return games


def _scan_folder(system: System, folder: Path, labels_dir: Path, prefix: str, listing: Listing, breathe=None) -> list:
    files = []
    for p in _walk(folder, system.recursive, dir_exts=DIR_GAMES.get(system.id, ())):
        if breathe is not None:
            breathe()
        if _accepts(system, p):
            files.append(p)
    skip = _m3u_members(files)
    meta = _gamelist(folder, listing)
    for root in EXTRA_GAMELISTS if not meta else ():   # PC build: ES-DE's own gamelist for this folder
        meta = _gamelist(folder, listing, Path(root) / folder.name / "gamelist.xml")
        if meta:
            break
    arcade = _arcade_names(files, meta) if system.id in arcade_names.SYSTEMS else None
    games = []
    for path in files:
        if breathe is not None:
            breathe()
        try:
            game = _game(system, folder, labels_dir, prefix, path, skip, meta, listing, arcade)
        except OSError as exc:   # an unreadable picture or file: skip it, keep the rest
            safe_fs.warn(path, exc)
            continue
        if game is not None:
            games.append(game)
    return games


def _arcade_names(files, meta) -> tuple:
    """({code: title}, BIOS / device codes) for an arcade folder's sets (arcade_names.py): the names list on this
    machine is read for these codes only."""
    entries = [(rom_stem(p), meta.get(os.path.normcase(os.path.normpath(p)), ("",))[0]) for p in files]
    names, bioses, devices = (list(ARCADE_LISTS) + [None, None, None])[:3]
    local = arcade_names.read_names(names, [code for code, _ in entries]) if names else {}
    not_games = arcade_names.read_not_games(*(p for p in (bioses, devices) if p))
    return arcade_names.titles(entries, local), not_games


def _game(system, folder, labels_dir, prefix, path, skip, meta, listing, arcade=None):
    """One game, or None (hidden / a disc of an .m3u / an arcade BIOS set). `arcade`: _arcade_names() for an arcade folder."""
    norm = os.path.normcase(os.path.normpath(path))
    if norm in skip:
        return None
    name, image, cart, hidden, year, video, sort_name = meta.get(norm, ("", None, None, False, None, None, ""))
    if hidden:
        return None
    stem = rom_stem(path)
    if arcade is not None:
        titles, not_games = arcade
        if arcade_names.hidden(stem, name, not_games):
            return None
        name = titles.get(stem) or name
    if not name and system.id in FOLDER_TITLES and path.parent != folder:
        name = clean_title(path.parent.name)
    def downloaded(folder):
        return listing.first(labels_dir.parent / folder / system.id, stem, (".png", ".jpg"))
    def skraped(sub):
        # Skraper set to save into the system's ROM folder: media/labels (its "Support
        # texture" = cartridge label scan), media/cartphotos ("Support 2D"); 2026-11-20
        return listing.first(folder / "media" / sub, stem, (".png", ".jpg", ".jpeg"))
    # more whole-cart pictures to pick from in Cart Studio: cartphotos/<system>/<stem>/*
    # (2026-11-20, owner wanted several SteamGridDB carts per port)
    def folder_pictures(sub):
        return listing.pictures(labels_dir.parent / sub / system.id / stem)
    extra = folder_pictures("cartphotos")
    # ... except shape-<media>.png: the real cart for another shape (2026-12-07), never a Deck cart
    shape_carts = [p for p in extra if p.stem.casefold().startswith(SHAPE_CART_PREFIX)]
    extra = [p for p in extra if p not in shape_carts]
    # alternative label art (SteamGridDB, cut to the label's shape on the PC): altart/<system>/<stem>/*
    # (2026-11-21, owner: "for all systems I want to download alt art")
    alt = folder_pictures("altart")
    shaped = shape_files(listing, labels_dir.parent, system.id, stem)
    sub_dir = path.parent.relative_to(folder) if EXTRA_MEDIA else None
    esde = [(kind, listing.first(Path(root) / folder.name / kind_dir / sub_dir, stem, (".png", ".jpg", ".jpeg")))
            for root in EXTRA_MEDIA for kind, kind_dir in ESDE_MEDIA]   # PC build: ES-DE's downloaded_media
    found = [("label", downloaded(labels_dir.name)), ("label", skraped("labels")), *esde,
             ("cart", downloaded("cartphotos")), *(("cart", p) for p in extra),
             ("cart", skraped("cartphotos")),
             ("cart", listing.file(cart) if cart else None), ("art", downloaded("boxart")),
             ("art", listing.file(image) if image else None), *shaped[:-1], *(("alt", p) for p in alt), shaped[-1],
             *((SHAPE_CART, p) for p in shape_carts)]
    # video snaps (2026-11-22): CartShelf's own folder, Skraper's default "videos/<rom>-video.mp4",
    # its media folder, then gamelist.xml's <video>
    clip = (listing.first(labels_dir.parent / "videos" / system.id, stem, OWN_VIDEO_EXTS)
            or listing.first(folder / "videos", stem + "-video", VIDEO_EXTS)
            or listing.first(folder / "media" / "videos", stem, VIDEO_EXTS)
            or (listing.file(video) if video else None)
            # PC build: ES-DE's downloaded_media/<folder>/videos/<sub>/<rom>.mp4 (library.EXTRA_MEDIA, 2026-11-22)
            or next((v for root in EXTRA_MEDIA
                     if (v := listing.first(Path(root) / folder.name / "videos" / sub_dir, stem, VIDEO_EXTS))), None))
    if path.name.lower().endswith(".p8.png"):
        found.append(("label", path))  # a PICO-8 game file is a picture of its own cart
    choices, seen_paths = [], set()
    for kind, p in found:
        if p is not None and os.path.normcase(str(p)) not in seen_paths:
            seen_paths.add(os.path.normcase(str(p)))
            choices.append((kind, p))
    pics = [c for c in choices if c[0] in PICTURE_KINDS]
    label, kind = pics[0][1] if pics else None, pics[0][0] if pics else "label"
    rel = path.relative_to(folder).as_posix()
    game = Game(system, path, name or clean_title(stem), label, prefix + rel, kind, tuple(choices), year, clip)
    if sort_name:
        game.sort_name = sort_name           # (ES-DE gap #5: sorting.title_key)
    return game


def shape_files(listing, data_dir: Path, system_id: str, ident: str) -> list:
    """[("shape" | "square" | "hero" | "logoart", picture) ..., ("logo", logo.json or None)] from
    <data_dir>/shapes/<system>/<ident>/ (the last item is always the logo.json entry, None when there's none)."""
    folder = Path(data_dir) / "shapes" / system_id / ident
    hit = listing.names(folder.parent).get(ident.casefold())   # one listing per system (none on the handheld)
    if not hit or not hit[1]:
        return [("logo", None)]
    folder = folder.parent / hit[0]
    pics = [(SHAPE_NAMES.get(p.stem.casefold(), "shape"), p) for p in listing.pictures(folder)]
    order = ("shape", "square", "hero", "logoart")
    pics.sort(key=lambda kp: order.index(kp[0]))
    return pics + [("logo", listing.first(folder, "logo", (".json",)))]


def link_ident(game) -> str:
    """A link game's folder name under videos/ and shapes/ (the key after "<shelf>:", Windows-safe)."""
    ident = game.key.split(":", 1)[1] if ":" in game.key else game.title
    return _BAD.sub("_", ident).strip(" .") or "game"


def add_shape_files(games, data_dir: Path, listing=None) -> None:
    """Give link games (PC sources) their shapes/ pictures and logo.json, like ROM games get them in _game."""
    listing = listing or Listing()
    for g in games:
        found = [(k, p) for k, p in shape_files(listing, data_dir, g.system.id, link_ident(g)) if p is not None]
        if found:
            seen = {os.path.normcase(str(p)) for _, p in g.choices if p}
            g.choices = tuple(g.choices) + tuple((k, p) for k, p in found if os.path.normcase(str(p)) not in seen)


def _places(roms_dir):
    """game_places.Folders for this scan when FINDER is set, else None (roms_dir's own folders, as always)."""
    if FINDER is None:
        return None
    from . import game_places
    try:
        found = FINDER()
    except Exception as exc:   # noqa: BLE001 - finding more games never stops the scan
        log.warning("game finder failed, only %s scanned: %s", roms_dir, exc)
        return None
    log.info(game_places.describe(found))
    return game_places.Folders(roms_dir, found)


def scan(roms_dir: Path, labels_dir: Path, progress=None, sources=(), systems=None, breathe=None) -> dict:
    """Every system's games. `progress(done, total, system, games)` is called before each
    system (done = systems finished) and once at the end (START > Rescan games' bar).
    `sources`: extra game finders (PC build: Steam / Epic / Minecraft scanners), each a callable
    returning {system id: [Game]}; their games are added after the ROM folders. A source that
    fails is logged and skipped. The handheld passes none. `systems`: the ROM systems to scan
    (default SYSTEMS; the PC build adds its newer consoles). `breathe`: scan_system's."""
    library = {}
    listing = Listing()
    places = _places(roms_dir)
    systems = SYSTEMS if systems is None else [s for s in systems if s.extensions]
    total, found = len(systems), 0
    for i, system in enumerate(systems):
        if progress:
            progress(i, total, system, found)
        try:
            games = scan_system(system, roms_dir, labels_dir, listing,
                                None if places is None else places.for_system(system), breathe)
        except OSError as exc:   # last line of defence: a system's games go missing, CartShelf starts
            log.warning("%s not scanned: %s", system.id, exc)
            games = []
        if games:
            library[system.id] = games
            found += len(games)
    for source in sources:
        try:
            extra = source()
        except Exception as exc:   # a launcher's files changed shape: its shelf goes missing, not the app
            log.warning("game source %s failed: %s", getattr(source, "__name__", source), exc)
            continue
        for sid, games in extra.items():
            if games:
                add_shape_files(games, labels_dir.parent, listing)
                library.setdefault(sid, []).extend(games)
                found += len(games)
    if progress:
        progress(total, total, None, found)
    log.info("library: %s", {k: len(v) for k, v in library.items()})
    return library
