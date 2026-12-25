"""Port updates from a private GitHub repo (owner, 2026-12-14: "If we make updates to a port, I want the gift to be able
to download it"; mock-ups 1-5 of that day, the owner said go).

What the user sees (handheld only, and only with a key saved):
  - START > Accounts > "Port store key": the key, typed or put in a file. It is kept only on this handheld (<data>/port_store/key,
    chmod 600) and never logged. Without a key nothing below shows, and nothing is fetched: CartShelf holds no port list and no
    store address; the key names the repo and everything comes from it.
  - The Ports shelf: an UPDATE badge on a port whose newer version is in the store.
  - START > This game on such a port: "Update   1.3 ready" (A downloads and installs it; the help line is what's new), then
    "Updating to 1.3" with its progress; "Roll back to 1.2" after an update; "Game files" with the port's own steps when they
    are missing.
  - START > Games & Library > "Get more ports": a shelf of the store's ports this handheld doesn't have. A installs one; X shows
    its game-file steps; B leaves (a download keeps going).

The key: "<owner>/<repo>:<token>" (a fine-grained GitHub token, read-only Contents on that one private repo). The repo holds
store.json (STORE_FILE, format below) and one release per port version whose asset is the port's zip. Nothing installs by
itself: the store's list is fetched when the user opens it or presses A, and at most once in CHECK_EVERY after a start (for the
badge); a download only ever starts on A.

store.json: {"format": 1, "ports": [{"id", "title", "version", "sh", "release", "asset", "sha256", "size", "notes",
"folder", "game_files": [globs under roms/ports], "what": those files in words, "instructions": [paragraphs], "keep": [globs]}]}.
A port zip mirrors roms/ports (e.g. "FTL.sh", "ftl/ftl.aarch64"). Installing (install()):
  - only names inside roms/ports; never a name matching the port's game_files or a save / settings pattern (KEEP + its keep):
    those that already exist are left as they are, so an update replaces program files only;
  - every file it replaces is copied first to <data>/port_store/backup/<id>/ (the last update only), with a journal of what was
    replaced and added: Roll back puts those back and takes the added ones away. A failed install rolls itself back;
  - each file written whole (tmp + replace), .sh files executable.

Never logged: the key, a URL with or without it (only port ids, versions and sizes are).
"""
from __future__ import annotations

import fnmatch
import hashlib
import json
import logging
import os
import re
import shutil
import threading
import time
import zipfile
from pathlib import Path

from . import safe_fs

log = logging.getLogger(__name__)

API = "https://api.github.com"
STORE_FILE = "store.json"
FOLDER = "port_store"
KEY_FILE = "key"
KEY_DROP = "store-key.txt"          # put by hand into the data folder (\\<handheld>\share\system\cartshelf): read once, then moved
TIMEOUT = 20
CHECK_EVERY = 6 * 3600              # the badge's quiet look at store.json, at most this often (and never during a game)
MIN_FREE = 32 * 2**20
KEY_RE = re.compile(r"^\s*([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)\s*[:#\s]\s*([A-Za-z0-9_]{20,255})\s*$")
# saves and settings: never replaced by an update, never removed by a roll back (a port's own "keep" adds to these)
KEEP = ("*/saves/*", "*/save/*", "*/savedata/*", "*/conf/*", "*/config/*", "*/userdata/*", "*.sav", "*.srm", "*.save", "*.cfg.user")
# the store's zip never brings these (tools/port_store_pack.py refuses them too): game data
GAME_DATA = ("*.iso", "*.ciso", "*.gcm", "*.rvz", "*.wbfs", "*.wad", "*.nsp", "*.xci", "*.chd", "*.cue", "*.bin.ecm", "*.dat.gz")


_gen = [0]          # bumped by every write here: the memos below are made again (the badges read them every frame)
_memo: dict = {}


def _changed() -> None:
    _gen[0] += 1
    _memo.clear()


