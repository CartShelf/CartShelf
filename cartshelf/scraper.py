"""Downloads cart label art from ScreenScraper, falling back to TheGamesDB.

Each download is filed by what it is, so better kinds always win (library.py):
  <data_dir>/labels/<system>/      flat label scans (ScreenScraper support-texture)
  <data_dir>/cartphotos/<system>/  photos of the cart (support-2D), cropped to the label
  <data_dir>/boxart/<system>/      box art (ScreenScraper box-2D, TheGamesDB, libretro)

ScreenScraper (https://www.screenscraper.fr) matches a ROM by checksum, size
and file name, and has flat label scans ("support-texture") for many games:
exactly what belongs on a cart front. Its API needs developer credentials
(devid/devpassword, requested on their forum) and optionally a free user
account, which raises the daily limit.

TheGamesDB (https://thegamesdb.net) only has box art, matched by title. Its
API needs a key, requested from them.

libretro's thumbnail server (https://thumbnails.libretro.com, what RetroArch
uses) needs no account at all: box art matched by the standard No-Intro ROM
file name. It is always tried last, so Download art works over Wi-Fi with no
setup.

Credentials live in <data_dir>/accounts.json and are never logged: request
URLs carry them, so only the host and path are ever written to the log.
"""
from __future__ import annotations

import hashlib
import http.client
import json
import logging
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
import zlib
from .record import record   # (not dataclasses: no exec() at import, 4b)
from pathlib import Path

from .background_work import Breather
from .library import rom_stem

log = logging.getLogger(__name__)

SS_API = "https://api.screenscraper.fr/api2/"
TGDB_API = "https://api.thegamesdb.net/v1/"
SOFTNAME = "CartShelf"
USER_AGENT = "CartShelf/0.1"
HASH_LIMIT = 64 * 1024 * 1024
LABEL_EXTS = (".png", ".jpg")

# ScreenScraper system ids
SS_SYSTEMS = {
    "megadrive": 1, "mastersystem": 2, "nes": 3, "snes": 4, "gb": 9, "gbc": 10,
    "gba": 12, "n64": 14, "nds": 15, "psx": 57, "pico8": 234,
    "pcengine": 31, "pcenginecd": 114, "dreamcast": 23, "psp": 61, "c64": 66,
    "gamegear": 21, "segacd": 20,   # missing-systems group 1 (checked live by the scrape helper session, 2026-11-22)
    # PC build's newer consoles (2026-11-22): NOT yet checked against ScreenScraper's systemesListe
    # (needs developer access); check them before relying on ScreenScraper for these
    "ps2": 58, "gc": 13, "wii": 16, "wiiu": 18, "ps3": 59, "xbox": 32, "switch": 225,
    "n3ds": 17,   # Nintendo 3DS: checked on ScreenScraper's site (scrape helper session, 2026-11-22)
}
# TheGamesDB platform ids
TGDB_PLATFORMS = {
    "n64": 3, "gb": 4, "gba": 5, "snes": 6, "nes": 7, "nds": 8, "psx": 10,
    "megadrive": 18, "mastersystem": 35, "gbc": 41,
    "pcengine": 34, "pcenginecd": 4955, "dreamcast": 16, "psp": 13, "c64": 40,
    "gamegear": 20, "segacd": 21,   # missing-systems group 1 (checked live, 2026-11-22)
    # PC build's newer consoles (2026-11-22): NOT yet checked against TheGamesDB's Platforms list
    "ps2": 11, "gc": 2, "wii": 9, "wiiu": 38, "ps3": 12, "xbox": 14, "switch": 4971,
    "n3ds": 4912,   # Nintendo 3DS: checked on TheGamesDB (scrape helper session, 2026-11-22)
}
# libretro thumbnail folders
LIBRETRO_API = "https://thumbnails.libretro.com/"
LIBRETRO_SYSTEMS = {
    "nes": "Nintendo - Nintendo Entertainment System",
    "snes": "Nintendo - Super Nintendo Entertainment System",
    "megadrive": "Sega - Mega Drive - Genesis",
    "mastersystem": "Sega - Master System - Mark III",
    "gb": "Nintendo - Game Boy", "gbc": "Nintendo - Game Boy Color",
    "gba": "Nintendo - Game Boy Advance", "nds": "Nintendo - Nintendo DS",
    "n64": "Nintendo - Nintendo 64", "psx": "Sony - PlayStation",
    "pcengine": "NEC - PC Engine - TurboGrafx 16", "pcenginecd": "NEC - PC Engine CD - TurboGrafx-CD",
    "dreamcast": "Sega - Dreamcast", "psp": "Sony - PlayStation Portable", "c64": "Commodore - 64",
    "gamegear": "Sega - Game Gear", "segacd": "Sega - Mega-CD - Sega CD",   # group 1 (checked, 2026-11-22)
    "fbneo": "FBNeo - Arcade Games", "mame": "MAME", "neogeo": "SNK - Neo Geo",   # group 2 (sets checked on libretro's GitHub, 2026-11-30)
    "atari2600": "Atari - 2600", "atari7800": "Atari - 7800",   # group 2 (checked on libretro's GitHub, 2026-11-30)
    "saturn": "Sega - Saturn", "sega32x": "Sega - 32X",   # group 2 (checked on libretro's GitHub, 2026-11-30)
    "ngpc": "SNK - Neo Geo Pocket Color",   # group 2 (checked on libretro's GitHub, 2026-11-30)
    "scummvm": "ScummVM", "dos": "DOS", "lynx": "Atari - Lynx", "wswanc": "Bandai - WonderSwan Color",
    "virtualboy": "Nintendo - Virtual Boy",   # group 4 (checked on libretro's GitHub, 2026-11-30)
    # PC build's newer consoles (2026-11-22; sets checked to exist on libretro's GitHub; none for Switch)
    "ps2": "Sony - PlayStation 2", "gc": "Nintendo - GameCube", "wii": "Nintendo - Wii",
    "wiiu": "Nintendo - Wii U", "ps3": "Sony - PlayStation 3", "xbox": "Microsoft - Xbox",
    "n3ds": "Nintendo - Nintendo 3DS",   # checked on libretro-thumbnails' GitHub (2026-11-22)
}
# libretro's own GitHub copies of the same sets (their README's official route). Used when the
# server doesn't have a picture: on 2026-11-22 thumbnails.libretro.com was up but EMPTY (every file 404).
LIBRETRO_GITHUB = "https://raw.githubusercontent.com/libretro-thumbnails/"
# Which ScreenScraper picture to try first, per shape on the shelf. The real thing first (owner 2026-12-21: "pull real
# cartridges, the support media for every console"): a disc shape takes the disc scan (support-2D: drawn whole when its
# corners are see-through, art.real_choice), a cart shape the flat label scan (support-texture), then the photo of the
# cart (cropped to its label); box art only when ScreenScraper has no scan of the game's media.
DISC_MEDIA_ORDER = ("support-2D", "support-texture", "box-2D")
MEDIA_ORDER = {
    "disc": DISC_MEDIA_ORDER,
    "cd": DISC_MEDIA_ORDER,
    "dvd": DISC_MEDIA_ORDER,
    "gcdisc": DISC_MEDIA_ORDER,
    "umd": DISC_MEDIA_ORDER,
    "port": ("box-2D",),
}
DEFAULT_MEDIA_ORDER = ("support-texture", "support-2D", "box-2D")
PHYSICAL_MEDIA = ("support-texture", "support-2D")   # a scan of the real cart / disc / label (not box art)
SS_ASKED = "ss2:"  # art_asked.json: "ss2:<game key>" = ScreenScraper was asked for this game's real media, both scans (signed in;
                   # "ss:" was the first pass, main scan only: those games are asked once more for the second scan)
