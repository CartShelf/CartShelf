"""The in-game menu on the display engine's free hardware layer (plan 2026-12-03, step 1; owner: "build the menu on the hardware
layer next"). The SP's display engine (Allwinner disp2, /dev/disp) shows the screen on channel 1 layer 0; channel 0 layer 0 at z 1
is free and sits above it. The menu is one 720x480 BGRA picture in an ION buffer shown there: the game's own frames are never read
or written, and switching the layer off takes the menu away at once.

Proven on the SP with test scripts before any of this was built:
- gate c2 (2026-12-03): a picture on ch 0 lyr 0 from legacy ION, heap "cma" id 4 (the heap query is refused on the SP, so the BSP
  source's id is used), uncached; the screen layer's own fields copied (align 0, color_space 0x104, eotf 2); ARGB_8888 is
  B, G, R, A in memory;
- G1 (2026-12-04): per-pixel alpha (alpha_mode 0) blends over the screen; pre-multiplied colour (pre_multiply 1) and straight
  colour look the same, so the menu uses pre-multiplied, as compositors do. No flicker. ALLOC + SHARE + mmap took 2-3 ms; writing
  the whole picture 1-2 ms. CmaFree came back after the free (run 2 ended 392 kB above its start: other CMA users, not a leak), so
  each opening allocates and each close frees: nothing is held while the menu is closed.

Safety:
- a SET is refused for anything but ch 0 lyr 0, so the screen's own layer is never touched;
- `Layer.open` refuses (LayerError, so the watcher uses fb0 instead) if the screen layer doesn't read back as expected or
  ch 0 lyr 0 is already on (never fight another user of it);
- `close()` is idempotent and never raises: off first, then unmap, close the dma-buf, free;
- the display driver keeps its last few buffers after a close (2 or 3 on both SPs after 20 hours, listed as "orphaned" by ION, held by
  1000000.disp). That is its own cache: closing and freeing here is complete, and the number doesn't grow with the openings;
- `python3 -m cartshelf.ingame.layer --off` switches a layer left by a killed watcher off (cartshelf-loop.sh and CartShelf's start).

No pygame and nothing at import time but the stdlib: ctypes is only loaded by `Kernel()`, at an opening.
"""
from __future__ import annotations

import logging
import os
import struct
import sys

log = logging.getLogger(__name__)

W, H = 720, 480                      # the RG SP's screen; another handheld's comes from its own screen layer (SCREEN)
SCREEN = [None]                      # (w, h) of the screen layer as last read (Layer._check): the RG35XX SP's 640x480 (2026-12-15)
CH, LYR, Z = 0, 0, 1                 # ours: free, above the screen
SCREEN_CH, SCREEN_LYR = 1, 0         # the screen's own layer: never SET
SET2, GET2 = 0x49, 0x4A              # DISP_LAYER_SET_CONFIG2 / GET_CONFIG2
CFG_SIZE, CFG_BUF = 224, 4096        # disp_layer_config2 (the buffer is bigger, as in the gates)
FORMAT_ARGB8888, COLOR_SPACE, EOTF = 0, 0x104, 2
PRE_MULTIPLY = 1                     # G1: the menu's pixels are pre-multiplied (colour x alpha / 255)
OFF = dict(mode=0, zorder=4, alpha_mode=5, alpha_value=6, screen_win=8, fd=32, size=36, align=60, format=72, color_space=76,
           pre_multiply=84, crop=88, eotf=128, enable=208, channel=212, layer_id=216)
assert (CH, LYR) != (SCREEN_CH, SCREEN_LYR)


def _iowr(nr: int, size: int) -> int:
    return (3 << 30) | (size << 16) | (ord("I") << 8) | nr


