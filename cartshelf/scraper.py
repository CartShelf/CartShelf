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
from dataclasses import dataclass, field
from pathlib import Path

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
# Which ScreenScraper picture to try first, per shape on the shelf.
MEDIA_ORDER = {
    "disc": ("box-2D", "support-2D"),
    "cd": ("box-2D", "support-2D"),
    "port": ("box-2D",),
    "dvd": ("box-2D", "support-2D"),
    "gcdisc": ("box-2D", "support-2D"),
}
DEFAULT_MEDIA_ORDER = ("support-texture", "box-2D", "support-2D")
REGION_ORDER = ("us", "wor", "eu", "ss", "uk", "jp")
DISC_SYSTEMS = {"psx", "pcenginecd", "segacd", "saturn", "dreamcast", "psp", "ps2", "gc", "wii", "wiiu", "ps3", "xbox"}


class ScrapeError(Exception):
    """Something went wrong for one game; carry on with the next."""


class StopScraping(ScrapeError):
    """Bad sign-in, daily limit, or the service is closed: stop the run."""


# -- accounts -----------------------------------------------------------------

@dataclass
class Accounts:
    ss_user: str = ""
    ss_password: str = ""
    ss_devid: str = ""
    ss_devpassword: str = ""
    tgdb_key: str = ""
    path: Path | None = field(default=None, repr=False)

    FIELDS = ("ss_user", "ss_password", "ss_devid", "ss_devpassword", "tgdb_key")

    @classmethod
    def load(cls, path: Path) -> "Accounts":
        acc = cls(path=path)
        from . import safe_fs
        try:
            raw = safe_fs.read_json(path, keeps=True)
        except FileNotFoundError:
            return acc
        except (OSError, ValueError) as exc:
            log.error("accounts.json unreadable: %s", exc)
            return acc
        for key in cls.FIELDS:
            if isinstance(raw.get(key), str):
                setattr(acc, key, raw[key])
        return acc

    def save(self, new: bool = False) -> bool:
        """False = not saved (the person is told). `new`: a damaged file gives way to a new one (App.sign_out)."""
        if self.path is None:
            return True
        # keep what else is in the file (RetroAchievements' ra_user / ra_key, ra_progress.py, 2026-11-22):
        # only the scraper's own fields are written over
        from . import safe_fs
        try:
            try:
                data = {} if new else safe_fs.read_json(self.path)
            except (FileNotFoundError, ValueError):
                data = {}
            if new:
                safe_fs.forget(self.path)
            if not isinstance(data, dict):
                data = {}
            data.update({k: getattr(self, k) for k in self.FIELDS})
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
            try:
                os.chmod(tmp, 0o600)
            except OSError:
                pass
            safe_fs.replace(tmp, self.path)   # retried: Windows may hold the file a moment
            safe_fs.save_worked(self.path)
            return True
        except OSError as exc:         # one that can't be read isn't written over (RetroAchievements' log-in is in it too)
            log.error("accounts.json not saved: %s", exc)
            safe_fs.save_failed(self.path)
            try:
                self.path.with_suffix(".tmp").unlink(missing_ok=True)      # log-ins under another name: never left behind
            except OSError:
                pass
            return False

    def clear(self) -> None:
        for key in self.FIELDS:
            setattr(self, key, "")

    @property
    def ss_ready(self) -> bool:
        return bool(self.ss_devid and self.ss_devpassword)

    @property
    def tgdb_ready(self) -> bool:
        return bool(self.tgdb_key)


# -- http ---------------------------------------------------------------------

def _where(url: str) -> str:
    """The URL without its query string, which holds the credentials."""
    parts = urllib.parse.urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}{parts.path}"


