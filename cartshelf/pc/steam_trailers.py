"""Steam trailers streamed onto a Steam game's cart label (PC build, owner-approved 2026-11-22). In-label only: no full-screen viewer.

Only after the cursor RESTS on a Steam game (the video-snap rest, video.REST): Steam's public store data
(store.steampowered.com/api/appdetails?appids=<id>&filters=movies; only the app id is sent, no log-in) lists the
trailers as HLS master playlists (checked 2026-11-22: "hls_h264", variants 940x528 / 854x480 / 640x360, video-only).
We pick the "highlight" trailer and its smallest variant of HEIGHT lines or more (behind the shelf: its LOWEST-bandwidth one) and hand that link to
pc/clips.py (ffmpeg at the label's own size, silent, looped), exactly like a video snap. One stream at a time; it stops when the cursor moves
(the App stops the player). NOTHING is saved: the trailer links live in memory for this run only.
Offline / no trailer / an error: no video, so the cover stays, as before.

Steam may change any of this one day (owner, 2026-11-24: "just add error handling incase steam changes things"): an answer of another shape, a too big
one, a link (the list's and the playlist's; not what is in the stream's own list) elsewhere than on Steam's own hosts, a stream ffmpeg gets no picture from = no trailer, one log line a game, nothing on the screen. A bad
answer is not asked for again this run; after FAILS failures in a row nothing is asked for REST_S, and the next time no more this run (Health).
"""
from __future__ import annotations

import json
import logging
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

log = logging.getLogger(__name__)

API = "https://store.steampowered.com/api/appdetails?appids={appid}&filters=movies"
TIMEOUT = 8
REST = 1.5                # seconds resting on a Steam game before anything is fetched (the App starts the
                          # player after video.REST; the player waits the rest of this before going online)
ENABLED = [True]          # pc.setup sets it from the "steam_trailers" setting (default on) and the battery
_LINKS: dict = {}         # appid -> lowest-variant link, or None when there is none (memory only, this run)


# Steam's own names (every trailer looked at on 2026-11-24 was on video.akamai.steamstatic.com; akamaihd.net is shared by many, so only Steam's there)
HOSTS = ("steampowered.com", "steamstatic.com", "steamcdn-a.akamaihd.net")
BIGGEST = 2 << 20         # bytes of one answer (seen: 12 kB at most)
LONGEST = 15.0            # seconds for a whole answer (TIMEOUT is for each piece of it)
FIRST = 15.0              # seconds ffmpeg may take to its first picture
TRIES = 2                 # streams without a picture before a game has no trailer this run
FAILS, REST_S = 4, 300.0  # this many failures in a row: nothing is asked for so long; a second time, no more this run


class Bad(ValueError):
    """An answer we can't use: not asked for again this run."""


