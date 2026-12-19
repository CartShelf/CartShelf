"""The screen shown when CartShelf can't start at all, before EmulationStation takes over (owner, 2026-12-01: "when it fails to run can
it tell the user they need to manually update cartshelf by taking the SD card?").

It has to work when Python or pygame is what broke, so nothing here runs then: a healthy CartShelf draws the two screens ahead of time
as raw framebuffer files, and device/knulli/custom.sh copies one to /dev/fb0 (cat, no Python) and waits 12 s before EmulationStation:
  <data>/fail-update.bgrx   CartShelf ended with an error before its start-up screen (after an update: the new version and then
                            the one before it)
  <data>/fail-knulli.bgrx   python3 or pygame is missing or broken (a Knulli update changed them)
Raw BGRX, the framebuffer's whole virtual size (on the RG SP 720x960: the picture on both 720x480 pages, so whichever page is on screen
shows it), the size custom.sh checks before writing it. Written again only when the words or the screen size change.
The same words, as plain text for a PC: README-if-cartshelf-fails.txt in the settings folder and beside the PortMaster copy.

Recovery screens (owner 2026-12-15: "if it falls out of CartShelf, it'll just reboot CartShelf instead of going back to EmulationStation";
his pick on the card: a recovery screen). custom.sh shows one when CartShelf keeps failing, then reads the buttons itself (raw
/dev/input, no pygame): any button starts CartShelf again, a button held 3 s starts EmulationStation this time only, nothing for
RECOVER_WAIT_S starts CartShelf again. The power button powers off as always (Knulli's own).
  <data>/fail-recover.bgrx   CartShelf closed with an error again and again after its start-up screen
  <data>/fail-badstart.bgrx  CartShelf ends with an error before its start-up screen (after an update: the one before it too)
Files with new names, so a custom.sh never shows the old "update" page's words ("EmulationStation starts in 12 s") over a choice.
"""
from __future__ import annotations

import hashlib
import logging
import os
import threading
from pathlib import Path

from . import one_pixel, safe_fs  # noqa: F401 - one_pixel: the guard round pygame's smoothscale (draw); safe_fs: atomic saves

log = logging.getLogger(__name__)

FB_SYS = Path("/sys/class/graphics/fb0")
WAIT_S = 12
DOWNLOAD = "cartshelf.app/download"
HELP = "cartshelf.app/help"
README = "README-if-cartshelf-fails.txt"

STEPS = ["Put the games SD card in a PC.",
         f"Download the newest cartshelf.zip: {DOWNLOAD}",
         "Copy it into roms/ports/autoinstall on that card.",
         "In the handheld: EmulationStation > Ports > PortMaster once.",
         "CartShelf starts again at the next power-on."]

PAGES = {
    "update": ("CartShelf couldn't start",
               ["CartShelf stopped with an error as it started (after an update, the",
                "version before it was tried too). EmulationStation is starting instead."],
               STEPS),
    "knulli": ("CartShelf can't start on this Knulli",
               ["Knulli was updated and its Python / pygame changed, so CartShelf",
                "can't run yet. EmulationStation is starting instead, so you can play."],
               STEPS[:2] + ["   (a CartShelf made for this Knulli version)"] + STEPS[2:4]),
}
FOOT = f"EmulationStation starts in {WAIT_S} s. Your games and saves are fine."

RECOVER_WAIT_S = 60     # custom.sh CARTSHELF_RECOVER_WAIT: with no press, CartShelf starts again after this
HOLD_S = 3              # custom.sh CARTSHELF_RECOVER_HOLD: a button held this long = EmulationStation
CHOICES = ["Press any button: start CartShelf again",
           f"Hold any button for {HOLD_S} seconds: EmulationStation, this time only",
           "Power button: power off"]
RECOVER = {   # kind: (title, lines, steps "To fix it", or none)
    "recover": ("CartShelf keeps closing",
                ["CartShelf closed with an error several times in a row.",
                 "Your games and saves are fine."],
                []),
    "badstart": ("CartShelf couldn't start",
                 ["CartShelf stopped with an error as it started (after an update, the",
                  "version before it was tried too). Your games and saves are fine."],
                 ["Put the games SD card in a PC and copy the newest cartshelf.zip",
                  f"   ({DOWNLOAD}) into roms/ports/autoinstall.",
                  "Hold a button here for EmulationStation, then Ports > PortMaster."]),
}
RECOVER_FOOT = f"With no button pressed, CartShelf starts again in {RECOVER_WAIT_S} s."


