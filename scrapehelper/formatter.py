"""Fit for CartShelf: pictures and videos made the size CartShelf uses, and videos trimmed.

CartShelf fits every picture to each cart's label shape by itself (label_fit.py), so pictures
only need to be smaller: a huge Skraper photo takes longer to read the first time.

Videos: CartShelf plays the WHOLE clip, looped forever (`-stream_loop -1`), always silent
(`-an`), at 240x160 / 12 fps on the label, after resting 1 s on a game (cartshelf/video.py).
So the helper trims every clip to a short loop (VideoSettings.seconds, 10 s by default):
  - a good part: one cheap ffmpeg pass (blackdetect, tiny size) over the first INTRO_LOOK s;
    the loop starts after the last black stretch that ends in the first INTRO_MAX s (studio
    logos, fades), else SKIP_LONG s into a long clip;
  - a clean loop: FADE s fade in from black and out to black, so the jump back is a quick dip;
  - the size: Profile SMALL (handheld, 320 px long side, 15 fps) or PC (1280 px, 30 fps), H.264
    MP4, silent unless VideoSettings.sound.

Pictures  bigger than the profile's pic_max on the long side -> a shrunk copy (.jpg when it has
          no see-through pixels) in CartShelf's own folder (labels/, cartphotos/, boxart/),
          which CartShelf prefers. Skraper's files and gamelist pictures stay as they are.
          Pictures this helper downloaded in this run (`fresh`) are shrunk in place.
Videos    any clip that isn't already a fitted loop -> trimmed as above, as
          videos/<system>/<stem>.mp4 (CartShelf's first choice). Skraper's clips stay where they
          are. A clip that was already in videos/ (e.g. your own Ports clips) is replaced; the
          original is kept in videos/_originals/ only with keep_originals (owner, 2026-11-22:
          "originals not kept unless the user asks"). An own .mkv / .webm / .avi wins over the .mp4
          beside it (clips.py); if that .mp4 isn't the helper's, a copy goes to videos/_originals/.

Needs ffmpeg for videos (the installed helper brings one).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from cartshelf.library import rom_stem, scan_system
from cartshelf.scraper import Progress

from . import problems
from .clips import ORIGINALS, Clips
from .jobs import _Job

KIND_DIRS = {"label": "labels", "cart": "cartphotos", "art": "boxart"}
FITTED = "_fitted.json"           # videos/_fitted.json: clips already made by this helper
NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
BELOW_NORMAL = 0x00004000 if sys.platform == "win32" else 0   # keep the PC quick (owner)
FADE = 0.3
INTRO_LOOK, INTRO_MAX, SKIP_LONG = 40, 20, 3.0
AUDIO_KBPS = 96


@dataclass(frozen=True)
class Profile:
    """One output size. kbps / pic_mb are what the space estimate uses."""
    name: str
    label: str
    box: tuple          # the video fits inside this (w, h), aspect kept
    fps: int
    kbps: int
    pic_max: int        # long side of a fitted picture
    pic_mb: float       # typical picture size, for estimates
    trim_s: float       # typical seconds to trim one clip on a laptop, for estimates


SMALL = Profile("small", "Small, for the handheld", (320, 240), 15, 260, 640, 0.25, 0.5)
PC = Profile("pc", "PC quality", (1280, 720), 30, 2500, 1280, 0.6, 2.0)
PROFILES = {p.name: p for p in (SMALL, PC)}
LENGTHS = (10, 15, 30)


@dataclass(frozen=True)
class VideoSettings:
    profile: Profile = SMALL
    seconds: int = 10           # owner, 2026-11-22: 10 s loops by default (15 / 30 as options)
    sound: bool = False
    keep_originals: bool = False

    @property
    def mb(self) -> float:
        """Typical size of one trimmed clip."""
        return (self.profile.kbps + (AUDIO_KBPS if self.sound else 0)) * self.seconds / 8 / 1000


# old names, still used by tests and older callers
PIC_MAX = SMALL.pic_max
VIDEO_W, VIDEO_H = SMALL.box
VIDEO_FPS, VIDEO_SECONDS = SMALL.fps, 30


def find_ffmpeg() -> str | None:
    """ffmpeg beside the helper, or CartShelf's own copy one folder up (installed together), CartShelf's own search, then the
    one the Windows demo build downloaded (developer PCs only), then the one fetched on first need (cartshelf/ffmpeg_get.py)."""
    here = Path(getattr(sys, "_MEIPASS", Path(sys.argv[0]).resolve().parent))
    exe_dir = Path(sys.executable).resolve().parent
    # the installer puts the helper in <CartShelf>/ScrapeHelper and shares CartShelf's own <CartShelf>/ffmpeg
    for folder in (here, here / "ffmpeg", exe_dir / "ffmpeg", here.parent / "ffmpeg", exe_dir.parent / "ffmpeg"):
        f = folder / "ffmpeg.exe"
        if f.is_file():
            return str(f)
    from cartshelf import video
    found = video.ffmpeg(fetched=False)
    if found:
        return found
    dev = Path(__file__).resolve().parent.parent / "dist" / "demo-build" / "ffmpeg-dl" / "x"
    hits = sorted(dev.glob("*/bin/ffmpeg.exe"))
    if hits:
        return str(hits[-1])
    from cartshelf import ffmpeg_get
    return ffmpeg_get.installed()


QUICK_TIMEOUT = 120      # seconds: probes, encoder list, the intro check (owner: every ffmpeg call has one)
TRIM_TIMEOUT = 600       # seconds: one clip, even at PC quality on a slow laptop


def _run(cmd, timeout: float = QUICK_TIMEOUT, **kw):
    """ffmpeg, quietly, at below-normal priority, never longer than `timeout`. A timeout comes back
    as a failed run (returncode -1, stderr "timed out ...") instead of hanging the job."""
    try:
        return subprocess.run([str(c) for c in cmd], capture_output=True, text=True,
                              creationflags=NO_WINDOW | BELOW_NORMAL, timeout=timeout, **kw)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(cmd, -1, "", f"timed out after {timeout:.0f} s")


def encoder(ffmpeg: str, kbps: int = SMALL.kbps) -> list:
    """Best H.264 encoder this ffmpeg has (LGPL builds have OpenH264, not x264)."""
    out = _run([ffmpeg, "-hide_banner", "-encoders"]).stdout
    if re.search(r"\blibx264\b", out):
        return ["-c:v", "libx264", "-preset", "medium", "-b:v", f"{kbps}k", "-maxrate", f"{kbps * 3 // 2}k",
                "-bufsize", f"{kbps * 2}k", "-pix_fmt", "yuv420p"]
    if re.search(r"\blibopenh264\b", out):
        return ["-c:v", "libopenh264", "-b:v", f"{kbps}k", "-pix_fmt", "yuv420p"]
    return ["-c:v", "mpeg4", "-b:v", f"{kbps}k", "-pix_fmt", "yuv420p"]


def probe(ffmpeg: str, path: Path) -> dict:
    """What `ffmpeg -i` says about a clip: codec, w, h, fps, seconds, audio."""
    err = _run([ffmpeg, "-hide_banner", "-i", path]).stderr
    info = {"codec": "", "w": 0, "h": 0, "fps": 0.0, "seconds": 0.0, "audio": "Audio:" in err}
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", err)
    if m:
        info["seconds"] = int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3])
    m = re.search(r"Video: (\w+).*?, (\d{2,5})x(\d{2,5})", err)
    if m:
        info.update(codec=m[1], w=int(m[2]), h=int(m[3]))
    m = re.search(r"([\d.]+) fps", err)
    if m:
        info["fps"] = float(m[1])
    return info


def small_enough(info: dict, settings: VideoSettings = VideoSettings()) -> bool:
    """Already a fitted loop for these settings: nothing to do."""
    bw, bh = settings.profile.box
    return (info["codec"] == "h264" and 0 < max(info["w"], info["h"]) <= max(bw, bh)
            and 0 < min(info["w"], info["h"]) <= min(bw, bh)
            and 0 < info["fps"] <= settings.profile.fps + 0.5 and 0 < info["seconds"] <= settings.seconds + 1
            and (settings.sound or not info["audio"]))


def black_ends(stderr: str) -> list:
    """End times of the black stretches ffmpeg's blackdetect reported."""
    return [float(x) for x in re.findall(r"black_end:\s*([\d.]+)", stderr)]