def http_get(url: str, timeout: float = 25) -> tuple:
    """Returns (status, body bytes). Never raises for HTTP error codes."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read() or b""
    except (urllib.error.URLError, OSError) as exc:
        raise ScrapeError(f"network error at {_where(url)}: {getattr(exc, 'reason', exc)}") from None
    except (http.client.HTTPException, ValueError) as exc:         # (its words may hold the whole address, log-in and all)
        raise ScrapeError(f"network error at {_where(url)}: {type(exc).__name__}") from None


# -- rom identity -------------------------------------------------------------

@dataclass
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
        params = {"devid": self.acc.ss_devid, "devpassword": self.acc.ss_devpassword,
                  "softname": SOFTNAME, "output": "json"}
        if self.acc.ss_user:
            params["ssid"] = self.acc.ss_user
            params["sspassword"] = self.acc.ss_password
        params.update({k: v for k, v in extra.items() if v not in ("", None)})
        return SS_API + endpoint + "?" + urllib.parse.urlencode(params)

    def _json(self, endpoint: str, **extra):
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
        try:
            return json.loads(text)
        except ValueError:
            raise ScrapeError(f"ScreenScraper sent something unexpected: {text[:120]}") from None

    def user_info(self) -> dict:
        data = self._json("ssuserInfos.php")
        if not data:
            raise StopScraping("ScreenScraper did not recognise that account.")
        return data.get("response", {}).get("ssuser", {}) or {}

    def medias(self, system_id: str, rom: RomInfo) -> list:
        ss_system = SS_SYSTEMS.get(system_id)
        if ss_system is None:
            return []
        data = self._json("jeuInfos.php", systemeid=ss_system,
                          romtype="iso" if system_id in DISC_SYSTEMS else "rom",
                          romnom=rom.name, romtaille=rom.size,
                          crc=rom.crc, md5=rom.md5, sha1=rom.sha1)
        if not data:
            return []
        return data.get("response", {}).get("jeu", {}).get("medias", []) or []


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
    """Box art from libretro's server, else from libretro's GitHub copy of the same set. After
    SERVER_MISSES games in a row that only GitHub had, the server is skipped for this run (it was
    empty on 2026-11-22, which would double every request)."""

    SERVER_MISSES = 3

    def __init__(self, get=http_get):
        self.get = get
        self._misses = 0

    def _bases(self, folder: str) -> list:
        server = LIBRETRO_API + urllib.parse.quote(folder) + "/Named_Boxarts/"
        github = LIBRETRO_GITHUB + urllib.parse.quote(folder.replace(" ", "_")) + "/master/Named_Boxarts/"
        return ([] if self._misses >= self.SERVER_MISSES else [("server", server)]) + [("github", github)]

    def boxart(self, system_id: str, stem: str) -> bytes | None:
        folder = LIBRETRO_SYSTEMS.get(system_id)
        if not folder:
            return None
        names = libretro_names(stem)
        for where, base in self._bases(folder):
            for name in names:
                status, data = self.get(base + urllib.parse.quote(name) + ".png")
                if status == 200 and image_ext(data):
                    if where == "server":
                        self._misses = 0
                    else:
                        self._misses += 1
                    return data
        return None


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

@dataclass
class Progress:
    total: int = 0
    done: int = 0
    found: int = 0
    missing: int = 0
    skipped: int = 0
    errors: int = 0
    current: str = ""
    message: str = ""
    finished: bool = False


class ScrapeJob(threading.Thread):
    """Downloads labels for `games`. Safe to run in the background: it only
    writes files and updates `progress`."""

    def __init__(self, games: list, labels_dir: Path, accounts: Accounts,
                 force: bool = False, get=http_get, pause: float = 0.3):
        super().__init__(daemon=True)
        self.games = list(games)
        self.labels_dir = labels_dir
        self.force = force
        self.get = get
        self.pause = pause
        self.ss = ScreenScraper(accounts, get) if accounts.ss_ready else None
        self.tgdb = TheGamesDB(accounts, get) if accounts.tgdb_ready else None
        self.libretro = Libretro(get)  # no account needed
        self.progress = Progress(total=len(self.games))
        self._cancel = threading.Event()

    def cancel(self):
        self._cancel.set()

    def _art_for(self, game):
        """(picture bytes, kind) from the best source that has one, or (None, None)."""
        if self.ss and game.system.id in SS_SYSTEMS:
            medias = self.ss.medias(game.system.id, rom_info(game.path, game.system.id))
            order = MEDIA_ORDER.get(game.system.media, DEFAULT_MEDIA_ORDER)
            media = pick_media(medias, order)
            if media:
                status, data = self.get(media["url"])
                if status == 200 and image_ext(data):
                    return data, SS_KINDS.get(media.get("type"), "art")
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

    def run(self):
        p = self.progress
        try:
            for game in self.games:
                if self._cancel.is_set():
                    p.message = "Stopped"
                    break
                p.current = game.title
                if not self.force and existing_label(self.labels_dir, game):
                    p.skipped += 1
                    p.done += 1
                    continue
                try:
                    data, kind = self._art_for(game)
                    if data:
                        save_label(self.labels_dir, game, data, kind)
                        p.found += 1
                        log.info("art saved for %s", game.key)
                    else:
                        p.missing += 1
                        log.info("no art found for %s", game.key)
                except StopScraping:
                    raise
                except ScrapeError as exc:
                    p.errors += 1
                    log.warning("art for %s failed: %s", game.key, exc)
                except OSError as exc:
                    p.errors += 1
                    log.warning("art for %s failed: %s", game.key, exc)
                p.done += 1
                if self.pause:
                    time.sleep(self.pause)
        except StopScraping as exc:
            p.message = str(exc)
            log.warning("art download stopped: %s", exc)
        if not p.message:
            p.message = (f"Art: {p.found} new, {p.missing} not found"
                         + (f", {p.errors} failed" if p.errors else ""))
        p.current = ""
        p.finished = True