def _memoised(name: str, data_dir, make):
    k = (name, str(data_dir))
    hit = _memo.get(k)
    if hit is not None and hit[0] == _gen[0]:
        return hit[1]
    v = make()
    _memo[k] = (_gen[0], v)
    return v


# -- the key --------------------------------------------------------------------------------------------------------------------

def folder(data_dir) -> Path:
    return Path(data_dir) / FOLDER


def parse_key(text: str):
    """(repo, token) from "<owner>/<repo>:<token>" (or a space / # between them); None for anything else."""
    m = KEY_RE.match(text or "")
    return (m.group(1), m.group(2)) if m else None


def key(data_dir, take_drop: bool = False):
    """(repo, token) of the saved key, or None. take_drop: a key file dropped into the data folder is taken in first (and removed;
    after a start and when Accounts opens, never per frame)."""
    d = folder(data_dir)
    drop = Path(data_dir) / KEY_DROP
    try:
        if take_drop and drop.is_file():
            text = drop.read_text(encoding="utf-8-sig", errors="replace")
            if parse_key(text):
                save_key(data_dir, text)
                log.info("port store: key taken from %s", KEY_DROP)
            else:
                log.warning("port store: %s doesn't hold a key (owner/repo:token)", KEY_DROP)
            drop.unlink()
    except OSError as exc:
        log.warning("port store: %s not read: %s", KEY_DROP, type(exc).__name__)

    def read():
        try:
            return parse_key((d / KEY_FILE).read_text(encoding="utf-8"))
        except OSError:
            return None
    return _memoised("key", data_dir, read)


