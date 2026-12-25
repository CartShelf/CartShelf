"""CartShelf updates itself over Wi-Fi on the handheld (owner, 2026-12-01: "is there anyway we can update cartshelf wirelessly";
picks: the rows in System Information, no new page; "A to restart into it").

From the System Information row (A), or from the pop-up of the quiet check at every start (update_check.py, owner, 2026-12-15):
  1. check:    GitHub's latest CartShelf release (REPO), its tag against __version__; a test build (TEST_BUILD, below) counts as
               older than the release of the same number;
  2. download: cartshelf.zip and cartshelf.zip.sha256 (tools/make_port.py's release copy) into <data>/update/, the zip as .part
               until its SHA-256 matches; enough free space first; a wrong file is thrown away and nothing changes;
  3. stage:    the zip's cartshelf/app/ unpacked into a NEW folder <data>/app.new (only names inside it: no "..", no absolute
               paths), checked (main.py, its version) and marked ready (app.new/.ready). The running CartShelf is never touched;
  4. restart:  A again. CartShelf ends with RESTART (76); the start script (device/knulli/custom.sh or CartShelf.sh) moves app to
               app.prev and app.new to app, and starts it. An older start script (no CARTSHELF_SWAP=1 in our environment) gets a
               restart of the handheld instead, which runs the swap at boot.
After the swap the start script writes <data>/update/trial ("X from Y"). The new CartShelf, once it has drawn its start-up screen,
writes <data>/update/ok-X (mark_ok): the update is final. If it ends with an error before that, the start script puts app.prev back
and writes <data>/update/fell-back; the next CartShelf says so once (notes()) and the row shows "X didn't start" (owner: the
previous version runs, then EmulationStation only if that fails too; device/knulli/custom.sh).

Never logged: a URL (public release URLs carry no token, but the rule stays: only names and versions are logged).
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import threading
from pathlib import Path

from . import __version__, safe_fs

log = logging.getLogger(__name__)

REPO = "CartShelf/CartShelf"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
ASSET = "cartshelf.zip"                 # tools/make_port.py: dist/release/cartshelf.zip + cartshelf.zip.sha256
TIMEOUT = 20
RESTART = 76                            # CartShelf's exit code for "an update is staged: swap and start me again"
FOLDER = "update"
NEW, PREV = "app.new", "app.prev"
READY = ".ready"
PREFIX = "cartshelf/app/"               # where CartShelf itself sits in cartshelf.zip
# In a test build (release candidate) only, written by tools/make_port.py: its name ("rc2"). Its __version__ is already the coming
# release's, so by number alone the final one was never offered (SP 4, 2026-12-16: five files of 0.9.12 differed and stayed old).
TEST_BUILD = Path(__file__).resolve().parent / "test_build.txt"
MIN_FREE = 64 * 2**20                   # beyond 3 x the zip: room for the unpacked copy and the old one


def version_key(text: str):
    """(0, 9, 3) for "0.9.3" / "v0.9.3"; None for anything else (never compared then)."""
    m = re.fullmatch(r"v?(\d+(?:\.\d+){0,3})", (text or "").strip())
    return tuple(int(p) for p in m.group(1).split(".")) if m else None


def newer(latest: str, current: str = __version__) -> bool:
    a, b = version_key(latest), version_key(current)
    return a is not None and b is not None and a > b


def test_build(path: Path | None = None) -> str:
    """The test build's name ("rc2"), "" for a release. Read when asked: a check and a page opening, never a frame."""
    try:
        return (path or TEST_BUILD).read_text(encoding="utf-8", errors="replace").strip()[:20] or "test"
    except OSError:
        return ""


def name() -> str:
    """"0.9.13", or "0.9.13 rc2" for a test build."""
    return f"{__version__} {test_build()}".strip()


def offered(latest: str) -> bool:
    """The latest release is for this device: a newer version, or the final one of the version this test build was for."""
    return newer(latest) or (version_key(latest) is not None and version_key(latest) == version_key(__version__) and bool(test_build()))


