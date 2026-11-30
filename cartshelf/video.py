"""Video snaps (owner, 2026-11-22): after resting 1 s on a game, its video plays silently either on
the selected cart's label or softened behind the shelf (config `video_snaps`, START > Look).

pygame can't decode video, but Knulli ships ffmpeg (/usr/bin/ffmpeg). `Player` runs it as a
child process that loops the clip at its own speed (-re) and writes raw RGB frames to a pipe; a
reader thread keeps only the newest frame. ffmpeg does ALL the picture work (2026-11-22, after the
SP showed ~58 ms per frame and the CPU pinned at full speed while a video played in "both" mode:
blurring and blending the full screen in Python was the cost):
- "label": small frames (W x H), cut to fill.
- "behind": full-screen frames, already blurred and darkened (DIM), so the app only copies them.
The main thread converts a frame once when a new one arrives (`frame()` is cached by number).
Stopping kills the process. No ffmpeg (the PC) = no video snaps.
"""
from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import pygame

log = logging.getLogger(__name__)

W, H = 240, 160     # label frames: enough for any label slot, cheap to decode
SCREEN = (720, 480)
FPS = 12            # label frames per second
BEHIND_FPS = 10     # background frames per second (full screen: kept lower)
DIM = 0.45          # background brightness (the old look: faint video over the desk, then a veil)
MODES = ("label", "behind", "off")
NAMES = {"label": "On the label", "behind": "Behind the shelf", "off": "Off"}
REST = 1.0          # seconds resting on a game before its video starts
FADE = 0.35         # fade in


def ffmpeg(fetched: bool = True) -> str | None:
    """ffmpeg on the PATH (Knulli's /usr/bin/ffmpeg), else CARTSHELF_FFMPEG, else an ffmpeg(.exe)
    next to the running program (the Windows demo .exe bundles one, 2026-11-22). The built PC program's
    own one (tools/pc_main.py names it) comes before the PATH's: the one that was tested (2026-11-24).
    Last, in CartShelf PC only (ffmpeg_get.in_use: main.py's PC branch): the copy fetched on first need into its data
    folder (ffmpeg_get.py, 2026-11-28: public downloads don't bundle it). Never for the handheld / Android profiles,
    even on a Windows PC (2026-11-29: a dev run found the PC's own fetched copy in %APPDATA%)."""
    env = os.environ.get("CARTSHELF_FFMPEG")
    if env and getattr(sys, "frozen", False) and Path(env).is_file():
        return env
    found = shutil.which("ffmpeg")
    if found:
        return found
    if env and Path(env).is_file():
        return env
    for folder in {Path(sys.executable).resolve().parent, Path(sys.argv[0]).resolve().parent}:
        for name in ("ffmpeg.exe", "ffmpeg"):
            if (folder / name).is_file():
                return str(folder / name)
    if fetched and sys.platform == "win32":
        from . import ffmpeg_get
        if ffmpeg_get.in_use():
            return ffmpeg_get.installed()
    return None


def size_for(behind: bool) -> tuple:
    return SCREEN if behind else (W, H)


def command(exe: str, path, behind: bool = False, want: tuple | None = None) -> list:
    """`want` = (w, h, frames a second): PC (pc/clips.py), else the handheld's own."""
    if want is not None:
        w, h, fps = want
        vf = f"fps={fps},scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h}"
    elif behind:
        w, h = SCREEN
        # tiny + box blur, then a cheap bilinear blow-up: soft without per-pixel work in Python
        vf = (f"fps={BEHIND_FPS},scale=96:64:force_original_aspect_ratio=increase,crop=96:64,"
              f"boxblur=2:1,scale={w}:{h}:flags=bilinear,"
              f"colorchannelmixer=rr={DIM}:gg={DIM}:bb={DIM}")
    else:
        vf = f"fps={FPS},scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}"
    return [exe, "-hide_banner", "-loglevel", "error", "-nostdin", "-re", "-stream_loop", "-1",
            "-i", str(path), "-an", "-sn", "-vf", vf, "-pix_fmt", "rgb24", "-f", "rawvideo", "-"]