def save_key(data_dir, text: str) -> bool:
    """Keep the key (only on this handheld; chmod 600); "" forgets it, its store list and its badges. False for text that isn't a key."""
    d = folder(data_dir)
    f = d / KEY_FILE
    if not (text or "").strip():
        for name in (KEY_FILE, "store.json", "checked", "ok"):
            (d / name).unlink(missing_ok=True)
        _changed()
        log.info("port store: key removed")
        return True
    k = parse_key(text)
    if k is None:
        return False
    d.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(f"{k[0]}:{k[1]}\n", encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    safe_fs.replace(tmp, f)
    for name in ("store.json", "checked", "ok"):
        (d / name).unlink(missing_ok=True)       # another key: another store
    _changed()
    log.info("port store: key saved (repo %s)", k[0].split("/")[0] + "/…")
    return True


def accepted(data_dir) -> bool:
    """A key is saved and the store answered it (the store's rows show only then; a refused key hides them again)."""
    return key(data_dir) is not None and _memoised("ok", data_dir, lambda: (folder(data_dir) / "ok").is_file())


# -- GitHub ---------------------------------------------------------------------------------------------------------------------

class KeyRefused(OSError):
    """401 / 403 / 404 from the store: the key is wrong, expired or taken back."""


def _request(url: str, token: str | None, accept: str):
    import urllib.request
    headers = {"User-Agent": "CartShelf", "Accept": accept, "X-GitHub-Api-Version": "2022-11-28"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return urllib.request.Request(url, headers=headers)


def _no_redirect():
    """A urllib handler that hands a redirect back instead of following it (the key must never go to the file host)."""
    import urllib.request

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None
    return NoRedirect()


def _open(url: str, token: str | None, accept: str = "application/vnd.github+json", follow: bool = True):
    """The answer to GET url. With follow=False a redirect comes back as ("redirect", location)."""
    import urllib.error
    import urllib.request
    opener = urllib.request.build_opener(_no_redirect()) if not follow else urllib.request.build_opener()
    try:
        return opener.open(_request(url, token, accept), timeout=TIMEOUT)
    except urllib.error.HTTPError as exc:
        if exc.code in (301, 302, 303, 307, 308) and not follow:
            loc = exc.headers.get("Location", "")
            exc.close()
            return ("redirect", loc)
        if exc.code in (401, 403, 404):
            raise KeyRefused(f"the store said {exc.code}") from None
        raise OSError(f"the store said {exc.code}") from None


class Client:
    """The store's repo, reached with the key. `opener(url, token, accept, follow)` is injectable (tests)."""

    def __init__(self, repo: str, token: str, opener=_open):
        self.repo, self.token, self.opener = repo, token, opener

    def _json(self, path: str, raw: bool = False):
        accept = "application/vnd.github.raw" if raw else "application/vnd.github+json"
        r = self.opener(f"{API}/repos/{self.repo}/{path}", self.token, accept, True)
        with r:
            return json.loads(r.read(4_000_000).decode("utf-8"))

    def store(self) -> dict:
        try:
            data = self._json(f"contents/{STORE_FILE}", raw=True)
        except KeyRefused as exc:
            if "404" not in str(exc):
                raise
            # 404 = no store.json yet OR a wrong key (GitHub hides private repos). The repo itself answering means the
            # key works: an empty store, not a refused key.
            self.opener(f"{API}/repos/{self.repo}", self.token, "application/vnd.github+json", True).close()
            log.info("port store: the store has no %s yet (empty store)", STORE_FILE)
            return {"format": 1, "ports": []}
        return check_store(data)

    def asset_stream(self, release: str, asset: str):
        """The asset's bytes as a stream: its id from the release, then GitHub's redirect to the file, fetched WITHOUT the key."""
        from urllib.parse import quote
        rel = self._json(f"releases/tags/{quote(release, safe='')}")
        found = [a for a in rel.get("assets") or [] if isinstance(a, dict) and a.get("name") == asset]
        if not found:
            raise ValueError(f"the store's release {release} has no {asset}")
        r = self.opener(f"{API}/repos/{self.repo}/releases/assets/{int(found[0]['id'])}", self.token,
                        "application/octet-stream", False)
        if isinstance(r, tuple):
            loc = r[1]
            if not loc.startswith("https://"):
                raise OSError("the store's file isn't on https")
            return self.opener(loc, None, "application/octet-stream", True)
        return r


# -- store.json -----------------------------------------------------------------------------------------------------------------

ID_RE = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,40}$")


def _rel_ok(rel: str) -> bool:
    if not rel or rel.startswith(("/", "\\")) or "\\" in rel or ":" in rel:
        return False
    return ".." not in rel.split("/")


def _pc_source(pc):
    """The optional PC Helper hint {"steam_appid": int, "copy": [{"from": rel, "to": rel}]}, checked; None when absent or bad."""
    if not isinstance(pc, dict):
        return None
    try:
        appid = int(pc.get("steam_appid") or 0)
    except (TypeError, ValueError):
        return None
    copy = [{"from": str(c["from"]), "to": str(c["to"])} for c in pc.get("copy") or []
            if isinstance(c, dict) and _rel_ok(str(c.get("from", ""))) and _rel_ok(str(c.get("to", "")))][:32]
    return {"steam_appid": appid, "copy": copy} if appid > 0 and copy else None


def check_store(data) -> dict:
    """store.json with only well-formed ports kept (a bad entry is logged and left out, never trusted)."""
    if not isinstance(data, dict) or data.get("format") != 1 or not isinstance(data.get("ports"), list):
        raise ValueError("store.json isn't a CartShelf store (format 1)")
    ports = []
    for p in data["ports"]:
        try:
            ok = (isinstance(p, dict) and ID_RE.match(str(p.get("id", ""))) and str(p.get("sh", "")).endswith(".sh")
                  and "/" not in p["sh"] and _rel_ok(p["sh"]) and re.fullmatch(r"[0-9a-fA-F]{64}", str(p.get("sha256", "")))
                  and str(p.get("version", "")).strip() and str(p.get("release", "")).strip() and str(p.get("asset", "")).strip()
                  and (not p.get("folder") or _rel_ok(str(p["folder"]))))
        except (TypeError, KeyError):
            ok = False
        if not ok:
            log.warning("port store: an entry of store.json left out (%s)", str(p.get("id") if isinstance(p, dict) else "?")[:40])
            continue
        ports.append({"id": p["id"], "title": str(p.get("title") or p["sh"][:-3])[:80], "version": str(p["version"])[:24],
                      "sh": p["sh"], "folder": str(p.get("folder") or ""), "release": str(p["release"]),
                      "asset": str(p["asset"]), "sha256": p["sha256"].lower(), "size": int(p.get("size") or 0),
                      "notes": str(p.get("notes") or "")[:300],
                      "game_files": [str(g) for g in p.get("game_files") or [] if _rel_ok(str(g))],
                      "what": str(p.get("what") or "")[:120],
                      "instructions": [str(t)[:400] for t in p.get("instructions") or []][:8],
                      "keep": [str(g) for g in p.get("keep") or [] if _rel_ok(str(g))]})
        pc = _pc_source(p.get("pc_source"))
        if pc:
            ports[-1]["pc_source"] = pc         # for the PC Helper only; the SP never reads it (kept so its cache has it)
    return {"format": 1, "ports": ports}


def cached(data_dir) -> list:
    """The store's ports as last fetched ([] without a key)."""
    if key(data_dir) is None:
        return []

    def read():
        try:
            return check_store(json.loads((folder(data_dir) / "store.json").read_text(encoding="utf-8")))["ports"]
        except (OSError, ValueError):
            return []
    return _memoised("store", data_dir, read)


def fetch(data_dir, opener=_open) -> list:
    """store.json from the store (raises KeyRefused / OSError / ValueError); kept for the badges. A refused key hides the store."""
    k = key(data_dir)
    if k is None:
        raise KeyRefused("no key")
    d = folder(data_dir)
    try:
        store = Client(*k, opener=opener).store()
    except KeyRefused:
        (d / "ok").unlink(missing_ok=True)
        (d / "store.json").unlink(missing_ok=True)      # its badges and rows go with it
        _changed()
        log.info("port store: the key wasn't accepted")
        raise
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / "store.json.tmp"
    tmp.write_text(json.dumps(store), encoding="utf-8")
    safe_fs.replace(tmp, d / "store.json")
    (d / "ok").write_text("1\n", encoding="utf-8")
    (d / "checked").write_text(str(int(time.time())), encoding="utf-8")
    _changed()
    log.info("port store: %d ports listed", len(store["ports"]))
    return store["ports"]


def due(data_dir, now=None) -> bool:
    """The badge's quiet look is due (a key, and CHECK_EVERY since the last look)."""
    if key(data_dir) is None:
        return False
    try:
        last = int((folder(data_dir) / "checked").read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return True
    return (now or time.time()) - last >= CHECK_EVERY


# -- versions -------------------------------------------------------------------------------------------------------------------

def version_key(text: str):
    parts = re.findall(r"\d+|[a-z]+", (text or "").lower())
    return tuple((0, int(p)) if p.isdigit() else (-1, p) for p in parts)


def newer(a: str, b: str | None) -> bool:
    """a is newer than b (None = installed without the store: any store version is newer)."""
    return b is None or version_key(a) > version_key(b)


def _installed_file(data_dir) -> Path:
    return folder(data_dir) / "installed.json"


def installed_versions(data_dir) -> dict:
    def read():
        try:
            v = json.loads(_installed_file(data_dir).read_text(encoding="utf-8"))
            return v if isinstance(v, dict) else {}
        except (OSError, ValueError):
            return {}
    return dict(_memoised("installed", data_dir, read))


def _set_version(data_dir, pid: str, version) -> None:
    v = installed_versions(data_dir)
    if version is None:
        v.pop(pid, None)
    else:
        v[pid] = version
    d = folder(data_dir)
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / "installed.json.tmp"
    tmp.write_text(json.dumps(v, indent=1, sort_keys=True), encoding="utf-8")
    safe_fs.replace(tmp, _installed_file(data_dir))
    _changed()


def ports_dir(roms_dir) -> Path:
    return Path(roms_dir) / "ports"


def is_installed(port: dict, roms_dir) -> bool:
    return safe_fs.is_file(ports_dir(roms_dir) / port["sh"])


def has_game_files(port: dict, roms_dir) -> bool:
    """Every game_files pattern matches a file under roms/ports (none listed: nothing needed)."""
    from . import port_files
    return not port_files.missing(port.get("game_files") or (), roms_dir)


NEEDS = "needs.json"


def kept_need(data_dir, sh: str) -> dict | None:
    """What an installed port needs from the user, as the store said when it was installed: port_files.py still knows it without the key
    or once the store no longer lists the port."""
    def read():
        try:
            v = json.loads((folder(data_dir) / NEEDS).read_text(encoding="utf-8"))
            return v if isinstance(v, dict) else {}
        except (OSError, ValueError):
            return {}
    got = _memoised("needs", data_dir, read).get(sh)
    return got if isinstance(got, dict) else None


def _keep_need(data_dir, port: dict) -> None:
    f = folder(data_dir) / NEEDS
    try:
        v = json.loads(f.read_text(encoding="utf-8"))
        v = v if isinstance(v, dict) else {}
    except (OSError, ValueError):
        v = {}
    v[port["sh"]] = {k: port.get(k) for k in ("title", "sh", "game_files", "what", "instructions")}
    try:
        tmp = f.with_name(NEEDS + ".tmp")
        tmp.write_text(json.dumps(v, indent=1, sort_keys=True), encoding="utf-8")
        safe_fs.replace(tmp, f)
    except OSError as exc:                       # (the port is installed all the same)
        log.warning("port store: %s not kept: %s", NEEDS, type(exc).__name__)
    _changed()


def for_game(game, data_dir) -> dict | None:
    """The store's entry for a port on the shelf (by its .sh name), from the last fetched list."""
    if getattr(getattr(game, "system", None), "id", "") != "ports":
        return None
    name = Path(str(getattr(game, "path", ""))).name
    return next((p for p in cached(data_dir) if p["sh"] == name), None)


def update_for(game, data_dir) -> dict | None:
    """The store's entry when it is newer than what this handheld has."""
    p = for_game(game, data_dir)
    if p is None:
        return None
    return p if newer(p["version"], installed_versions(data_dir).get(p["id"])) else None


def missing(data_dir, roms_dir) -> list:
    """The store's ports this handheld doesn't have: the "Get more ports" shelf."""
    return [p for p in cached(data_dir) if not is_installed(p, roms_dir)]


# -- install / roll back --------------------------------------------------------------------------------------------------------

def _match(rel: str, patterns) -> bool:
    rel = rel.replace("\\", "/")
    for pat in patterns:
        if fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch("/" + rel, pat):
            return True
    return False


def keep_patterns(port: dict) -> tuple:
    return KEEP + tuple(port.get("keep") or ())


def _backup_dir(data_dir, pid: str) -> Path:
    return folder(data_dir) / "backup" / pid


def rollback_to(data_dir, pid: str) -> str | None:
    """The version Roll back would bring back (the one before the last update), or None."""
    try:
        j = json.loads((_backup_dir(data_dir, pid) / "journal.json").read_text(encoding="utf-8"))
        return (j.get("from") or "the earlier version") if j.get("done") else None
    except (OSError, ValueError):
        return None


def _write(target: Path, src, mode: int) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".cs-new")
    with open(tmp, "wb") as dst:
        shutil.copyfileobj(src, dst)
    if target.suffix == ".sh":
        mode = 0o755
    if mode:
        try:
            os.chmod(tmp, mode)
        except OSError:
            pass
    safe_fs.replace(tmp, target)


def install(zip_path: Path, port: dict, data_dir, roms_dir) -> dict:
    """The port's zip into roms/ports (rules in the module docstring). Returns the journal. Raises ValueError for a zip that isn't
    right (nothing changed then); any failure while writing puts every file back as it was."""
    base = ports_dir(roms_dir).resolve()
    keep, game = keep_patterns(port), tuple(a for g in port.get("game_files") or () for a in g.split("|")) + GAME_DATA
    with zipfile.ZipFile(zip_path) as z:
        entries = []
        for info in z.infolist():
            rel = info.filename
            if info.is_dir():
                continue
            if not _rel_ok(rel):
                raise ValueError(f"the port's zip has a name outside roms/ports: {rel!r}")
            t = (base / rel).resolve()
            try:
                t.relative_to(base)
            except ValueError:
                raise ValueError(f"the port's zip has a name outside roms/ports: {rel!r}") from None
            if _match(rel, game):
                raise ValueError(f"the port's zip holds game files ({rel}): not installed")
            entries.append((info, rel, t))
        if not any(rel == port["sh"] for _, rel, _ in entries):
            raise ValueError(f"the port's zip has no {port['sh']}")
        bdir = _backup_dir(data_dir, port["id"])
        old = installed_versions(data_dir).get(port["id"])
        if bdir.exists():
            shutil.rmtree(bdir)                  # the last update only
        (bdir / "files").mkdir(parents=True)
        journal = {"id": port["id"], "from": old, "to": port["version"], "replaced": [], "added": [], "kept": [], "done": False}

        def note():
            (bdir / "journal.json").write_text(json.dumps(journal, indent=1), encoding="utf-8")
        note()
        try:
            for info, rel, t in entries:
                exists = t.exists()
                if exists and _match(rel, keep):
                    journal["kept"].append(rel)  # a save / setting already there: never replaced
                    continue
                if exists:
                    b = bdir / "files" / rel
                    b.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(t, b)
                    journal["replaced"].append(rel)
                else:
                    journal["added"].append(rel)
                note()
                with z.open(info) as src:
                    _write(t, src, (info.external_attr >> 16) & 0o777)
        except BaseException:
            log.warning("port store: %s %s didn't install: putting the files back", port["id"], port["version"])
            _undo(bdir, journal, base)
            shutil.rmtree(bdir, ignore_errors=True)
            raise
    journal["done"] = True
    note()
    _set_version(data_dir, port["id"], port["version"])
    _keep_need(data_dir, port)
    log.info("port store: %s %s installed (%d replaced, %d added, %d kept)", port["id"], port["version"],
             len(journal["replaced"]), len(journal["added"]), len(journal["kept"]))
    return journal


def _undo(bdir: Path, journal: dict, base: Path) -> None:
    for rel in journal.get("added", ()):
        if _rel_ok(rel):
            (base / rel).unlink(missing_ok=True)
    for rel in journal.get("replaced", ()):
        src = bdir / "files" / rel
        if _rel_ok(rel) and src.is_file():
            with open(src, "rb") as f:
                _write(base / rel, f, src.stat().st_mode & 0o777)


def rollback(data_dir, roms_dir, pid: str) -> str | None:
    """The last update of port `pid` undone (saves and settings untouched). Returns the version back in place."""
    bdir = _backup_dir(data_dir, pid)
    try:
        journal = json.loads((bdir / "journal.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ValueError("nothing to roll back") from None
    if not journal.get("done"):
        raise ValueError("nothing to roll back")
    _undo(bdir, journal, ports_dir(roms_dir).resolve())
    _set_version(data_dir, pid, journal.get("from"))
    shutil.rmtree(bdir, ignore_errors=True)
    _changed()
    log.info("port store: %s rolled back from %s to %s", pid, journal.get("to"), journal.get("from") or "the version before the store")
    return journal.get("from")


def download(port: dict, data_dir, client: Client, progress=lambda f: None, cancelled=lambda: False) -> Path:
    """The port's zip into <data>/port_store/dl/, kept only when its SHA-256 is store.json's. Raises OSError / ValueError."""
    d = folder(data_dir) / "dl"
    d.mkdir(parents=True, exist_ok=True)
    size = int(port.get("size") or 0)
    free = shutil.disk_usage(d).free
    if free < 3 * size + MIN_FREE:
        raise OSError(f"not enough space ({free // 2**20} MB free)")
    out = d / f"{port['id']}-{re.sub(r'[^A-Za-z0-9_.-]', '_', port['version'])}.zip"
    part = out.with_name(out.name + ".part")
    h, done = hashlib.sha256(), 0
    try:
        with client.asset_stream(port["release"], port["asset"]) as r, open(part, "wb") as f:
            while True:
                if cancelled():
                    raise OSError("download stopped")
                block = r.read(1 << 16)
                if not block:
                    break
                f.write(block)
                h.update(block)
                done += len(block)
                if size:
                    progress(min(0.99, done / size))
        if done < size:                          # (urllib ends a cut-off answer like a whole one)
            raise ConnectionError("cut off")
        if h.hexdigest() != port["sha256"]:
            raise ValueError("the download isn't the store's file (SHA-256 differs): nothing changed")
        safe_fs.replace(part, out)
    finally:
        part.unlink(missing_ok=True)
    log.info("port store: %s %s downloaded (%d bytes)", port["id"], port["version"], done)
    return out


# -- the job the screens read ---------------------------------------------------------------------------------------------------

class Store:
    """One download / install at a time, on a thread; rows and badges read it each frame (cheap: plain attributes)."""

    def __init__(self, data_dir, roms_dir, opener=_open):
        self.data_dir, self.roms_dir, self.opener = Path(data_dir), Path(roms_dir), opener
        self.job = None              # {"id", "title", "version", "kind": "update"|"install"|"rollback"|"check", "progress", "error"}
        self.finished = []           # jobs done since the app last looked (poll)
        self._thread = None
        self._stop = False
        self.fetching = False

    @property
    def busy(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def state_of(self, pid: str):
        j = self.job
        return j if j is not None and j["id"] == pid and self.busy else None

    def _run(self, job: dict, work) -> bool:
        if self.busy:
            return False
        self.job, self._stop = job, False

        def run():
            try:
                work()
            except Exception as exc:  # noqa: BLE001 - said on the row / in a note
                from .net_open import why
                job["error"] = "the store didn't accept the key" if isinstance(exc, KeyRefused) else why(exc)
                job["refused"] = isinstance(exc, KeyRefused)
                log.warning("port store: %s %s: %s (%s)", job["kind"], job["id"], job["error"], type(exc).__name__)
            finally:
                self.finished.append(job)
        self._thread = threading.Thread(target=run, name="port-store", daemon=True)
        self._thread.start()
        return True

    def check(self, quiet: bool = False) -> bool:
        """store.json fetched again (A on a row, opening the shelf, or the quiet look after a start)."""
        def work():
            self.fetching = True
            try:
                fetch(self.data_dir, self.opener)
            finally:
                self.fetching = False
        return self._run({"id": "", "title": "", "version": "", "kind": "check", "progress": 0.0, "error": None, "quiet": quiet},
                         work)

    def get(self, port: dict) -> bool:
        """Download and install (an update or a new port)."""
        kind = "update" if is_installed(port, self.roms_dir) else "install"
        job = {"id": port["id"], "title": port["title"], "version": port["version"], "kind": kind, "progress": 0.0,
               "error": None}

        def work():
            k = key(self.data_dir)
            if k is None:
                raise OSError("no store key")
            z = download(port, self.data_dir, Client(*k, opener=self.opener),
                         lambda f: job.__setitem__("progress", f), lambda: self._stop)
            job["progress"] = 0.995
            try:
                install(z, port, self.data_dir, self.roms_dir)
            finally:
                z.unlink(missing_ok=True)
            job["progress"] = 1.0
        return self._run(job, work)

    def undo(self, pid: str, title: str) -> bool:
        job = {"id": pid, "title": title, "version": rollback_to(self.data_dir, pid) or "", "kind": "rollback", "progress": 0.5,
               "error": None}
        return self._run(job, lambda: rollback(self.data_dir, self.roms_dir, pid))

    def cancel(self) -> None:
        self._stop = True

    def poll(self) -> list:
        """Jobs finished since the last call (the app's main thread: notes, a rescan)."""
        done, self.finished = self.finished, []
        return done