def choose_start(total: float, seconds: float, blacks: list) -> float:
    """Where the loop starts: after the last black stretch ending in the first INTRO_MAX s,
    else SKIP_LONG s into a clip that's much longer than the loop, else the start; never so
    late that the loop runs past the end."""
    if total and total <= seconds + 0.5:
        return 0.0
    early = [b for b in blacks if 0 < b <= INTRO_MAX]
    start = max(early) + 0.2 if early else (SKIP_LONG if total > seconds + 10 else 0.0)
    if total:
        start = min(start, max(0.0, total - seconds))
    return round(start, 2)


def pick_start(ffmpeg: str, src: Path, total: float, seconds: float) -> float:
    if total and total <= seconds + 0.5:
        return 0.0
    done = _run([ffmpeg, "-hide_banner", "-nostdin", "-t", INTRO_LOOK, "-i", src, "-an", "-sn",
                 "-vf", "scale=64:-2,blackdetect=d=0.2:pix_th=0.10", "-f", "null", "-"])
    return choose_start(total, seconds, black_ends(done.stderr))


def video_command(ffmpeg: str, src: Path, dst: Path, enc: list, settings: VideoSettings = None,
                  start: float = 0.0, total: float = 0.0, cover: bool = False) -> list:
    """cover=True: an animated cover, already a designed loop: no fades. Either way the picture
    fits the profile's box by its LONG side, so a portrait cover stays portrait (600x900 -> 214x320
    Small), and a landscape clip is as before (1920x1080 -> 320x180)."""
    settings = settings or VideoSettings(seconds=VIDEO_SECONDS)
    long_side, short_side = max(settings.profile.box), min(settings.profile.box)
    dur = settings.seconds if not total else max(0.5, min(settings.seconds, total - start))
    fit = (f"scale='if(gte(iw,ih),min({long_side},iw),-2)':'if(gte(iw,ih),-2,min({long_side},ih))',"
           f"scale='if(gte(iw,ih),-2,min({short_side},iw))':'if(gte(iw,ih),min({short_side},ih),-2)'")
    vf = f"fps={settings.profile.fps},{fit},scale=trunc(iw/2)*2:trunc(ih/2)*2"
    if not cover:
        vf += f",fade=t=in:st=0:d={FADE},fade=t=out:st={max(0.0, dur - FADE):.2f}:d={FADE}"
    audio = (["-c:a", "aac", "-b:a", f"{AUDIO_KBPS}k",
              "-af", f"afade=t=in:st=0:d={FADE},afade=t=out:st={max(0.0, dur - FADE):.2f}:d={FADE}"]
             if settings.sound else ["-an"])
    return [ffmpeg, "-v", "error", "-y", "-ss", f"{start:.2f}", "-t", f"{dur:.2f}", "-i", src, "-sn",
            "-vf", vf, *audio, *enc, "-movflags", "+faststart", dst]