ION_ALLOC, ION_FREE, ION_SHARE = _iowr(0, 32), _iowr(1, 4), _iowr(4, 8)       # legacy ION (H616 BSP uapi/ion.h)
CMA_ID = 4                           # memory in one piece, from the 64 MB the kernel shares with programs' ordinary pages
SYS_ID = 0                           # ordinary memory in any pieces ("sys_user"), where the screen's own picture is too: only for a display
#                                      engine that sees memory through its IOMMU (iommu())
DISP_SYS = "/sys/class/disp/disp/attr/sys"    # the display driver's own state: "... iommu[1]"
HEAP_FILE = "/tmp/cartshelf-layer-heap"       # tests: "sys" in it = as if no large piece were ever free


class LayerError(OSError):
    """The layer can't be used for this opening: the caller falls back to fb0."""


class NoMemory(LayerError):
    """No memory for the picture just now: says nothing about the layer itself, so it isn't counted against it (watcher.py)."""


def iommu(path: str | None = None) -> bool:
    """The display engine reads memory through its IOMMU, so a picture needn't lie in one piece (both SPs, 2026-12-25)."""
    try:
        with open(path or DISP_SYS, encoding="ascii", errors="replace") as f:
            return "iommu[1]" in f.read()
    except OSError:
        return False


def heaps(iommu_path: str | None = None, heap_file: str | None = None) -> list:
    """The ION heaps to ask, in this order. One piece first, as proven since 2026-12-03. An SP that was up for 14 hours had 33 of the
    64 MB free but not 1.4 MB of it in a row, and every later opening was refused (2026-12-25): then ordinary memory."""
    if not iommu(iommu_path):
        return [CMA_ID]
    try:
        with open(heap_file or HEAP_FILE, encoding="ascii", errors="replace") as f:
            if f.read().strip() == "sys":
                return [SYS_ID]
    except OSError:
        pass
    return [CMA_ID, SYS_ID]


def page_round(n: int) -> int:
    return (n + 4095) // 4096 * 4096


def _cfg(ch: int = CH, lyr: int = LYR) -> bytearray:
    b = bytearray(CFG_BUF)
    struct.pack_into("<II", b, OFF["channel"], ch, lyr)
    return b


def screen_size() -> tuple:
    """The screen's (w, h): as its layer read back at the last opening, else the RG SP's."""
    return SCREEN[0] or (W, H)


def pack_off(win=None) -> bytearray:
    """Gate (c)'s proven off: COLOR mode, enable 0, ch 0 lyr 0 (no buffer in it)."""
    win = win or (0, 0) + screen_size()
    b = _cfg()
    struct.pack_into("<I", b, OFF["mode"], 1)
    struct.pack_into("<BBB", b, OFF["zorder"], Z, 1, 255)
    struct.pack_into("<iiII", b, OFF["screen_win"], *win)
    return b


def pack_on(fd: int, w: int, h: int, win=None, crop=None) -> bytearray:
    """BUFFER mode, our dma-buf, per-pixel alpha (alpha_mode 0), pre-multiplied; `win` = where on the screen, `crop` = which part of
    the buffer (x, y, w, h in pixels; both the whole picture by default). The other fields are the screen layer's own."""
    win = win or (0, 0, w, h)
    cx, cy, cw, ch = crop or (0, 0, w, h)
    b = _cfg()
    struct.pack_into("<I", b, OFF["mode"], 0)
    struct.pack_into("<BBB", b, OFF["zorder"], Z, 0, 255)
    struct.pack_into("<iiII", b, OFF["screen_win"], *win)
    struct.pack_into("<i", b, OFF["fd"], fd)
    struct.pack_into("<6I", b, OFF["size"], w, h, w, h, w, h)
    struct.pack_into("<3I", b, OFF["align"], 0, 0, 0)
    struct.pack_into("<II", b, OFF["format"], FORMAT_ARGB8888, COLOR_SPACE)
    b[OFF["pre_multiply"]] = PRE_MULTIPLY
    struct.pack_into("<4q", b, OFF["crop"], cx << 32, cy << 32, cw << 32, ch << 32)
    struct.pack_into("<I", b, OFF["eotf"], EOTF)
    b[OFF["enable"]] = 1
    return b


