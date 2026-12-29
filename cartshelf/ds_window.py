"""DS games on a Knulli handheld that was on for long: a black screen, then the game ended by itself after about 20 seconds.

DraStic's own SDL library shows its picture through three buffers of about 1.5 MB, each in one piece, from the graphics chip's 64 MB pool.
Other programs' memory lies in that pool too, and after some hours no piece that large is left (SP 4, 2026-12-29, up for 16 hours: 46 MB
free, the largest piece 512 KB). SDL then gives up its window, DraStic doesn't notice, nothing is shown, and every picture it makes stays
in memory, 30 MB a second, until the kernel ends the game. A restart of the handheld cured it, nothing else did.

That library can also draw straight into the screen's own window, which needs no such piece: SDL_BLITTER_DISABLED=1, which it only looks at
when SDL_ROTATION isn't 0; without the blitter nothing is turned (Knulli's sdl2_drastic patches 0002 and 0010). So right before a DS game
the same pieces are asked for and given back at once. All there: the game starts as always. Refused: it gets those two values.
"""
from __future__ import annotations

import logging
import os
import re
import struct

log = logging.getLogger(__name__)

VALUES = ("SDL_ROTATION=1", "SDL_BLITTER_DISABLED=1")
LIBRARY = "/userdata/system/configs/advanced_drastic/libs/libSDL2-2.0.so.0"
PIECE, PIECES = 1536000, 6              # three are needed; three more, because others go on taking memory while the emulator starts


def is_ds(cmd) -> bool:
    """emulatorlauncher asked for a DS game (a port's script on the DS shelf goes to "ports")."""
    args = [str(a) for a in cmd]
    return bool(args) and os.path.basename(args[0]) == "emulatorlauncher" and "-system" in args[:-1] and args[args.index("-system") + 1] == "nds"


def other_emulator(rom: str, conf=None) -> bool:
    """Did the player choose another emulator than DraStic, for DS games or for this one? (The game's own line wins.)"""
    from .device import device_conf
    chosen, text = {}, ""
    try:
        with open(conf or device_conf(), encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError:
        pass
    for m in re.finditer(r'^[ \t]*nds(\["(.*)"\])?\.emulator[ \t]*=[ \t]*(\S+)', text, re.M):
        if m.group(2) in (None, os.path.basename(rom)):
            chosen[m.group(2) is not None] = m.group(3).lower()
    name = chosen.get(True) or chosen.get(False) or "auto"
    return name != "auto" and "drastic" not in name


def knows(library: str = LIBRARY) -> bool:
    try:
        with open(library, "rb") as f:
            raw = f.read()
    except OSError:
        return False
    return b"SDL_BLITTER_DISABLED" in raw and b"SDL_ROTATION" in raw


def room(ion=None, size: int = PIECE, pieces: int = PIECES) -> bool:
    """Can the pool give that many large pieces right now? All are given back. (An SP that can't be asked: yes, nothing is changed.)"""
    from .ingame import layer
    fd = None
    if ion is None:
        import ctypes
        try:
            fd = os.open("/dev/ion", os.O_RDWR | os.O_CLOEXEC)
        except OSError:
            return True
        libc = ctypes.CDLL(None, use_errno=True)
        libc.ioctl.argtypes, libc.ioctl.restype = (ctypes.c_int, ctypes.c_ulong, ctypes.c_void_p), ctypes.c_int

        def ion(cmd, buf):
            return libc.ioctl(fd, cmd, ctypes.addressof((ctypes.c_char * len(buf)).from_buffer(buf)))
    got = []
    try:
        for _ in range(pieces):
            a = bytearray(32)
            struct.pack_into("<QQII", a, 0, size, 4096, 1 << layer.CMA_ID, 0)
            if ion(layer.ION_ALLOC, a) < 0:
                return False
            got.append(struct.unpack_from("<i", a, 24)[0])
        return True
    finally:
        for handle in got:
            ion(layer.ION_FREE, bytearray(struct.pack("<i", handle)))
        if fd is not None:
            os.close(fd)


def wrap(cmd, rom, environ=None, ask=room, known=knows, other=other_emulator):
    """`cmd`, with the two values in front when it is a DS game that couldn't show its picture. Never raises."""
    try:
        env = os.environ if environ is None else environ
        if not is_ds(cmd) or any(v.split("=")[0] in env for v in VALUES) or not known() or other(str(rom)):
            return cmd
        if ask():
            return cmd
        log.info("DS game: no large piece of graphics memory left, DraStic draws straight into the screen's window")
        out = type(cmd)(["env", *VALUES] + [str(a) for a in cmd])
        for attr in ("cwd", "found"):
            if hasattr(cmd, attr):
                setattr(out, attr, getattr(cmd, attr))
        return out
    except Exception:  # noqa: BLE001 - never stops a game
        log.exception("DS game: started as always")
        return cmd