def trim(ffmpeg: str, src: Path, dst: Path, settings: VideoSettings, enc: list | None = None,
         cover: bool = False) -> str:
    """src -> a fitted loop at dst (written as .part first). "" when it worked, else the reason.
    cover=True: an animated cover (start at 0, no intro search, no fades, never any sound)."""
    enc = enc or encoder(ffmpeg, settings.profile.kbps)
    total = probe(ffmpeg, src)["seconds"]
    if cover:
        settings = VideoSettings(settings.profile, settings.seconds, False, settings.keep_originals)
    start = 0.0 if cover else pick_start(ffmpeg, src, total, settings.seconds)
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.stem + ".part.mp4")
    done = _run(video_command(ffmpeg, src, tmp, enc, settings, start, total, cover), timeout=TRIM_TIMEOUT)
    if done.returncode != 0 or not tmp.is_file() or tmp.stat().st_size < 1024:
        tmp.unlink(missing_ok=True)
        return (done.stderr.strip() or "no output")[:160]
    from cartshelf import safe_fs
    safe_fs.replace(tmp, dst)   # retried: Windows may hold the file a moment
    return ""


def fresh_files(card, since: float) -> list:
    """Pictures in CartShelf's download folders written at or after `since` (this run's)."""
    out = []
    for sub in KIND_DIRS.values():
        root = card.data / sub
        if root.is_dir():
            out += [f for f in root.rglob("*") if f.suffix.lower() in (".png", ".jpg")
                    and f.parent.name != "ports"      # Ports carts keep the shell's 600x900
                    and f.is_file() and f.stat().st_mtime >= since - 2]
    return out


