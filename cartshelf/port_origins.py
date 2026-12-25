"""Ports scrape as the console game they are named after (owner 2026-12-22). No list of games here: the
port's name is cleaned (brackets, version tags, words such as "port" / "PC") and looked up by that name; only a game
whose WHOLE name is the same counts (apostrophes and punctuation aside), never a part of it.

Which console: ScreenScraper's search covers every system. When games of that name exist on more than one, the port's own
files decide: the game files it reads (a disc image, a cartridge ROM ...) in the folder its launcher names (GAMEDIR=). No
hint and still more than one system: nothing is guessed and the port keeps the art it has. Without a ScreenScraper sign-in,
libretro's box art is tried under that name on the hinted systems, and taken only when exactly one of them has it. No hint (a port
may unpack its disc and leave nothing that names a console): asked for by hand, the same search runs over WIDE_SYSTEMS."""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import NamedTuple

# words a port's name adds to the game's own: "(Own Port)", "PC", "port", "native" (version tags: clean())
EXTRA = {"port", "ports", "own", "pc", "decomp", "decompilation", "recomp", "native", "linux", "arm", "arm64", "aarch64",
         "portmaster"}

# a game file the port reads -> the consoles it can come from
GAME_FILES = {
    ".iso": ("gc", "wii", "ps2", "psp"),
    ".gcm": ("gc",), ".gcz": ("gc",), ".ciso": ("gc", "wii"), ".rvz": ("gc", "wii"), ".wbfs": ("wii",), ".wad": ("wii",),
    ".z64": ("n64",), ".n64": ("n64",), ".v64": ("n64",),
    ".sfc": ("snes",), ".smc": ("snes",), ".nes": ("nes",), ".gba": ("gba",), ".gb": ("gb",), ".gbc": ("gbc",),
    ".nds": ("nds",), ".gen": ("megadrive",), ".smd": ("megadrive",), ".sms": ("mastersystem",),
    ".cue": ("psx", "saturn", "segacd", "pcenginecd", "dreamcast"),
    ".chd": ("psx", "saturn", "segacd", "pcenginecd", "dreamcast", "ps2"),
    ".gdi": ("dreamcast",), ".cso": ("psp", "ps2"), ".pbp": ("psp",), ".wia": ("gc", "wii"),
}
# files every unpacked disc of a console has, whatever their size
DISC_MARKS = {"opening.bnr": ("gc", "wii"), "system.cnf": ("psx", "ps2"), "umd_data.bin": ("psp",)}
MAX_FILES = 3000      # a port folder is walked this far at most (an SD card; on the job's thread)
MIN_GAME_FILE = 16384  # smaller files are never a game (a note, a patch); README.md once made a disc port look like a Mega Drive
                       # one (SP 6, 2026-12-22), so .md is not in GAME_FILES at all
MAX_NAMES = 4          # names a port is looked up by at most (its title, launcher, gameinfo.xml, game files)
LIBRETRO_MAX_ASKS = 24       # without a sign-in, libretro is asked this many (console, name) pairs at most per port
# no hint and asked for by hand: the consoles whose lists are searched for the whole name, WIDE_AT_ONCE requests at a time
WIDE_SYSTEMS = ("gc", "n64", "wii", "snes", "nes", "gba", "gb", "gbc", "nds", "megadrive", "psx", "ps2", "dreamcast", "saturn", "psp",
                "xbox")
WIDE_ONE, WIDE_SHELF = 160, 32        # (console, name) pairs at most: for one game, for each port of a whole shelf
WIDE_AT_ONCE = 3
LIBRETRO_REGIONS = ("(USA)", "(USA, Europe)", "(World)", "(Europe)", "(Japan)")


class Match(NamedTuple):
    system: str      # our system id of the console game
    media: str       # its shape: the real picture goes to cartphotos/ports/<rom>/shape-<media>.png (shapes.real_shape)
    name: str        # the name it was found under
    medias: list     # ScreenScraper's medias of that game ([] from libretro)
    libretro: str    # the libretro-thumbnails name that had box art ("" when ScreenScraper found it)
    box: bytes | None = None   # that box art, already downloaded while finding the match


