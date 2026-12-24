"""Settings self-test (owner, 2026-11-21: "a second diagnostics check ... go through every setting").

    python main.py --selftest [--data DIR] [--roms DIR]      (CartShelf.exe --selftest on the PC build)

Walks every page of the START menu (menus.main_menu and every sub-menu, with a game selected so the per-game
pages are there too) and, for each of CartShelf's OWN settings (config.json / theme.json:
Look, Theme and its pages, Games & Library, Advanced, this game's and each system's cart colour, Interface
sounds, Night light), tries every value: choices all of them,
toggles both, sliders low / middle / high, text a sample. After each value it draws the menu page, the Systems
page and a shelf off-screen (a few frames), and checks:
  - no exception;
  - no missing picture or file (pygame.image.load of a file that isn't there);
  - the setting reads back the value it was given;
  - config.json and theme.json on disk hold the same values as the running app (saved / loaded correctly).
Anything else (Knulli's game / per-system / emulator settings in batocera.conf, brightness, volume, Wi-Fi,
accounts, scraping, controllers, quit / restart / power off, every action button) is only READ, never changed.

Safety: it runs on a COPY of the data folder (config.json, theme.json, state.json, desk.json, the library cache;
pictures folders linked read-only where the system allows), with Device(live=False) on a copy of batocera.conf,
off-screen. The user's real files are backed up first (<data_dir>/selftest-backup) and compared afterwards;
if anything changed they are put back (always, even after a failure).

Report: <data_dir>/selftest.txt, one PASS / WARN / FAIL line per setting with the failing values, then a
summary line "SELFTEST: N passed, W warnings, F failed". Exit code 0 = no failures, 1 = failures, 2 = it
could not run. App.run_selftest (START > System Information) and the remote command `selftest` start it.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import sys
import tempfile
import time
import traceback
from .record import fields
from pathlib import Path

REPORT = "selftest.txt"
BACKUP = "selftest-backup"
SETTINGS_FILES = ("config.json", "theme.json", "state.json", "desk.json", "folders.json")   # + custom folders
LINKED_DIRS = ("labels", "cartphotos", "boxart", "videos", "wallpapers", "altart", "consoles", "shapes")

# pages whose settings are CartShelf's own (changed and checked); everything else is read only
# (START menu layout "A", 2026-11-21)
SET_PAGES = {"Look", "Theme", "Background", "Shelf", "Bar & highlight", "Cart colour",
             "Games & Library", "Shelves", "Start-up", "Advanced"}
SET_ITEMS = {("Display & Sound", "Interface sounds"), ("Display & Sound", "Night light")}
READ_ONLY = {"Show framerate",        # Knulli's batocera.conf
             "Start at power-on",     # installs / removes the boot script
             "Start CartShelf when Windows starts"}   # PC: the user's own HKCU Run value, never written here
SET_PARENTS = {"Cart & console colours"}      # Theme > Cart & console colours > (group >) <system> > its cart / console colour
SAMPLE_TEXT = "Self-test"
STOP_FILE, COUNT_FILE = "CARTSHELF_SELFTEST_STOP", "CARTSHELF_SELFTEST_COUNT"      # environment: files App.run_selftest makes / reads
STOPPED = 3             # exit code
FRAMES = 2              # frames drawn per screen after each value

log = logging.getLogger(__name__)


class Result:
    def __init__(self):
        self.lines: list = []          # (status, name, detail)
        self.full: dict = {}           # colour_kind -> the system it was tried on in full
        self.stop_file = self.count_file = None

    def add(self, status: str, name: str, detail: str = "") -> None:
        self.lines.append((status, name, detail))
        if self.count_file is not None:
            try:
                self.count_file.write_text(str(len(self.lines)), encoding="ascii")
            except OSError:
                self.count_file = None
        print(f"[{status}] {name}" + (f": {detail}" if detail else ""), flush=True)

    def watch(self, stop_file, count_file) -> None:
        self.stop_file = Path(stop_file) if stop_file else None
        self.count_file = Path(count_file) if count_file else None

    def check_stop(self) -> None:
        if self.stop_file is not None and self.stop_file.exists():
            raise Stopped

    def counts(self) -> dict:
        return {s: sum(1 for r in self.lines if r[0] == s) for s in ("PASS", "WARN", "FAIL")}

    def summary(self) -> str:
        c = self.counts()
        return f"SELFTEST: {c['PASS']} passed, {c['WARN']} warnings, {c['FAIL']} failed"


# -- the user's files: backed up, compared, put back ----------------------------------------------

def _digest(path: Path):
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def backup(data: Path) -> dict:
    """Copy the user's settings files to <data>/selftest-backup; returns {name: sha256 or None}."""
    dest = data / BACKUP
    dest.mkdir(parents=True, exist_ok=True)
    before = {}
    for name in SETTINGS_FILES:
        src = data / name
        before[name] = _digest(src)
        if before[name] is not None:
            shutil.copy2(src, dest / name)
        else:
            (dest / name).unlink(missing_ok=True)
    return before