def fields(raw) -> dict:
    raw = bytes(raw[:CFG_SIZE])
    u = lambda o: struct.unpack_from("<I", raw, o)[0]      # noqa: E731
    return dict(mode=u(0), zorder=raw[4], alpha_mode=raw[5], alpha_value=raw[6], screen_win=struct.unpack_from("<iiII", raw, 8),
                fd=struct.unpack_from("<i", raw, 32)[0], size0=struct.unpack_from("<II", raw, 36), format=u(72),
                color_space=u(76), pre_multiply=raw[84], crop=tuple(v >> 32 for v in struct.unpack_from("<4q", raw, 88)),
                eotf=u(128), enable=raw[208], channel=u(212), layer_id=u(216))


class Kernel:
    """The real /dev/disp and /dev/ion. Calls take bytearrays (filled in place); ctypes passes their addresses (the disp call's
    argument holds a pointer to the config)."""

    def __init__(self):
        import ctypes
        self.ct = ctypes
        libc = ctypes.CDLL(None, use_errno=True)
        libc.ioctl.argtypes = (ctypes.c_int, ctypes.c_ulong, ctypes.c_void_p)
        libc.ioctl.restype = ctypes.c_int
        self.libc = libc
        self.dfd = os.open("/dev/disp", os.O_RDWR)
        try:
            self.ifd = os.open("/dev/ion", os.O_RDWR)
        except OSError:
            os.close(self.dfd)
            raise

    def _addr(self, buf: bytearray) -> int:
        return self.ct.addressof((self.ct.c_char * len(buf)).from_buffer(buf))

    def errno(self) -> int:
        return self.ct.get_errno()

    def disp(self, cmd: int, cfg: bytearray) -> int:
        args = (self.ct.c_size_t * 4)(0, self._addr(cfg), 1, 0)
        return self.libc.ioctl(self.dfd, cmd, self.ct.addressof(args))

    def ion(self, cmd: int, buf: bytearray) -> int:
        return self.libc.ioctl(self.ifd, cmd, self._addr(buf))

    def mmap(self, fd: int, n: int):
        import mmap
        return mmap.mmap(fd, n, mmap.MAP_SHARED, mmap.PROT_READ | mmap.PROT_WRITE)

    def close_fd(self, fd: int) -> None:
        os.close(fd)

    def close(self) -> None:
        for fd in (self.ifd, self.dfd):
            try:
                os.close(fd)
            except OSError:
                pass


def get(kernel, ch: int = CH, lyr: int = LYR) -> dict:
    b = _cfg(ch, lyr)
    if kernel.disp(GET2, b) < 0:
        raise LayerError(kernel.errno(), "GET_CONFIG2 failed")
    return fields(b)


def _set(kernel, cfg: bytearray) -> int:
    if struct.unpack_from("<II", cfg, OFF["channel"]) != (CH, LYR):
        raise RuntimeError("refused: a SET for another layer than ch%d lyr%d" % (CH, LYR))
    return kernel.disp(SET2, cfg)


PROBE_FILE = "/tmp/cartshelf-layer-probe"   # without a data folder: this boot's answer (/tmp is emptied at power-on)
SAVED_NAME = "layer-probe.json"             # in CartShelf's data folder: the answer for this board + screen (owner 2026-12-15)
FB_SYS = "/sys/class/graphics/fb0"
MODEL_FILES = ("/proc/device-tree/model", "/sys/firmware/devicetree/base/model")


def _fb_size(fb_sys: str):
    """fb0's visible size from sysfs ("U:640x480p-59" in modes), or None."""
    try:
        with open(os.path.join(fb_sys, "modes"), encoding="ascii", errors="replace") as f:
            for line in f.read().split():
                mode = line.split(":")[-1].split("p")[0].split("i")[0]
                w, h = (int(v) for v in mode.split("x"))
                return (w, h)
    except (OSError, ValueError):
        pass
    return None