PORT_ASKED = "port:"   # art_asked.json: "port:<game key>" = a port was looked up as its console game (port_origins.py, 2026-12-22;
                       # ports asked before that had nothing found and are asked once more)
SGDB_ASKED = "sg:"     # art_asked.json: "sg:<game key>" = SteamGridDB was asked for a game without any picture (label_fill.py)
LEAST_FREE = 300 << 20          # bytes: with less free on the memory card no more art is downloaded
CARD_FULL = "Memory card nearly full: no more art downloaded"
SECOND_NAME = "ss-label"   # a disc's label scan, the second picture: cartphotos/<system>/<rom>/ss-label.png (Cart Studio's extras)
REGION_ORDER = ("us", "wor", "eu", "ss", "uk", "jp")
DISC_SYSTEMS = {"psx", "pcenginecd", "segacd", "saturn", "dreamcast", "psp", "ps2", "gc", "wii", "wiiu", "ps3", "xbox"}


class ScrapeError(Exception):
    """Something went wrong for one game; carry on with the next."""


class StopScraping(ScrapeError):
    """Bad sign-in, daily limit, or the service is closed: stop the run."""


# -- accounts: cartshelf/accounts.py (R1: loading the log-ins at start no longer imports the network code below) --

from .accounts import Accounts  # noqa: E402,F401  (scraper.Accounts, as before)


# -- http ---------------------------------------------------------------------

def _where(url: str) -> str:
    """The site's name only: the rest of an address says which game, and its query string holds the sign-in."""
    if url.startswith(LIBRETRO_GITHUB):
        return "libretro on GitHub"
    return urllib.parse.urlsplit(url).hostname or "the site"


MAX_BYTES = 12 * 1024 * 1024      # an answer or a picture larger than this is not read to its end


def read_all(resp) -> bytes:
    """An answer's bytes; ValueError when there are more than MAX_BYTES (a handheld has 1 GB of memory for everything)."""
    data = resp.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("too large")
    return data


def http_get(url: str, timeout: float = 25) -> tuple:
    """Returns (status, body bytes). Never raises for HTTP error codes."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        from . import net_open
        with net_open.urlopen(req, timeout=timeout) as resp:
            return resp.status, read_all(resp)
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read() or b""
    except (urllib.error.URLError, OSError) as exc:
        raise ScrapeError(f"network error at {_where(url)}: {getattr(exc, 'reason', exc)}") from None
    except (http.client.HTTPException, ValueError) as exc:         # (its words may hold the whole address, log-in and all)
        raise ScrapeError(f"network error at {_where(url)}: {type(exc).__name__}") from None


# -- rom identity -------------------------------------------------------------

@record
class RomInfo:
    name: str
    size: int
    crc: str = ""
    md5: str = ""
    sha1: str = ""


def rom_info(path: Path, system_id: str = "") -> RomInfo:
    if path.suffix.lower() == ".zip":
        try:
            with zipfile.ZipFile(path) as z:
                files = [i for i in z.infolist() if not i.is_dir()]
                if files:
                    biggest = max(files, key=lambda i: i.file_size)
                    return RomInfo(os.path.basename(biggest.filename), biggest.file_size,
                                   f"{biggest.CRC:08X}")
        except (zipfile.BadZipFile, OSError):
            pass
    size = path.stat().st_size
    info = RomInfo(path.name, size)
    if system_id in DISC_SYSTEMS or size > HASH_LIMIT or size == 0:
        return info
    crc, md5, sha1 = 0, hashlib.md5(), hashlib.sha1()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            crc = zlib.crc32(chunk, crc)
            md5.update(chunk)
            sha1.update(chunk)
    info.crc, info.md5, info.sha1 = f"{crc & 0xFFFFFFFF:08X}", md5.hexdigest(), sha1.hexdigest()
    return info


# -- ScreenScraper ------------------------------------------------------------

class ScreenScraper:
    def __init__(self, accounts: Accounts, get=http_get):
        self.acc = accounts
        self.get = get

    def _url(self, endpoint: str, **extra) -> str:
        params = {"devid": self.acc.dev_id, "devpassword": self.acc.dev_password,
                  "softname": SOFTNAME, "output": "json"}
        if self.acc.ss_user:
            params["ssid"] = self.acc.ss_user
            params["sspassword"] = self.acc.ss_password
        params.update({k: v for k, v in extra.items() if v not in ("", None)})
        return SS_API + endpoint + "?" + urllib.parse.urlencode(params)

    def _json(self, endpoint: str, **extra):
        text = self._text(endpoint, **extra)
        if text is None:
            return None
        try:
            return json.loads(text)
        except ValueError:
            raise ScrapeError(f"ScreenScraper sent something unexpected: {text[:120]}") from None

    def _text(self, endpoint: str, **extra):
        """The answer's text (None = not found); ScreenScraper's refusals raise."""
        status, body = self.get(self._url(endpoint, **extra))
        text = body.decode("utf-8", errors="replace").strip()
        if status == 404 or (status == 200 and not text.startswith("{")
                             and ("non trouv" in text.lower() or "not found" in text.lower())):
            return None
        if status in (401, 403):
            raise StopScraping("ScreenScraper refused the sign-in. Check the developer ID, "
                               "developer password, user name and password.")
        if status in (429, 430, 431):
            raise StopScraping("ScreenScraper daily limit reached. Try again tomorrow.")
        if status == 423:
            raise StopScraping("ScreenScraper's API is closed right now. Try later.")
        if status == 426:
            raise StopScraping("ScreenScraper does not accept this app name.")
        if status != 200:
            raise ScrapeError(f"ScreenScraper answered {status}: {text[:120]}")
        if not text.startswith("{"):
            raise ScrapeError(f"ScreenScraper sent something unexpected: {text[:120]}")
        return text

    def user_info(self) -> dict:
        data = self._json("ssuserInfos.php")
        if not data:
            raise StopScraping("ScreenScraper did not recognise that account.")
        return data.get("response", {}).get("ssuser", {}) or {}

    def medias(self, system_id: str, rom: RomInfo) -> list:
        ss_system = SS_SYSTEMS.get(system_id)
        if ss_system is None:
            return []
        text = self._text("jeuInfos.php", systemeid=ss_system,
                          romtype="iso" if system_id in DISC_SYSTEMS else "rom",
                          romnom=rom.name, romtaille=rom.size,
                          crc=rom.crc, md5=rom.md5, sha1=rom.sha1)
        return media_list(text) if text else []

    def search(self, name: str) -> list:
        """ScreenScraper's search for `name` on every system (a port's console original: port_origins.py): [(our system id or
        "", {"names": [...], "medias": [...]})], best match first. Parsed whole on the job's thread (one answer per port,
        asked once: not media_list's every-game case)."""
        text = self._text("jeuRecherche.php", recherche=name)
        if not text:
            return []
        try:
            games = (json.loads(text).get("response") or {}).get("jeux") or []
        except (ValueError, AttributeError):
            raise ScrapeError(f"ScreenScraper sent something unexpected: {text[:120]}") from None
        ours = {}
        for sid, ss_id in SS_SYSTEMS.items():
            ours.setdefault(str(ss_id), sid)
        ours[str(SS_PC)] = "pc"                 # (no shelf of ours: pick() never takes it for a cart, every() offers its pictures)
        out = []
        for g in games:
            if not isinstance(g, dict) or not g.get("id"):
                continue
            ss_id = str((g.get("systeme") or {}).get("id", ""))
            names = [n.get("text", "") for n in g.get("noms") or [] if isinstance(n, dict)]
            medias = [{k: m.get(k) for k in ("type", "url", "region")} for m in g.get("medias") or [] if isinstance(m, dict)]
            out.append((ours.get(ss_id, ""), {"names": names, "medias": medias}))
        return out