def _opener(url: str):
    import urllib.request        # here, not at the top: self_update is imported in an early frame of every start (R1)
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "CartShelf",
                                                                       "Accept": "application/vnd.github+json"}), timeout=TIMEOUT)


def folder(data_dir) -> Path:
    return Path(data_dir) / FOLDER


def failed_versions(data_dir) -> set:
    """Versions that didn't start here (fell back): never offered again, a newer one is."""
    try:
        return set(json.loads((folder(data_dir) / "set-aside.json").read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        return set()


def latest_release(opener=_opener) -> dict:
    """{"version", "zip", "sha", "size", "notes"} of the latest release with cartshelf.zip and its .sha256. Raises OSError / ValueError."""
    with opener(API) as r:
        data = json.loads(r.read(2_000_000).decode("utf-8"))
    tag = str(data.get("tag_name") or "")
    if version_key(tag) is None:
        raise ValueError(f"release tag {tag!r} isn't a version")
    assets = {a.get("name"): a for a in data.get("assets") or [] if isinstance(a, dict)}
    z, s = assets.get(ASSET), assets.get(ASSET + ".sha256")
    if not z or not s:
        raise ValueError(f"release {tag} has no {ASSET} with its .sha256")
    return {"version": tag.lstrip("v"), "zip": z["browser_download_url"], "sha": s["browser_download_url"],
            "size": int(z.get("size") or 0), "notes": str(data.get("html_url") or "")}


def parse_sha(text: str) -> str:
    """The hex digest of a sha256sum line ("<64 hex>  cartshelf.zip"), lower case."""
    m = re.match(r"\s*([0-9a-fA-F]{64})\b", text or "")
    if not m:
        raise ValueError("the .sha256 file doesn't hold a SHA-256")
    return m.group(1).lower()


def download(info: dict, data_dir, progress=lambda f: None, opener=_opener, cancelled=lambda: False) -> Path:
    """cartshelf.zip into <data>/update/cartshelf-X.zip, only once its SHA-256 is the release's. Raises OSError / ValueError, leaving no
    .part behind."""
    d = folder(data_dir)
    d.mkdir(parents=True, exist_ok=True)
    size = int(info.get("size") or 0)
    free = shutil.disk_usage(d).free
    if free < 3 * size + MIN_FREE:
        raise OSError(f"not enough space for the update ({free // 2**20} MB free)")
    with opener(info["sha"]) as r:
        want = parse_sha(r.read(4096).decode("ascii", "replace"))
    out = d / f"cartshelf-{info['version']}.zip"
    part = out.with_name(out.name + ".part")
    h, done = hashlib.sha256(), 0
    try:
        with opener(info["zip"]) as r, open(part, "wb") as f:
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
                    progress(min(1.0, done / size))
        if done < size:                          # (urllib ends a cut-off answer like a whole one)
            raise ConnectionError("cut off")
        if h.hexdigest() != want:
            raise ValueError("the download isn't the release's file (SHA-256 differs): nothing changed")
        safe_fs.replace(part, out)
    finally:
        part.unlink(missing_ok=True)
    log.info("update: cartshelf %s downloaded and checked (%d bytes)", info["version"], done)
    return out


def _target(base: Path, rel: str) -> Path | None:
    """Where an archive name lands under base, or None for a name that would land anywhere else."""
    if not rel or rel.startswith(("/", "\\")) or "\\" in rel or ":" in rel.split("/")[0]:
        return None
    parts = rel.split("/")
    if any(p in ("..",) for p in parts):
        return None
    t = (base / rel).resolve()
    try:
        t.relative_to(base.resolve())
    except ValueError:
        return None
    return t


def stage(zip_path: Path, data_dir, version: str, sha: str = "") -> Path:
    """The zip's CartShelf into <data>/app.new, marked ready. Raises ValueError for a zip that isn't a CartShelf of `version`;
    nothing is left half-made (app.new appears whole or not at all)."""
    data = Path(data_dir)
    tmp = data / (NEW + ".tmp")
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    try:
        import zipfile                     # (here, not at the top: it was in the first drawn frame's imports, SP 4 12-19)
        with zipfile.ZipFile(zip_path) as z:
            names = [n for n in z.namelist() if n.startswith(PREFIX) and n != PREFIX]
            if not names:
                raise ValueError("the zip holds no CartShelf (cartshelf/app/)")
            for info in z.infolist():
                if not info.filename.startswith(PREFIX) or info.filename == PREFIX:
                    continue
                rel = info.filename[len(PREFIX):]
                target = _target(tmp, rel.rstrip("/"))
                if target is None:
                    raise ValueError(f"the zip has a file outside its folder: {info.filename!r}")
                if info.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                with z.open(info) as src, open(target, "wb") as dst:
                    shutil.copyfileobj(src, dst)
                mode = (info.external_attr >> 16) & 0o777
                if mode:
                    try:
                        os.chmod(target, mode)
                    except OSError:
                        pass
        init = tmp / "cartshelf" / "__init__.py"
        if not (tmp / "main.py").is_file() or not init.is_file():
            raise ValueError("the zip's CartShelf has no main.py")
        m = re.search(r'^__version__\s*=\s*"([^"]+)"', init.read_text(encoding="utf-8"), re.M)
        if not m or m.group(1) != version:
            raise ValueError(f"the zip holds CartShelf {m.group(1) if m else '?'}, not {version}")
        (tmp / "cartshelf" / TEST_BUILD.name).unlink(missing_ok=True)   # what GitHub released is the final one: never offered again
        (tmp / READY).write_text(json.dumps({"version": version, "sha256": sha, "from": __version__}) + "\n", encoding="utf-8")
        new = data / NEW
        if new.exists():
            shutil.rmtree(new)
        safe_fs.replace(tmp, new)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    log.info("update: cartshelf %s ready in %s", version, NEW)
    return new


def staged(data_dir) -> str | None:
    """The version waiting in <data>/app.new, if it is complete."""
    try:
        return json.loads((Path(data_dir) / NEW / READY).read_text(encoding="utf-8"))["version"]
    except (OSError, ValueError, KeyError, TypeError):
        return None


# -- after a start ------------------------------------------------------------------------------------------------------------

def mark_ok(data_dir, version: str = __version__) -> None:
    """The start-up screen is drawn: this version starts here. Ends a trial (the start script then keeps app.prev as the version to
    fall back on next time) and is what the start script checks before putting the old version back."""
    d = folder(data_dir)
    try:
        d.mkdir(parents=True, exist_ok=True)
        try:   # this start's token from the start script (custom.sh / CartShelf.sh mark_start): started_ok compares it, never times
            token = (d / ".start").read_text(encoding="utf-8", errors="replace").strip() or "ok"
        except OSError:
            token = "ok"
        (d / f"ok-{version}").write_text(token + "\n", encoding="utf-8")
        trial = d / "trial"
        if trial.exists():
            log.info("update: %s started fine (%s)", version, trial.read_text(encoding="utf-8", errors="replace").strip())
            trial.unlink()
        for old in d.glob("cartshelf-*.zip"):
            old.unlink(missing_ok=True)     # the download is done with once it runs
    except OSError as exc:
        log.warning("update: ok mark not written: %s", exc)


def notes(data_dir) -> str | None:
    """Once, after the start script fell back to the previous version: what to tell the user. The version is set aside."""
    f = folder(data_dir) / "fell-back"
    try:
        text = f.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return None
    try:
        f.unlink()
    except OSError:
        pass
    m = re.search(r"\b(\d+(?:\.\d+){1,3})\b", text)
    bad = m.group(1) if m else "the new version"
    if m:
        aside = failed_versions(data_dir) | {bad}
        try:
            (folder(data_dir) / "set-aside.json").write_text(json.dumps(sorted(aside)), encoding="utf-8")
        except OSError:
            pass
    log.warning("update: fell back after %s didn't start (%s)", bad, text)
    return f"CartShelf {bad} couldn't start after the update, so {__version__} is running again. {bad} is set aside."


# -- the row --------------------------------------------------------------------------------------------------------------------

class Updater:
    """The CartShelf row's state. Work runs on threads; the row reads words() each frame."""

    def __init__(self, data_dir, opener=_opener, environ=None):
        self.data_dir = Path(data_dir)
        self.opener = opener
        self.environ = os.environ if environ is None else environ
        self.state = "ready" if staged(data_dir) else "idle"
        self.info: dict = {"version": staged(data_dir)} if self.state == "ready" else {}
        self.error = ""
        self.progress = 0.0
        self.fell_back = ""
        self._thread = None
        self._stop = False

    @property
    def busy(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def refresh(self) -> None:
        """What is staged now (when the page opens and on A, never per frame): a version staged after this row was made, by this
        CartShelf's own download or by hand, is "Restart to use X" (SP T3, 2026-12-02: it stayed "Check for update" and A ran a
        check instead)."""
        if self.busy or self.state in ("checking", "downloading"):
            return
        v = staged(self.data_dir)
        if v:
            self.state, self.info = "ready", {**self.info, "version": v}
        elif self.state == "ready":
            self.state = "idle"             # app.new went (used or removed)

    def words(self) -> tuple:
        """(right word, help) for the row: the shared update words (update_words)."""
        from . import update_words as uw
        v = self.info.get("version", "")
        if self.state == "checking":
            return uw.CHECKING, "Asking GitHub for the newest CartShelf."
        if self.state == "available":
            mb = max(1, round(self.info.get("size", 0) / 1e6))
            return uw.offer(v), f"CartShelf {v} ({mb} MB): what's new is in its release notes. A downloads it; nothing changes until CartShelf restarts."
        if self.state == "downloading":
            return uw.downloading(self.progress * 100), "It is checked (SHA-256) before it is used. B leaves it going."
        if self.state == "ready":
            return f"Restart to use {v}", f"Checked and ready. A restarts CartShelf into {v}; {__version__} is kept to fall back on."
        if self.state == "up-to-date":
            return uw.latest(__version__), f"{__version__} is the newest CartShelf. A checks again."
        if self.state == "set-aside":
            return f"{v} didn't start", f"CartShelf {v} couldn't start here, so it is set aside. A checks for a newer one."
        if self.state == "error":
            return uw.CANT, self.error or "No answer from GitHub. Wi-Fi on? A tries again."
        return uw.CHECK, "Checks GitHub for a newer CartShelf, only when you press A."

    def press(self, app) -> None:
        if self.busy:
            log.info("update: A on the CartShelf row while it is %s: nothing new", self.state)
            return
        self.refresh()
        log.info("update: A on the CartShelf row (%s%s)", self.state,
                 f" {self.info.get('version')}" if self.info.get("version") else "")
        if self.state == "available":
            self._run(self._download)
        elif self.state == "ready":
            restart(app)
        else:
            self._run(self._check)

    def _run(self, work):
        self._thread = threading.Thread(target=work, name="cartshelf-update", daemon=True)
        self._thread.start()

    def _check(self):
        self.state, self.error = "checking", ""
        try:
            info = latest_release(self.opener)
        except Exception as exc:  # noqa: BLE001 - offline, no release yet, a damaged answer: said on the row
            log.info("update check: no answer (%s)", type(exc).__name__)
            self.state = "error"
            return
        self.info = info
        if info["version"] in failed_versions(self.data_dir):
            self.state = "set-aside"
        elif offered(info["version"]):
            self.state = "available"
        else:
            self.state = "up-to-date"
        log.info("update check: %s (latest %s, this %s)", self.state, info["version"], name())

    def _download(self):
        self.state, self.progress = "downloading", 0.0
        try:
            z = download(self.info, self.data_dir, lambda f: setattr(self, "progress", f), self.opener, lambda: self._stop)
            stage(z, self.data_dir, self.info["version"], "")
        except Exception as exc:  # noqa: BLE001
            log.warning("update: %s", exc)
            self.state = "error"
            from .net_open import why
            words = why(exc, "the update didn't download. A tries again")
            self.error = words[:1].upper() + words[1:]
            return
        self.state = "ready"


def restart(app) -> None:
    """End CartShelf so the start script swaps the staged version in (RESTART), or restart the handheld when the start script is
    older than this (it would start EmulationStation on an unknown exit code)."""
    app.state.save()
    v = staged(getattr(app.cfg, "data_dir", "")) if getattr(app, "cfg", None) is not None else None
    if os.environ.get("CARTSHELF_SWAP") == "1":
        log.info("update: restarting into the staged version %s (exit %d: the start script swaps it in)", v, RESTART)
        app.exit_code = RESTART
        app.running = False
    else:
        log.info("update: the start script can't swap (no CARTSHELF_SWAP=1): restarting the handheld for %s", v)
        app.reboot()


PORTS_SH = Path("/userdata/roms/ports/CartShelf.sh")
VOLUME_SH = Path("/userdata/system/cartshelf/volume-key.sh")     # (what multimedia_keys.conf runs)


def refresh_scripts(app_dir=None, targets=None, bash="bash") -> list:
    """After this version has started fine: the installed start scripts made the same as this version's (an update over Wi-Fi
    replaces only the app folder; Knulli runs /userdata/system/custom.sh, the Ports menu runs roms/ports/CartShelf.sh, the volume keys VOLUME_SH). Only
    CartShelf's own files are replaced (device.boot_script_installed), only by a copy `bash -n` accepts, the old one kept as .prev,
    written whole (tmp + replace). Returns the names replaced."""
    import subprocess
    from . import device
    src = Path(app_dir or Path(__file__).resolve().parent.parent) / "device" / "knulli"
    pairs = targets if targets is not None else ((src / "custom.sh", device.CUSTOM_SH), (src / "CartShelf.sh", PORTS_SH), (src / VOLUME_SH.name, VOLUME_SH))
    done = []
    for new, installed in pairs:
        try:
            if not installed.is_file() or not device.boot_script_installed(installed):
                continue                       # not installed (start at power-on off), or someone else's file
            data = new.read_bytes()
            if installed.read_bytes() == data or b"\r" in data:
                continue
            tmp = installed.with_name(installed.name + ".new")
            tmp.write_bytes(data)
            if subprocess.run([bash, "-n", str(tmp)], capture_output=True, timeout=20).returncode != 0:
                tmp.unlink(missing_ok=True)
                log.warning("update: %s from this version doesn't pass bash -n: kept the installed one", new.name)
                continue
            shutil.copy2(installed, installed.with_name(installed.name + ".prev"))
            os.chmod(tmp, 0o755)
            safe_fs.replace(tmp, installed)
            done.append(installed.name)
        except (OSError, subprocess.SubprocessError) as exc:
            log.warning("update: %s not refreshed: %s", installed.name, exc)
    if done:
        log.info("update: start scripts refreshed: %s", ", ".join(done))
    return done


def _refresh_quietly() -> None:
    """refresh_scripts on the start-scripts thread: low priority, and an error only logged."""
    try:
        os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), 19)   # (Linux: this thread only)
    except (AttributeError, OSError):
        pass
    try:
        refresh_scripts()
    except Exception as exc:  # noqa: BLE001 - a thread's error must not end the app
        log.warning("start scripts not refreshed: %s", exc)


def after_start(app) -> None:
    """The start-up screen is drawn (App, wall_scene.START_FRAMES), on the handheld itself: this version starts here (mark_ok), the
    one-time note after a fall-back, and the fail screens + README for a start that may not get this far (fail_screen).
    All at once (tests, tools); the App runs chores(app) one a frame instead."""
    for chore in chores(app, threaded=False):
        chore()


def chores(app, threaded: bool = True) -> list:
    """after_start's work as small steps, in order; the App runs one a frame (SP 4 2026-12-19: all of it in one frame was
    200-230 ms of imports and small file reads). Each one keeps its own guard: never in the way of the start itself."""
    from .config import on_device
    from .menus import knulli_build
    if not (knulli_build(app) and on_device()) or app.cfg.dry_run:
        return []
    data = app.cfg.data_dir
    after_game = bool(getattr(app, "_after", None))   # back after a handed-over game: the start before the game did the rest (2026-12-03)

    marks = {}

    def files():
        """The update folder's small files: what's new (before mark_ok: the trial note / ok marks say which version ran
        before), then this version's ok mark and a fall-back's note. On the "start-marks" thread (SP 4 2026-12-19, round 3:
        whats_new's reads were a 148 ms frame); the card itself appears when it's ready (app.whats_new, one assignment)."""
        try:
            from . import whats_new
            whats_new.start(app, data)
            mark_ok(data)
            marks["note"] = notes(data)    # before anything slower: the note and its log line come first
        except Exception as exc:  # noqa: BLE001 - never in the way of the start itself
            log.warning("update marks not written: %s", exc)
            marks["note"] = None

    def news():
        if not threaded:
            files()
            return
        marks["thread"] = threading.Thread(target=files, name="start-marks", daemon=True)
        marks["thread"].start()

    def ok():
        if "note" not in marks:            # the thread hasn't finished: look again on a later frame, after the other chores
            queue = getattr(app, "_start_chores", None)
            if queue is not None and marks.get("thread") is not None and marks["thread"].is_alive():
                queue.append(ok)
                return
            if marks.get("thread") is not None:
                marks["thread"].join(5)
        note = marks.get("note")
        if note:
            app.notify(note, 10)
        log.info("update: CartShelf %s started fine%s", __version__, " after a fall-back (note shown)" if note else "")

    def check():
        try:
            from . import update_check
            update_check.after_start(app)   # waits for Wi-Fi on a thread, one look at the latest release, a pop-up only if newer
        except Exception as exc:  # noqa: BLE001 - never in the way of the start itself
            log.warning("update check not started: %s", exc)

    def scripts():
        try:   # on a thread (SP 4 2026-12-19: a 444 ms start-up frame had refresh_scripts' file reads in it; after an update it
            # also writes and runs bash -n, up to 20 s): files only, nothing the app's frames read
            app._scripts_thread = threading.Thread(target=_refresh_quietly, name="start-scripts", daemon=True)
            app._scripts_thread.start()
        except Exception as exc:  # noqa: BLE001 - never in the way of the start itself
            log.warning("start scripts not refreshed: %s", exc)

    def helpers():
        try:
            from . import own_helpers
            app._helpers_thread = own_helpers.start(data)   # the Wi-Fi helper an update left running from the old version, replaced
        except Exception as exc:  # noqa: BLE001 - never in the way of the start itself
            log.warning("helpers not looked at: %s", exc)

    def screens():
        try:
            from . import fail_screen
            app._fail_job = fail_screen.start(data, app.cfg.roms_dir)   # (looked at and written on threads, drawn one a frame)
        except Exception as exc:  # noqa: BLE001 - never in the way of the start itself
            log.warning("fail screens not made: %s", exc)

    if after_game:
        def ok_only():
            mark_ok(data)
            note = notes(data)
            if note:
                app.notify(note, 10)
            log.info("update: CartShelf %s started fine%s", __version__, " after a fall-back (note shown)" if note else "")
        return [ok_only]
    return [news, ok, check, scripts, helpers, screens]