def _fb_rotate(fb_sys: str) -> int:
    try:
        with open(os.path.join(fb_sys, "rotate"), encoding="ascii") as f:
            return int(f.read().strip() or 0)
    except (OSError, ValueError):
        return 0


def fingerprint(fb_sys: str = FB_SYS, models=MODEL_FILES) -> str:
    """The board and the screen: a saved answer is only used on the same ones (a card moved to another handheld probes again)."""
    model = ""
    for path in models:
        try:
            with open(path, "rb") as f:
                model = f.read().replace(b"\0", b"").decode("utf-8", "replace").strip()
            break
        except OSError:
            continue
    fb = _fb_size(fb_sys)
    return "%s|%s|rot%d" % (model or "?", "%dx%d" % fb if fb else "?", _fb_rotate(fb_sys))


def probe(kernel=None, fb_sys: str = FB_SYS, saved: str | None = None, disp: str = "/dev/disp", models=MODEL_FILES) -> dict:
    """Can this handheld show the in-game menu on a free hardware layer? (owner 2026-12-15: "so that it works right away, first
    try" on other Anbernics; asked at CartShelf's start on a new board / screen, so at the first setup.) Nothing is assumed:
    /dev/disp must exist, the screen's own layer must read back on, at 0,0 and as big as fb0's visible mode (a rotated or scaled
    panel, e.g. a portrait panel turned in software, is not: fb0 for those), fb0 not rotated, then one real opening: ION buffer,
    a fully transparent SET on, off, freed (nothing shows). {"ok": True, "w", "h"} or {"ok": False, "why"}, plus "key" (the
    fingerprint). A "no" is kept only when it is about the board or the screen ("lasting"): SP 4 kept one from 2026-12-19 to 12-24
    because the memory for the picture wasn't free that once ("ION alloc ... failed"); older saved ones are asked again. Kept in `saved` (CartShelf's data folder) for this board + screen, else in /tmp for this boot; `forget` drops it
    after a later failure, so the next opening asks again."""
    import json
    path = saved or PROBE_FILE
    key = fingerprint(fb_sys, models)
    try:
        with open(path, encoding="utf-8") as f:
            got = json.load(f)
        if isinstance(got, dict) and got.get("key") == key and (got.get("ok") or got.get("lasting")):
            return got
    except (OSError, ValueError):
        pass
    got = dict(_probe(kernel, fb_sys, disp), key=key)
    if not got["ok"] and not got.get("lasting"):               # no memory free just now, the layer in use ...: said, never kept
        forget(saved)
        log.info("layer probe (%s): fb0 this time: %s", key, got.get("why"))
        return got
    try:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(got, f)
        from .. import safe_fs
        safe_fs.replace(tmp, path)
    except OSError:
        pass
    log.info("layer probe (%s): %s", key, "%dx%d free layer" % (got["w"], got["h"]) if got.get("ok") else "fb0: %s" % got.get("why"))
    return got


def forget(saved: str | None = None) -> None:
    """A layer that failed after a good probe: ask again at the next opening."""
    for path in (saved, PROBE_FILE):
        if path:
            try:
                os.remove(path)
            except OSError:
                pass