_MEDIA = None


def media_list(text: str) -> list:
    """The "medias" of a jeuInfos answer, WITHOUT parsing the whole answer (SP 4 2026-12-19: json.loads of a 100-300 KB
    answer holds the GIL for 200-320 ms at 792 MHz, a stalled shelf frame per game). Each media is a flat object
    {"type": ..., "url": ..., "region": ...}: found with one regular expression (fast, in C) and parsed alone."""
    global _MEDIA
    import re
    if _MEDIA is None:
        _MEDIA = re.compile(r'\{\s*"type"\s*:\s*"[^"]*"[^{}]*\}')
    at = text.find('"medias"')
    if at < 0:
        return []
    out = []
    for m in _MEDIA.finditer(text, at):
        try:
            item = json.loads(m.group(0))
        except ValueError:
            continue
        if isinstance(item, dict):
            out.append(item)
    return out


def pick_media(medias: list, order) -> dict | None:
    """The first media type in `order` that exists, in the preferred region."""
    for kind in order:
        found = [m for m in medias if m.get("type") == kind and m.get("url")]
        if not found:
            continue
        rank = {r: i for i, r in enumerate(REGION_ORDER)}
        found.sort(key=lambda m: rank.get(m.get("region", ""), len(rank)))
        return found[0]
    return None


def media_candidates(medias: list, order) -> list:
    """Every media of the types in `order`, type by type, each in region order (pick_media's first is the first here)."""
    rank = {r: i for i, r in enumerate(REGION_ORDER)}
    out = []
    for kind in order:
        found = [m for m in medias if m.get("type") == kind and m.get("url")]
        found.sort(key=lambda m: rank.get(m.get("region", ""), len(rank)))
        out += found
    return out


def fetch_media(get, medias: list, order, what: str = "") -> tuple:
    """(media, picture bytes) of the first media in `order`, or (None, None). A scan of the real cart / disc
    that is a store or download card is skipped for the next one (store_cards.py, owner 2026-12-22): the game's other cart
    pictures first, then the next kind (box art)."""
    from . import store_cards
    for media in media_candidates(medias, order):
        status, data = get(media["url"])
        if status != 200 or not image_ext(data):
            return None, None                    # (as before: no second request when the site doesn't give a picture)
        if media.get("type") in PHYSICAL_MEDIA and store_cards.is_store_card(data):
            log.info("store card skipped%s (%s, %s)", f" for {what}" if what else "", media.get("type"), media.get("region", ""))
            continue
        return media, data
    return None, None


# -- TheGamesDB ---------------------------------------------------------------

def same_title(title: str) -> str:
    """A title as compared between sources: case, accents on Latin letters, punctuation, "Name, The", & / and don't
    matter; every word and number does, in any script."""
    import re
    import unicodedata
    t = re.sub("(?<=[A-Za-z])[\u0300-\u036f]+", "", unicodedata.normalize("NFKD", title))   # (other scripts keep theirs: ga isn't ka)
    t = unicodedata.normalize("NFKC", t).casefold().replace("&", " and ")
    t = re.sub(r"^(.*?), (the|a|an)\b(.*)$", r"\2 \1\3", t)
    t = re.sub("['\u2019]", "", t)
    return " ".join("".join(c if unicodedata.category(c)[0] in "LNM" else " " for c in t).split())


class TheGamesDB:
    def __init__(self, accounts: Accounts, get=http_get):
        self.acc = accounts
        self.get = get

    def _json(self, endpoint: str, **params):
        params["apikey"] = self.acc.tgdb_key
        url = TGDB_API + endpoint + "?" + urllib.parse.urlencode(params)
        status, body = self.get(url)
        if status in (401, 403):
            raise StopScraping("TheGamesDB refused the API key.")
        if status == 429:
            raise StopScraping("TheGamesDB monthly limit reached for this key.")
        if status != 200:
            raise ScrapeError(f"TheGamesDB answered {status}")
        try:
            return json.loads(body.decode("utf-8", errors="replace"))
        except ValueError:
            raise ScrapeError("TheGamesDB sent something unexpected") from None

    def boxart_url(self, system_id: str, title: str) -> str | None:
        platform = TGDB_PLATFORMS.get(system_id)
        if platform is None:
            return None
        data = self._json("Games/ByGameName", name=title, **{"filter[platform]": platform})
        games = (data.get("data") or {}).get("games") or []
        if not games:
            return None
        # the same title only: the first of other hits was another game's cover, put on without a word (2026-11-25)
        want = same_title(title)
        game = next((g for g in games if want and same_title(str(g.get("game_title", ""))) == want), None)
        if game is None:
            return None
        gid = str(game.get("id"))
        data = self._json("Games/Images", games_id=gid, **{"filter[type]": "boxart"})
        payload = data.get("data") or {}
        base = (payload.get("base_url") or {}).get("original", "")
        images = (payload.get("images") or {}).get(gid) or []
        front = next((i for i in images if i.get("side") == "front"), None)
        if not front or not base:
            return None
        return base + front["filename"]


# -- libretro thumbnails ------------------------------------------------------

_ILLEGAL = str.maketrans({c: "_" for c in '&*/:`<>?\\|"'})   # \\ = one backslash (also replaced)


def libretro_names(stem: str) -> list:
    """File names to try: as is, without revision / version tags, then name + region only."""
    import re
    names = [stem]
    no_rev = re.sub(r"\s*\((Rev [^)]*|v\d[^)]*|Beta[^)]*|Proto[^)]*)\)", "", stem).strip()
    names.append(no_rev)
    m = re.match(r"^(.*?)\s*(\([^)]*\))", no_rev)
    if m:
        names.append(f"{m.group(1)} {m.group(2)}")
    out = []
    for n in names:
        n = n.translate(_ILLEGAL)
        if n and n not in out:
            out.append(n)
    return out


class Libretro:
    """Pictures from libretro's server, else from libretro's GitHub copy of the same set. After
    SERVER_MISSES games in a row that only GitHub had, the server is skipped for this run (it was
    empty on 2026-11-22, which would double every request).

    On GitHub many files are git links to another region's picture (2026-12-19: 111 of 254 of the owner's box arts and
    logos): raw.githubusercontent.com then sends the link's text, e.g. "Banjo-Kazooie (USA).png", not a picture.
    That name is followed once, in the same folder."""

    SERVER_MISSES = 3
    BOXART, LOGO = "Named_Boxarts", "Named_Logos"   # (no label scans in libretro's sets: Boxarts, Logos, Titles, Snaps)
    TITLE, SNAP = "Named_Titles", "Named_Snaps"     # (pixel art at the game's own size: ArtFetch's callers scale it nearest)

    def __init__(self, get=http_get):
        self.get = get
        self._misses = 0

    def _bases(self, folder: str, kind: str) -> list:
        server = LIBRETRO_API + urllib.parse.quote(folder) + "/" + kind + "/"
        github = LIBRETRO_GITHUB + urllib.parse.quote(folder.replace(" ", "_")) + "/master/" + kind + "/"
        return ([] if self._misses >= self.SERVER_MISSES else [("server", server)]) + [("github", github)]

    def _picture(self, url: str, base: str) -> bytes | None:
        status, data = self.get(url)
        if status != 200:
            return None
        if image_ext(data):
            return data
        link = linked_name(data)
        if link:
            status, data = self.get(base + urllib.parse.quote(link))
            if status == 200 and image_ext(data):
                return data
        return None

    def fetch(self, system_id: str, stem: str, kind: str) -> bytes | None:
        folder = LIBRETRO_SYSTEMS.get(system_id)
        if not folder:
            return None
        names = libretro_names(stem)
        for where, base in self._bases(folder, kind):
            for name in names:
                data = self._picture(base + urllib.parse.quote(name) + ".png", base)
                if data:
                    if where == "server":
                        self._misses = 0
                    else:
                        self._misses += 1
                    return data
        return None

    def boxart(self, system_id: str, stem: str) -> bytes | None:
        return self.fetch(system_id, stem, self.BOXART)

    def logo(self, system_id: str, stem: str) -> bytes | None:
        return self.fetch(system_id, stem, self.LOGO)


