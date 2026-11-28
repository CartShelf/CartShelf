"""The store launchers' own icons for the Systems page, read at runtime from the user's install
(PC build, owner 2026-11-22: "DON'T ship any logos").

The icon resource inside the launcher's program (steam.exe, EpicGamesLauncher.exe, the Minecraft Launcher's
Minecraft.exe) is drawn with Windows' own icon calls (ctypes: PrivateExtractIconsW + DrawIconEx into a 32-bit
DIB), un-premultiplied and saved as <data_dir>/cache/launcher_icons/<system>.png. Nothing is ever written to
the repo or the build, and only the program files are read (never settings, logs or log-ins). No icon (not
Windows, not installed, unreadable) = no file, and the Systems page falls back to our code-drawn Deck-style
icon (consoles_drawn/ports.png).
"""
from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

log = logging.getLogger(__name__)

SIZE = 256
SYSTEM_IDS = ("steam", "epic", "minecraft")


def folder(data_dir) -> Path:
    return Path(data_dir) / "cache" / "launcher_icons"


# -- where each launcher's program is ---------------------------------------------------------------

def steam_exe() -> Path | None:
    from . import steam
    root = steam.find_root()
    exe = root / "steam.exe" if root else None
    return exe if exe and exe.is_file() else None


def epic_exe() -> Path | None:
    env = os.environ
    for p in (Path(env.get("LOCALAPPDATA", "")) / "Epic Games" / "Launcher" / "EpicGamesLauncher.exe",   # new launcher
              Path(env.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Epic Games" / "Launcher" / "Portal"
              / "Binaries" / "Win64" / "EpicGamesLauncher.exe"):
        if env.get("LOCALAPPDATA") or "Program Files" in str(p):
            if p.is_file():
                return p
    return None


# the Minecraft Launcher package's own logo pictures (checked in C:\XboxGames\Minecraft Launcher\Content,
# 2026-11-22), biggest plain one first; its exe's icon resource has no alpha to cut it out with
MINECRAFT_LOGOS = ("SmallLogo.altform-unplated_targetsize-256.png", "SmallLogo.scale-400.png",
                   "SmallLogo.scale-200.png", "SmallLogo.png", "StoreLogo.png")


def minecraft_exe() -> Path | None:
    """The package's logo picture if there is one, else its program."""
    from . import minecraft
    for exe in minecraft.exe_candidates():
        if exe.is_file():
            for name in MINECRAFT_LOGOS:
                if (exe.parent / name).is_file():
                    return exe.parent / name
            return exe
    return None


EXES = {"steam": steam_exe, "epic": epic_exe, "minecraft": minecraft_exe}


# -- reading an icon (Windows) -----------------------------------------------------------------------

def exe_icon_rgba(path: Path, size: int = SIZE):
    """(width, height, RGBA bytes) of the program's main icon (or of a launcher's own .png logo), or None."""
    if Path(path).suffix.lower() == ".png":
        import pygame
        img = pygame.image.load(str(path))
        return img.get_width(), img.get_height(), pygame.image.tobytes(img, "RGBA")
    if not sys.platform.startswith("win"):
        return None
    import ctypes
    from ctypes import wintypes
    user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
    user32.PrivateExtractIconsW.argtypes = [wintypes.LPCWSTR, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                            ctypes.POINTER(wintypes.HICON), ctypes.POINTER(wintypes.UINT),
                                            wintypes.UINT, wintypes.UINT]
    user32.DrawIconEx.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int, wintypes.HICON, ctypes.c_int,
                                  ctypes.c_int, wintypes.UINT, wintypes.HBRUSH, wintypes.UINT]
    user32.DestroyIcon.argtypes = [wintypes.HICON]
    user32.GetDC.restype = wintypes.HDC
    user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    gdi32.CreateCompatibleDC.restype = wintypes.HDC
    gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
    gdi32.CreateDIBSection.restype = wintypes.HBITMAP
    gdi32.CreateDIBSection.argtypes = [wintypes.HDC, ctypes.c_void_p, wintypes.UINT,
                                       ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD]
    gdi32.SelectObject.restype = wintypes.HGDIOBJ
    gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
    gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
    gdi32.DeleteDC.argtypes = [wintypes.HDC]

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                    ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                    ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                    ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                    ("biClrImportant", wintypes.DWORD)]

    hicon, icon_id = wintypes.HICON(), wintypes.UINT()
    got = user32.PrivateExtractIconsW(str(path), 0, size, size, ctypes.byref(hicon), ctypes.byref(icon_id), 1, 0)
    if got in (0, 0xFFFFFFFF) or not hicon:
        return None
    screen = user32.GetDC(None)
    dc = gdi32.CreateCompatibleDC(screen)
    head = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), size, -size, 1, 32, 0, 0, 0, 0, 0, 0)   # top-down
    bits = ctypes.c_void_p()
    bmp = gdi32.CreateDIBSection(dc, ctypes.byref(head), 0, ctypes.byref(bits), None, 0)
    try:
        if not bmp or not bits:
            return None
        old = gdi32.SelectObject(dc, bmp)
        ctypes.memset(bits, 0, size * size * 4)
        ok = user32.DrawIconEx(dc, 0, 0, hicon, size, size, 0, None, 3)   # DI_NORMAL
        raw = bytearray(ctypes.string_at(bits, size * size * 4)) if ok else None
        gdi32.SelectObject(dc, old)
    finally:
        if bmp:
            gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(dc)
        user32.ReleaseDC(None, screen)
        user32.DestroyIcon(hicon)
    if raw is None:
        return None
    return size, size, bgra_premultiplied_to_rgba(raw)