def _probe(kernel, fb_sys: str, disp: str) -> dict:
    if kernel is None and not os.path.exists(disp):
        return {"ok": False, "lasting": True, "why": "no %s (not an Allwinner display engine)" % disp}
    try:
        k = kernel if kernel is not None else Kernel()
    except Exception as exc:                                 # noqa: BLE001
        return {"ok": False, "why": "can't open the display engine: %s" % exc}
    try:
        scr = get(k, SCREEN_CH, SCREEN_LYR)
    except Exception as exc:                                 # noqa: BLE001
        _close_kernel(k)
        return {"ok": False, "why": "the screen layer can't be read: %s" % exc}
    x, y, sw, sh = scr["screen_win"]
    fb = _fb_size(fb_sys)
    why, lasting = None, True
    if not (scr["enable"] and scr["mode"] == 0):
        lasting = False                                      # (a blank screen, a video: another time it may be)
        why = "the screen isn't on ch%d lyr%d as a buffer" % (SCREEN_CH, SCREEN_LYR)
    elif (x, y) != (0, 0):
        why = "the screen layer starts at %d,%d" % (x, y)
    elif fb is not None and fb != (sw, sh):
        why = "the screen layer is %dx%d but fb0 shows %dx%d (rotated or scaled panel)" % (sw, sh, fb[0], fb[1])
    elif _fb_rotate(fb_sys):
        why = "fb0 is rotated (%d)" % _fb_rotate(fb_sys)
    if why:
        _close_kernel(k)
        return {"ok": False, "why": why, "lasting": lasting}
    try:
        lay = Layer.open(kernel=k)                            # (refuses if ch0 lyr0 is in use, the size is odd, ION says no ...)
    except LayerError as exc:
        return {"ok": False, "why": str(exc)}
    try:
        lay.clear()
        lay.show()
        lay.off()
    except Exception as exc:                                 # noqa: BLE001
        lay.close()
        return {"ok": False, "why": "a test opening failed: %s" % exc}
    lay.close()
    return {"ok": True, "w": sw, "h": sh}


def _close_kernel(k) -> None:
    try:
        k.close()
    except Exception:                                        # noqa: BLE001
        pass