def linked_name(data: bytes) -> str | None:
    """The picture a git link on libretro's GitHub points to (its whole text is a file name in the same folder)."""
    if not data or len(data) > 300:
        return None
    try:
        text = data.decode("utf-8").strip()
    except UnicodeDecodeError:
        return None
    if "/" in text or "\\" in text or "\n" in text or not text.lower().endswith(".png"):
        return None
    return text


# -- saving -------------------------------------------------------------------

def image_ext(data: bytes) -> str | None:
    if data.startswith(b"\x89PNG"):
        return ".png"
    if data.startswith(b"\xff\xd8"):
        return ".jpg"
    return None


# what each kind of download is, and the folder (next to labels/) it is saved in
KIND_FOLDERS = {"label": "labels", "cart": "cartphotos", "art": "boxart"}
SS_KINDS = {"support-texture": "label", "support-2D": "cart", "box-2D": "art"}


def kind_dir(labels_dir: Path, kind: str) -> Path:
    return labels_dir.parent / KIND_FOLDERS[kind]


def existing_label(labels_dir: Path, game) -> Path | None:
    """Any art already downloaded for this game, of any kind."""
    for kind in KIND_FOLDERS:
        for ext in LABEL_EXTS:
            p = kind_dir(labels_dir, kind) / game.system.id / (rom_stem(game.path) + ext)
            if p.is_file():
                return p
    return None


def _write(target: Path, data: bytes) -> None:
    """A picture written whole (a .part file first), the other picture type of the same name removed."""
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".part")
    tmp.write_bytes(data)
    from . import safe_fs
    safe_fs.replace(tmp, target)
    for other in LABEL_EXTS:
        if other != target.suffix:
            target.with_suffix(other).unlink(missing_ok=True)


def save_label(labels_dir: Path, game, data: bytes, kind: str = "label") -> Path:
    ext = image_ext(data)
    if not ext:
        raise ScrapeError("downloaded file is not a PNG or JPEG")
    folder = kind_dir(labels_dir, kind) / game.system.id
    folder.mkdir(parents=True, exist_ok=True)
    stem = rom_stem(game.path)
    target = folder / (stem + ext)
    tmp = folder / (stem + ext + ".part")
    tmp.write_bytes(data)
    from . import safe_fs
    safe_fs.replace(tmp, target)   # retried: Windows may hold the file a moment
    for other in LABEL_EXTS:
        if other != ext:
            (folder / (stem + other)).unlink(missing_ok=True)
    return target


# -- a whole run --------------------------------------------------------------

@record
class Progress:
    total: int = 0
    done: int = 0
    found: int = 0
    missing: int = 0
    skipped: int = 0
    errors: int = 0
    current: str = ""
    message: str = ""
    changed: bool = False     # something was saved that wasn't there before
    why: str = ""             # one game that got nothing: what would help (App._poll_art shows it)
    finished: bool = False


