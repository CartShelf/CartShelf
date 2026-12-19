"""RetroAchievements progress: the data layer, no UI (2026-11-22).

Read-only. CartShelf never unlocks anything and never writes emulator configs (on the PC the
user signs in inside RetroArch / their emulators). It only reads, through the RA Web API:
  - GetUserProfile            test_profile(): does this user + Web API key work?
  - GetUserCompletionProgress fetch_progress(): per RA game id earned / total / highest award,
                              500 games per call (one call for most libraries)
  - GetGameList (f=1, h=1)    fetch_game_list(): per console, the ROM hashes RA knows -> game id
and matches local games to RA game ids by hashing the ROM the way RetroArch / rcheevos does.

THE KEY. Each user enters their OWN Web API key (retroachievements.org > Settings > Keys). It is
NOT the emulator password Knulli keeps in knulli.conf. It is stored in <data_dir>/accounts.json as
"ra_user" / "ra_key" (save_credentials keeps every other field of that file). It is never logged:
request URLs carry it in `y=`, so only the endpoint name is ever written (`_where`), error texts
never contain the URL, and RAClient's repr hides it.

CACHE (<data_dir>/achievements/, everything works offline from it):
  progress.json          {"user", "fetched_at", "games": {ra_id: {earned, earned_hc, total, award, kind, title}}}
  gamelists/<cid>.json   {"fetched_at", "games": {ra_id: {"title", "achievements"}}, "hashes": {md5: ra_id}}
  hashes.json            {game_key: {"sig": [size, mtime_ns], "hash": md5 | "", "status", "why"}}
  games/<ra_id>.json     {"user", "fetched_at", "title", "achievements": [{id, title, description, points, order,
                         earned (date or ""), hardcore}]} (GetGameInfoAndUserProgress; the per-game page)
status: "ok" (hashed), "unsupported" (no RA hash method here: .7z, .wbfs, Wii...), "error" (damaged
file, e.g. a CHD hunk failing its crc16; retried on the next run).
A hashed game whose hash is in no cached game list is "unmatched": partial matching is expected
(hacks, bad dumps, translations, region variants RA doesn't list), and match_status() says so.

FOR THE UI (all O(1) dictionary reads; safe to call per frame, never touch the disk or network):
  progress_for(game_key) -> (earned, total, award) | None   award: "mastered" | "completed" |
      "beaten" | "none". None = not matched (or RA not set up). A matched game the user never
      played gives (0, NumAchievements, "none").
  match_status(game_key) -> "matched" | "unmatched" | "unsupported" | "error" | "pending" | "off"
  RAProgress.summary() -> counts per status, for a "12 of 40 games matched" line.
  ProgressJob(thread): hashes games lazily (oldest-first, small reads, pauses between files),
      refreshes stale game lists and progress, then swaps the new data in. `.status` is a short
      text; `.done` when finished; `.cancel()`.

HASH RULES (rcheevos master src/rhash, read 2026-11-22; the develop branch URL was 404):
  MD5, lowercase hex, of at most the first 64 MiB. Zips: the biggest inner file (rcheevos itself
  doesn't open zips; RetroArch hands it the inner file).
  NES/FDS: skip 16 bytes if it starts "NES\\x1a" / "FDS\\x1a".  SNES: skip 512 if size % 8192 == 512.
  PC Engine HuCard: skip 512 if size & 512.  N64: to big-endian z64 first (0x37 = v64, swap
  16-bit pairs; 0x40 = n64, reverse 32-bit words; 0x80 z64 / 0xE8, 0x22 ndd as is; else no hash).
  DS: header[0:0x160] + arm9 + arm7 + 0xA00 icon bytes (zero padded), SuperCard 512 skip.
  PS1: boot exe name from SYSTEM.CNF (BOOT = cdrom:\\NAME;1) + the exe's bytes ("PS-X EXE" size
  at +28 plus 2048). PSP: PSP_GAME\\PARAM.SFO + PSP_GAME\\SYSDIR\\EBOOT.BIN; .pbp whole file.
  GB/GBC/GBA/Mega Drive/Master System/Game Gear/C64: whole file. .m3u: its first entry (PS1, MD, C64).
  (2026-11-28, rcheevos master src/rhash/hash_disc.c + hash.c:)
  PS2: BOOT2 = cdrom0:\\NAME;1 in SYSTEM.CNF, MD5 of NAME then the file's bytes (no size fix-up).
  Sega CD: track 1, sector 0's first 512 bytes, which must start "SEGADISCSYSTEM  " (or "SEGA SEGASATURN ").
  GameCube: magic C2339F3D at 0x1C; bytes 0 .. 0x2460 + apploader body (BE32 at 0x2454) + trailer
  (0x2458), capped at 1 MiB; then the DOL (BE32 at 0x420): 18 sections, offsets at +0, sizes at +0x90.
  .iso / .gcm / .ciso (CISO read as the plain disc); .rvz / .gcz / .wbfs stay unsupported.
  PC Engine CD (.cue / .chd, first data track): sector 1 "PC Engine CD-ROM SYSTEM" at 32; MD5 of title bytes
  106..127 + the boot program's sectors (start BE24 at 0, count at 3); GameExpress: ISO9660 BOOT.BIN.
  Dreamcast (.gdi only): track 3's IP.BIN ("SEGA SEGAKATANA "), MD5 of its 256 bytes + the boot file (name
  at byte 96), sectors addressed by disc LBA (track 3 = 45000). Dreamcast .chd / .cue: unsupported for now.
  HASH_RULES: an "unsupported" record from an older rule set is retried once.
  .chd (PS1 / PSP 2026-11-22; PS2 / Sega CD 2026-11-28): read by chd.py (pure Python: map + cdlz / cdzl / lzma / zlib
  hunks, every hunk crc16-checked), then the same PS1 / PSP rules on track 1 (CD) or the DVD sectors.
  Checked on the owner's 16 chdman-0.270 PS1 CHDs (data tracks are cdlz / cdzl only; FLAC is used
  for audio tracks, which hashing never reads). A FLAC / zstd / Huffman data hunk or a parent CHD
  -> unsupported. PSP DVD-type CHDs: built from the format, no real file checked yet.
  Unsupported here (marked, never guessed): .7z / .cso / .rvz and other compressed images,
  Wii, Dreamcast .chd / .cue, PICO-8 (RA has no hash method for it), Ports, PC store games, PS3+.

UNCONFIRMED (no key was used to build this; tested only against a fake API):
  - Field casing: the docs show PascalCase (NumAwarded) for HTTP and camelCase for their client
    library; both are read.
  - What an invalid key returns is not documented: 401/403, or a JSON body with "error"/"message",
    are treated as "key not accepted".
  - Rate limits: "enabled", no numbers published. We wait MIN_INTERVAL s between calls, back off
    on 429 (Retry-After, capped), refresh progress at most every PROGRESS_MAX_AGE and game lists
    every GAMELIST_MAX_AGE (the docs ask to cache GetGameList aggressively).
  - HighestAwardKind values: "beaten-hardcore" is in the docs; "mastered", "completed",
    "beaten-softcore" come from GetRecentGameAwards' list. Unknown values -> "none" (kept in "kind").
  - Console ids: from rcheevos include/rc_consoles.h, not from the live GetConsoleIDs.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import struct
import threading
import time
import urllib.parse      # (urllib.request / urllib.error: inside http_get; owner 2026-12-02 "speed up the way back": ~90 ms
#                          of every start on the SP went to the web modules, which only a RetroAchievements request needs.
#                          zipfile likewise: inside _Rom and _hash_all, only a game's hash reads a zip; lean imports, ~15 ms, 2026-12-05)
from pathlib import Path

log = logging.getLogger(__name__)

API = "https://retroachievements.org/API/"
USER_AGENT = "CartShelf/0.1"
TIMEOUT = 20.0
MIN_INTERVAL = 1.5            # seconds between two API calls (our choice; RA publishes no numbers)
MAX_RETRY_AFTER = 60.0        # cap on a 429's Retry-After
PROGRESS_MAX_AGE = 15 * 60    # refresh GetUserCompletionProgress at most this often (unless forced)
GAMELIST_MAX_AGE = 7 * 86400  # GetGameList per console: weekly
HASH_NAMES_MAX = 6             # supported file names kept per game (GetGameHashes)
HASH_NAMES_PER_RUN = 20       # GetGameHashes calls per ProgressJob run at most (only games whose copy isn't supported)
PAGE = 500                    # GetUserCompletionProgress c= maximum (docs)
MAX_PAGES = 40                # 20,000 played games: stop there whatever the server says
MAX_HASH = 64 * 1024 * 1024   # rcheevos MAX_BUFFER_SIZE
CHUNK = 1 << 18               # 256 KiB reads: low memory on the SP
FIELDS = ("ra_user", "ra_key")

# our system id -> RetroAchievements console id (rcheevos rc_consoles.h)
RA_CONSOLES = {
    "nes": 7, "snes": 3, "megadrive": 1, "mastersystem": 11, "gb": 4, "gbc": 6, "gba": 5,
    "nds": 18, "n64": 2, "psx": 12, "pcengine": 8, "psp": 41, "c64": 30,
    "gamegear": 15, "segacd": 9, "ps2": 21, "gc": 16, "pcenginecd": 76, "dreamcast": 40,
    # RA has achievements for these, but no hash method here yet (marked unsupported):
    "wii": 19,
}
FDS_CONSOLE = 81
HASHABLE = {"nes", "snes", "megadrive", "mastersystem", "gb", "gbc", "gba", "nds", "n64", "psx",
            "pcengine", "psp", "c64", "gamegear", "segacd", "ps2", "gc", "pcenginecd", "dreamcast"}
DISC_SYSTEMS = {"psx", "psp", "ps2", "segacd"}          # ISO9660 / CD sector rules, .cue / .chd too
GC_MAGIC = b"\xc2\x33\x9f\x3d"                         # GameCube disc header word at 0x1C
GC_HEADER_CAP = 1 << 20
HASH_RULES = 3       # bump when a system / format gains a hash method: older "unsupported" records are retried
COMPRESSED = {".chd", ".7z", ".cso", ".rvz", ".wbfs", ".gcz", ".pbp.7z", ".rar", ".zst", ".z"}
M3U_SYSTEMS = {"psx", "megadrive", "c64", "pcenginecd", "dreamcast", "segacd", "ps2"}
AWARDS = {"mastered": "mastered", "completed": "completed",
          "beaten-hardcore": "beaten", "beaten-softcore": "beaten", "beaten": "beaten"}


class RAError(Exception):
    """A failed API call. The text never contains the URL or the key."""


class AuthError(RAError):
    """The user name / Web API key was refused."""


# -- credentials (accounts.json) ------------------------------------------------

def load_credentials(path: Path) -> tuple:
    """(user, key) from accounts.json; ("", "") when missing or unreadable."""
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return "", ""
    except (OSError, ValueError) as exc:
        log.error("accounts.json unreadable: %s", exc)
        return "", ""
    if not isinstance(raw, dict):
        return "", ""
    user, key = raw.get("ra_user"), raw.get("ra_key")
    return (user.strip() if isinstance(user, str) else ""), (key.strip() if isinstance(key, str) else "")


def save_credentials(path: Path, user: str | None, key: str | None) -> None:
    """Writes ra_user / ra_key into accounts.json, keeping every other field (the picture sites' log-ins etc.).
    chmod 600 where the filesystem allows. "" clears a field, None leaves it. Refuses to replace a file it can't
    parse (that would lose the other accounts)."""
    path = Path(path)
    from . import safe_fs
    data = {}
    try:
        data = safe_fs.read_json(path)         # (retried on Windows)
    except FileNotFoundError:
        data = {}
    except (OSError, ValueError) as exc:
        raise RAError(f"accounts.json unreadable, not overwritten: {exc}") from None
    if not isinstance(data, dict):
        raise RAError("accounts.json is not an object, not overwritten")
    for name, value in (("ra_user", user), ("ra_key", key)):
        if value is None:
            continue
        value = value.strip()
        if value:
            data[name] = value
        else:
            data.pop(name, None)
    _write_json(path, data, private=True, indent=1)


# -- small file helpers -----------------------------------------------------------

def _write_json(path: Path, data, private: bool = False, indent=None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=indent, separators=None if indent else (",", ":")),
                   encoding="utf-8")
    if private:
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
    from . import safe_fs
    try:
        safe_fs.replace(tmp, path)
    except OSError:
        if private:
            try:
                tmp.unlink(missing_ok=True)    # log-ins under another name: never left behind
            except OSError:
                pass
        raise


def _read_json(path: Path, default):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default
    except (OSError, ValueError) as exc:
        log.warning("achievements cache unreadable, ignored: %s: %s", Path(path).name, exc)
        return default
    return data if isinstance(data, type(default)) else default


def _f(d: dict, name: str, default=None):
    """A field in PascalCase (HTTP docs) or camelCase (client docs): NumAwarded / numAwarded."""
    if name in d:
        return d[name]
    camel = name[0].lower() + name[1:]
    if camel in d:
        return d[camel]
    if name.endswith("ID"):          # GameID -> gameId, ConsoleID -> consoleId, ID -> id
        alt = camel[:-2] + "Id" if len(name) > 2 else "id"
        if alt in d:
            return d[alt]
    return default


def _int(value, default=0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


# -- http ---------------------------------------------------------------------

def _where(url: str) -> str:
    """The URL without its query string (which holds the key)."""
    parts = urllib.parse.urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}{parts.path}"


def http_get(url: str, timeout: float = TIMEOUT) -> tuple:
    """(status, body bytes, headers dict). Never raises for HTTP codes; network errors -> RAError
    with no URL in the text."""
    import urllib.error
    import urllib.request
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read(), dict(resp.headers.items())
    except urllib.error.HTTPError as exc:
        try:
            body = exc.read() or b""
        except OSError:
            body = b""
        return exc.code, body, dict(exc.headers.items()) if exc.headers else {}
    except (urllib.error.URLError, OSError, ValueError) as exc:
        reason = getattr(exc, "reason", exc)
        raise RAError(f"RetroAchievements unreachable ({type(reason).__name__})") from None


class RAClient:
    """The Web API with a polite pace. `get(url) -> (status, body[, headers])` is injectable
    (tests pass a fake); `clock` / `sleep` too."""

    def __init__(self, user: str, key: str, get=http_get, clock=time.monotonic, sleep=time.sleep,
                 min_interval: float = MIN_INTERVAL):
        self.user = (user or "").strip()
        self._key = (key or "").strip()
        self._get, self._clock, self._sleep = get, clock, sleep
        self.min_interval = min_interval
        self._last = None
        self.calls = 0

    def __repr__(self) -> str:
        return f"RAClient(user={self.user!r}, key={'set' if self._key else 'none'})"

    @property
    def ready(self) -> bool:
        return bool(self.user and self._key)

    def _pace(self) -> None:
        if self._last is not None:
            wait = self.min_interval - (self._clock() - self._last)
            if wait > 0:
                self._sleep(wait)
        self._last = self._clock()

    def call(self, endpoint: str, **params):
        """JSON from API_<endpoint>.php. Raises AuthError / RAError (texts never hold the key)."""
        if not self.ready:
            raise AuthError("RetroAchievements user name and Web API key are needed")
        query = urllib.parse.urlencode({**{k: v for k, v in params.items() if v is not None},
                                        "y": self._key})
        url = f"{API}API_{endpoint}.php?{query}"
        for attempt in (1, 2):
            self._pace()
            self.calls += 1
            answer = self._get(url)
            status, body = answer[0], answer[1]
            headers = answer[2] if len(answer) > 2 else {}
            log.info("RetroAchievements %s -> %s", endpoint, status)   # endpoint only, never the URL
            if status == 429 and attempt == 1:
                retry = _int({k.lower(): v for k, v in (headers or {}).items()}.get("retry-after"), 10)
                self._sleep(min(max(retry, 1), MAX_RETRY_AFTER))
                continue
            break
        if status == 429:
            raise RAError("RetroAchievements says too many requests; try again later")
        if status in (401, 403):
            raise AuthError("RetroAchievements did not accept the user name / Web API key")
        if status == 404:
            raise RAError("RetroAchievements: not found")
        if status != 200:
            raise RAError(f"RetroAchievements answered {status}")
        try:
            data = json.loads(body.decode("utf-8", "replace") or "null")
        except ValueError:
            raise RAError("RetroAchievements sent something that isn't JSON") from None
        if isinstance(data, dict) and ("error" in data or "Error" in data or
                                       (set(data) <= {"message", "errors"} and "message" in data)):
            msg = str(data.get("error") or data.get("Error") or data.get("message") or "")
            if self._key:
                msg = msg.replace(self._key, "***")      # redact first: never echo or classify on the key
            low = msg.lower()
            if any(w in low for w in ("key", "auth", "unauth", "credential", "denied", "permission")):
                raise AuthError("RetroAchievements did not accept the user name / Web API key")
            raise RAError("RetroAchievements: " + msg[:120])
        return data


# -- the three calls ------------------------------------------------------------

def test_profile(user: str, key: str, get=http_get, sleep=time.sleep) -> tuple:
    """(ok, text) for a "Test sign-in" item: ok -> "Signed in as NAME (N points)"."""
    if not (user or "").strip() or not (key or "").strip():
        return False, "Enter your RetroAchievements user name and Web API key"
    client = RAClient(user, key, get=get, sleep=sleep, min_interval=0)
    try:
        data = client.call("GetUserProfile", u=client.user)
    except AuthError:
        return False, "Web API key not accepted (copy it from retroachievements.org > Settings > Keys)"
    except RAError as exc:
        if "not found" in str(exc):
            return False, f"No RetroAchievements user called {client.user}"
        return False, str(exc)
    if not isinstance(data, dict) or not _f(data, "User"):
        return False, f"No RetroAchievements user called {client.user}"
    points = _int(_f(data, "TotalPoints"))
    return True, f"Signed in as {_f(data, 'User')} ({points} points)"


def parse_award(kind) -> str:
    return AWARDS.get(str(kind or "").strip().lower(), "none")


def fetch_progress(client: RAClient, store: "RAStore") -> dict:
    """GetUserCompletionProgress, 500 games per call, saved to progress.json. Returns the games dict."""
    games, offset, total = {}, 0, None
    for _ in range(MAX_PAGES):
        data = client.call("GetUserCompletionProgress", u=client.user, c=PAGE, o=offset)
        if not isinstance(data, dict):
            raise RAError("RetroAchievements sent an unexpected progress answer")
        results = _f(data, "Results", []) or []
        total = _int(_f(data, "Total"), len(results)) if total is None else total
        for r in results:
            if not isinstance(r, dict):
                continue
            gid = _int(_f(r, "GameID"))
            if not gid:
                continue
            kind = _f(r, "HighestAwardKind") or ""
            games[str(gid)] = {
                "earned": _int(_f(r, "NumAwarded")), "earned_hc": _int(_f(r, "NumAwardedHardcore")),
                "total": _int(_f(r, "MaxPossible")), "award": parse_award(kind), "kind": str(kind),
                "title": str(_f(r, "Title") or "")}
        offset += len(results)
        if not results or offset >= total:
            break
    store.save_progress(client.user, games)
    return games


def fetch_game_list(client: RAClient, store: "RAStore", console_id: int) -> dict:
    """GetGameList?i=&f=1&h=1 for one console, saved to gamelists/<cid>.json. Returns {md5: ra_id}."""
    data = client.call("GetGameList", i=console_id, f=1, h=1)
    if not isinstance(data, list):
        raise RAError("RetroAchievements sent an unexpected game list")
    games, hashes = {}, {}
    for g in data:
        if not isinstance(g, dict):
            continue
        gid = _int(_f(g, "ID"))
        if not gid:
            continue
        games[str(gid)] = {"title": str(_f(g, "Title") or ""), "achievements": _int(_f(g, "NumAchievements"))}
        for h in _f(g, "Hashes", []) or []:
            if isinstance(h, str) and len(h) == 32:
                hashes[h.lower()] = gid
    store.save_game_list(console_id, games, hashes)
    return hashes


def fetch_game_detail(client: RAClient, store: "RAStore", game_id: int) -> list:
    """GetGameInfoAndUserProgress?g=&u= for the per-game Achievements page: every achievement with the user's
    earned dates, saved to games/<id>.json. Returns the list (sorted by RA's DisplayOrder, then id).
    UNCONFIRMED (no key used): "Achievements" is a dict keyed by id (docs), a list is read too; an empty
    DateEarned / DateEarnedHardcore means not earned."""
    data = client.call("GetGameInfoAndUserProgress", g=int(game_id), u=client.user)
    if not isinstance(data, dict):
        raise RAError("RetroAchievements sent an unexpected game answer")
    raw = _f(data, "Achievements", {}) or {}
    rows = raw.values() if isinstance(raw, dict) else raw if isinstance(raw, list) else []
    out = []
    for a in rows:
        if not isinstance(a, dict):
            continue
        hard = str(_f(a, "DateEarnedHardcore") or "")
        badge = str(_f(a, "BadgeName") or "")       # (or badgeName) the badge pictures' name (ra_badges; 2026-12-01)
        soft = str(_f(a, "DateEarned") or "")
        out.append({"id": _int(_f(a, "ID")), "title": str(_f(a, "Title") or "")[:120],
                    "description": str(_f(a, "Description") or "")[:300], "points": _int(_f(a, "Points")),
                    "order": _int(_f(a, "DisplayOrder")), "earned": (hard or soft)[:10], "hardcore": bool(hard),
                    "badge": badge[:40]})
    out.sort(key=lambda a: (a["order"], a["id"]))
    store.save_game(client.user, game_id, str(_f(data, "Title") or ""), out)
    return out


def fetch_game_hashes(client: RAClient, game_id: int) -> list:
    """GetGameHashes?i=: the file names RetroAchievements supports for one game ("Mario vs. Donkey Kong (Europe) (En,Fr,De,Es,It)"),
    extension dropped, sorted, at most HASH_NAMES_MAX. UNCONFIRMED (no key used): {"Results": [{"Name", "MD5", "Labels"}]} per the
    docs; a bare list is read too."""
    data = client.call("GetGameHashes", i=int(game_id))
    rows = _f(data, "Results", []) if isinstance(data, dict) else data if isinstance(data, list) else None
    if rows is None:
        raise RAError("RetroAchievements sent an unexpected hash list")
    names = set()
    for r in rows or []:
        name = str(_f(r, "Name") or "").strip() if isinstance(r, dict) else ""
        if name:
            stem, dot, ext = name.rpartition(".")
            names.add((stem if dot and 1 <= len(ext) <= 4 and ext.isalnum() else name)[:120])
    return sorted(names)[:HASH_NAMES_MAX]


def title_key(title: str) -> str:
    """A title for matching a local game to RA's list by name: no (...) / [...] tags, lower case letters and digits
    only, the word "the" dropped (RA writes "Legend of Zelda, The: The Minish Cap", No-Intro "Legend of Zelda, The - The Minish
    Cap"). "Mario vs. Donkey Kong (USA, Australia)" and RA's "Mario vs. Donkey Kong" -> "mariovsdonkeykong"."""
    kept, depth = [], 0                       # (no `re`: this module's imports stay lean, test_ra_progress.Imports)
    for ch in str(title or "").lower().replace("&", " and "):
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth = max(0, depth - 1)
        elif not depth:
            kept.append(ch if ch.isascii() and ch.isalnum() else " ")
    return "".join(w for w in "".join(kept).split() if w != "the")


# -- hashing (rcheevos rules) ------------------------------------------------------

class Unsupported(Exception):
    """No RetroAchievements hash method for this file here (said honestly, never guessed)."""


def console_for(system_id: str, path: Path) -> int | None:
    if system_id == "nes" and path.suffix.lower() == ".fds":
        return FDS_CONSOLE
    return RA_CONSOLES.get(system_id)


def _m3u_first(path: Path) -> Path:
    try:
        text = path.read_bytes()[:1023].decode("utf-8", "replace")
    except OSError as exc:
        raise Unsupported(f"m3u unreadable: {exc}") from None
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            p = Path(line)
            return p if p.is_absolute() else path.parent / p
    raise Unsupported("empty m3u")


class _Rom:
    """A seekable view of the ROM bytes: the file itself, or a zip's biggest inner file."""

    def __init__(self, path: Path):
        self.zip = None
        if path.suffix.lower() == ".zip":
            import zipfile
            try:
                self.zip = zipfile.ZipFile(path)
                files = [i for i in self.zip.infolist() if not i.is_dir()]
            except (zipfile.BadZipFile, OSError) as exc:
                self.close()
                raise Unsupported(f"bad zip: {exc}") from None
            if not files:
                self.close()
                raise Unsupported("empty zip")
            info = max(files, key=lambda i: i.file_size)
            self.name, self.size = info.filename, info.file_size
            if Path(info.filename).suffix.lower() in COMPRESSED:
                self.close()
                raise Unsupported(f"{Path(info.filename).suffix} inside a zip")
            try:
                self.f = self.zip.open(info)
            except (NotImplementedError, RuntimeError, zipfile.BadZipFile) as exc:
                self.close()
                raise Unsupported(f"zip method not supported: {exc}") from None
        else:
            self.name, self.size = path.name, path.stat().st_size
            self.f = open(path, "rb")

    @property
    def ext(self) -> str:
        return Path(self.name).suffix.lower()

    def seek(self, pos: int) -> None:
        self.f.seek(pos)

    def read(self, n: int) -> bytes:
        return self.f.read(n)

    def close(self) -> None:
        for obj in (getattr(self, "f", None), self.zip):
            if obj is not None:
                try:
                    obj.close()
                except OSError:
                    pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def _md5_stream(rom: _Rom, start: int, length: int, md5=None, transform=None, pause=None):
    md5 = md5 or hashlib.md5()
    rom.seek(start)
    left = length
    while left > 0:
        chunk = rom.read(min(CHUNK, left))
        if not chunk:
            break
        left -= len(chunk)
        md5.update(transform(chunk) if transform else chunk)
        if pause:
            pause()
    return md5


def _swap16(b: bytes) -> bytes:
    a = bytearray(b[: len(b) & ~1])
    a[0::2], a[1::2] = a[1::2], a[0::2]
    return bytes(a) + b[len(a):]


def _swap32(b: bytes) -> bytes:
    n = len(b) & ~3
    a = bytearray(b[:n])
    out = bytearray(n)
    out[0::4], out[1::4], out[2::4], out[3::4] = a[3::4], a[2::4], a[1::4], a[0::4]
    return bytes(out) + b[n:]


def _hash_cart(rom: _Rom, system_id: str, pause=None) -> str:
    size = min(rom.size, MAX_HASH)
    if size == 0:
        raise Unsupported("empty file")
    start, transform = 0, None
    if system_id == "nes":
        rom.seek(0)
        if size > 16 and rom.read(4) in (b"NES\x1a", b"FDS\x1a"):
            start = 16
    elif system_id == "snes":
        if size % 8192 == 512:
            start = 512
    elif system_id == "pcengine":
        if size & 512:
            start = 512
    elif system_id == "n64":
        rom.seek(0)
        first = rom.read(1)[:1]
        if first == b"\x37":
            transform = _swap16
        elif first == b"\x40":
            transform = _swap32
        elif first not in (b"\x80", b"\xe8", b"\x22"):
            raise Unsupported("not an N64 ROM (unknown byte order)")
    return _md5_stream(rom, start, size - start, transform=transform, pause=pause).hexdigest()


def _hash_nds(rom: _Rom, pause=None) -> str:
    rom.seek(0)
    head = rom.read(512)
    if len(head) < 0x160:
        raise Unsupported("DS header too short")
    offset = 0
    if head[0:4] == b"\x2e\x00\x00\xea" and head[0xB0:0xB4] == b"\x44\x46\x96\x00":
        offset = 512
        rom.seek(offset)
        head = rom.read(512)
        if len(head) < 0x160:
            raise Unsupported("DS header too short")
    arm9_addr, arm9_size = struct.unpack_from("<I", head, 0x20)[0], struct.unpack_from("<I", head, 0x2C)[0]
    arm7_addr, arm7_size = struct.unpack_from("<I", head, 0x30)[0], struct.unpack_from("<I", head, 0x3C)[0]
    icon_addr = struct.unpack_from("<I", head, 0x68)[0]
    if arm9_size + arm7_size > 16 * 1024 * 1024:
        raise Unsupported("DS arm9 + arm7 bigger than 16 MiB")
    md5 = hashlib.md5(head[:0x160])
    _md5_stream(rom, arm9_addr + offset, arm9_size, md5, pause=pause)
    _md5_stream(rom, arm7_addr + offset, arm7_size, md5, pause=pause)
    rom.seek(icon_addr + offset)
    icon = rom.read(0xA00)
    md5.update(icon + b"\x00" * (0xA00 - len(icon)))
    return md5.hexdigest()


# discs: ISO9660 in 2048-byte sectors (.iso) or raw 2352-byte sectors (.bin / .img, or via .cue)

SYNC = b"\x00" + b"\xff" * 10 + b"\x00"


class _Disc:
    """One track's 2048-byte user data. `base` = the track's first sector on the disc (rcheevos addresses
    sectors by absolute LBA: ISO9660 records on GD-ROM track 3 point at 45000+); `start` = the byte where
    that sector begins in the file (a later track inside a single .bin)."""
    base = 0
    start = 0

    def __init__(self, rom: _Rom, sector_size: int = 2048, data_offset: int = 0, base: int = 0, start: int = 0):
        self.rom, self.ss, self.off = rom, sector_size, data_offset
        self.base, self.start = base, start

    @classmethod
    def detect(cls, rom: _Rom, mode: str = ""):
        mode = mode.upper()
        if mode.endswith("/2048"):
            return cls(rom, 2048, 0)
        if mode == "MODE1/2352":
            return cls(rom, 2352, 16)
        if mode == "MODE2/2352":
            return cls(rom, 2352, 24)
        rom.seek(0)
        head = rom.read(16)
        if head[:12] == SYNC and len(head) == 16:
            return cls(rom, 2352, 16 if head[15] == 1 else 24)
        return cls(rom, 2048, 0)

    def sector(self, lba: int) -> bytes:
        lba -= self.base
        if lba < 0:
            return b""
        self.rom.seek(self.start + lba * self.ss + self.off)
        return self.rom.read(2048)

    def read_file(self, lba: int, size: int, md5=None, pause=None):
        md5 = md5 or hashlib.md5()
        size = min(size, MAX_HASH)
        while size > 0:
            data = self.sector(lba)
            if not data:
                break
            md5.update(data[:min(2048, size)])
            size -= 2048
            lba += 1
            if pause and lba % 16 == 0:
                pause()
        return md5

    def find(self, path: str):
        """(lba, size) of a file by backslash path, or None."""
        pvd = self.sector(self.base + 16)
        if len(pvd) < 190 or pvd[1:6] != b"CD001":
            return None
        rec = pvd[156:156 + 34]
        lba, size = struct.unpack_from("<I", rec, 2)[0], struct.unpack_from("<I", rec, 10)[0]
        parts = [p for p in path.replace("/", "\\").split("\\") if p]
        for i, part in enumerate(parts):
            found = self._lookup(lba, size, part)
            if found is None:
                return None
            lba, size, is_dir = found
            if i < len(parts) - 1 and not is_dir:
                return None
        return lba, size

    def _lookup(self, lba: int, size: int, name: str):
        want = name.upper().encode("ascii", "replace")
        for n in range(max(1, (min(size, 1 << 20) + 2047) // 2048)):
            data = self.sector(lba + n)
            pos = 0
            while pos < len(data):
                length = data[pos]
                if length == 0:
                    break
                rec = data[pos:pos + length]
                if len(rec) >= 33:
                    nlen = rec[32]
                    rname = rec[33:33 + nlen].upper()
                    if rname == want or rname.startswith(want + b";"):
                        return (struct.unpack_from("<I", rec, 2)[0], struct.unpack_from("<I", rec, 10)[0],
                                bool(rec[25] & 2))
                pos += length
        return None


class _ChdDisc(_Disc):
    """The same ISO9660 walk over a CHD's track 1 (CD) or its 2048-byte sectors (DVD, PSP)."""

    def __init__(self, reader, base: int = 0):
        self.reader, self.base = reader, base

    def sector(self, lba: int) -> bytes:
        return self.reader.sector(lba - self.base)


def _hash_chd(path: Path, system_id: str, pause=None) -> str:
    from . import chd
    try:
        with chd.Chd(path, pause=pause) as c:
            if c.dvd:
                return _hash_disc(_ChdDisc(chd.DvdReader(c)), system_id, pause)
            if system_id == "pcenginecd":                # rcheevos: the first data track
                track = c.data_track()
                base = sum(t.frames for t in c.tracks if t.number < track.number)
                return _hash_pce_cd(_ChdDisc(chd.TrackReader(c, track), base), pause)
            # rcheevos: PS1, PS2, PSP and Sega CD read track 1
            return _hash_disc(_ChdDisc(chd.TrackReader(c, c.data_track(1))), system_id, pause)
    except chd.ChdUnsupported as exc:
        raise Unsupported(str(exc)) from None
    except chd.ChdError as exc:
        raise ValueError(str(exc)) from None        # damaged: recorded as "error", retried next run


def _cue_track1(cue: Path) -> tuple:
    """(bin path, mode) of the first FILE / TRACK in a .cue."""
    try:
        text = cue.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise Unsupported(f"cue unreadable: {exc}") from None
    file, mode = None, ""
    for line in text.splitlines():
        words = line.strip().split()
        if not words:
            continue
        if words[0].upper() == "FILE" and file is None:
            rest = line.strip()[4:].strip()
            if rest.startswith('"'):
                name = rest[1:].split('"', 1)[0]
            else:
                name = rest.rsplit(" ", 1)[0]
            file = cue.parent / name
        elif words[0].upper() == "TRACK" and file is not None and len(words) >= 3:
            mode = words[2]
            break
    if file is None:
        raise Unsupported("cue has no FILE")
    if mode.upper() == "AUDIO":
        raise Unsupported("cue's first track is audio")
    return file, mode


MODE_SIZES = {"MODE1/2048": (2048, 0), "MODE1/2352": (2352, 16), "MODE2/2352": (2352, 24),
              "MODE2/2336": (2336, 8), "AUDIO": (2352, None), "CDG": (2448, None)}


def _cue_tracks(cue: Path) -> list:
    """Every TRACK of a .cue: dicts {number, mode, file, start (byte in its file), lba (on the disc)}.
    One .bin per track or one .bin for all; INDEX 01 is where the track's data starts (pregaps skipped)."""
    try:
        text = cue.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise Unsupported(f"cue unreadable: {exc}") from None
    tracks, file, file_lba, cur = [], None, 0, None
    for line in text.splitlines():
        words = line.strip().split()
        if not words:
            continue
        head = words[0].upper()
        if head == "FILE":
            if file is not None:                     # the disc continues after the previous file
                file_lba += _file_sectors(file, tracks)
            rest = line.strip()[4:].strip()
            name = rest[1:].split('"', 1)[0] if rest.startswith('"') else rest.rsplit(" ", 1)[0]
            file = cue.parent / name
        elif head == "TRACK" and file is not None and len(words) >= 3:
            cur = {"number": _int(words[1]), "mode": words[2].upper(), "file": file, "start": 0, "lba": file_lba,
                   "file_lba": file_lba}
            tracks.append(cur)
        elif head == "INDEX" and cur is not None and len(words) >= 3 and _int(words[1]) == 1:
            try:
                m, sec, f = (int(x) for x in words[2].split(":"))
            except ValueError:
                raise Unsupported("cue with a bad INDEX time") from None
            frames = (m * 60 + sec) * 75 + f
            size = MODE_SIZES.get(cur["mode"], (2352, None))[0]
            cur["start"], cur["lba"] = frames * size, file_lba + frames
    if not tracks:
        raise Unsupported("cue has no TRACK")
    return tracks


def _file_sectors(file: Path, tracks: list) -> int:
    size = MODE_SIZES.get(tracks[-1]["mode"], (2352, None))[0] if tracks else 2352
    try:
        return file.stat().st_size // size
    except OSError:
        raise Unsupported(f"cue names a missing file: {file.name}") from None


def _gdi_tracks(gdi: Path) -> list:
    """A .gdi: first line the track count, then "n lba type sector_size file offset" (type 4 = data)."""
    try:
        lines = gdi.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as exc:
        raise Unsupported(f"gdi unreadable: {exc}") from None
    tracks = []
    for line in lines[1:]:
        line = line.strip()
        if not line:
            continue
        parts = line.split(None, 4)
        if len(parts) < 5:
            raise Unsupported("gdi line not understood")
        rest = parts[4]
        if rest.startswith('"'):
            name = rest[1:].split('"', 1)[0]
        else:
            name = rest.rsplit(" ", 1)[0] if " " in rest else rest
        tracks.append({"number": _int(parts[0]), "lba": _int(parts[1]), "data": _int(parts[2]) == 4,
                       "size": _int(parts[3]), "file": gdi.parent / name})
    if not tracks:
        raise Unsupported("gdi lists no tracks")
    return tracks


def _psx_boot_name(cnf: bytes, key: bytes = b"BOOT", prefix: bytes = b"cdrom:") -> str | None:
    text = cnf[:2047].split(b"\x00", 1)[0]
    i = 0
    while True:
        i = text.find(key, i)
        if i < 0:
            return None
        j = i + len(key)
        while j < len(text) and text[j:j + 1] in b" \t":
            j += 1
        if text[j:j + 1] != b"=":
            nl = text.find(b"\n", j)
            if nl < 0:
                return None
            i = nl
            continue
        j += 1
        while j < len(text) and text[j:j + 1] in b" \t":
            j += 1
        if text[j:j + len(prefix)].lower() == prefix:
            j += len(prefix)
        while text[j:j + 1] == b"\\":
            j += 1
        k = j
        while k < len(text) and text[k:k + 1] not in b" \t\r\n;":
            k += 1
        return text[j:k].decode("ascii", "replace") or None


def _hash_psx(disc: _Disc, pause=None) -> str:
    cnf = disc.find("SYSTEM.CNF")
    name, where = None, None
    if cnf:
        raw = b""
        lba, size = cnf
        while len(raw) < min(size, 2047):
            s = disc.sector(lba)
            if not s:
                break
            raw += s
            lba += 1
        name = _psx_boot_name(raw[:min(size, 2047)])
        if name:
            where = disc.find(name)
    if where is None:
        where = disc.find("PSX.EXE")
        if where is None:
            raise Unsupported("no PS1 boot file (SYSTEM.CNF / PSX.EXE)")
        name = "PSX.EXE"
    lba, size = where
    head = disc.sector(lba)[:32]
    if head[:7] == b"PS-X EX" and len(head) >= 32:
        size = struct.unpack_from("<I", head, 28)[0] + 2048
    md5 = hashlib.md5(name.encode("ascii", "replace"))
    return disc.read_file(lba, size, md5, pause=pause).hexdigest()


def _read_small(disc: _Disc, where: tuple, cap: int = 2047) -> bytes:
    lba, size = where
    raw = b""
    while len(raw) < min(size, cap):
        s = disc.sector(lba)
        if not s:
            break
        raw += s
        lba += 1
    return raw[:min(size, cap)]


def _hash_ps2(disc: _Disc, pause=None) -> str:
    """rcheevos rc_hash_ps2: BOOT2 = cdrom0:\\NAME;1 in SYSTEM.CNF; MD5 of the name, then the file."""
    cnf = disc.find("SYSTEM.CNF")
    if cnf is None:
        raise Unsupported("not a PS2 disc (no SYSTEM.CNF)")
    raw = _read_small(disc, cnf)
    if raw and not raw.strip(bytes(1)):
        raise ValueError("PS2 SYSTEM.CNF is blank (incomplete or damaged image?)")
    name = _psx_boot_name(raw, b"BOOT2", b"cdrom0:")
    if not name:
        raise Unsupported("PS2 SYSTEM.CNF without BOOT2")
    where = disc.find(name)
    if where is None:
        raise Unsupported(f"PS2 boot file {name} not on the disc")
    md5 = hashlib.md5(name.encode("ascii", "replace"))
    return disc.read_file(*where, md5=md5, pause=pause).hexdigest()


SEGA_MAGIC = (b"SEGADISCSYSTEM  ", b"SEGA SEGASATURN ")


def _hash_segacd(disc: _Disc) -> str:
    """rcheevos rc_hash_sega_cd: the first 512 bytes of track 1's sector 0, after the magic check."""
    head = disc.sector(0)[:512]
    if len(head) < 512 or head[:16] not in SEGA_MAGIC:
        raise Unsupported("not a Sega CD disc (no SEGADISCSYSTEM header)")
    return hashlib.md5(head).hexdigest()


PCE_MAGIC = b"PC Engine CD-ROM SYSTEM"


def _hash_pce_cd(disc: _Disc, pause=None) -> str:
    """rcheevos rc_hash_pce_cd, on the first data track: sector 1 holds "PC Engine CD-ROM SYSTEM" at 32;
    MD5 of the 22-byte title (bytes 106..127), then the boot program's sectors (first sector: bytes 0-2
    big-endian, from the track's start; count: byte 3). GameExpress discs: ISO9660 BOOT.BIN instead."""
    head = disc.sector(disc.base + 1)[:128]
    if len(head) == 128 and head[32:32 + len(PCE_MAGIC)] == PCE_MAGIC:
        md5 = hashlib.md5(head[106:128])
        first = int.from_bytes(head[0:3], "big")
        for i in range(head[3]):
            data = disc.sector(disc.base + first + i)
            if len(data) < 2048:
                raise ValueError("PC Engine CD boot sectors past the end of the track")
            md5.update(data)
        return md5.hexdigest()
    boot = disc.find("BOOT.BIN")
    if boot is not None and boot[1] < MAX_HASH:
        return disc.read_file(*boot, pause=pause).hexdigest()
    raise Unsupported("not a PC Engine CD (no CD-ROM SYSTEM header or BOOT.BIN)")


DC_MAGIC = b"SEGA SEGAKATANA "


def _hash_dreamcast(open_track, numbers: list, pause=None) -> str:
    """rcheevos rc_hash_dreamcast: track 3 (else the first data track, mil-CD) starts with IP.BIN
    ("SEGA SEGAKATANA "); MD5 of its first 256 bytes, then the boot file named at byte 96 (16 chars, up to
    the first blank), found by ISO9660 on that track, read there, or from the last track when it lies past
    the end of that track. The file name itself is not hashed. `open_track(n)` -> _Disc or None."""
    disc = open_track(3)
    ip = disc.sector(disc.base)[:256] if disc else b""
    if ip[:16] != DC_MAGIC:
        first = open_track("first")
        disc = first
        ip = first.sector(first.base)[:256] if first else b""
        if ip[:16] != DC_MAGIC:
            raise Unsupported("not a Dreamcast disc (no IP.BIN)")
    name = ip[96:112].split()[0].decode("ascii", "replace") if ip[96:112].split() else ""
    if not name:
        raise Unsupported("Dreamcast IP.BIN names no boot file")
    where = disc.find(name)
    if where is None:
        raise ValueError(f"Dreamcast boot file {name} not on the disc")
    lba, size = where
    src = disc
    if not disc.sector(lba):
        src = open_track("last")
        if src is None or not src.sector(lba):
            raise ValueError("Dreamcast boot file past the end of the image")
    md5 = hashlib.md5(ip)
    return src.read_file(lba, size, md5, pause=pause).hexdigest()


def _hash_gdi(path: Path, pause=None) -> str:
    tracks = _gdi_tracks(path)
    roms = []

    def open_track(which):
        if which == "first":
            pick = next((t for t in tracks if t["data"]), None)
        elif which == "last":
            pick = tracks[-1]
        else:
            pick = next((t for t in tracks if t["number"] == which), None)
        if pick is None or not pick["data"]:
            return None
        try:
            rom = _Rom(pick["file"])
        except OSError:
            raise Unsupported(f"gdi names a missing file: {pick['file'].name}") from None
        roms.append(rom)
        if rom.ext in COMPRESSED:
            raise Unsupported(f"{rom.ext} track can't be hashed here")
        disc = _Disc.detect(rom, "MODE1/2352" if pick["size"] == 2352 else "MODE1/2048")
        rom.seek(0)
        if pick["size"] == 2352 and rom.read(16)[:12] == SYNC:
            disc = _Disc.detect(rom)                  # mode byte decides 16 / 24
        disc.base = pick["lba"]
        return disc
    try:
        return _hash_dreamcast(open_track, [t["number"] for t in tracks], pause)
    finally:
        for r in roms:
            r.close()


def _hash_pce_cue(cue: Path, pause=None) -> str:
    tracks = _cue_tracks(cue)
    track = next((t for t in tracks if t["mode"] != "AUDIO" and MODE_SIZES.get(t["mode"], (0, None))[1] is not None),
                 None)
    if track is None:
        raise Unsupported("cue has no data track")
    size, off = MODE_SIZES[track["mode"]]
    with _Rom(track["file"]) as rom:
        if rom.ext in COMPRESSED:
            raise Unsupported(f"{rom.ext} track can't be hashed here")
        return _hash_pce_cd(_Disc(rom, size, off, base=track["lba"], start=track["start"]), pause)


def _hash_disc(disc: _Disc, system_id: str, pause=None) -> str:
    if system_id == "psx":
        return _hash_psx(disc, pause)
    if system_id == "psp":
        return _hash_psp(disc, pause)
    if system_id == "ps2":
        return _hash_ps2(disc, pause)
    return _hash_segacd(disc)


class _Ciso:
    """A .ciso GameCube image (Dolphin's CISO): "CISO", u32 block size, a 1-byte-per-block map in a
    0x8000-byte header; present blocks stored in order, absent ones read as zeros. Read as the
    plain disc it stands for (rcheevos reads plain discs; RetroArch / Dolphin hand it the same bytes)."""

    HEADER = 0x8000

    def __init__(self, rom: "_Rom"):
        rom.seek(0)
        head = rom.read(self.HEADER)
        if len(head) < self.HEADER or head[:4] != b"CISO":
            raise Unsupported("not a CISO image")
        self.rom = rom
        self.block = struct.unpack_from("<I", head, 4)[0]
        if not self.block or self.block > 1 << 26:
            raise ValueError("CISO image with a bad block size")
        self.where = {}
        n = 0
        for i, flag in enumerate(head[8:]):
            if flag:
                self.where[i] = self.HEADER + n * self.block
                n += 1

    def read_at(self, pos: int, size: int) -> bytes:
        out = bytearray()
        while size > 0:
            b, within = divmod(pos, self.block)
            take = min(size, self.block - within)
            at = self.where.get(b)
            if at is None:
                out += bytes(take)
            else:
                self.rom.seek(at + within)
                got = self.rom.read(take)
                out += got + bytes(take - len(got))
            pos += take
            size -= take
        return bytes(out)


class _Plain:
    def __init__(self, rom: "_Rom"):
        self.rom = rom

    def read_at(self, pos: int, size: int) -> bytes:
        self.rom.seek(pos)
        return self.rom.read(size)


def _be32(b: bytes, at: int) -> int:
    return struct.unpack_from(">I", b, at)[0] if len(b) >= at + 4 else 0


def _hash_gc(img, pause=None) -> str:
    """rcheevos rc_hash_gamecube: the disc header + apploader (capped at 1 MiB), then the main DOL's 18
    sections (7 text + 11 data) in index order, empty ones skipped."""
    head = img.read_at(0, 0x2460)
    if len(head) < 0x2460 or head[0x1C:0x20] != GC_MAGIC:
        raise Unsupported("not a GameCube disc (no disc magic)")
    size = min(0x2440 + 0x20 + _be32(head, 0x2454) + _be32(head, 0x2458), GC_HEADER_CAP)
    md5 = hashlib.md5()
    pos = 0
    while pos < size:
        chunk = img.read_at(pos, min(CHUNK, size - pos))
        if not chunk:
            break
        md5.update(chunk)
        pos += len(chunk)
    dol = _be32(head, 0x420)
    table = img.read_at(dol, 0xD8)
    if len(table) < 0xD8:
        raise ValueError("GameCube DOL header cut short")
    for ix in range(18):
        off, length = _be32(table, ix * 4), _be32(table, 0x90 + ix * 4)
        if not length:
            continue
        if length > 64 * 1024 * 1024:
            raise ValueError("GameCube DOL section too big (damaged?)")
        done = 0
        while done < length:
            chunk = img.read_at(off + done, min(CHUNK, length - done))
            if not chunk:
                raise ValueError("GameCube DOL section past the end of the image")
            md5.update(chunk)
            done += len(chunk)
            if pause:
                pause()
    return md5.hexdigest()


def _hash_psp(disc: _Disc, pause=None) -> str:
    sfo = disc.find("PSP_GAME\\PARAM.SFO")
    if sfo is None:
        raise Unsupported("not a PSP game disc (no PARAM.SFO)")
    eboot = disc.find("PSP_GAME\\SYSDIR\\EBOOT.BIN")
    if eboot is None:
        raise Unsupported("PSP disc without EBOOT.BIN")
    md5 = disc.read_file(*sfo, pause=pause)
    return disc.read_file(*eboot, md5=md5, pause=pause).hexdigest()


def rom_hash(path: Path, system_id: str, pause=None) -> str:
    """The RetroAchievements hash of one game file. Raises Unsupported (said in the cache as
    "unsupported") or OSError. `pause()` is called between chunks (the job yields there)."""
    path = Path(path)
    if system_id not in HASHABLE:
        raise Unsupported(f"no RetroAchievements hash for {system_id} here")
    ext = path.suffix.lower()
    if ext == ".m3u":
        if system_id not in M3U_SYSTEMS:
            raise Unsupported(".m3u not used by RetroAchievements for this system")
        path = _m3u_first(path)
        ext = path.suffix.lower()
    if system_id == "dreamcast":
        if ext != ".gdi":
            raise Unsupported(f"Dreamcast {ext} images can't be hashed here (.gdi only)")
        return _hash_gdi(path, pause)
    if ext == ".chd" and system_id in DISC_SYSTEMS | {"pcenginecd"}:
        return _hash_chd(path, system_id, pause)
    if system_id == "pcenginecd":
        if ext != ".cue":
            raise Unsupported(f"PC Engine CD {ext} images can't be hashed here (.cue / .chd only)")
        return _hash_pce_cue(path, pause)
    if system_id == "gc":
        if ext not in (".iso", ".gcm", ".ciso", ".zip"):
            raise Unsupported(f"{ext} GameCube images can't be hashed here (.iso / .gcm / .ciso only)")
        with _Rom(path) as rom:
            if rom.ext in COMPRESSED:
                raise Unsupported(f"{rom.ext} images can't be hashed here")
            rom.seek(0)
            img = _Ciso(rom) if rom.read(4) == b"CISO" else _Plain(rom)
            return _hash_gc(img, pause)
    if ext in COMPRESSED or path.name.lower().endswith(".pbp.7z"):
        raise Unsupported(f"{ext} images can't be hashed here (RetroArch decompresses them)")
    if system_id in DISC_SYSTEMS:
        if system_id == "psp" and ext == ".pbp":
            with _Rom(path) as rom:
                return _md5_stream(rom, 0, min(rom.size, MAX_HASH), pause=pause).hexdigest()
        mode = ""
        if ext == ".cue":
            path, mode = _cue_track1(path)
        with _Rom(path) as rom:
            if rom.ext in COMPRESSED:
                raise Unsupported(f"{rom.ext} images can't be hashed here")
            return _hash_disc(_Disc.detect(rom, mode), system_id, pause)
    with _Rom(path) as rom:
        if rom.ext == ".m3u":
            raise Unsupported(".m3u inside a zip")
        if system_id == "nds":
            return _hash_nds(rom, pause)
        return _hash_cart(rom, system_id, pause)


# -- the cache ------------------------------------------------------------------

class RAStore:
    """<data_dir>/achievements/. Only this module writes it; reads tolerate damage."""

    def __init__(self, data_dir: Path, clock=time.time):
        self.dir = Path(data_dir) / "achievements"
        self.clock = clock

    # progress
    def load_progress(self) -> dict:
        return _read_json(self.dir / "progress.json", {})

    def save_progress(self, user: str, games: dict) -> None:
        _write_json(self.dir / "progress.json", {"user": user, "fetched_at": self.clock(), "games": games})

    def progress_age(self, user: str) -> float | None:
        p = self.load_progress()
        if not p or str(p.get("user", "")).lower() != (user or "").lower():
            return None
        return self.clock() - float(p.get("fetched_at", 0) or 0)

    # game lists
    def _list_path(self, cid: int) -> Path:
        return self.dir / "gamelists" / f"{int(cid)}.json"

    def load_game_list(self, cid: int) -> dict:
        return _read_json(self._list_path(cid), {})

    def save_game_list(self, cid: int, games: dict, hashes: dict) -> None:
        _write_json(self._list_path(cid), {"fetched_at": self.clock(), "games": games, "hashes": hashes})

    def game_list_age(self, cid: int) -> float | None:
        data = self.load_game_list(cid)
        if not data:
            return None
        return self.clock() - float(data.get("fetched_at", 0) or 0)

    def all_game_lists(self) -> list:
        folder = self.dir / "gamelists"
        try:
            names = sorted(os.listdir(folder))
        except OSError:
            return []
        out = []
        for n in names:
            if n.endswith(".json") and n[:-5].isdigit():
                out.append(self.load_game_list(int(n[:-5])))
        return out

    def game_lists_by_console(self) -> dict:
        """{console id: its cached game list} (why_none: is RA's list for this console here, and which titles it has)."""
        folder = self.dir / "gamelists"
        try:
            names = sorted(os.listdir(folder))
        except OSError:
            return {}
        return {int(n[:-5]): self.load_game_list(int(n[:-5])) for n in names if n.endswith(".json") and n[:-5].isdigit()}

    # the file names RA supports per game (GetGameHashes), for "your copy isn't a supported version" (2026-12-18)
    def load_hash_names(self) -> dict:
        data = _read_json(self.dir / "hashnames.json", {})
        return data if isinstance(data, dict) else {}

    def save_hash_names(self, data: dict) -> None:
        _write_json(self.dir / "hashnames.json", data)

    # one game's achievements (the per-game page)
    def _game_path(self, game_id: int) -> Path:
        return self.dir / "games" / f"{int(game_id)}.json"

    def load_game(self, user: str, game_id: int) -> dict:
        """{"user", "fetched_at", "title", "achievements": [...]}, or {} (none saved, or another user's)."""
        data = _read_json(self._game_path(game_id), {})
        if not isinstance(data, dict) or str(data.get("user", "")).lower() != (user or "").lower():
            return {}
        if not isinstance(data.get("achievements"), list):
            return {}
        return data

    def save_game(self, user: str, game_id: int, title: str, achievements: list) -> None:
        _write_json(self._game_path(game_id), {"user": user, "fetched_at": self.clock(), "title": title,
                                               "achievements": achievements})

    def game_age(self, user: str, game_id: int) -> float | None:
        data = self.load_game(user, game_id)
        return self.clock() - float(data.get("fetched_at", 0) or 0) if data else None

    # hashes
    def load_hashes(self) -> dict:
        return _read_json(self.dir / "hashes.json", {})

    def save_hashes(self, hashes: dict) -> None:
        _write_json(self.dir / "hashes.json", hashes)


def _sig(path: Path) -> list:
    st = Path(path).stat()
    return [st.st_size, st.st_mtime_ns]


# -- what the UI reads ------------------------------------------------------------

class RAProgress:
    """In-memory maps built from the cache. Lookups never touch the disk."""

    def __init__(self, store: RAStore, user: str = ""):
        self.store, self.user = store, user
        self._lock = threading.Lock()
        self._key_hash, self._key_status, self._hash_id = {}, {}, {}
        self._progress, self._totals = {}, {}
        self._titles, self._lists, self._names = {}, set(), {}
        self.reload()

    def reload(self) -> None:
        hashes = self.store.load_hashes()
        key_hash, key_status = {}, {}
        for key, rec in hashes.items():
            if isinstance(rec, dict):
                key_status[key] = rec.get("status", "error")
                if rec.get("hash"):
                    key_hash[key] = rec["hash"]
        hash_id, totals = {}, {}
        for gl in self.store.all_game_lists():
            for h, gid in (gl.get("hashes") or {}).items():
                hash_id[str(h).lower()] = str(gid)
            for gid, g in (gl.get("games") or {}).items():
                if isinstance(g, dict):
                    totals[str(gid)] = _int(g.get("achievements"))
        titles = {}
        for cid, gl in self.store.game_lists_by_console().items():
            for gid, g in (gl.get("games") or {}).items():
                name = str(g.get("title", "")) if isinstance(g, dict) else ""
                if name and not name.startswith("~") and "[subset" not in name.lower():   # (hacks, homebrew, subsets: never "your game")
                    titles.setdefault((cid, title_key(name)), str(gid))
        names = {str(k): list(v.get("names") or []) for k, v in self.store.load_hash_names().items() if isinstance(v, dict)}
        progress = self._saved_progress()
        with self._lock:
            self._key_hash, self._key_status = key_hash, key_status
            self._hash_id, self._totals, self._progress = hash_id, totals, progress
            self._titles, self._lists, self._names = titles, {cid for cid, _ in titles}, names

    def _saved_progress(self) -> dict:
        p = self.store.load_progress()
        if p and (not self.user or str(p.get("user", "")).lower() == self.user.lower()):
            return {str(k): v for k, v in (p.get("games") or {}).items() if isinstance(v, dict)}
        return {}

    def reload_progress(self) -> None:
        """Only the user's progress (FetchJob)."""
        progress = self._saved_progress()
        with self._lock:
            self._progress = progress

    def ra_id(self, game_key: str) -> int | None:
        h = self._key_hash.get(game_key)
        gid = self._hash_id.get(h) if h else None
        return int(gid) if gid else None

    def progress_for(self, game_key: str):
        """(earned, total, award) or None when the game isn't matched to a RA game."""
        h = self._key_hash.get(game_key)
        gid = self._hash_id.get(h) if h else None
        if not gid:
            return None
        p = self._progress.get(gid)
        if p:
            return _int(p.get("earned")), _int(p.get("total")), p.get("award", "none")
        return 0, self._totals.get(gid, 0), "none"

    def details_for(self, game_key: str) -> dict | None:
        """Everything cached for a matched game (earned_hc, raw award kind, title, ra_id)."""
        gid = self.ra_id(game_key)
        if gid is None:
            return None
        p = dict(self._progress.get(str(gid)) or {})
        p.setdefault("total", self._totals.get(str(gid), 0))
        p["ra_id"] = gid
        return p

    def match_status(self, game_key: str) -> str:
        status = self._key_status.get(game_key)
        if status is None:
            return "pending"
        if status == "ok":
            return "matched" if self.ra_id(game_key) is not None else "unmatched"
        return status

    def title_match(self, system_id: str, path, title: str) -> int | None:
        """The RA game with this game's name on its console (GB and GBC both looked at), or None."""
        cid = console_for(system_id, Path(path)) if system_id in RA_CONSOLES else None
        if not cid:
            return None
        cids = (4, 6) if system_id in ("gb", "gbc") else (cid,)
        for name in (title, Path(str(path)).stem):
            k = title_key(name)
            for c in cids:
                if k and (c, k) in self._titles:
                    return int(self._titles[(c, k)])
        return None

    def why_none(self, game_key: str, system_id: str, path, title: str) -> dict:
        """Why a game has no RA id, for the in-game Achievements tab (2026-12-18, owner: "say when your copy is the wrong
        version"): {"status": ..., "ra_id": the RA game of that name or None, "versions": RA's supported file names}.
          matched        it has one (nothing to explain)
          wrong_version  hashed, RA's list has a game of this name, but not this file (a region / revision RA doesn't support)
          no_set         hashed, and RA's list has no game of this name: no achievements for it on RetroAchievements
          no_list        hashed, but RA's game list for its console isn't downloaded yet (no key, or never online)
          pending        not hashed yet;  unsupported / error: no hash method here / the file couldn't be read;  off: RA not set up"""
        status = self.match_status(game_key)
        out = {"status": status, "ra_id": None, "versions": []}
        if status != "unmatched":
            return out
        cid = console_for(system_id, Path(path)) if system_id in RA_CONSOLES else None
        cids = (4, 6) if system_id in ("gb", "gbc") else (cid,)
        if not cid or not any(c in self._lists for c in cids):
            out["status"] = "no_list"
            return out
        gid = self.title_match(system_id, path, title)
        if gid is None:
            out["status"] = "no_set"
            return out
        out.update(status="wrong_version", ra_id=gid, versions=list(self._names.get(str(gid)) or []))
        return out

    def summary(self, game_keys=None) -> dict:
        keys = list(self._key_status) if game_keys is None else list(game_keys)
        out = {"matched": 0, "unmatched": 0, "unsupported": 0, "error": 0, "pending": 0}
        for k in keys:
            s = self.match_status(k)
            out[s] = out.get(s, 0) + 1
        return out


_active: RAProgress | None = None


def activate(progress: RAProgress | None) -> None:
    """Sets the instance progress_for / match_status read (None = RA off)."""
    global _active
    _active = progress


def progress_for(game_key: str):
    """(earned, total, award) | None. Module-level for the UI; None when RA isn't set up."""
    return _active.progress_for(game_key) if _active is not None else None


def match_status(game_key: str) -> str:
    return _active.match_status(game_key) if _active is not None else "off"


def why_none(game_key: str, system_id: str, path, title: str) -> dict:
    if _active is None:
        return {"status": "off", "ra_id": None, "versions": []}
    return _active.why_none(game_key, system_id, path, title)


# -- the background job -------------------------------------------------------------

def _game_parts(game) -> tuple:
    """(key, path, system id) from a library Game (or any object with key/path/system.id)."""
    sys_id = getattr(getattr(game, "system", None), "id", None) or getattr(game, "system_id", "")
    return game.key, Path(game.path), sys_id


class ProgressJob(threading.Thread):
    """Hashes new / changed games, refreshes stale game lists and progress, swaps the result into
    `progress`. Never blocks the UI: daemon thread, small reads, pauses between files; network
    failures keep the cache (offline works) and end up in `.status` / `.errors`."""

    def __init__(self, games, progress: RAProgress, client: RAClient | None, force: bool = False,
                 pause_s: float = 0.002, file_pause_s: float = 0.05, save_every: int = 25):
        super().__init__(daemon=True, name="ra-progress")
        self.games = list(games)
        self.progress, self.store, self.client = progress, progress.store, client
        self.force = force
        self.pause_s, self.file_pause_s, self.save_every = pause_s, file_pause_s, save_every
        self._halt = threading.Event()
        self.status = "waiting"
        self.errors: list = []
        self.hashed = 0
        self.after = None          # called with the job, on this thread, when it ends without being stopped (ra_menus.prefetch)
        self.done = False

    def cancel(self) -> None:
        self._halt.set()

    @property
    def stopped(self) -> bool:
        return self._halt.is_set()

    def _then(self) -> None:
        """The `after` hook, unless the job was stopped (a game is starting); a failure there is logged, never raised."""
        if self.after is not None and not self._halt.is_set():
            try:
                self.after(self)
            except Exception:                       # noqa: BLE001 - the UI must never feel it
                log.exception("RetroAchievements after-job step failed")

    def _pause(self) -> None:
        if self._halt.is_set():
            raise _Cancelled()
        if self.pause_s:
            time.sleep(self.pause_s)

    def run(self) -> None:
        try:
            self._hash_all()
            if self.client is not None and self.client.ready and not self._halt.is_set():
                self._refresh()
            self.progress.reload()
            if not self.errors:
                self.status = "up to date"
        except _Cancelled:
            self.status = "stopped"
        except Exception as exc:                    # a bug must never take the UI down
            log.exception("RetroAchievements job failed")
            self.status = f"failed: {type(exc).__name__}"
        finally:
            try:
                self.progress.reload()
            except Exception:
                log.exception("RetroAchievements reload failed")
            self._then()
            self.done = True

    def _hash_all(self) -> None:
        import zipfile         # (its BadZipFile below; on this thread, not at every start)
        hashes = self.store.load_hashes()
        todo = []
        live = set()
        for game in self.games:
            key, path, sys_id = _game_parts(game)
            live.add(key)
            if sys_id not in RA_CONSOLES:
                continue                             # Ports, PICO-8, PC stores: not RA games
            rec = hashes.get(key)
            try:
                sig = _sig(path)
            except OSError:
                continue
            if isinstance(rec, dict) and rec.get("sig") == sig and rec.get("status") != "error" and not (
                    rec.get("status") == "unsupported" and _int(rec.get("rules"), 1) < HASH_RULES):
                continue
            todo.append((key, path, sys_id, sig))
        n = 0
        for key, path, sys_id, sig in todo:
            if self._halt.is_set():
                break
            self.status = f"checking games {n + 1}/{len(todo)}"
            try:
                h = rom_hash(path, sys_id, pause=self._pause)
                hashes[key] = {"sig": sig, "hash": h, "status": "ok", "why": ""}
                self.hashed += 1
            except _Cancelled:
                break
            except Unsupported as exc:
                hashes[key] = {"sig": sig, "hash": "", "status": "unsupported", "why": str(exc)[:120],
                               "rules": HASH_RULES}
            except (OSError, ValueError, struct.error, zipfile.BadZipFile, EOFError) as exc:
                hashes[key] = {"sig": sig, "hash": "", "status": "error", "why": type(exc).__name__}
            n += 1
            if n % self.save_every == 0:
                self.store.save_hashes(hashes)
                self.progress.reload()
            if self.file_pause_s:
                time.sleep(self.file_pause_s)
        if todo:
            self.store.save_hashes(hashes)
        if self._halt.is_set():
            raise _Cancelled()

    def _refresh(self) -> None:
        consoles = set()
        hashes = self.store.load_hashes()
        for game in self.games:
            key, path, sys_id = _game_parts(game)
            rec = hashes.get(key)
            if isinstance(rec, dict) and rec.get("status") == "ok":
                cid = console_for(sys_id, path)
                if cid:
                    consoles.add(cid)
                # GB games often sit in the GBC folder and the other way round: RA lists them apart
                if sys_id in ("gb", "gbc"):
                    consoles.update((4, 6))
        try:
            for cid in sorted(consoles):
                if self._halt.is_set():
                    raise _Cancelled()
                age = self.store.game_list_age(cid)
                if age is None or age > GAMELIST_MAX_AGE or self.force:
                    self.status = f"downloading game list {cid}"
                    fetch_game_list(self.client, self.store, cid)
            age = self.store.progress_age(self.client.user)
            if age is None or age > PROGRESS_MAX_AGE or self.force:
                self.status = "downloading progress"
                fetch_progress(self.client, self.store)
            self._fetch_hash_names()
        except AuthError as exc:
            self.errors.append(str(exc))
            self.status = str(exc)
        except RAError as exc:
            self.errors.append(str(exc))
            self.status = f"{exc} (showing saved numbers)"


    def _fetch_hash_names(self) -> None:
        """For each game RA knows by name but not by this file (why_none "wrong_version"): which files RA supports, so the
        in-game tab can name the version to get. At most HASH_NAMES_PER_RUN calls; kept GAMELIST_MAX_AGE, like the lists."""
        self.progress.reload()                     # (the game lists just fetched)
        saved = self.store.load_hash_names()
        now, todo = self.store.clock(), []
        for game in self.games:
            key, path, sys_id = _game_parts(game)
            if self.progress.match_status(key) != "unmatched":
                continue
            gid = self.progress.title_match(sys_id, path, getattr(game, "title", "") or "")
            rec = saved.get(str(gid)) if gid else None
            if gid and str(gid) not in todo and not (isinstance(rec, dict) and
                                                     now - float(rec.get("fetched_at", 0) or 0) < GAMELIST_MAX_AGE):
                todo.append(str(gid))
        for gid in todo[:HASH_NAMES_PER_RUN]:
            if self._halt.is_set():
                raise _Cancelled()
            self.status = f"checking supported versions {gid}"
            saved[gid] = {"fetched_at": now, "names": fetch_game_hashes(self.client, int(gid))}
            self.store.save_hash_names(saved)


class FetchJob(ProgressJob):
    """After a game: only the user's progress, one request at most every PROGRESS_MAX_AGE (no file is looked at, no game list read or
    fetched: on the handheld that would cost frames). Offline or refused: the saved numbers stay."""

    def __init__(self, progress: RAProgress, client: RAClient):
        super().__init__([], progress, client)

    def run(self) -> None:
        try:
            age = self.store.progress_age(self.client.user)
            if age is not None and 0 <= age <= PROGRESS_MAX_AGE:
                self.status = "up to date"
                return
            self.status = "downloading progress"
            fetch_progress(self.client, self.store)
            if not self._halt.is_set():
                self.progress.reload_progress()
            self.status = "up to date"
        except RAError as exc:
            self.errors.append(str(exc))
            self.status = f"{exc} (showing saved numbers)"
        except Exception as exc:                    # a bug must never take the UI down
            log.exception("RetroAchievements fetch failed")
            self.status = f"failed: {type(exc).__name__}"
        finally:
            self._then()
            self.done = True


class _Cancelled(Exception):
    pass


def start(games, data_dir: Path, accounts_path: Path, get=http_get, force: bool = False,
          min_interval: float = MIN_INTERVAL, **job_kw) -> ProgressJob:
    """One call for app.py: loads the cache, activates it for progress_for(), and starts a job.
    Without credentials the job still hashes (matching needs cached game lists, so nothing shows
    until a key is set)."""
    user, key = load_credentials(accounts_path)
    progress = RAProgress(RAStore(data_dir), user)
    activate(progress)
    client = RAClient(user, key, get=get, min_interval=min_interval) if user and key else None
    job = ProgressJob(games, progress, client, force=force, **job_kw)
    job.start()
    return job
