"""The framebuffer put back to the panel's own layout before CartShelf opens the screen (SP 4, 2026-12-19).

A force-closed Silksong (Unity) left fb0 at virtual_size 720,1875 with the picture panned to 0,930. SDL opened its window on
that layout and CartShelf drew to a black screen, also after a CartShelf restart; `fbset` back to 720x960 at pan 0 fixed it
by hand. So, on a Knulli handheld, before every display init (start-up, after a game, after RetroArch's own menu, after the
diagnostics) the layout is checked once and written only when it isn't the panel's:

  visible   the panel's mode (/sys/class/graphics/fb0/modes, "U:720x480p-60"; the RG35XX SP's "U:640x480p-59")
  virtual   as wide as that, PAGES pages tall (Knulli's own boot layout: 720x960 on the RG SP, 640x960 on the RG35XX SP)
  pan       0,0

The pan goes to 0,0 first (FBIOPAN_DISPLAY on the layout as it is), then the size (FBIOPUT_VSCREENINFO), so the kernel never
sees a pan that falls outside a smaller virtual screen. `fbset -g` is the fallback when the ioctl is refused. The colour depth
is left as it is. Nothing is written when the layout already matches (one ioctl read, well under a millisecond).
"""
from __future__ import annotations

import logging
import os
import struct
from pathlib import Path

log = logging.getLogger(__name__)

FB_DEV = "/dev/fb0"
FB_SYS = Path("/sys/class/graphics/fb0")
PAGES = 2                     # Knulli boots fb0 with two pages the size of the panel (the games flip between them)

FBIOGET_VSCREENINFO = 0x4600
FBIOPUT_VSCREENINFO = 0x4601
FBIOPAN_DISPLAY = 0x4606
VAR_SIZE = 160                # struct fb_var_screeninfo: 40 x u32
ACTIVATE = 21                 # its u32 index of `activate` (FB_ACTIVATE_NOW = 0)
FIELDS = ("xres", "yres", "xv", "yv", "xo", "yo")   # u32 0..5: xres, yres, xres_virtual, yres_virtual, xoffset, yoffset


def native(sys_dir: Path = FB_SYS) -> tuple | None:
    """(width, height) of the panel's own mode, or None (no fb0, no modes line)."""
    try:
        text = (Path(sys_dir) / "modes").read_text()
    except OSError:
        return None
    for line in text.split():
        mode = line.split(":")[-1].lower()
        size = mode.split("p")[0].split("i")[0]
        try:
            w, h = (int(v) for v in size.split("x"))
        except ValueError:
            continue
        if 160 <= w <= 8192 and 120 <= h <= 8192:
            return w, h
    return None


def wanted(w: int, h: int, pages: int = PAGES) -> dict:
    return dict(xres=w, yres=h, xv=w, yv=h * pages, xo=0, yo=0)


def layout(var: bytes) -> dict:
    return dict(zip(FIELDS, struct.unpack_from("6I", var)))


def _text(lay: dict) -> str:
    return f"{lay['xres']}x{lay['yres']} virtual {lay['xv']}x{lay['yv']} pan {lay['xo']},{lay['yo']}"


def _with(var: bytes, lay: dict) -> bytes:
    out = bytearray(var)
    struct.pack_into("6I", out, 0, *(lay[k] for k in FIELDS))
    struct.pack_into("I", out, ACTIVATE * 4, 0)
    return bytes(out)


def reset(dev: str = FB_DEV, sys_dir: Path = FB_SYS, ioctl=None, fbset=None, pages: int = PAGES) -> str | None:
    """Put fb0 back to the panel's layout when it isn't; returns a line for the log when something was changed (or tried),
    None when there is nothing to do. Never raises."""
    size = native(sys_dir)
    if size is None or not os.path.exists(dev):
        return None
    want = wanted(*size, pages=pages)
    try:
        if ioctl is None:
            import fcntl
            ioctl = fcntl.ioctl
        fd = os.open(dev, os.O_RDWR)
    except (ImportError, OSError) as exc:
        log.debug("fb layout not checked: %s", exc)
        return None
    try:
        var = bytes(ioctl(fd, FBIOGET_VSCREENINFO, bytes(VAR_SIZE)))
        was = layout(var)
        if was == want:
            return None
        if was["xo"] or was["yo"]:          # the pan first, on the layout as it is
            try:
                var = bytes(ioctl(fd, FBIOPAN_DISPLAY, _with(var, dict(was, xo=0, yo=0))))
            except OSError as exc:
                log.warning("fb pan to 0,0 refused: %s", exc)
        if layout(var) == want:             # the size was right: the pan was all
            how = "pan"
        else:
            try:
                ioctl(fd, FBIOPUT_VSCREENINFO, _with(var, want))
                how = "ioctl"
            except OSError as exc:
                how = _fbset(want, struct.unpack_from("I", var, 24)[0], fbset, exc)
        now = layout(bytes(ioctl(fd, FBIOGET_VSCREENINFO, bytes(VAR_SIZE))))
    except OSError as exc:
        return f"fb layout not read: {exc}"
    finally:
        os.close(fd)
    line = f"fb layout {_text(was)} -> {_text(now)} ({how})"
    if now != want:
        line += f"; wanted {_text(want)}"
    return line


def _fbset(want: dict, bpp: int, fbset, why) -> str:
    import shutil
    import subprocess
    exe = fbset if fbset is not None else shutil.which("fbset")
    if not exe:
        return f"ioctl refused ({why}), no fbset"
    cmd = [exe, "-g", *(str(want[k]) for k in ("xres", "yres", "xv", "yv")), str(bpp)]   # (busybox's too; the pan is 0,0 already)
    try:
        code = subprocess.call(cmd, timeout=5, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as exc:
        return f"ioctl refused ({why}), fbset failed: {exc}"
    return f"ioctl refused ({why}), fbset exit {code}"


def before_display(on_device: bool) -> None:
    """Called right before pygame's display init on a Knulli handheld; a no-op anywhere else."""
    if not on_device or not os.path.exists(FB_DEV):
        return
    line = reset()
    if not line:
        return
    if logging.getLogger().handlers:
        _log(line)
    else:
        HELD.append(line)     # start-up: config.load_config runs before main.py opens the log (SP 4 2026-12-19: line lost)


HELD: list = []               # lines from before the log was opened; main.py logs them with log_held()


def _log(line: str) -> None:
    (log.info if line.endswith("(pan)") else log.warning)(line)   # a game left on its second page: normal enough


def log_held() -> None:
    while HELD:
        _log(HELD.pop(0))