class ScrapeJob(threading.Thread):
    """Downloads labels for `games`. Safe to run in the background: it only
    writes files and updates `progress`."""

    def __init__(self, games: list, labels_dir: Path, accounts: Accounts,
                 force: bool = False, get=http_get, pause: float = 0.3, logos: bool = False, auto: bool = False,
                 id_only: bool = False, ss_asked=()):
        super().__init__(name="label-lookup", daemon=True)
        self.ss_asked = set(ss_asked)   # SS_ASKED keys: games whose real media ScreenScraper was already asked for
        self.games = list(games)
        self.logos = logos     # also the game's logo for the logo label (logo_label.py), where box art is its best picture
        self.one = None        # This game > Download art: the one game this job is for (art_menus.start_art)
        self.auto = auto       # started by CartShelf itself (App._auto_art): quiet, and gives up when there's no network
        self.asked = []        # keys of the games this job asked the sites about (found or not): App keeps them in art_asked
        self.on_asked = None   # called on this thread with each game's new keys as its answer comes in (App._remember_asked:
                               # SP 6 2026-12-22, a restart mid-run asked every game again from the first)
        self._flushed = 0
        self.breathe = Breather()      # gives way to the screen between games; App's own runs wait for a scroll too (App._auto_art)
        self.labels_dir = labels_dir
        self.force = force
        self.get = get
        self.pause = pause
        # id_only (config ss_id_only, a test 2026-12-19): CartShelf's own developer ID with no member sign-in
        self.ss = ScreenScraper(accounts, get) if accounts.ss_use or (id_only and accounts.ss_ready) else None
        self.tgdb = TheGamesDB(accounts, get) if accounts.tgdb_ready else None
        self.libretro = Libretro(get)  # no account needed
        from . import label_fill
        self.sgdb = label_fill.client(accounts.sgdb_key, self.stopping)
        self._medias: list = []         # this game's pictures at ScreenScraper (here from the start: set on the job's thread)
        self._real = False              # this game just got a scan of its real label, cart or disc
        self.progress = Progress(total=len(self.games))
        self._cancel = threading.Event()

    def cancel(self):
        self._cancel.set()

    def stopping(self) -> bool:
        return self._cancel.is_set()

    def _flush_asked(self) -> None:
        """The keys asked since the last call, handed to on_asked (saved at once, so a restart carries on where it stopped). A
        game whose lookup failed on the network never got its keys: it is asked again."""
        new = self.asked[self._flushed:]
        self._flushed = len(self.asked)
        if new and self.on_asked is not None:
            try:
                self.on_asked(new)
            except Exception:                   # (saving never stops the downloads)
                log.exception("art_asked not saved")

    def media_order(self, game) -> tuple:
        return MEDIA_ORDER.get(game.system.media, DEFAULT_MEDIA_ORDER)

    def _art_for(self, game, physical_only: bool = False):
        """(picture bytes, kind) from the best source that has one, or (None, None). physical_only: only a ScreenScraper
        scan of the real media (a game that has box art already, looked up again once signed in: ScrapeJob._todo)."""
        if self.ss and game.system.id in SS_SYSTEMS:
            try:
                medias = self.ss.medias(game.system.id, rom_info(game.path, game.system.id))
            except StopScraping as exc:
                if not self.auto:
                    raise
                # by itself: ScreenScraper refused (sign-in, daily limit, closed): the rest of this run from libretro
                log.warning("ScreenScraper stopped (%s): the rest from libretro", exc)
                self.ss, medias = None, []
            self._medias = medias
            order = self.media_order(game)
            if physical_only:
                order = tuple(k for k in order if k in PHYSICAL_MEDIA)
            media, data = fetch_media(self.get, medias, order, game.key)
            if media:
                return data, SS_KINDS.get(media.get("type"), "art")
        if physical_only:
            return None, None
        if self.tgdb and game.system.id in TGDB_PLATFORMS:
            url = self.tgdb.boxart_url(game.system.id, game.title)
            if url:
                status, data = self.get(url)
                if status == 200 and image_ext(data):
                    return data, "art"
        if game.system.id in LIBRETRO_SYSTEMS:
            data = self.libretro.boxart(game.system.id, rom_stem(game.path))
            if data:
                return data, "art"
        return None, None

    def _save(self, game, data: bytes, kind: str) -> None:
        old = kind_dir(self.labels_dir, kind) / game.system.id / (rom_stem(game.path) + (image_ext(data) or ""))
        try:
            same = old.read_bytes() == data
        except OSError:
            same = False
        save_label(self.labels_dir, game, data, kind)
        self.progress.changed |= not same
        self._real |= kind != "art"

    def _card_full(self) -> bool:
        import shutil
        try:
            return shutil.disk_usage(self.labels_dir.parent).free < LEAST_FREE
        except OSError:
            return False

    def _asked_all(self, game) -> bool:
        """By itself: the other sites had their turn with this game, only SteamGridDB hasn't."""
        return (self.auto and self.sgdb is not None and game.key in self.ss_asked and (not self.ss or SS_ASKED + game.key in self.ss_asked)
                and (PORT_ASKED + game.key in self.ss_asked or not self._origin(game)))

    def _fill(self, game, found: int, missing: int) -> None:
        """One picture from SteamGridDB (label_fill.py). A single game asked for by hand: when it has no real scan. Otherwise only for a
        game without any picture. `found`, `missing`: the counts before this game."""
        from . import label_fill
        p = self.progress
        if self.sgdb is None or self._cancel.is_set():
            return
        if self.one is None:
            if p.found > found or game.label is not None or existing_label(self.labels_dir, game) is not None:
                return
        elif self._real or self._has_real(game):
            return
        from . import give_way, sgdb_art
        try:
            with give_way.working():
                data = label_fill.best(self.sgdb, game, self.labels_dir.parent)
        except sgdb_art.Error as exc:           # (refused, or too many requests: not asked again in this run)
            log.warning("%s", exc)
            self.sgdb, p.why = None, p.why if p.found > found else str(exc)
            return
        except Exception as exc:                # (one broken picture never ends the run)
            log.warning("no SteamGridDB picture for %s (%s)", game.key, type(exc).__name__)
            return
        if self._cancel.is_set():
            return
        self.asked.append(SGDB_ASKED + game.key)
        if not data:
            log.info("nothing on SteamGridDB fits the label of %s", game.key)
            return
        p.changed |= label_fill.keep(self.labels_dir, game, data)
        log.info("SteamGridDB picture kept for %s", game.key)
        p.why, p.missing = "", missing
        p.found = found + 1

    def _has_real(self, game) -> bool:
        """A scan or photo of the real label, cart or disc is there for the shape it has now."""
        from . import art
        if art.real_choice(game) is not None:
            return True
        have = existing_label(self.labels_dir, game)
        kind = game.label_kind if game.label is not None else ""
        if have is not None and have.parent.parent.name != KIND_FOLDERS["art"]:
            kind = "cart" if have.parent.parent.name == KIND_FOLDERS["cart"] else "label"
        return kind == "label" or kind == "cart" and not art.other_shape(game)

    def _logo_pair(self, game, box: bytes | None) -> bool:
        """The logo label's two pictures for this game (logo_label.py), from libretro; True when written."""
        from . import logo_label
        stem = rom_stem(game.path)
        data_dir = self.labels_dir.parent
        if game.system.id not in LIBRETRO_SYSTEMS or logo_label.has_pair(data_dir, game.system.id, stem):
            return False
        if box is None:
            return False
        logo = self.libretro.logo(game.system.id, stem)
        return bool(logo) and logo_label.save_pair(data_dir, game.system.id, stem, box, logo)

    def second_target(self, game, kind: str) -> Path:
        """Where the second real scan goes (owner 2026-12-21, "the cart pictures of the secondary media"), never in the way
        of the first: a cart's photo (support-2D) in cartphotos/ (after its label scan), a disc's label scan in
        cartphotos/<system>/<rom>/ss-label (one of the extra pictures Cart Studio offers, after the disc scan)."""
        stem = rom_stem(game.path)
        folder = kind_dir(self.labels_dir, "cart") / game.system.id
        return folder / stem / SECOND_NAME if kind == "support-texture" else folder / stem

    def second_kind(self, game) -> str | None:
        """The second real scan for this game's shape: the physical kind after the first in media_order."""
        kinds = [k for k in self.media_order(game) if k in PHYSICAL_MEDIA]
        return kinds[1] if len(kinds) > 1 else None

    def has_second(self, game) -> bool:
        kind = self.second_kind(game)
        if kind is None:
            return True
        t = self.second_target(game, kind)
        return any(t.with_name(t.name + e).is_file() for e in LABEL_EXTS)

    def _second(self, game) -> bool:
        """The second real scan from the answer _art_for just got (one more picture, no new lookup); True when saved."""
        kind = self.second_kind(game)
        medias = getattr(self, "_medias", None) or []
        if kind is None or self.has_second(game):
            return False
        media, data = fetch_media(self.get, medias, (kind,), game.key)
        ext = image_ext(data) if media else None
        if not ext:
            return False
        t = self.second_target(game, kind)
        t.parent.mkdir(parents=True, exist_ok=True)
        tmp = t.with_name(t.name + ext + ".part")
        tmp.write_bytes(data)
        from . import safe_fs
        safe_fs.replace(tmp, t.with_name(t.name + ext))
        log.info("second scan (%s) saved for %s", kind, game.key)
        return True

    def upgrade(self, game, have) -> bool:
        """Signed in to ScreenScraper and this game has only box art (CartShelf's boxart/ or gamelist.xml's picture): ask
        once for a scan of its real cart / disc (owner 2026-12-21), keeping the box art when there is none."""
        if not self.ss or game.system.id not in SS_SYSTEMS or SS_ASKED + game.key in self.ss_asked:
            return False
        if not any(k in PHYSICAL_MEDIA for k in self.media_order(game)):
            return False
        if have is not None:
            return have.parent.parent.name == KIND_FOLDERS["art"] or not self.has_second(game)
        return getattr(game, "label_kind", "label") == "art"

    def _todo(self, game):
        """(look up art?, box art already here for a logo label or None). look is "upgrade" for a game with box art only
        that ScreenScraper may have a real scan of (ScrapeJob.upgrade)."""
        have = existing_label(self.labels_dir, game)
        if not self.force and self.upgrade(game, have):
            return "upgrade", None
        if self.force or have is None:
            return True, None
        if self.logos and have.parent.parent.name == KIND_FOLDERS["art"]:
            from . import logo_label
            if not logo_label.has_pair(self.labels_dir.parent, game.system.id, rom_stem(game.path)):
                return False, have
        return False, None

    @staticmethod
    def _origin(game):
        from . import port_origins
        return port_origins.is_candidate(game) or None

    def port_targets(self, game) -> tuple:
        """(the folder of its real disc / cart pictures, box art's path without its extension): cartphotos/ports/<rom>/, where
        shape-<media>.png gives the port that console's shape (shapes.real_shape), and boxart/ports/<rom>."""
        stem = rom_stem(game.path)
        return kind_dir(self.labels_dir, "cart") / game.system.id / stem, kind_dir(self.labels_dir, "art") / game.system.id / stem

    def _port(self, game, p) -> None:
        """A port named as a console game (owner 2026-12-22; port_origins.find): its real disc / cart scan
        (ScreenScraper's support-2D, signed in) and its box art. Never over a picture the user put there: with any shape-*
        picture already there no scan is saved, whatever `force` says; box art is CartShelf's own download (boxart/), redone
        only with force (This game > Download art, Replace all art). No whole-name match: nothing changes."""
        from . import port_origins
        from .library import SHAPE_CART_PREFIX
        folder, box = self.port_targets(game)
        try:
            has_shape = any(f.name.casefold().startswith(SHAPE_CART_PREFIX) for f in folder.iterdir())
        except OSError:
            has_shape = False
        has_box = any(box.with_name(box.name + e).is_file() for e in LABEL_EXTS)
        need_shape, need_box = not has_shape and self.ss is not None, not has_box or self.force
        if not need_shape and not need_box:
            p.skipped += 1
            return
        match, why = None, []
        wide = 0 if self.auto else port_origins.WIDE_ONE if self.one is not None else port_origins.WIDE_SHELF
        try:
            match = port_origins.find(game, self.ss, self.libretro, wide=wide, why=why)
        except StopScraping as exc:
            if not self.auto:
                raise
            log.warning("ScreenScraper stopped (%s): the rest from libretro", exc)
            self.ss = None
            match = port_origins.find(game, None, self.libretro, wide=wide, why=why)
        self.asked += [game.key, PORT_ASKED + game.key] + ([SS_ASKED + game.key] if self.ss else [])
        if match is None:
            log.info("no console game named as %s", game.key)
            p.missing += 1
            p.why = ("several consoles have this game" if why else "no console game of that name" if self.ss else
                     "add ScreenScraper in Accounts")
            return
        found = False
        if need_shape:
            media, data = fetch_media(self.get, match.medias, ("support-2D",), game.key)
            if media:
                ext = image_ext(data)
                if ext:
                    _write(folder / (SHAPE_CART_PREFIX + match.media + ext), data)
                    found = self._real = self.progress.changed = True
                    log.info("%s scan saved for %s (as the %s game)", match.media, game.key, match.system)
        if need_box:
            data = match.box
            media = None if data else pick_media(match.medias, ("box-2D",))
            if media:
                status, data = self.get(media["url"])
                data = data if status == 200 and image_ext(data) else None
            if data:
                self._save(game, data, "art")
                found = True
                log.info("box art saved for %s (as the %s game)", game.key, match.system)
        if found:
            p.found += 1
        else:
            p.missing += 1

    def run(self):
        p = self.progress
        offline = 0
        try:
            for game in self.games:
                self._flush_asked()
                self.breathe()
                if self._cancel.is_set():
                    p.message = "Stopped"
                    break
                if self._card_full():
                    raise StopScraping(CARD_FULL)
                p.current = game.title
                was, self._real = (p.found, p.missing), False
                if self._asked_all(game):
                    self._fill(game, *was)
                    p.done += 1
                    continue
                if self._origin(game):          # a port named as a console game: scraped as that game (port_origins.py)
                    try:
                        self._port(game, p)
                    except StopScraping:
                        raise
                    except (ScrapeError, OSError) as exc:
                        p.errors += 1
                        log.warning("art for %s failed: %s", game.key, exc)
                    self._fill(game, *was)
                    p.done += 1
                    continue
                look, have = self._todo(game)
                if not look and have is None:
                    p.skipped += 1
                    p.done += 1
                    continue
                try:
                    if look == "upgrade":
                        have = existing_label(self.labels_dir, game)
                        real = have is not None and have.parent.parent.name != KIND_FOLDERS["art"]
                        if real:                 # the main scan is here: only the second one
                            self._medias = []
                            try:
                                self._medias = self.ss.medias(game.system.id, rom_info(game.path, game.system.id))
                            except StopScraping as exc:
                                if not self.auto:
                                    raise
                                log.warning("ScreenScraper stopped (%s)", exc)
                                self.ss = None
                            data = None
                        else:
                            data, kind = self._art_for(game, physical_only=True)
                        self.asked += [game.key, SS_ASKED + game.key]
                        if data:
                            self._save(game, data, kind)
                            log.info("real %s scan saved for %s (had box art)", kind, game.key)
                        second = bool(self.ss) and (real or data is not None) and self._second(game)
                        if data or second:
                            p.found += 1
                        else:
                            p.skipped += 1
                        box = None
                    elif look:
                        data, kind = self._art_for(game)
                        self.asked.append(game.key)
                        if self.ss:
                            self.asked.append(SS_ASKED + game.key)
                        if data:
                            self._save(game, data, kind)
                            p.found += 1
                            log.info("art saved for %s", game.key)
                            if self.ss and kind in ("label", "cart"):
                                p.changed |= self._second(game)
                        else:
                            p.missing += 1
                            log.info("no art found for %s", game.key)
                        box = data if data and kind == "art" else None
                    else:
                        box = have.read_bytes()
                    if self.logos and box is not None and self._logo_pair(game, box):
                        if not look:
                            p.found += 1
                        log.info("logo label saved for %s", game.key)
                    offline = 0
                    if look and look != "upgrade":
                        self._fill(game, *was)
                except StopScraping:
                    raise
                except (ScrapeError, OSError) as exc:
                    p.errors += 1
                    log.warning("art for %s failed: %s", game.key, exc)
                    offline = offline + 1 if str(exc).startswith("network error") else 0
                    if self.auto and offline >= 3:
                        raise StopScraping("No internet: art downloads wait for the next start") from None
                p.done += 1
                if self.pause:
                    time.sleep(self.pause)
        except StopScraping as exc:
            p.message = str(exc)
            log.warning("art download stopped: %s", exc)
        self._flush_asked()
        if not p.message:
            p.message = (f"Art: {p.found} new, {p.missing} not found"
                         + (f", {p.errors} failed" if p.errors else ""))
        p.current = ""
        p.finished = True