def fb_geometry(sys_dir: Path = FB_SYS):
    """(width, height, virtual height) of the framebuffer, 32 bits a pixel; None when there is no fb0 or it isn't 32-bit."""
    try:
        w, h = (int(v) for v in (sys_dir / "virtual_size").read_text().strip().split(","))
        bpp = int((sys_dir / "bits_per_pixel").read_text().strip())
    except (OSError, ValueError):
        return None
    try:   # "U:720x480p-60": the visible page
        ww, hh = (int(v) for v in (sys_dir / "modes").read_text().split()[0].split(":")[-1].split("p")[0].split("x"))
    except (OSError, ValueError, IndexError):
        ww, hh = w, (h // 2 if h >= 2 * w * 9 // 16 and h % 2 == 0 else h)   # no mode list: two pages when it is that tall (SP: 720x960)
    if bpp != 32 or ww != w or hh <= 0 or h % hh:
        return None
    return w, hh, h


def text(kind: str) -> str:
    title, lines, steps = PAGES[kind]
    out = [title, "", *lines, "", "To fix it:"]
    n = 0
    for s in steps:
        if s.startswith(" "):
            out.append("     " + s.strip())
        else:
            n += 1
            out.append(f"{n}. {s}")
    return "\n".join(out + ["", f"Help: {HELP}"]) + "\n"


def readme() -> str:
    """The plain-text copy, for reading on a PC (CRLF)."""
    body = ("If CartShelf can't start on your handheld, it shows one of these screens. Your games and saves are fine.\n\n"
            + recover_text("recover") + "\n" + recover_text("badstart") + "\n" + text("knulli"))
    return body.replace("\n", "\r\n")


def recover_text(kind: str) -> str:
    title, lines, steps = RECOVER[kind]
    out = [title, "", *lines, ""]
    if steps:
        out += ["To fix it:", *steps, ""]
    return "\n".join(out + CHOICES + [RECOVER_FOOT, "", f"Help: {HELP}"]) + "\n"


def draw_recover(kind: str, size=(720, 480)):
    """A recovery screen (custom.sh reads the buttons) as a pygame Surface."""
    import pygame
    from . import art, logo
    W, H = size
    bg, cream, amber, grey = (24, 24, 30), (240, 236, 226), (240, 186, 80), (170, 166, 158)
    k = H / 480
    s = pygame.Surface((W, H))
    s.fill(bg)
    title, lines, steps = RECOVER[kind]
    x, y = int(40 * k), int(34 * k)
    mark = logo.draw(1.0)
    lh = int(44 * k)
    mark = pygame.transform.smoothscale(mark, (max(1, int(mark.get_width() * lh / mark.get_height())), lh))
    s.blit(mark, (x, y))
    s.blit(art.font(int(30 * k)).render(title, True, amber), (x + mark.get_width() + int(16 * k), y + int(6 * k)))
    y += int(74 * k)
    for ln in lines:
        s.blit(art.font(int(19 * k)).render(ln, True, cream), (x, y))
        y += int(28 * k)
    if steps:
        y += int(10 * k)
        s.blit(art.font(int(19 * k)).render("To fix it:", True, amber), (x, y))
        y += int(28 * k)
        for ln in steps:
            s.blit(art.font(int(17 * k)).render(ln, True, cream), (x + int(12 * k), y))
            y += int(25 * k)
    y += int(18 * k)
    for ln in CHOICES:
        key, _, what = ln.partition(": ")
        f = art.font(int(20 * k))
        kw = f.render(key, True, amber)
        s.blit(kw, (x, y))
        s.blit(f.render(what, True, cream), (x + kw.get_width() + int(12 * k), y))
        y += int(32 * k)
    s.blit(art.font(int(16 * k)).render(f"Help: {HELP}", True, grey), (x, H - int(66 * k)))
    s.blit(art.font(int(16 * k)).render(RECOVER_FOOT, True, grey), (x, H - int(40 * k)))
    return s


def surfaces(size):
    """Every screen custom.sh may show: {file name: Surface}."""
    out = {f"fail-{kind}.bgrx": draw(kind, size) for kind in PAGES}
    out.update({f"fail-{kind}.bgrx": draw_recover(kind, size) for kind in RECOVER})
    return out


def draw(kind: str, size=(720, 480)):
    """The screen as a pygame Surface (the app's own fonts and logo)."""
    import pygame
    from . import art, logo
    W, H = size
    bg, cream, amber, grey = (24, 24, 30), (240, 236, 226), (240, 186, 80), (170, 166, 158)
    k = H / 480
    s = pygame.Surface((W, H))
    s.fill(bg)
    title, lines, steps = PAGES[kind]
    x, y = int(40 * k), int(34 * k)
    mark = logo.draw(1.0)
    lh = int(44 * k)
    mark = pygame.transform.smoothscale(mark, (max(1, int(mark.get_width() * lh / mark.get_height())), lh))
    s.blit(mark, (x, y))
    s.blit(art.font(int(30 * k)).render(title, True, amber), (x + mark.get_width() + int(16 * k), y + int(6 * k)))
    y += int(74 * k)
    for ln in lines:
        s.blit(art.font(int(19 * k)).render(ln, True, cream), (x, y))
        y += int(28 * k)
    y += int(14 * k)
    s.blit(art.font(int(19 * k)).render("To fix it:", True, amber), (x, y))
    y += int(30 * k)
    n = 0
    for ln in steps:
        if ln.startswith(" "):
            words = "     " + ln.strip()
        else:
            n += 1
            words = f"{n}.  {ln}"
        s.blit(art.font(int(18 * k)).render(words, True, cream), (x + int(12 * k), y))
        y += int(27 * k)
    s.blit(art.font(int(16 * k)).render(f"Help: {HELP}", True, grey), (x, H - int(66 * k)))
    s.blit(art.font(int(16 * k)).render(FOOT, True, grey), (x, H - int(40 * k)))
    return s


def raw(surface, pages: int) -> bytes:
    """BGRX bytes of the surface, repeated for each page of the framebuffer."""
    import pygame
    return bgrx(pygame.image.tobytes(surface, "RGB"), pages)


def bgrx(rgb: bytes, pages: int) -> bytes:
    """RGB bytes as BGRX, repeated for each page: no pygame, so the writer thread can do it."""
    out = bytearray(len(rgb) // 3 * 4)
    out[0::4], out[1::4], out[2::4] = rgb[2::3], rgb[1::3], rgb[0::3]
    out[3::4] = b"\xff" * (len(rgb) // 3)
    return bytes(out) * pages


def _write(path: Path, data: bytes) -> bool:
    """Write when different; tmp + replace, so custom.sh never reads a half-written file."""
    try:
        if path.is_file() and path.stat().st_size == len(data) and \
                hashlib.sha256(path.read_bytes()).digest() == hashlib.sha256(data).digest():
            return False
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_bytes(data)
        safe_fs.replace(tmp, path)
        return True
    except OSError as exc:
        log.warning("%s not written: %s", path.name, exc)
        return False


# What the screens are drawn from besides the words, by CONTENT (owner 2026-12-19, SP 4 perf.log: a 1348 ms frame on the Systems
# page after an install. main.py's time used to be here, and tools/install_to_sp.py re-dates main.py at every install, so every
# install drew, read back, hashed and wrote all four 2.7 MB screens on the main thread). A new version is in the stamp anyway
# (__version__). Tests change it.
SOURCES = (Path(__file__), Path(__file__).parent / "logo.py")   # (no resolve() at import: it was in a start-up frame, SP 4 12-19)
STAMP = "fail-screens.stamp"


def stamp(geo, places) -> str:
    """One line naming everything the screens and READMEs were made from: the version, the screen, the words, the places, what
    SOURCES hold, the font file's size."""
    from . import __version__
    parts = [__version__, repr(geo), readme(), FOOT, RECOVER_FOOT, *(str(p) for p in places)]
    for f in SOURCES:
        try:
            parts.append(hashlib.sha256(Path(f).read_bytes()).hexdigest())
        except OSError:
            parts.append("-")
    try:
        from . import art
        parts.append(str(art._FONT_FILE.stat().st_size))
    except (OSError, ImportError, AttributeError):
        parts.append("-")
    return hashlib.sha256("\0".join(parts).encode("utf-8")).hexdigest()


def _made(data: Path, geo, places) -> bool:
    """Every screen there at the screen's size, and the README in each place."""
    try:
        if geo is not None:
            w, _h, vh = geo
            for name in (*(f"fail-{k}.bgrx" for k in PAGES), *(f"fail-{k}.bgrx" for k in RECOVER)):
                p = data / name
                if not p.is_file() or p.stat().st_size != w * vh * 4:
                    return False
        return all((p / README).is_file() for p in places)
    except OSError:
        return False


def _plan(data_dir, roms_dir=None, geometry=None):
    """(data, geo, places, stamp) when the screens need making, None when the stamp says they are made (one small read)."""
    data = Path(data_dir)
    geo = geometry if geometry is not None else fb_geometry()
    places = [data]
    if roms_dir is not None and (Path(roms_dir) / "ports" / "cartshelf").is_dir():
        places.append(Path(roms_dir) / "ports" / "cartshelf")
    want = stamp(geo, places)
    try:
        if (data / STAMP).read_text(encoding="utf-8").strip() == want and _made(data, geo, places):
            return None
    except OSError:
        pass
    return data, geo, places, want


def _drawers(geo):
    """[(file name, draw())] for every screen at the framebuffer's size (none without a usable framebuffer)."""
    if geo is None:
        return []
    w, h, _vh = geo
    return ([(f"fail-{k}.bgrx", (lambda k=k: draw(k, (w, h)))) for k in PAGES]
            + [(f"fail-{k}.bgrx", (lambda k=k: draw_recover(k, (w, h)))) for k in RECOVER])


def _finish(data: Path, geo, places, want, rgbs) -> list:
    """Converts, compares and writes (no pygame: the writer thread runs this); the stamp once everything is there."""
    written = []
    if geo is not None:
        _w, h, vh = geo
        for name, rgb in rgbs:
            if _write(data / name, bgrx(rgb, vh // h)):
                written.append(name)
    for place in places:
        if _write(place / README, readme().encode("utf-8")):
            written.append(str(place / README))
    if written:
        log.info("fail screens ready: %s", ", ".join(Path(n).name for n in written))
    if _made(data, geo, places):             # (a screen that couldn't be written is tried again next start)
        try:
            (data / STAMP).write_text(want + "\n", encoding="utf-8")
        except OSError as exc:
            log.warning("%s not written: %s", STAMP, exc)
    return written


def prepare(data_dir, roms_dir=None, geometry=None) -> list:
    """Every screen and the README, made now while CartShelf is healthy, all at once (tests, tools). Returns the names written.
    Only when something they're made from changed (owner 2026-12-03, SP perf.log: drawing, converting, reading back and hashing both
    2.7 MB screens took one 0.55-0.9 s frame of every start, and wrote nothing): the stamp says what they were made from.
    The app itself uses start(): one screen drawn a frame, the rest on a thread."""
    plan = _plan(data_dir, roms_dir, geometry)
    if plan is None:
        return []
    import pygame
    data, geo, places, want = plan
    rgbs = [(name, pygame.image.tobytes(make(), "RGB")) for name, make in _drawers(geo)]
    return _finish(data, geo, places, want, rgbs)


_current: list = []   # [the last Job]: one at a time (a second start while one still looks or writes: that start leaves it be)


def _low_priority() -> None:
    try:
        os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), 19)   # (Linux: this thread only)
    except (AttributeError, OSError):
        pass


class Job:
    """The app's way (owner 2026-12-19, SP 4: one 1348 ms frame after an install, then a 426 ms one in the stamp alone):
    1. a low-priority thread works out whether anything changed (the stamp: file reads, sysfs, stats);
    2. when something did, step() on the main thread draws ONE screen a frame (pygame and its fonts stay on the main thread);
    3. then a low-priority thread converts, reads back, hashes and writes them (the slow part: SD card), then the stamp.
    The usual start: step() only looks at a finished thread until it says nothing changed."""

    def __init__(self, data_dir, roms_dir=None, geometry=None):
        self.plan = None
        self.done = False
        self._todo, self._rgbs = [], []
        self.thread = None                        # the writer
        self._args = (data_dir, roms_dir, geometry)
        self.planner = threading.Thread(target=self._find, name="fail-screens-look", daemon=True)
        self.planner.start()

    def _find(self) -> None:
        _low_priority()
        try:
            self.plan = _plan(*self._args)
        except Exception as exc:  # noqa: BLE001 - a thread's error must not end the app
            log.warning("fail screens not made: %s", exc)

    def step(self) -> bool:
        """At most one screen drawn; True once the job needs no more frames (nothing to do, handed to the writer, or it failed)."""
        if self.done:
            return True
        if self.planner.is_alive():
            return False
        self.done = True                          # (until a screen is left to draw, below)
        try:
            if self.plan is None:
                return True
            if self._rgbs == [] and not self._todo:
                self._todo = _drawers(self.plan[1])
            if self._todo:
                import pygame
                name, make = self._todo.pop(0)
                self._rgbs.append((name, pygame.image.tobytes(make(), "RGB")))
                if self._todo:
                    self.done = False
                    return False
            writer = threading.Thread(target=self._run, name="fail-screens", daemon=True)
            writer.start()
            self.thread = writer
        except Exception as exc:  # noqa: BLE001 - never in the way of the app
            log.warning("fail screens not made: %s", exc)
            self._todo, self._rgbs = [], []
        return True

    def busy(self) -> bool:
        """Its look or its writer still runs (a job the app dropped, or one that is drawing, is not)."""
        return self.planner.is_alive() or (self.thread is not None and self.thread.is_alive())

    def _run(self) -> None:
        try:
            _low_priority()
            _finish(*self.plan, self._rgbs)
        except Exception as exc:  # noqa: BLE001 - a thread's error must not end the app
            log.warning("fail screens not made: %s", exc)
        finally:
            self._rgbs = []

    def wait(self, timeout=10) -> None:
        """Tests: steps and waits until it is all done."""
        while not self.step():
            self.planner.join(timeout)
        if self.thread is not None:
            self.thread.join(timeout)


def busy() -> bool:
    return bool(_current) and _current[0].busy()


def start(data_dir, roms_dir=None, geometry=None):
    """A Job (the app calls job.step() once a frame until it says True); None while another job still looks or writes."""
    if busy():
        return None
    _current[:] = [Job(data_dir, roms_dir, geometry)]
    return _current[0]