def restore_if_changed(data: Path, before: dict) -> list:
    """Put back any settings file that changed during the run; returns the names put back."""
    put_back = []
    for name, digest in before.items():
        if _digest(data / name) == digest:
            continue
        saved = data / BACKUP / name
        if digest is None:
            (data / name).unlink(missing_ok=True)
        else:
            shutil.copy2(saved, data / name)
        put_back.append(name)
    return put_back


def sandbox(data: Path) -> Path:
    """A temporary copy of the data folder the self-test may change freely."""
    tmp = Path(tempfile.mkdtemp(prefix="retroshelf-selftest-"))  # RENAME-STEP2
    for name in SETTINGS_FILES:
        if (data / name).is_file():
            shutil.copy2(data / name, tmp / name)
    lib = data / "cache" / "library.json"
    if lib.is_file():
        (tmp / "cache").mkdir()
        shutil.copy2(lib, tmp / "cache" / "library.json")
    for name in LINKED_DIRS:          # pictures, read only: linked when the system allows it
        if (data / name).is_dir():
            try:
                os.symlink(data / name, tmp / name, target_is_directory=True)
            except (OSError, NotImplementedError):
                pass
    return tmp


# -- one setting ------------------------------------------------------------------------------------

def values_for(item) -> list:
    if item.kind == "choice":
        return [k for k, _ in item.options]
    if item.kind == "toggle":
        return [True, False]
    if item.kind == "slider":
        mid = item.lo + ((item.hi - item.lo) // 2 // max(1, item.step)) * max(1, item.step)
        return sorted({item.lo, mid, item.hi})
    if item.kind == "text":
        return [SAMPLE_TEXT]
    return []


SAME_TITLES = ("Console colour",)      # every system has one: the report names the system too (a cart page's title is the system's name)


def row_name(page, item) -> str:
    up = getattr(page, "parent", None)
    before = f"{up.title} > " if page.title in SAME_TITLES and up is not None else ""
    return f"{before}{page.title} > {item.label}"


def settable(page, item) -> bool:
    if item.kind not in ("choice", "toggle", "slider", "text") or item.set is None or item.secret:
        return False
    if item.label in READ_ONLY:
        return False
    ancestors, up = set(), getattr(page, "parent", None)
    while up is not None:
        ancestors.add(up.title)
        up = getattr(up, "parent", None)
    return (page.title in SET_PAGES or (page.title, item.label) in SET_ITEMS
            or bool(ancestors & SET_PARENTS))


class Stopped(Exception):
    """Asked to stop (App.run_selftest: B). The report says how far it came."""


def light_value(item, now):
    """One other value for a page whose kind another system was already tried on in full."""
    if item.kind == "choice":
        return next((k for k, _ in reversed(item.options) if k != now), now)
    if item.kind == "toggle":
        return not now
    return next((v for v in reversed(values_for(item)[:2]) if v != now), now)


def colour_kind(page):
    """A system's colour page (Look > Theme > Cart & console colours): what kind, or None. Every system has the same rows, so the first one
    of a kind is tried in full and the others with one value a row, drawn once a page (2026-11-23: in full it would take minutes on the SP)."""
    up = getattr(page, "parent", None)
    while up is not None and up.title not in SET_PARENTS:
        up = getattr(up, "parent", None)
    labels = tuple(i.label for i in page.items)
    if up is None or "Colour" not in labels or "Finish" not in labels:
        return None
    return page.title in SAME_TITLES, labels


class Watch:
    """Missing files (pygame.image.load of a path that isn't there) and warnings during one step."""

    def __init__(self):
        self.missing: list = []
        self.warnings: list = []

    def __enter__(self):
        import pygame
        self._load = real = pygame.image.load
        watch = self

        def load(obj, *a, **k):
            if isinstance(obj, (str, os.PathLike)) and not Path(obj).exists():
                watch.missing.append(str(obj))
            return real(obj, *a, **k)
        pygame.image.load = load
        self._handler = logging.Handler(logging.WARNING)
        self._handler.emit = lambda rec: self.warnings.append(rec.getMessage())
        logging.getLogger("cartshelf").addHandler(self._handler)
        return self

    def __exit__(self, *exc):
        import pygame
        pygame.image.load = self._load
        logging.getLogger("cartshelf").removeHandler(self._handler)
        return False


def draw_screens(app, page) -> None:
    """The menu page, the Systems page and a shelf, a few frames each (off-screen)."""
    now = time.monotonic()
    app.menu = page.load()
    app.renderer._backdrop = None
    for i in range(FRAMES):
        app.update(1 / 60, now + i / 60)
        app.render()
    app.menu = None
    app.mode = "home"
    for i in range(FRAMES):
        app.update(1 / 60, now + i / 60)
        app.render()
    if app.shelves:
        app.enter_shelf(min(app.home_i, len(app.shelves) - 1))
        for i in range(FRAMES):
            app.update(1 / 60, now + i / 60)
            app.render()
        app.mode = "home"


def saved_matches(app) -> list:
    """Differences between the running app and what config.json / theme.json now hold."""
    from .config import _JSON_KEYS, load_config
    from .theme import Theme
    bad = []
    cfg = load_config(str(app.cfg.roms_dir), str(app.cfg.data_dir), dry_run=True, profile=app.cfg.profile)
    for key in sorted(_JSON_KEYS):
        if getattr(cfg, key, None) != getattr(app.cfg, key, None):
            bad.append(f"config {key}: saved {getattr(cfg, key, None)!r}, running {getattr(app.cfg, key, None)!r}")
    if (app.cfg.data_dir / "theme.json").is_file():
        handheld = getattr(app, "_handheld", lambda: False)()       # read as the app reads it (the handheld's real shelf starts Off;
        saved = Theme.load(app.cfg.data_dir / "theme.json", handheld=handheld)   # 2026-12-18: Display & Sound now comes before Look)
        for f in fields(app.theme):
            if f.name == "path":
                continue
            a, b = getattr(saved, f.name), getattr(app.theme, f.name)
            if a != b:
                bad.append(f"theme {f.name}: saved {a!r}, running {b!r}")
    return bad


def test_setting(app, page, item, result: Result) -> None:
    name = row_name(page, item)
    problems, warned = [], []
    try:
        original = item.get() if item.get else None
    except Exception as exc:  # noqa: BLE001 - a report must keep going
        result.add("FAIL", name, f"can't read it: {type(exc).__name__}: {exc}")
        return
    tried = values_for(item)
    for value in tried + ([original] if original is not None and original not in tried else []):
        with Watch() as w:
            try:
                item.change(value)
                got = item.get() if item.get else value
                if got != value:
                    near = (item.kind == "slider" and isinstance(got, (int, float))
                            and abs(got - value) < max(1, item.step))   # stored as a colour: rounding
                    (warned if near else problems).append(f"{value!r}: reads back {got!r}")
                draw_screens(app, page)
                problems += [f"{value!r}: {d}" for d in saved_matches(app)]
            except Exception as exc:  # noqa: BLE001
                problems.append(f"{value!r}: {type(exc).__name__}: {exc}")
                log.debug("self-test step failed", exc_info=True)
        problems += [f"{value!r}: missing file {m}" for m in w.missing]
        warned += [f"{value!r}: {m}" for m in w.warnings]
    try:                                   # back to how it was (in the copy) for the next setting
        if original is not None:
            item.change(original)
    except Exception as exc:  # noqa: BLE001
        problems.append(f"restoring {original!r}: {type(exc).__name__}: {exc}")
    if problems:
        result.add("FAIL", name, "; ".join(problems[:6]) + (f" (+{len(problems) - 6} more)" if len(problems) > 6 else ""))
    elif warned:
        result.add("WARN", name, f"{len(tried)} values OK; " + "; ".join(warned[:3]))
    else:
        result.add("PASS", name, f"{len(tried)} values")


def same(item, got, value) -> str:
    """"" = what was set is read back, "near" = a colour's rounding, else "bad"."""
    if got == value:
        return ""
    return "near" if item.kind == "slider" and isinstance(got, (int, float)) and abs(got - value) < max(1, item.step) else "bad"


def test_lightly(app, page, result: Result, full: str) -> None:
    """A system's colour page: every row set once and read back, all of them drawn and looked up in the saved file once, then put back."""
    done = []
    with Watch() as w:
        for item in page.items:
            if not settable(page, item):
                continue
            problems, warned, original = [], [], None
            try:
                original = item.get()
                value = light_value(item, original)
                item.change(value)
                got = item.get()
                how = same(item, got, value)
                (warned if how == "near" else problems if how else []).append(f"{value!r}: reads back {got!r}")
            except Exception as exc:  # noqa: BLE001 - a report must keep going
                problems.append(f"{type(exc).__name__}: {exc}")
            done.append((item, original, problems, warned))
        page_problems = []
        try:
            draw_screens(app, page)
            page_problems = list(saved_matches(app))
        except Exception as exc:  # noqa: BLE001
            page_problems.append(f"{type(exc).__name__}: {exc}")
        for item, original, problems, _ in reversed(done):       # Colour last: "as drawn" takes the sliders' colour away again
            try:
                if original is not None:
                    item.change(original)
            except Exception as exc:  # noqa: BLE001
                problems.append(f"restoring {original!r}: {type(exc).__name__}: {exc}")
    page_problems += [f"missing file {m}" for m in w.missing]
    for n, (item, _, problems, warned) in enumerate(done):
        problems += page_problems if n == 0 else []
        warned += w.warnings if n == 0 else []
        name = row_name(page, item)
        if problems:
            result.add("FAIL", name, "; ".join(problems[:6]))
        elif warned:
            result.add("WARN", name, "; ".join(warned[:3]))
        else:
            result.add("PASS", name, f"1 value (all of them at {full})")


def read_setting(page, item, result: Result) -> None:
    """Settings the self-test never changes: they must read without an error."""
    name = row_name(page, item)
    try:
        value = item.get()
        if item.kind == "choice" and item.options and value not in [k for k, _ in item.options] and value not in ("", None):
            result.add("WARN", name, "read only; its value isn't one of the menu's choices" if item.secret
                       else f"read only; value {value!r} isn't one of the menu's choices")
        else:
            result.add("PASS", name, "read only")
    except Exception as exc:  # noqa: BLE001
        result.add("FAIL", name, f"read only; can't read it: {type(exc).__name__}: {exc}")


def walk(app, page, result: Result, seen: set, depth: int = 0) -> None:
    kind = colour_kind(page)
    if kind is not None:
        name = page.parent.title if page.title in SAME_TITLES else page.title
        if kind in result.full:
            result.check_stop()
            test_lightly(app, page, result, result.full[kind])
            return
        result.full[kind] = name
    for item in list(page.items):
        result.check_stop()
        if item.kind == "submenu" and app.shelves and getattr(app, "game", None) is None:
            # a setting tried before (Theme > Preset ...) may have gone back to the Systems page: a game selected again, so the
            # per-game pages are there too (Theme > Cart & console colours > This game's cart, since This game lost its Cart colour row)
            app.mode = "home"
            app.enter_shelf(0)
        if item.kind == "submenu":
            from .menus import NO_WALK, WALK_DEPTH, page_path
            key = page_path(page) + (item.label,)    # the whole path: "Nintendo" is under two pages
            if key in seen or depth >= WALK_DEPTH or item.label in NO_WALK:
                continue
            seen.add(key)
            try:
                sub = item.action()
            except Exception as exc:  # noqa: BLE001
                result.add("FAIL", f"{page.title} > {item.label}", f"page doesn't open: {type(exc).__name__}: {exc}")
                continue
            if sub is not None:
                sub.parent = page
                walk(app, sub, result, seen, depth + 1)
        elif settable(page, item):
            test_setting(app, page, item, result)
        elif item.get is not None and item.kind in ("choice", "toggle", "slider", "text", "info"):
            read_setting(page, item, result)


# -- the whole run ----------------------------------------------------------------------------------

OFFSCREEN_DRIVERS = ("dummy", "offscreen")   # SDL drivers that never show anything


def pick_driver():
    """An SDL video driver that draws nowhere, or None. 2026-11-22: the RG SP's SDL has no "dummy" driver
    ("dummy not available"), and the self-test must never open the real screen (CartShelf holds it while
    the self-test runs); with none, the self-test draws into plain Surfaces only (no display at all)."""
    import pygame
    for name in OFFSCREEN_DRIVERS:
        os.environ["SDL_VIDEODRIVER"] = name
        try:
            pygame.display.init()
        except pygame.error as exc:
            log.info("video driver %s: %s", name, exc)
            continue
        pygame.display.quit()
        return name
    os.environ["SDL_VIDEODRIVER"] = OFFSCREEN_DRIVERS[0]   # nothing below opens a display any more
    return None


def _surfaces_only():
    """Run App with no display: pygame.display.init does nothing and the "screen" is a plain Surface.
    Returns the undo function (always called)."""
    import pygame
    from .app import App
    real_init, real_open = pygame.display.init, App._open_display

    def open_offscreen(self):
        self.window = self.canvas = pygame.Surface((self.cfg.width, self.cfg.height))

    pygame.display.init = lambda: None
    App._open_display = open_offscreen

    def undo():
        pygame.display.init = real_init
        App._open_display = real_open
    return undo


CLOSED = "CARTSHELF_SELFTEST_CLOSED"     # "1": nothing of this PC beyond the folders it is given (our build checks; manager, 2026-11-25)


def closed_off() -> list:
    """For a self-test of a build on a developer's PC: no store's games (Steam, Epic, Minecraft), no ROM folder looked for, no ES-DE, no emulator
    search, no launcher icons, no registry. Returns what puts it back. The owner's own self-test (from the menu or --selftest) stays real."""
    if os.environ.get(CLOSED) != "1":
        return []
    from . import pc, rom_setup
    from .pc import emulators, epic_covers, steam_trailers
    done = []
    for name in ("CARTSHELF_FIND_EMULATORS", epic_covers.NET_ENV):     # (the search for emulators, Epic's covers: their own switches)
        if name in os.environ:
            done.append((os.environ, name, os.environ.pop(name)))

    def put(owner, name, value):
        done.append((owner, name, getattr(owner, name)))
        setattr(owner, name, value)
    for owner, name, value in ((pc, "sources", lambda: []), (pc, "installed_launchers", lambda: set()), (pc, "esde_install", lambda: None),
                               (rom_setup, "candidates", lambda: []), (emulators, "_registry", lambda *a: None),
                               (emulators, "DEFAULT_FIND", {k: [] for k in emulators.DEFAULT_FIND}), (steam_trailers, "ENABLED", [False])):
        put(owner, name, value)
    from .pc import icons
    put(icons, "refresh", lambda *a, **k: None)
    put(steam_trailers, "configure", lambda cfg: None)
    put(epic_covers, "configure", lambda cfg: None)
    pc._TABLES.clear()
    return done


def run(data: Path, roms: Path | None = None, profile: str | None = None, out=None) -> int:
    """Run the self-test for the data folder `data`; writes <data>/selftest.txt. Exit code."""
    os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
    shut = closed_off() if (profile or "") in ("", "pc") else []
    data = Path(data)
    result = Result()
    started = time.time()
    before = backup(data)
    tmp = None
    code = 2
    undo = None
    try:
        import pygame
        driver = pick_driver()                       # off-screen: never touches the real screen
        if driver is None:
            undo = _surfaces_only()
        from .app import App
        from .config import load_config
        from .device import Device, device_conf
        tmp = sandbox(data)
        cfg = load_config(str(roms) if roms else None, str(tmp), dry_run=True, profile=profile)
        cfg.dry_run = True                           # never start a game
        app = App(cfg, headless=True)
        conf_copy = tmp / "batocera.conf"            # Knulli's settings: a copy, only read
        try:
            src = device_conf() if app.device.live else data / "batocera.conf"
            if Path(src).is_file():
                shutil.copy2(src, conf_copy)
        except (OSError, AttributeError):
            pass
        app.device = Device(tmp, live=False)
        from . import remote_cmd
        app.remote_dir = None                        # never take the remote launch / command files
        app.remote_cmd = remote_cmd.Channel(None)
        result.add("PASS", "start", f"profile {cfg.profile}, {sum(len(g) for g in app.library.values())} games, "
                                    f"{len(app.shelves)} shelves, drawn off-screen with "
                                    f"{('the ' + driver + ' video driver') if driver else 'no display (plain surfaces)'}")
        if app.shelves:
            app.mode = "home"
            app.enter_shelf(0)                       # a game selected: the per-game pages are there too
        from . import menus
        result.watch(os.environ.get(STOP_FILE), os.environ.get(COUNT_FILE))
        try:
            walk(app, menus.main_menu(app), result, set())
            code = 1 if result.counts()["FAIL"] else 0
        except Stopped:
            result.add("WARN", "stopped", "before the end: B was pressed")
            code = STOPPED
        pygame.quit()
    except Exception as exc:  # noqa: BLE001
        result.add("FAIL", "self-test could not finish", f"{type(exc).__name__}: {exc}")
        traceback.print_exc()
        code = 2
    finally:
        if undo is not None:
            undo()
        for owner, name, value in reversed(shut):
            if owner is os.environ:
                os.environ[name] = value
            else:
                setattr(owner, name, value)
        put_back = restore_if_changed(data, before)
        if put_back:
            result.add("FAIL", "your settings files changed during the test (put back from the backup)",
                       ", ".join(put_back))
            code = max(code, 1)
        else:
            result.add("PASS", "your settings files", "unchanged")
        if tmp is not None:
            shutil.rmtree(tmp, ignore_errors=True)
        write_report(data, result, time.time() - started)
    return code


def write_report(data: Path, result: Result, seconds: float) -> Path:
    path = data / REPORT
    lines = [f"CartShelf settings self-test, {time.strftime('%Y-%m-%d %H:%M:%S')}, {seconds:.0f} s", ""]
    order = {"FAIL": 0, "WARN": 1, "PASS": 2}
    for status, name, detail in sorted(result.lines, key=lambda r: order[r[0]]):
        lines.append(f"{status:4}  {name}" + (f": {detail}" if detail else ""))
    lines += ["", result.summary()]
    tmp = path.with_suffix(".tmp")
    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    from . import safe_fs
    safe_fs.replace(tmp, path)   # retried: Windows may hold the file a moment
    print(result.summary(), flush=True)
    return path


def read_report(data: Path):
    """(summary line, [failure lines]) from the last report, or (None, []) if there is none."""
    try:
        text = (Path(data) / REPORT).read_text(encoding="utf-8").splitlines()
    except OSError:
        return None, []
    summary = next((ln for ln in reversed(text) if ln.startswith("SELFTEST:")), None)
    return summary, [ln for ln in text if ln.startswith(("FAIL", "WARN"))]


def command(cfg) -> list:
    """How the running CartShelf starts the self-test as its own process (the PC exe: itself)."""
    if getattr(sys, "frozen", False):
        base = [sys.executable]
    else:
        from .config import PROJECT_ROOT
        base = [sys.executable, str(PROJECT_ROOT / "main.py")]
    return base + ["--selftest", "--data", str(cfg.data_dir), "--roms", str(cfg.roms_dir)]


if __name__ == "__main__":
    sys.exit(run(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(".")))