# -- one game, the pictures asked for (posters, 2026-12-21) ----------------------------------------------------------------------

# ScreenScraper media type -> libretro's folder, where libretro has the same kind of picture (no account needed)
LIBRETRO_KINDS = {"box-2D": Libretro.BOXART, "wheel": Libretro.LOGO, "sstitle": Libretro.TITLE, "ss": Libretro.SNAP}


MAX_PICTURES = 24         # one game's `more` fetch at most (each is downloaded and looked at on the handheld)
MAX_SIDE = 800            # ScreenScraper is asked for pictures no larger (a poster is drawn far smaller)
REGION_TAGS = (("us", "(USA)"), ("eu", "(Europe)"), ("jp", "(Japan)"), ("", "(World)"), ("us", "(USA, Europe)"))
LONG_TAGS = (("eu", "(Europe) (En,Fr,De)"), ("us", "(Japan, USA) (En,Ja)"), ("eu", "(Europe) (En,Fr,De,Es,It)"))   # libretro's names often
# end in languages; asked for only when that region's plain name had nothing
NO_REGION_SETS = {"fbneo", "mame", "neogeo", "scummvm", "dos"}   # (libretro names these without a region)
SS_PC = 138               # ScreenScraper's "PC Windows": a port's PC version (its pictures only, for the poster picker)


def media_variants(medias: list, kind: str) -> list:
    """[(region, url)] of every picture of one type, best region first, each address once."""
    rank = {r: i for i, r in enumerate(REGION_ORDER)}
    found = [m for m in medias if m.get("type") == kind and m.get("url")]
    found.sort(key=lambda m: rank.get(m.get("region") or "", len(rank)))
    return list({m["url"]: (str(m.get("region") or "").lower(), m["url"]) for m in reversed(found)}.values())[::-1]


def needs_account() -> str:
    """For a port that nothing can be asked about: no sign-in, and no game files that say which console it is from."""
    try:
        from . import sgdb_art  # noqa: F401 - (taken out: only ScreenScraper is named)
        key = " or a SteamGridDB key"
    except ImportError:
        key = ""
    return f"To get art for this port, add a free ScreenScraper account{key} in Accounts"


def _smaller(url: str) -> str:
    """A ScreenScraper picture's address asking for at most MAX_SIDE a side (mediaJeu.php's own maxwidth / maxheight)."""
    return f"{url}&maxwidth={MAX_SIDE}&maxheight={MAX_SIDE}" if "mediaJeu.php?" in url and "maxwidth" not in url else url