class Layer:
    """One opening of the menu: a w x h BGRA (pre-multiplied) buffer on ch 0 lyr 0. `buf` is its memory: write rows there, then
    `show()`; later writes show at the next scan-out. Always `close()` (a `with` block does)."""

    def __init__(self, kernel, w: int | None = W, h: int | None = H):
        self.k = kernel
        self._size(w, h)
        self.handle = self.fd = self.buf = None
        self.heap = None                                     # which one the memory came from (_alloc)
        self.on = self.closed = False

    def _size(self, w, h) -> None:
        self.w, self.h = w, h
        self.stride, self.size = ((w * 4, page_round(w * h * 4)) if w and h else (0, 0))

    @classmethod
    def open(cls, w: int | None = None, h: int | None = None, kernel=None) -> "Layer":
        """`w` x `h` = the picture; none given = the whole screen (as its own layer reads back: 720x480 on the RG SP, 640x480 on
        the RG35XX SP)."""
        """Checks, then ALLOC + SHARE + mmap. Any failure: what was taken is given back and LayerError is raised."""
        try:
            k = kernel if kernel is not None else Kernel()
        except Exception as exc:                             # noqa: BLE001 (no device, no libc: any reason means fb0)
            raise LayerError(getattr(exc, "errno", 0) or 0, "can't open /dev/disp or /dev/ion: %s" % exc) from exc
        lay = cls(k, w, h)
        try:
            lay._check()
            if not (w and h):
                lay._size(*screen_size())
            lay._alloc()
        except BaseException:
            lay.close()
            raise
        return lay

    def _check(self) -> None:
        scr = get(self.k, SCREEN_CH, SCREEN_LYR)
        x, y, sw, sh = scr["screen_win"]
        if not (scr["enable"] and scr["mode"] == 0 and (x, y) == (0, 0) and 320 <= sw <= 4096 and 320 <= sh <= 4096):
            raise LayerError(0, "the screen's layer doesn't read back as expected: %s" % scr)
        SCREEN[0] = (sw, sh)
        if get(self.k)["enable"]:
            raise LayerError(0, "ch%d lyr%d is already on" % (CH, LYR))

    def _alloc(self) -> None:
        for heap in heaps():
            a = bytearray(32)
            struct.pack_into("<QQII", a, 0, self.size, 4096, 1 << heap, 0)
            if self.k.ion(ION_ALLOC, a) >= 0:
                break
        else:
            raise NoMemory(self.k.errno(), "ION alloc of %d bytes failed" % self.size)
        self.heap = heap
        if heap == SYS_ID:
            log.info("layer: the picture is in ordinary memory (no large piece free)")
        self.handle = struct.unpack_from("<i", a, 24)[0]
        d = bytearray(8)
        struct.pack_into("<ii", d, 0, self.handle, -1)
        if self.k.ion(ION_SHARE, d) < 0:
            raise LayerError(self.k.errno(), "ION share failed")
        self.fd = struct.unpack_from("<i", d, 4)[0]
        try:
            self.buf = self.k.mmap(self.fd, self.size)
        except (OSError, ValueError) as exc:
            raise LayerError(getattr(exc, "errno", 0) or 0, "mmap failed: %s" % exc) from exc

    def write(self, offset: int, data) -> None:
        self.buf[offset:offset + len(data)] = data

    def clear(self) -> None:
        """All transparent (alpha 0): nothing of the layer shows."""
        self.buf[0:self.size] = bytes(self.size)

    def show(self, win=None, crop=None) -> None:
        """On (or moved: the same SET with another window / crop). A refused SET: off, LayerError."""
        if self.buf is None or self.closed:
            raise LayerError(0, "the layer is closed")
        self.on = True                                       # (a SET that half-worked is switched off below)
        if _set(self.k, pack_on(self.fd, self.w, self.h, win, crop)) < 0:
            err = self.k.errno()
            self.off()
            raise LayerError(err, "SET on refused")

    def off(self) -> None:
        if not self.on:
            return
        self.on = False
        try:
            if _set(self.k, pack_off()) < 0:
                log.warning("layer: SET off refused (errno %s)", self.k.errno())
        except Exception as exc:                             # noqa: BLE001 (close() must go on)
            log.warning("layer: SET off: %s", exc)

    def state(self) -> dict:
        """ch 0 lyr 0 as the display engine has it now."""
        return get(self.k)

    def close(self) -> None:
        """Off, unmap, close the dma-buf, free, close the devices. Idempotent; never raises."""
        if self.closed:
            return
        self.closed = True
        self.off()
        if self.buf is not None:
            buf, self.buf = self.buf, None
            try:
                buf.close()
            except Exception as exc:                         # noqa: BLE001
                log.warning("layer: unmap: %s", exc)
        if self.fd is not None:
            fd, self.fd = self.fd, None
            try:
                self.k.close_fd(fd)
            except OSError as exc:
                log.warning("layer: close: %s", exc)
        if self.handle is not None:
            d = bytearray(4)
            struct.pack_into("<i", d, 0, self.handle)
            self.handle = None
            try:
                if self.k.ion(ION_FREE, d) < 0:
                    log.warning("layer: ION free refused (errno %s)", self.k.errno())
            except OSError as exc:
                log.warning("layer: ION free: %s", exc)
        try:
            self.k.close()
        except OSError:
            pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


def clear_stray(kernel=None) -> bool:
    """Switches ch 0 lyr 0 off if it is on (a layer left by a watcher killed with -9): True if it was on. Nothing else is touched."""
    k = kernel if kernel is not None else Kernel()
    try:
        if not get(k)["enable"]:
            return False
        r = _set(k, pack_off())
        log.warning("layer: a stray layer was on: switched off (%s)", r)
        return r >= 0
    finally:
        k.close()


def main(argv=None, kernel=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["--off"]:
        try:
            was = clear_stray(kernel)
        except (OSError, RuntimeError) as exc:
            print("layer --off: %s" % exc)
            return 1
        print("layer: was on, switched off" if was else "layer: was off")
        return 0
    if argv[:1] == ["--state"]:
        k = kernel if kernel is not None else Kernel()
        try:
            print("ours ch%d lyr%d:" % (CH, LYR), get(k))
            print("screen ch%d lyr%d:" % (SCREEN_CH, SCREEN_LYR), get(k, SCREEN_CH, SCREEN_LYR))
        finally:
            k.close()
        return 0
    print("usage: python3 -m cartshelf.ingame.layer --off | --state")
    return 2


if __name__ == "__main__":
    sys.exit(main())