class Health:
    """Failures in a row, of the store's answers or of the streams. `gone`: it is the connection that is missing, not Steam: that only rests."""

    def __init__(self, what: str, clock=time.monotonic):
        self.what, self.clock = what, clock
        self.clear()

    def clear(self) -> None:
        self.row, self.until, self.rested, self.off, self.steam = 0, 0.0, False, False, False

    def ok(self) -> bool:
        return not self.off and self.clock() >= self.until

    def good(self) -> None:
        self.row, self.rested, self.steam = 0, False, False

    def failed(self, gone: bool = False) -> None:
        if not self.ok():                      # one that was on its way already
            return
        self.row += 1
        self.steam = self.steam or not gone
        if self.row < FAILS:
            return
        steam, self.row, self.steam = self.steam, 0, False
        if steam and self.rested:
            self.off = True
            log.warning("steam trailers: %s failed again %d times in a row: no more this run, the covers stay", self.what, FAILS)
            return
        self.rested = self.rested or steam
        self.until = self.clock() + REST_S
        log.info("steam trailers: %s failed %d times in a row: none for %d minutes, the covers stay", self.what, FAILS, REST_S // 60)


ANSWERS, STREAMS = Health("the store's answers"), Health("the streams")
_SAID: set = set()        # appids whose failure is in the log already
_NO_PICTURE: dict = {}    # appid -> streams that gave none


def reset() -> None:
    """As at the start of a run (the setting was changed; tests)."""
    _LINKS.clear()
    _SAID.clear()
    _NO_PICTURE.clear()
    ANSWERS.clear()
    STREAMS.clear()


def _say(appid: str, why) -> None:
    if appid not in _SAID:
        _SAID.add(appid)
        log.info("steam trailer %s: none (%s)", appid, str(why)[:200])


def on_steam(url) -> str:
    """The link as it is when it is https on Steam's own hosts, else Bad: it goes to ffmpeg."""
    if not isinstance(url, str) or not url.isascii() or not url.isprintable() or " " in url or "\\" in url:
        raise Bad("not a link")
    try:
        parts = urllib.parse.urlsplit(url)
        host, port = (parts.hostname or "").lower(), parts.port
    except ValueError:
        raise Bad("not a link") from None
    ours = host == HOSTS[2] or any(host == h or host.endswith("." + h) for h in HOSTS[:2])
    if parts.scheme != "https" or port not in (None, 443) or "@" in parts.netloc or not ours:
        raise Bad(f"a link elsewhere: {parts.scheme}://{host}")
    return url


class _OnSteam(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        on_steam(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def read_some(r, clock=time.monotonic) -> bytes:
    """What a response holds: at most BIGGEST bytes, in at most LONGEST seconds."""
    end, got = clock() + LONGEST, bytearray()
    while True:
        piece = r.read1(1 << 16)
        if not piece:
            return bytes(got)
        got += piece
        if len(got) > BIGGEST:
            raise Bad("a too big answer")
        if clock() > end:
            raise TimeoutError("a too slow answer")


def http_get(url: str) -> bytes:
    req = urllib.request.Request(on_steam(url), headers={"User-Agent": "CartShelf"})
    try:
        with urllib.request.build_opener(_OnSteam).open(req, timeout=TIMEOUT) as r:   # Steam's public store data
            return read_some(r)
    except urllib.error.HTTPError as exc:
        exc.close()
        if 400 <= exc.code < 500 and exc.code not in (401, 403, 408, 429):      # there is none (those: busy, or not now)
            raise Bad(f"HTTP {exc.code}") from None
        raise


def trailer_masters(appid: str, get=http_get) -> list:
    """The trailers' HLS master playlists, the highlighted one first. [] = Steam says there is none; anything odd = Bad."""
    try:
        data = json.loads(get(API.format(appid=appid)).decode("utf-8", "replace"))
    except (json.JSONDecodeError, RecursionError):
        raise Bad("not Steam's data") from None
    entry = data.get(str(appid)) if isinstance(data, dict) else None
    if not isinstance(entry, dict):
        raise Bad("not this game's data")
    data = entry.get("data")
    if not entry.get("success") or data == []:             # not on the store; no movies ("data": [] is Steam's own way to say it)
        return []
    movies = data.get("movies", []) if isinstance(data, dict) else None
    if not isinstance(movies, list):
        raise Bad("no list of movies")
    if not movies:
        return []
    masters, why = [], Bad("no stream in the list of movies")
    for m in sorted((m for m in movies if isinstance(m, dict)), key=lambda m: not m.get("highlight")):
        if m.get("hls_h264"):
            try:
                masters.append(on_steam(m["hls_h264"]))
            except Bad as exc:
                why = exc
    if not masters:
        raise why
    return masters


HEIGHT = 480              # lines: what a label on a shelf needs, with some to spare; never above MOST
MOST = 720


def variant(master: str, get=http_get, height: int = HEIGHT) -> str | None:
    """The smallest stream with at least `height` lines (not above MOST); without one the highest below; sizes not told = the lowest."""
    lines = get(master).decode("utf-8", "replace").splitlines()
    found = []
    for i, line in enumerate(lines):
        if line.startswith("#EXT-X-STREAM-INF") and i + 1 < len(lines):
            uri = lines[i + 1].strip()
            try:
                bw = int(line.split("BANDWIDTH=")[1].split(",")[0])
                h = int(line.split("RESOLUTION=")[1].split(",")[0].lower().split("x")[1])
            except (IndexError, ValueError):
                continue
            if uri and not uri.startswith("#"):
                found.append((h, bw, urllib.parse.urljoin(master, uri)))
    fine = [f for f in found if height <= f[0] <= MOST]
    below = [f for f in found if f[0] < height]
    if fine:
        return min(fine)[2]
    if below:
        top = max(f[0] for f in below)
        return min(f for f in below if f[0] == top)[2]
    return lowest_variant(master, lambda _: "\n".join(lines).encode())


def lowest_variant(master: str, get=http_get) -> str | None:
    """The lowest-bandwidth stream in an HLS master playlist, as an absolute link (or the master itself when it
    is already a media playlist)."""
    lines = get(master).decode("utf-8", "replace").splitlines()
    best = None
    for i, line in enumerate(lines):
        if line.startswith("#EXT-X-STREAM-INF") and i + 1 < len(lines):
            try:
                bw = int(line.split("BANDWIDTH=")[1].split(",")[0])
            except (IndexError, ValueError):
                continue
            uri = lines[i + 1].strip()
            if uri and not uri.startswith("#") and (best is None or bw < best[0]):
                best = (bw, urllib.parse.urljoin(master, uri))
    if best:
        return best[1]
    return master if any(line.startswith("#EXTINF") for line in lines) else None


def link_for(appid: str, get=http_get, height: int = 0) -> str | None:
    """The stream to play for this game, looked up once per run; None = no trailer (or offline). `height` 0 = the lowest. Never raises."""
    appid = str(appid)
    key = (appid, height) if height else appid
    if key in _LINKS:
        return _LINKS[key]
    if not (appid.isascii() and appid.isdigit()) or not ANSWERS.ok():
        return None
    try:
        masters = trailer_masters(appid, get)
        link = (variant(masters[0], get, height) if height else lowest_variant(masters[0], get)) if masters else None
        if masters and link is None:
            raise Bad("no stream in the playlist")
        _LINKS[key] = on_steam(link) if link is not None else None
    except OSError as exc:                     # offline, Steam busy: the cover stays, not remembered: try again next time
        _say(appid, exc)
        reason = getattr(exc, "reason", exc)
        ANSWERS.failed(gone=not isinstance(exc, urllib.error.HTTPError) and not isinstance(reason, TimeoutError))
        return None
    except Exception as exc:                   # noqa: BLE001 - whatever Steam sends: the cover stays, not asked for again
        _say(appid, exc if isinstance(exc, Bad) else f"{type(exc).__name__}: {exc}")
        _LINKS[key] = None
        ANSWERS.failed()
        return None
    ANSWERS.good()
    return _LINKS[key]


def no_picture(appid: str, why: str) -> None:
    """ffmpeg made nothing of this game's stream; the second time (TRIES) it isn't tried again this run."""
    _say(appid, why)
    _NO_PICTURE[appid] = _NO_PICTURE.get(appid, 0) + 1
    STREAMS.failed()


def may_play(appid: str) -> bool:
    return STREAMS.ok() and _NO_PICTURE.get(appid, 0) < TRIES


def on_battery() -> bool:
    """True when this PC runs on battery (Windows GetSystemPowerStatus); False when unknown."""
    if not sys.platform.startswith("win"):
        return False
    try:
        import ctypes

        class STATUS(ctypes.Structure):
            _fields_ = [("ACLineStatus", ctypes.c_byte), ("BatteryFlag", ctypes.c_byte),
                        ("BatteryLifePercent", ctypes.c_byte), ("SystemStatusFlag", ctypes.c_byte),
                        ("BatteryLifeTime", ctypes.c_ulong), ("BatteryFullLifeTime", ctypes.c_ulong)]
        s = STATUS()
        if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(s)):
            return s.ACLineStatus == 0
    except (OSError, AttributeError):
        pass
    return False


_PS_COST = ("[void][Windows.Networking.Connectivity.NetworkInformation,Windows.Networking.Connectivity,"
            "ContentType=WindowsRuntime];"
            "$p=[Windows.Networking.Connectivity.NetworkInformation]::GetInternetConnectionProfile();"
            "if($p){$c=$p.GetConnectionCost();"
            "Write-Output ('{0} {1} {2}' -f [int]$c.NetworkCostType,[int]$c.Roaming,[int]$c.OverDataLimit)}")
_COST_TIMEOUT = 6
_METERED_TTL = 60.0        # seconds a detection result is trusted
_metered_cache = [None, 0.0]   # [bool, monotonic time it was read]
_metered_lock = threading.Lock()
_warned = [False]


def parse_cost(text: str) -> bool | None:
    """'<NetworkCostType> <Roaming> <OverDataLimit>' (WinRT ConnectionCost) -> metered?; None = can't tell.
    Fixed (2) and Variable (3) are metered, as is roaming or over the data limit; Unrestricted (1) is not;
    Unknown (0) is unknown."""
    try:
        kind, roaming, over = (int(x) for x in text.split()[:3])
    except ValueError:
        return None
    if kind in (2, 3) or roaming or over:
        return True
    return False if kind == 1 else None


def detect_metered() -> bool | None:
    """Windows' ConnectionCost for the internet connection, read through PowerShell's WinRT bridge (no extra
    dependency; ~1 s, so only ever called off the main thread). True / False, or None when unknown."""
    if not sys.platform.startswith("win"):
        return None
    import subprocess
    out = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _PS_COST],
                         capture_output=True, text=True, timeout=_COST_TIMEOUT, stdin=subprocess.DEVNULL,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return parse_cost(out.stdout) if out.returncode == 0 else None


_detect = detect_metered   # tests swap this for a fake


def is_metered(max_age: float = _METERED_TTL, now=time.monotonic) -> bool:
    """Is the connection metered? Cached for max_age seconds. Fails safe: unknown or any error = False (not
    metered), logged once. Blocks for the detection when the cache is stale, so call it off the main thread."""
    with _metered_lock:
        value, at = _metered_cache
        if value is not None and now() - at < max_age:
            return value
        try:
            got = _detect()
        except Exception as exc:   # noqa: BLE001 - must never break playback: unknown = not metered
            got = None
            if not _warned[0]:
                _warned[0] = True
                log.info("metered check failed (%s): treating the connection as not metered", exc)
        if got is None and not _warned[0]:
            _warned[0] = True
            log.info("metered check: unknown, treating the connection as not metered")
        value = bool(got)
        _metered_cache[0], _metered_cache[1] = value, now()
        return value


def configure(cfg) -> None:
    """At start-up (pc.setup): the setting (default on), and off while on battery. A metered connection is checked
    lazily, when a trailer is about to play (it can change while running); the cache is warmed on a thread."""
    reset()
    ENABLED[0] = bool(getattr(cfg, "steam_trailers", True)) and not on_battery()
    if ENABLED[0]:
        threading.Thread(target=is_metered, name="metered-check", daemon=True).start()


class TrailerSource:
    """A Steam game's video: resolved to a stream only when it's about to play (never at scan time).
    str() is a stable name for caches ("steam-trailer:<appid>"), never a network call."""

    def __init__(self, appid: str):
        self.appid = str(appid)

    def __str__(self) -> str:
        return f"steam-trailer:{self.appid}"

    def __eq__(self, other) -> bool:
        return isinstance(other, TrailerSource) and other.appid == self.appid

    def __hash__(self) -> int:
        return hash(str(self))

    @staticmethod
    def make_player(key, source, started, behind=False, get=http_get, player_cls=None):
        return StreamPlayer(key, source, started, behind=behind, get=get, player_cls=player_cls)


def source_for(appid) -> TrailerSource | None:
    """The video for a Steam game in steam.games(): a TrailerSource, or None when trailers are switched off."""
    return TrailerSource(appid) if ENABLED[0] else None


class StreamPlayer:
    """Looks like video.Player to the App. Finds the stream on a thread (so the screen never waits), then plays it
    with a real video.Player. Before that (or with no trailer) it shows nothing, so the cover stays."""

    def __init__(self, key, source, started, behind=False, get=http_get, player_cls=None):
        self.key, self.behind, self.started = key, behind, started
        self._source, self._get = source, get
        self._player_cls = player_cls
        self._inner = None
        self._stopped = False
        self._over = False                       # ffmpeg gives no picture, or ended (_watch)
        self._cancel = threading.Event()
        self._lock = threading.Lock()
        self.thread = threading.Thread(target=self._resolve, name="steam-trailer", daemon=True)
        self.thread.start()

    def _resolve(self):
        try:
            self._find()
        except Exception as exc:   # noqa: BLE001 - a trailer is never worth an error: the cover stays
            _say(self._source.appid, f"{type(exc).__name__}: {exc}")

    def _find(self):
        from .. import video
        if self._cancel.wait(max(0.0, REST - video.REST)):   # moved on before the rest was over: no fetch
            return
        if self._player_cls is None and not video.ffmpeg():   # no ffmpeg: nothing could play it, so no fetch
            log.info("steam trailer %s: no ffmpeg", self._source.appid)
            return
        if not may_play(self._source.appid):
            return
        if is_metered():                             # metered: no trailer, the cover stays (cached check)
            log.info("steam trailer %s: metered connection", self._source.appid)
            return
        if self._cancel.is_set():
            return
        sharp = self._player_cls is None and not self.behind and not on_battery()      # on battery as before: the lowest
        link = link_for(self._source.appid, self._get, HEIGHT if sharp else 0)
        with self._lock:
            if link and not self._stopped:
                if self._player_cls is None:
                    from . import clips
                    self._player_cls = clips.maker() if sharp else video.Player
                self._inner = self._player_cls(self.key, link, self.started, behind=self.behind)
                threading.Thread(target=self._watch, args=(self._inner,), name="steam-trailer-watch", daemon=True).start()

    def _watch(self, inner, every=0.5, clock=time.monotonic):
        """ffmpeg gives no picture for FIRST seconds, or ends: the cover comes back. (pc/clips.py starts its ffmpeg with the label's size, and a new one
        with another size.) The player itself is stopped by the drawing thread (_live): it may be starting another ffmpeg just now."""
        appid, seen, ended, since, last = self._source.appid, False, 0, 0.0, None
        while not self._cancel.wait(every):
            now = getattr(inner, "_now", inner)          # pc/clips.py's own; else it is one itself
            if now is None:
                continue
            if now is not last:
                last, since, ended = now, clock(), 0
            if now.seq > 0 and not seen:
                seen = True
                _NO_PICTURE.pop(appid, None)
                STREAMS.good()
            proc = getattr(now, "proc", None)
            ended = ended + 1 if not now.playing or proc is not None and proc.poll() is not None else 0
            late = now.seq == 0 and clock() - since > FIRST
            if ended < 2 and not late:                   # ended twice: it may just be on its way to another size
                continue
            with self._lock:
                if self._stopped:
                    return
                self._over = True
            if not seen:
                no_picture(appid, "no picture from the stream" if late else "ffmpeg ended without a picture")
            return

    def _live(self):
        """The player to show, or None."""
        if not self._over:
            return self._inner
        inner, self._inner = self._inner, None
        if inner is not None:
            inner.stop()
        return None

    @property
    def playing(self) -> bool:
        inner = self._live()
        return inner is not None and inner.playing

    @property
    def seq(self) -> int:
        inner = self._live()
        return inner.seq if inner is not None else 0

    def fit(self, w: int, h: int) -> None:
        fit = getattr(self._live(), "fit", None)
        if fit is not None:
            fit(w, h)

    def frame(self):
        inner = self._live()
        return inner.frame() if inner is not None else None

    def alpha(self, now: float) -> int:
        inner = self._live()
        return inner.alpha(now) if inner is not None else 0

    def stop(self):
        with self._lock:
            self._stopped = True
            self._cancel.set()
            inner, self._inner = self._inner, None
        if inner is not None:
            inner.stop()