def _key(p: Path) -> list:
    st = p.stat()
    return [st.st_size, st.st_mtime_ns]


def _under(p: Path, root: Path) -> bool:
    try:
        Path(os.path.abspath(p)).relative_to(os.path.abspath(root))
        return True
    except ValueError:
        return False


class FormatJob(_Job):
    def __init__(self, card, pictures: bool = True, videos: bool = True, fresh=(),
                 ffmpeg: str | None = None, systems: list | None = None,
                 settings: VideoSettings | None = None, gate=None):
        super().__init__()
        self.card = card
        self.do_pictures = pictures
        self.ffmpeg = ffmpeg if ffmpeg is not None else (find_ffmpeg() if videos else None)
        self.want_videos = videos
        self.do_videos = videos and bool(self.ffmpeg)
        self.fresh = {os.path.normcase(os.path.abspath(p)) for p in fresh}
        self.systems = systems
        self.settings = settings or VideoSettings()
        self.gate = gate or (lambda: None)
        self.stats = {"pictures": 0, "videos": 0, "kept": 0, "failed": 0}

    def _systems(self):
        from .cards import systems_for
        return [s for s in systems_for(self.card) if not self.systems or s.id in self.systems]

    def run(self):
        p = self.progress = Progress()
        try:
            games = [g for s in self._systems()
                     for g in scan_system(s, self.card.roms, self.card.data / "labels")]
        except OSError as exc:
            p.message, p.finished = f"Card problem: {exc}", True
            self.stopped(exc)
            return
        p.total = len(games)
        vdir = self.card.data / "videos"
        try:
            fitted = json.loads((vdir / FITTED).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            fitted = {}
        self.clips = Clips(vdir)
        enc = encoder(self.ffmpeg, self.settings.profile.kbps) if self.do_videos else []
        if self.do_pictures:
            from . import carts
            carts.init()
        for game in games:
            if self.cancelled:
                p.message = "Stopped"
                break
            self.gate()
            p.current = game.title
            try:
                if self.do_pictures:
                    self._pictures(game)
                if self.do_videos and game.video:
                    self._video(game, vdir, fitted, enc)
            except OSError as exc:
                self.stats["failed"] += 1
                self.say(f"{game.title}: {exc}")
                self.failed(game.title, exc)
            p.done += 1
        self.clips.save()
        if self.do_videos and fitted:
            vdir.mkdir(parents=True, exist_ok=True)
            (vdir / FITTED).write_text(json.dumps(fitted, indent=0), encoding="utf-8")
        s = self.stats
        if not p.message:
            p.message = (f"Fitted {s['pictures']} pictures, {s['videos']} videos"
                         + (f", {s['failed']} failed" if s["failed"] else ""))
            if self.want_videos and not self.ffmpeg:
                p.message += " (videos skipped: no ffmpeg)"
        p.current = ""
        p.finished = True

    # -- pictures ---------------------------------------------------------------
    def _pictures(self, game):
        import pygame
        from cartshelf import one_pixel  # noqa: F401 - the guard round pygame's smoothscale
        stem = rom_stem(game.path)
        limit = self.settings.profile.pic_max
        for kind, path in game.choices:
            if kind not in KIND_DIRS or Path(path) == game.path:
                continue          # alt art is cut to size already; a PICO-8 cart is the game
            path = Path(path)
            fresh = os.path.normcase(os.path.abspath(path)) in self.fresh
            ours = _under(path, self.card.data)
            if ours and not fresh:
                continue          # CartShelf's own folder: someone put it there on purpose
            img = pygame.image.load(str(path))
            w, h = img.get_size()
            if max(w, h) <= limit:
                continue
            folder = path.parent if fresh else self.card.data / KIND_DIRS[kind] / game.system.id
            if not fresh and any((folder / (stem + e)).is_file() for e in (".png", ".jpg")):
                continue          # CartShelf already has its own picture of that kind
            # judged on the original: smoothscale leaves alpha 253 on fully opaque pictures
            opaque = ((not img.get_flags() & pygame.SRCALPHA and img.get_colorkey() is None)
                      or pygame.mask.from_surface(img, 250).count() == w * h)
            k = limit / max(w, h)
            img = pygame.transform.smoothscale(img.convert_alpha(),
                                               (max(1, round(w * k)), max(1, round(h * k))))
            dst = folder / (stem + (".jpg" if opaque else ".png"))
            folder.mkdir(parents=True, exist_ok=True)
            tmp = dst.with_name(dst.stem + ".part" + dst.suffix)
            pygame.image.save(img if not opaque else img.convert(), str(tmp))
            from cartshelf import safe_fs
            safe_fs.replace(tmp, dst)   # retried: Windows may hold the file a moment
            for other in (".png", ".jpg"):
                if fresh and other != dst.suffix:
                    (folder / (stem + other)).unlink(missing_ok=True)
            self.stats["pictures"] += 1

    # -- videos -----------------------------------------------------------------
    def _video(self, game, vdir, fitted, enc):
        src = Path(game.video)
        stem = rom_stem(game.path)
        dst = vdir / game.system.id / (stem + ".mp4")
        rel = f"{game.system.id}/{stem}.mp4"
        clips = self.clips
        src = clips.beside(rel) or src          # your own clip wins over the helper's .mp4 beside it
        inside = _under(src, vdir)
        own, made = clips.own(rel), clips.is_made(rel)
        if inside and src.suffix.lower() == ".mp4" and dst.is_file() and fitted.get(rel) == _key(dst):
            self.stats["kept"] += 1
            return
        if not inside and dst.is_file():
            return                # CartShelf already has its own clip for this game
        if src.suffix.lower() == ".mp4" and small_enough(probe(self.ffmpeg, src), self.settings):
            if inside:
                fitted[rel] = _key(src)
            self.stats["kept"] += 1
            return
        same = os.path.normcase(os.path.abspath(src)) == os.path.normcase(os.path.abspath(dst))
        if inside and self.settings.keep_originals:
            clips.keep_copy(src, game.system.id)
        kept = None
        if not same and dst.is_file() and not clips.is_made(rel):
            kept = clips.keep_copy(dst, game.system.id)     # perhaps another clip of yours: never lost
        why = trim(self.ffmpeg, src, dst, self.settings, enc)
        if why:
            if kept:
                kept.unlink(missing_ok=True)
            self.stats["failed"] += 1
            self.say(f"{game.title}: video not converted ({why})")
            self.failed(game.title, problems.convert_reason(why))
            return
        if inside and not same:   # e.g. an own .mkv beside the new .mp4: out of CartShelf's way
            src.unlink(missing_ok=True)
        fitted[rel] = _key(dst)
        if own or not inside:
            clips.disown(rel)
        elif made:                # an unclear old cover stays unclear
            clips.add(rel)
        self.stats["videos"] += 1