class Player:
    """One clip playing. `frame()` is the newest frame as a Surface, or None before the first;
    `seq` counts frames, so callers can redo work only when a new one came."""

    def __init__(self, key: str, path, started: float, cmd: list | None = None,
                 behind: bool = False, want: tuple | None = None):
        self.key = key
        self.want = want
        self.path = path
        self.started = started
        self.behind = behind
        self.size = size_for(behind) if want is None else tuple(want[:2])
        self._raw = None
        self._seq = 0
        self._shown = -1
        self._surf = None
        self._lock = threading.Lock()
        exe = ffmpeg()
        self.cmd = cmd or (command(exe, path, behind, want) if exe else None)
        self.proc = None
        self._stopped = False
        if self.cmd is None:
            return
        # starting ffmpeg (a fork of a ~270 MB process) and reaping it are slow on the RG SP, and they
        # happen while browsing: both run on this thread, never the drawing one (2026-11-22, SP
        # perf.log: 74-365 ms "still" frames while moving between games)
        threading.Thread(target=self._run, name="video", daemon=True).start()

    def _run(self):
        try:
            proc = subprocess.Popen(self.cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                    stdin=subprocess.DEVNULL, bufsize=0,
                                    # Windows demo .exe: no console window flashing per video
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as exc:
            log.warning("video snap not started: %s", exc)
            self._stopped = True
            return
        self.proc = proc
        if self._stopped:              # stopped while it was starting
            _reap(proc)
            return
        self._read()

    def _read(self):
        w, h = self.size
        size = w * h * 3
        pipe = self.proc.stdout if self.proc else None
        if pipe is None:
            return
        try:
            while True:
                buf = bytearray()
                while len(buf) < size:
                    chunk = pipe.read(size - len(buf))
                    if not chunk:
                        return            # ended or killed
                    buf += chunk
                if self.want is not None and self._raw is not None and buf == self._raw:
                    continue                  # a clip of fewer frames: the same one again needs no work
                with self._lock:
                    self._raw = bytes(buf)
                    self._seq += 1
        except (OSError, ValueError, AttributeError):
            return

    @property
    def playing(self) -> bool:
        return self.cmd is not None and not self._stopped

    @property
    def seq(self) -> int:
        return self._seq

    def frame(self):
        with self._lock:
            raw, seq = self._raw, self._seq
        if raw is None:
            return None
        if seq != self._shown:
            surf = pygame.image.frombuffer(raw, self.size, "RGB")
            # converted once per new frame, so every blit after is a plain copy
            self._surf = surf.convert() if pygame.display.get_surface() else surf
            self._shown = seq
        return self._surf

    def alpha(self, now: float) -> int:
        """0-255 fade in, counted from the start (only once a frame has arrived)."""
        if self._raw is None:
            return 0
        return int(255 * min(1.0, max(0.0, (now - self.started) / FADE)))

    def stop(self):
        """Kill ffmpeg (a signal: instant) and reap it on a thread (waiting can take a while)."""
        self._stopped = True
        proc, self.proc = self.proc, None
        if proc is None:
            return
        try:
            proc.kill()
        except OSError:
            pass
        threading.Thread(target=_reap, args=(proc,), name="video-stop", daemon=True).start()


def _reap(proc):
    try:
        proc.kill()
        proc.wait(timeout=2)
    except (OSError, subprocess.TimeoutExpired):
        pass
    try:
        proc.stdout.close()
    except (OSError, AttributeError):
        pass


def cover(img, w: int, h: int):
    """img scaled to fill w x h, centre cut."""
    iw, ih = img.get_size()
    if (iw, ih) == (w, h):
        return img
    k = max(w / iw, h / ih)
    sw, sh = max(w, int(iw * k + 0.5)), max(h, int(ih * k + 0.5))
    s = pygame.transform.scale(img, (sw, sh))
    return s.subsurface(((sw - w) // 2, (sh - h) // 2, w, h))
