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
"""
from __future__ import annotations

import hashlib
import logging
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
    body = ("If CartShelf can't start on your handheld, it shows one of these screens for a few seconds and EmulationStation starts\n"
            "instead. Your games and saves are fine.\n\n" + text("update") + "\n" + text("knulli"))
    return body.replace("\n", "\r\n")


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
    rgb = pygame.image.tobytes(surface, "RGB")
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


# What the screens are made from besides the words: this file, and main.py (tools/install_to_sp.py re-dates it at every install, so a
# new app always draws them again once). Tests change it.
SOURCES = (Path(__file__), Path(__file__).resolve().parent.parent / "main.py")
STAMP = "fail-screens.stamp"


def stamp(geo, places) -> str:
    """One line naming everything the screens and READMEs were made from: the version, the screen, the words, the places, SOURCES' times."""
    from . import __version__
    parts = [__version__, repr(geo), readme(), FOOT, *(str(p) for p in places)]
    for f in SOURCES:
        try:
            st = Path(f).stat()
            parts.append(f"{st.st_mtime_ns}:{st.st_size}")
        except OSError:
            parts.append("-")
    return hashlib.sha256("\0".join(parts).encode("utf-8")).hexdigest()


def _made(data: Path, geo, places) -> bool:
    """Both screens there at the screen's size, and the README in each place."""
    try:
        if geo is not None:
            w, _h, vh = geo
            for kind in PAGES:
                p = data / f"fail-{kind}.bgrx"
                if not p.is_file() or p.stat().st_size != w * vh * 4:
                    return False
        return all((p / README).is_file() for p in places)
    except OSError:
        return False


def prepare(data_dir, roms_dir=None, geometry=None) -> list:
    """Both screens and the README, made now while CartShelf is healthy. Returns the names written.
    Only when something they're made from changed (owner 2026-12-03, SP perf.log: drawing, converting, reading back and hashing both
    2.7 MB screens took one 0.55-0.9 s frame of every start, and wrote nothing): the stamp says what they were made from."""
    data = Path(data_dir)
    geo = geometry if geometry is not None else fb_geometry()
    places = [data]
    if roms_dir is not None and (Path(roms_dir) / "ports" / "cartshelf").is_dir():
        places.append(Path(roms_dir) / "ports" / "cartshelf")
    want = stamp(geo, places)
    try:
        if (data / STAMP).read_text(encoding="utf-8").strip() == want and _made(data, geo, places):
            return []
    except OSError:
        pass
    written = []
    if geo is not None:
        w, h, vh = geo
        for kind in PAGES:
            if _write(data / f"fail-{kind}.bgrx", raw(draw(kind, (w, h)), vh // h)):
                written.append(f"fail-{kind}.bgrx")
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