def clean(name: str) -> str:
    """The game's own name in a port's name: no brackets, version tags or port words, as written otherwise."""
    s = re.sub(r"[\(\[\{][^\)\]\}]*[\)\]\}]", " ", str(name))
    s = re.sub(r"(?<![A-Za-z0-9])[vV]\d+(?:[._-]\d+)*[a-z]?(?![A-Za-z0-9])", " ", s)       # v017, v0.1.2
    s = re.sub(r"(?<![A-Za-z0-9])\d+(?:\.\d+)+(?![A-Za-z0-9])", " ", s)                   # 1.2, 0.9.17 (never "64" or "2")
    s = s.replace("_", " ")
    words = [w for w in s.split() if re.sub(r"[^a-z0-9]", "", w.lower()) not in EXTRA]
    return " ".join(words).strip(" -:")


def key(name: str) -> str:
    """A name as compared: lower case, apostrophes dropped (Skys = Sky's), other punctuation a space, & = and, é = e."""
    import unicodedata
    s = unicodedata.normalize("NFKD", clean(name)).encode("ascii", "ignore").decode().lower()
    s = s.replace("&", " and ").replace("'", "").replace("`", "")
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s).split())


def name_of(game) -> str:
    """The name a port is looked up by: its title, else its launcher's name; "" when cleaning leaves nothing."""
    from .library import rom_stem
    for name in (getattr(game, "title", ""), rom_stem(game.path) if getattr(game, "path", None) else ""):
        if name and key(name):
            return clean(name)
    return ""


def is_candidate(game) -> bool:
    """A port that can be looked up as a console game (a name is left after cleaning); link games never."""
    return (getattr(getattr(game, "system", None), "id", "") == "ports" and not getattr(game, "uri", "")
            and bool(name_of(game)))


def _compact(name: str) -> str:
    return key(name).replace(" ", "")


def game_folder(launcher: Path) -> Path | None:
    """The folder a PortMaster-style launcher keeps its game in: the last part of any GAMEDIR= (GAMEDIR="/$directory/ports/
    <folder>", next to the launcher), else a folder next to it named as the launcher, spaces and punctuation aside
    ("Skys Quest.sh" -> skysquest/)."""
    try:
        with open(launcher, "rb") as f:
            text = f.read(65536).decode("utf-8", "replace")
    except OSError:
        text = ""
    names = [m.group(1).strip().rstrip("/").rsplit("/", 1)[-1]
             for m in re.finditer(r'^\s*(?:export\s+)?GAMEDIR\s*=\s*["\']?([^"\'\n;]+)', text, re.M)]
    names.append(launcher.stem)
    for name in names:
        folder = launcher.parent / name
        if name and "$" not in name and folder.is_dir():
            return folder
    want = _compact(launcher.stem)
    try:
        return next((d for d in launcher.parent.iterdir() if d.is_dir() and want and _compact(d.name) == want), None)
    except OSError:
        return None


def game_files(game) -> list:
    """[(file name without its extension, the consoles it can come from)] for the game files in the port's folder (GAME_FILES,
    MIN_GAME_FILE and up), biggest first; then those of an unpacked disc (DISC_MARKS), with no name of their own."""
    folder = game_folder(Path(game.path)) if getattr(game, "path", None) else None
    if folder is None:
        return []
    found, seen, marks = [], 0, {}
    for root, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for name in files:
            seen += 1
            stem, ext = os.path.splitext(name)
            if name.lower() in DISC_MARKS:
                marks[name.lower()] = ("", DISC_MARKS[name.lower()])
            systems = GAME_FILES.get(ext.lower())
            if systems:
                try:
                    size = os.path.getsize(os.path.join(root, name))
                except OSError:
                    size = 0
                if size >= MIN_GAME_FILE:
                    found.append((size, stem, systems))
            if seen >= MAX_FILES:
                break
        if seen >= MAX_FILES:
            break
    return [(stem, systems) for _size, stem, systems in sorted(found, key=lambda f: -f[0])] + list(marks.values())


def hints(game) -> set:
    """The consoles the port's own game files can come from (game_files); empty without."""
    return {s for _stem, systems in game_files(game) for s in systems}