class ArtFetch(threading.Thread):
    """The pictures `kinds` (ScreenScraper media types: "box-2D", "box-3D", "fanart", "screenmarquee", "wheel", "ss", "sstitle",
    "support-texture", "support-2D" ...) for ONE game, on demand (owner 2026-12-21: posters fetch art for the game picked, never
    every shape for every game ahead of time). One ScreenScraper lookup when signed in (ScrapeJob's rules), then libretro for the
    kinds it has (LIBRETRO_KINDS). Each found picture is written to `dest`/<kind>.png|.jpg; nothing else is kept, and no URL is
    written anywhere (ScreenScraper's media URLs carry the sign-in). Runs in the background: the caller polls `finished` (or
    passes `on_done`, called on this thread) and reads `found` {kind: Path}; `message` says why there is nothing.

    `more` (the poster picker, 2026-12-22): every region's and version's picture of each type, not only the best one, named as in
    art_kinds.py ("box-2D~jp"), ones that look the same once (looks.py). For a port, signed in: every game of its whole name on our
    systems and PC, each labelled with its system, because the person sees and chooses here. After cancel() returns nothing more is
    written, so the folder can be deleted."""

    def __init__(self, game, kinds, dest: Path, accounts: Accounts, get=http_get, id_only: bool = False, on_done=None,
                 more: bool = False, fan_made_kinds=None):
        super().__init__(daemon=True)
        self.game = game
        self.fan_made_kinds = fan_made_kinds    # (`more`: only these of SteamGridDB's types, for one cart; None = a few of each)
        self.kinds = tuple(dict.fromkeys(kinds))
        self.dest = Path(dest)
        self.get = get
        self.ss = ScreenScraper(accounts, get) if accounts.ss_use or (id_only and accounts.ss_ready) else None
        self.sgdb_key = accounts.sgdb_key
        self.libretro = Libretro(self._once if more else get)
        self._not_there = set()                 # (`more`: addresses that had nothing; the names tried overlap)
        self.on_done = on_done
        self.more = more
        self.found = {}
        self.message = ""
        self.needs = ""                         # (`more`: a port no site could be asked about, and what would change that)
        self.finished = False
        self._cancel = threading.Event()
        self._looks = None                      # (`more`: looks.Looks)
        self._answer, self._answered = None, threading.Event()      # (`more`: ScreenScraper's, while it is still to be taken)
        self._writing = threading.Lock()
        self._taken = 0                         # (`more`: bytes of pictures downloaded)
        self.fan_made = None                    # (`more`: sgdb_art.Search, for the next batches: MoreFanMade)
        self.full = {}                          # (`more`: a small preview's name in `found` -> its full picture's address)

    def _once(self, url: str) -> tuple:
        if url in self._not_there:
            return 404, b""
        status, data = self.get(url)
        if status == 404:
            self._not_there.add(url)
        return status, data

    def cancel(self):
        with self._writing:                     # (a picture being written is finished first; none after)
            self._cancel.set()

    def _add(self, kind: str, region: str, data: bytes, system: str = "", full: str = "") -> None:
        """One more picture of a type (`more`): saved under its own name unless one that looks the same is there already. `full`: this is a
        small preview of the picture at that address."""
        from . import small_pictures
        self._taken += len(data)
        data = small_pictures.small(data)
        if not image_ext(data):
            return
        from . import art_kinds
        n = 1
        while art_kinds.stem(kind, region, n, system) in self.found:
            n += 1
        name = art_kinds.stem(kind, region, n, system)
        if not self._looks.new(data, name if kind in art_kinds.FAN_MADE else ""):       # (the official one of two is the one shown)
            return
        if full:
            self.full[name] = full
        self._save(name, data)

    def _had(self) -> None:
        """The game's own box art and the pictures kept for its posters count as had: the picker shows them already."""
        from . import small_pictures
        own = list(getattr(self.game, "choices", ()) or ())
        label = getattr(self.game, "label", None)
        if label and str(label) not in {str(p) for _kind, p in own}:
            own.append(("", label))
        if self.dest.parent.name == "fetched":      # (posters/fetched/<game>/: its kept ones are posters/<game>-...)
            own += [("", p) for p in sorted(self.dest.parent.parent.glob(self.dest.name + "-*")) if p.suffix.lower() in LABEL_EXTS]
        for kind, p in own:
            if kind in ("art", "") and p:
                try:
                    self._looks.new(small_pictures.small(Path(p).read_bytes()))
                except OSError:
                    pass

    def _stop_now(self) -> bool:
        """Asked before every picture: closed, enough downloaded, or little memory left (what is there already stays)."""
        from . import small_pictures
        if self._cancel.is_set() or self._taken >= small_pictures.ALL_BYTES:
            return True
        if small_pictures.low():
            if not self.message.startswith("not enough"):
                self.message = "not enough free memory for more pictures"
                log.warning("poster art: under %d MB available: no more pictures", small_pictures.LOW_MB)
            return True
        return False

    @property
    def gone(self) -> set:
        """The names of fan-made pictures an official one that looks the same came in for: not shown any more."""
        return set(getattr(self._looks, "gone", ()))

    def _full(self) -> bool:
        return sum(name.split("~", 1)[0] in self.kinds for name in tuple(self.found)) >= MAX_PICTURES or self._stop_now()

    def _get(self, url: str) -> bytes:
        """A picture's bytes, b"" when there is none: one that fails never costs the others."""
        try:
            status, data = self.get(url)
        except ScrapeError as exc:
            log.warning("one picture not fetched: %s", exc)
            self.message = self.message or str(exc)
            return b""
        return data if status == 200 else b""

    def _more_screenscraper(self, games: list) -> None:
        """[(system for the label, medias)]: each game's best picture of each type first, then the next ones."""
        lists = [(kind, system, media_variants(medias, kind)) for system, medias in games for kind in self.kinds]
        for turn in range(max((len(pics) for _k, _s, pics in lists), default=0)):
            for kind, system, pics in lists:
                if self._full():
                    return
                if turn < len(pics):
                    region, url = pics[turn]
                    self._add(kind, region, self._get(_smaller(url)), system)

    def _more_libretro(self, system: str, stem: str, between=lambda: None, port: bool = False) -> None:
        """libretro's front boxes: this game's and the other regions' under the same name. `between`: called before each. A
        port's are labelled with the system, as ScreenScraper's are."""
        if "box-2D" not in self.kinds or system not in LIBRETRO_SYSTEMS:
            return
        tries = [(next((r for r, tag in REGION_TAGS if tag in stem), ""), stem)]
        if system not in NO_REGION_SETS:
            name = stem.split(" (", 1)[0]
            tries += [(r, f"{name} {tag}") for r, tag in REGION_TAGS if tag not in stem]
            if self.ss is None:                 # (ScreenScraper has every region)
                tries += [(r, f"{name} {tag}") for r, tag in LONG_TAGS if tag not in stem]
        long, had = {f"{name} {tag}" for _r, tag in LONG_TAGS} if len(tries) > 1 else set(), set()
        for region, title in tries:
            if title in long and region in had:
                continue
            between()
            if self._full():
                return
            try:
                data = self.libretro.fetch(system, title, Libretro.BOXART)
            except ScrapeError as exc:
                log.warning("one picture not fetched: %s", exc)
                self.message = self.message or str(exc)
                continue
            if data:
                had.add(region)
                self._add("box-2D", region, data, system if port else "")

    def _run_more(self) -> None:
        """Nothing waits for ScreenScraper (17 s for one answer on SP 5): libretro's and SteamGridDB's pictures are fetched while it looks the
        game up on a thread of its own, its own ones as soon as it has answered. All on this thread: never two writers."""
        from . import looks, port_origins       # (looks needs pygame: only here, never at start-up)
        game = self.game
        self._looks = looks.Looks()
        self._had()
        port, system = port_origins.is_candidate(game), game.system.id
        if self.ss and port:
            self._look_up(lambda: port_origins.every(game, self.ss))
        elif self.ss and system in SS_SYSTEMS:
            self._look_up(lambda: [("", self.ss.medias(system, rom_info(game.path, system)))])
        if not port:
            self._more_libretro(system, rom_stem(game.path), self._take)
        self._more_fan_made()
        while self._answer is not None and not self._answered.wait(0.2):
            if self._cancel.is_set():
                return
        self._take()
        if not port or self._full():
            return
        match = port_origins.find(game, None, self.libretro, asked=bool(self.ss))
        if match is not None:
            self._more_libretro(match.system, match.libretro, port=True)
        elif not self.ss and not self.sgdb_key and not any(systems for _stem, systems in port_origins.game_files(game)):
            self.needs = needs_account()

    def _look_up(self, lookup) -> None:
        """Ask ScreenScraper on a thread; _take fetches what it names."""
        self._answer = []

        def ask(answer=self._answer):
            try:
                answer.append(lookup())
            except Exception as exc:            # (raised again in _take, on the fetch's own thread)
                answer.append(exc)
            self._answered.set()
        threading.Thread(target=ask, name="poster-lookup", daemon=True).start()

    def _take(self) -> None:
        """ScreenScraper's pictures, once, when it has answered. Called between any two others."""
        if self._answer is None or not self._answered.is_set():
            return
        (got,), self._answer = self._answer, None
        if isinstance(got, (StopScraping, ScrapeError)):         # (refused, or no answer: the others' stay)
            log.warning("ScreenScraper: %s", got)
            self.message = str(got)
        elif isinstance(got, Exception):
            raise got
        else:
            self._more_screenscraper(got)

    def _more_fan_made(self) -> None:
        """SteamGridDB's posters and backgrounds, with the person's own key only (skipped without a word otherwise)."""
        if not self.sgdb_key or self._stop_now():
            return
        try:
            from . import sgdb_art
        except ImportError:                     # (taken out: sgdb_art.py)
            return
        self.fan_made = sgdb_art.Search(sgdb_art.Client(self.sgdb_key), sgdb_art.names_of(self.game))
        self._fan_made_batch(self.fan_made_kinds)

    def _fan_made_batch(self, kinds=None) -> None:
        from . import sgdb_art
        self.fan_made.client.stopped = self._stop_now
        try:
            for kind, data, full in self.fan_made.batch(kinds):
                self._add(kind, "", data, full=full)
                self._take()
        except sgdb_art.Error as exc:
            log.warning("%s", exc)
            self.message = self.message or str(exc)

    def _save(self, kind: str, data: bytes) -> None:
        ext = image_ext(data)
        if not ext:
            return
        with self._writing:
            if not self._cancel.is_set():
                self._write(kind, ext, data)

    def _write(self, kind: str, ext: str, data: bytes) -> None:
        self.dest.mkdir(parents=True, exist_ok=True)
        target = self.dest / (kind + ext)
        tmp = self.dest / (kind + ext + ".part")
        tmp.write_bytes(data)
        from . import safe_fs
        safe_fs.replace(tmp, target)
        for other in LABEL_EXTS:
            if other != ext:
                (self.dest / (kind + other)).unlink(missing_ok=True)
        self.found[kind] = target

    def _run_one(self) -> None:
        """The best picture of each kind asked for."""
        from . import port_origins
        game = self.game
        system, stem, medias = game.system.id, rom_stem(game.path), None
        if port_origins.is_candidate(game):     # a port named as a console game: that game's pictures (owner 2026-12-22)
            try:
                match = port_origins.find(game, self.ss, self.libretro)
            except StopScraping as exc:
                log.warning("ScreenScraper stopped (%s): libretro only", exc)
                self.message = str(exc)
                match = port_origins.find(game, None, self.libretro)
            if match is None:
                system, medias = "", []
            else:
                system, medias = match.system, match.medias
                stem = match.libretro or f"{match.name} (USA)"
        elif self.ss and system in SS_SYSTEMS:
            try:
                medias = self.ss.medias(system, rom_info(game.path, system))
            except StopScraping as exc:
                log.warning("ScreenScraper stopped (%s): libretro only", exc)
                self.message, medias = str(exc), []
        for kind in self.kinds:
            if self._cancel.is_set() or not medias:
                break
            media, data = fetch_media(self.get, medias, (kind,), game.key)
            if media:
                self._save(kind, data)
        for kind in self.kinds:
            if self._cancel.is_set() or kind in self.found or kind not in LIBRETRO_KINDS or not system:
                continue
            data = self.libretro.fetch(system, stem, LIBRETRO_KINDS[kind])
            if data:
                self._save(kind, data)

    def run(self):
        game = self.game
        try:
            if self.more:
                from . import give_way
                with give_way.working():        # (the picker is being drawn meanwhile)
                    self._run_more()
                from . import game_memory
                game_memory.trim()             # (what opening the pictures took goes back to the system)
            else:
                self._run_one()
        except (ScrapeError, OSError) as exc:
            log.warning("art for %s failed: %s", game.key, exc)
            self.message = self.message or str(exc)
        if self._cancel.is_set():
            self.message = "Stopped"
        elif not self.found and not self.message:
            self.message = f"No pictures found for {game.title}"
        log.info("art fetch for %s: %s", game.key, ", ".join(sorted(self.found)) or self.message)
        self.finished = True
        if self.on_done is not None:
            try:
                self.on_done(self)
            except Exception:                   # (a caller's mistake never kills the thread silently)
                log.exception("ArtFetch on_done failed")