def bgra_premultiplied_to_rgba(raw: bytearray) -> bytes:
    """Windows draws 32-bit icons premultiplied, blue first: plain RGBA, so edges aren't dark.
    An icon with no alpha at all (old 24-bit style) can't be cut out cleanly: empty result."""
    if not any(raw[3::4]):
        return b""
    out = bytearray(len(raw))
    for i in range(0, len(raw), 4):
        b, g, r, a = raw[i], raw[i + 1], raw[i + 2], raw[i + 3]
        if a:
            if a < 255:
                r, g, b = min(255, r * 255 // a), min(255, g * 255 // a), min(255, b * 255 // a)
            out[i:i + 4] = bytes((r, g, b, a))
    return bytes(out)


# -- the cache ----------------------------------------------------------------------------------------

def refresh(data_dir, ids=SYSTEM_IDS, exes=None, reader=exe_icon_rgba) -> dict:
    """Write <system>.png for every launcher whose icon can be read; remove stale ones (launcher gone).
    Returns {system id: saved path or None}. A file is only rewritten when the program changed."""
    import pygame
    exes = exes or EXES
    out_dir = folder(data_dir)
    found = {}
    for sid in ids:
        target = out_dir / f"{sid}.png"
        stamp = out_dir / f"{sid}.from"
        try:
            exe = exes[sid]()
        except Exception as exc:   # a launcher's files in a shape we don't know: no icon, never a crash
            log.info("launcher icon %s: not found (%s)", sid, exc)
            exe = None
        if exe is None:
            for p in (target, stamp):
                if p.exists():
                    p.unlink()
            found[sid] = None
            continue
        key = f"{exe}|{exe.stat().st_mtime_ns}|{exe.stat().st_size}"
        if target.is_file() and stamp.is_file() and stamp.read_text(encoding="utf-8") == key:
            found[sid] = target
            continue
        try:
            got = reader(exe)
        except OSError as exc:
            log.info("launcher icon %s unreadable: %s", sid, exc)
            got = None
        if not got or not got[2]:
            # installed, but no readable icon: our Deck-style drawing with "CartShelf" on it (never the
            # private one, whose screen says "STEAM DECK")
            from .custom import deck_drawing
            src = deck_drawing()
            if src is not None:
                import shutil
                out_dir.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, target)
                stamp.write_text(key, encoding="utf-8")
                found[sid] = target
            else:
                found[sid] = None
            continue
        w, h, rgba = got
        out_dir.mkdir(parents=True, exist_ok=True)
        img = pygame.image.frombuffer(rgba, (w, h), "RGBA")
        img = _trim(img)
        pygame.image.save(img, str(target))
        stamp.write_text(key, encoding="utf-8")
        found[sid] = target
    return found


def _trim(img):
    """Cut the empty margin round the icon, so it stands on the shelf like the console pictures."""
    rect = img.get_bounding_rect(min_alpha=8)
    return img.subsurface(rect).copy() if rect.w and rect.h else img