def gameinfo_name(game) -> str:
    """<name> from the port's gameinfo.xml (PortMaster ships one in the port's folder), or ""."""
    folder = game_folder(Path(game.path)) if getattr(game, "path", None) else None
    if folder is None:
        return ""
    for path in (folder / "gameinfo.xml", *sorted(folder.glob("*/gameinfo.xml"))[:3]):
        try:
            text = path.read_bytes()[:65536].decode("utf-8", "replace")
        except OSError:
            continue
        m = re.search(r"<name>\s*([^<]+?)\s*</name>", text)
        if m:
            import html
            return html.unescape(m.group(1))
    return ""


def names_of(game, files=None) -> list:
    """The names a port is looked up by, best first, each spelling once: its title, gameinfo.xml's <name>, its game files' names (no
    region tags) and its launcher's name."""
    from .library import rom_stem
    files = game_files(game) if files is None else files
    out, keys = [], set()
    for name in (getattr(game, "title", ""), gameinfo_name(game), *(stem for stem, _ in files),
                 rom_stem(game.path) if getattr(game, "path", None) else ""):
        c = clean(name) if name else ""
        if c and key(c) and c.casefold() not in keys:       # (spelled differently counts: libretro's names need the apostrophe)
            keys.add(c.casefold())
            out.append(c)
    return out[:MAX_NAMES]


def libretro_forms(name: str) -> list:
    """How libretro's lists may write a game's name: as is, and with a leading "The" moved the No-Intro way ("The Sky Quest:
    X" -> "Sky Quest, The - X"). Apostrophes matter there, so the names come from the port's own files where they can."""
    out = [name]
    m = re.match(r"(?i)^the\s+(.+?)(?:\s*[:\-]\s+(.+))?$", name)
    if m:
        out.append(f"{m.group(1)}, The" + (f" - {m.group(2)}" if m.group(2) else ""))
    if ": " in name:
        out += [n.replace(": ", " - ") for n in list(out) if ": " in n]
    return list(dict.fromkeys(out))


def media_of(system_id: str) -> str | None:
    from .systems import PC_EMU_SYSTEMS, SYSTEMS
    return next((s.media for s in SYSTEMS + PC_EMU_SYSTEMS if s.id == system_id), None)


def pick(games: list, name: str, hinted: set):
    """(our system id, game) among ScreenScraper's found games [(system id, {"names", "medias"})] whose whole name is `name`:
    the only system among them, else the only one the hints allow; None when that leaves none or several (never a guess)."""
    want = key(name)
    whole = [(sid, g) for sid, g in games if sid and media_of(sid) and any(key(n) == want for n in g.get("names", ()))]
    systems = list(dict.fromkeys(sid for sid, _ in whole))
    if len(systems) > 1 and hinted:
        systems = [s for s in systems if s in hinted]
    if len(systems) != 1:
        return None
    return next((sid, g) for sid, g in whole if sid == systems[0])


def searches(names) -> list:
    """The order ScreenScraper is asked in: a spelling with an apostrophe first: it is how ScreenScraper writes the name, and each
    search can take 20 s there."""
    return sorted(names, key=lambda n: "'" not in n)


def every(game, ss) -> list:
    """[(system id or "pc", its medias)] of every game on ScreenScraper whose whole name is the port's, on our systems and PC (the
    poster picker: the person sees each picture with its system and chooses; nothing is put on a cart from this). When the
    port's own game files point to consoles and the game is on one of them, only those and PC."""
    import logging
    files = game_files(game)
    hinted = {s for _stem, systems in files for s in systems}
    whole = []
    for name in searches(names_of(game, files)):          # every spelling, as find() does
        want = key(name)
        whole = [(sid, g) for sid, g in ss.search(name) if sid and any(key(n) == want for n in g.get("names", ()))]
        if whole:
            break
    if any(sid in hinted for sid, _ in whole):
        whole = [(sid, g) for sid, g in whole if sid in hinted or sid == "pc"]
    logging.getLogger(__name__).info("port %s: pictures of %s", game.key, [sid for sid, _ in whole] or "no game of its name")
    return [(sid, g.get("medias", [])) for sid, g in whole]