class MoreFanMade(ArtFetch):
    """The next batch of SteamGridDB's pictures after `before` (a finished ArtFetch or batch of the same game): Load more was
    pressed. `found` goes on growing; `kinds`: the types that can fill the style being looked through."""

    def __init__(self, before: ArtFetch, kinds):
        super().__init__(before.game, before.kinds, before.dest, Accounts(), get=before.get, more=True)
        self.want = tuple(kinds)
        self.found, self.full, self.fan_made, self._looks = before.found, before.full, before.fan_made, before._looks

    def _run_more(self) -> None:
        self._fan_made_batch(self.want)
        if not self._cancel.is_set() and self._stop_now():      # (little memory left, or enough for one batch: not asked again and again)
            self.fan_made.failed = True


def full_picture(url: str, preview: Path) -> Path:
    """The full picture of a small `preview`, in its place; the preview itself when it can't be had. Blocks: a thread's work."""
    from . import sgdb_art, small_pictures, smart_crop
    try:
        data = small_pictures.small(sgdb_art.Client("").picture(url))
    except sgdb_art.Error as exc:
        log.warning("%s", exc)
        return preview
    ext, size, was = image_ext(data), small_pictures.size_of(data), small_pictures.size_of(preview.read_bytes())
    if not ext or not size or not was or abs(size[0] * was[1] / (size[1] * was[0]) - 1) > 0.05 or max(size) <= max(was):
        return preview                                                   # (not that picture, or no better)
    to = preview.with_name(preview.stem + "~full" + ext)
    to.write_bytes(data)
    info = smart_crop.known(preview)
    if info is not None:
        smart_crop.put(to, info)
    return to


def fetch_art(app, game, kinds, dest: Path, on_done=None, more: bool = False, fan_made_kinds=None) -> ArtFetch:
    """Start an ArtFetch with the app's accounts and settings; returns the running thread. The poster picker (`more`) asks
    ScreenScraper without a sign-in only when poster_guest_art says so, never because of the ss_id_only test."""
    guest = getattr(app.cfg, "poster_guest_art", False) or (not more and getattr(app.cfg, "ss_id_only", False))
    job = ArtFetch(game, kinds, dest, app.accounts, on_done=on_done, more=more, id_only=guest, fan_made_kinds=fan_made_kinds)
    job.start()
    return job