def _wide(game, names, libretro, most: int, why: list, log) -> Match | None:
    """libretro's box art under the port's whole name on every console of WIDE_SYSTEMS, region by region, `most` pairs at most;
    taken only when one console alone has it."""
    from concurrent.futures import ThreadPoolExecutor
    from .scraper import LIBRETRO_SYSTEMS, Libretro
    systems = [s for s in WIDE_SYSTEMS if s in LIBRETRO_SYSTEMS and media_of(s)]
    tries = [f"{form} {region}" for region in LIBRETRO_REGIONS for name in searches(names) for form in libretro_forms(name)]
    with ThreadPoolExecutor(WIDE_AT_ONCE) as pool:
        for lr_name in list(dict.fromkeys(tries))[:max(1, most // len(systems))]:
            got = list(pool.map(lambda sid, n=lr_name: libretro.fetch(sid, n, Libretro.BOXART), systems))
            hits = [Match(sid, media_of(sid), names[0], [], lr_name, data) for sid, data in zip(systems, got) if data]
            if hits:
                log.info("port %s: libretro %r on every console, found on %s", game.key, lr_name, [h.system for h in hits])
                if len(hits) == 1:
                    return hits[0]
                why.append("several")
                return None
    log.info("port %s: libretro on every console, names %s, 0 found", game.key, names)
    return None


def find(game, ss=None, libretro=None, asked: bool = False, wide: int = 0, why: list | None = None) -> Match | None:
    """The console game this port is named after, from ScreenScraper (signed in: `ss`) or libretro (the consoles its game files
    can come from; without any, on every console, `wide` pairs at most). `why` gets "several" when more than one console has a game
    of that name. Logs the names, the consoles and the number of matches (never a URL); `asked`: that ScreenScraper was asked
    already, by every()."""
    import logging
    from .scraper import LIBRETRO_SYSTEMS, Libretro
    log = logging.getLogger(__name__)
    why = [] if why is None else why
    files = game_files(game)
    names = names_of(game, files)
    if not names:
        return None
    hinted = {s for _stem, systems in files for s in systems}
    if ss is not None:
        # every spelling is asked (SP 5, 2026-12-22: a title without its apostrophe found nothing while the name in the port's own
        # files has it); names_of keeps each spelling once and at most MAX_NAMES of them
        for name in searches(names):
            found = ss.search(name)
            chosen = pick(found, name, hinted)
            log.info("port %s: ScreenScraper %r, consoles %s, %d found, %s", game.key, name, sorted(hinted) or "any",
                     len(found), chosen[0] if chosen else "no single whole-name match")
            if chosen is not None:
                sid, best = chosen
                return Match(sid, media_of(sid), name, best.get("medias", []), "")
            if any(media_of(sid) and any(key(n) == key(name) for n in g.get("names", ())) for sid, g in found if sid):
                why.append("several")
        # no whole-name match there: libretro's lists, as without a sign-in (box art; the scan needs ScreenScraper)
    if libretro is not None and not hinted and wide:
        return _wide(game, names, libretro, wide, why, log)
    if libretro is None or not hinted:
        log.info("port %s: %s and no game files: libretro not asked (names %s)", game.key,
                 "no whole-name match on ScreenScraper" if ss is not None else
                 "ScreenScraper asked already" if asked else "no sign-in", names)
        return None
    systems = sorted(s for s in hinted if s in LIBRETRO_SYSTEMS and media_of(s))
    # the game files' own names first: dumps are named as libretro's lists are ("X (USA).iso"); then the names with regions
    tries = [(stem, tuple(s for s in sys_ids if s in systems)) for stem, sys_ids in files if stem]
    tries += [(f"{form} {region}", tuple(systems)) for name in names for form in libretro_forms(name)
              for region in LIBRETRO_REGIONS]
    done = set()
    for lr_name, sys_ids in tries:
        hits = []
        for sid in sys_ids:
            if (sid, lr_name) in done or len(done) >= LIBRETRO_MAX_ASKS:
                continue
            done.add((sid, lr_name))
            data = libretro.fetch(sid, lr_name, Libretro.BOXART)
            if data:
                hits.append(Match(sid, media_of(sid), names[0], [], lr_name, data))
        if hits:
            log.info("port %s: libretro %r, consoles %s, %d found", game.key, lr_name, list(sys_ids), len(hits))
            if len(hits) == 1:
                return hits[0]
            why.append("several")
            return None
    log.info("port %s: libretro, names %s, consoles %s, 0 found (%d asked)", game.key, names, systems, len(done))
    return None
