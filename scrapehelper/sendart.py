"""Send to your phone: a folder CartShelf for Android reads, made from this place's art (owner, 2026-11-25; the layout
agreed with the Android session: its plan android-no-art-download-2026-11-25.md, part 9).

    <where the user picks>/RetroShelf/  [RENAME-STEP2]
        labels/<system>/<game>.png|jpg        boxart/<system>/<game>.png|jpg
        cartphotos/<system>/<game>.png|jpg    cartphotos/<system>/<game>/<any>.png|jpg
        altart/<system>/<game>/<any>.png|jpg
        shapes/<system>/<game>/wide|tall|square|hero.jpg|png, logo.png, logo.json (src / size / box only)
        videos/<system>/<game>.mp4            only with "Clips too": H.264, at most 150 MB
<game> = the ROM file's name without its ending, as on the PC; systems = CartShelf for Android's own list.

Only the COPY is changed: a picture over 8 MB, 4096 px a side or 16 million pixels is shrunk; its ending follows what it is
(.png / .jpg; .jpeg, .webp and other endings become .png / .jpg, unreadable ones are left out and counted); one picture a
game and kind (.png first, as CartShelf picks); logo.json rewritten for the picture it belongs to. Never: games, log-ins,
keys, settings (theme / config / state / desk / folders / emulators / accounts .json), ledgers, half-written files,
consoles, PC-only shelves. Nothing here touches the network.

Writing: each file under a temporary name, then renamed; nothing is deleted; a different file already there is kept unless
`replace`; then every file is read back and compared (SHA-256). files.txt (names, sizes, hashes) goes BESIDE the folder.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from cartshelf import safe_fs
from cartshelf.library import rom_stem, scan_system

MAX_BYTES, MAX_SIDE, MAX_PIXELS = 8 * 2 ** 20, 4096, 16_000_000
MAX_CLIP = 150 * 2 ** 20
MAX_NAME = 180                       # bytes: a free file name inside altart/<game>/ and cartphotos/<game>/
PER_GAME = 40                        # pictures in altart/<game>/ and cartphotos/<game>/ together: the phone's page's limit
# The phone's / TV's Add games and art over Wi-Fi page takes this folder (android/wifi_art.py, on main since 8588edd) once the
# devices have that build. On since 2026-11-28 (the owner's phone check passed: pictures showed without a restart, not in
# the Gallery). Off: the Send page says the page takes no pictures yet.
WIFI_ART = True
KEEP_FREE = 64 * 2 ** 20
FLAT = ("labels", "boxart", "cartphotos")
FOLDERED = ("cartphotos", "altart")
SHAPE_NAMES = ("wide", "tall", "square", "hero")
PIC_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif")
OUT = "RetroShelf"  # RENAME-STEP2


def phone_systems() -> list:
    from cartshelf import systems
    return [s for s in systems.for_build("android")]


@dataclass
class Item:
    rel: str                     # path inside RetroShelf/, with "/"  # RENAME-STEP2
    src: Path | None = None      # copied as it is ...
    data: bytes | None = None    # ... or these bytes (a shrunk / renamed picture, a rewritten logo.json)

    def body(self) -> bytes:
        return self.data if self.data is not None else Path(self.src).read_bytes()

    @property
    def size(self) -> int:
        return len(self.data) if self.data is not None else Path(self.src).stat().st_size


@dataclass
class Plan:
    items: list = field(default_factory=list)
    games: int = 0
    left_out: dict = field(default_factory=dict)       # why -> count

    def skip(self, why: str) -> None:
        self.left_out[why] = self.left_out.get(why, 0) + 1

    @property
    def bytes(self) -> int:
        return sum(i.size for i in self.items)


def _kind(data: bytes) -> str | None:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if data.startswith(b"\xff\xd8"):
        return ".jpg"
    return None


def picture(path: Path) -> tuple:
    """(bytes, ending, (w, h)) of a picture as it goes to the phone, or (None, why, ()) when it can't go."""
    try:
        raw = path.read_bytes()
    except OSError:
        return None, "unreadable", ()
    from . import pictures            # pygame: the built helper has no Pillow
    dims = pictures.header_size(raw)
    if dims and dims[0] * dims[1] > pictures.MAX_DECODE:
        return None, "too big to open", ()
    try:
        surf = pictures.load(raw)
    except pictures.NotAPicture:
        return None, "not a picture", ()
    w, h = surf.get_size()
    ext = _kind(raw)
    if ext and len(raw) <= MAX_BYTES and max(w, h) <= MAX_SIDE and w * h <= MAX_PIXELS:
        return raw, ext, (w, h)
    k = min(1.0, MAX_SIDE / max(w, h), (MAX_PIXELS / (w * h)) ** 0.5)
    if k < 1.0:
        surf = pictures.scaled(surf, w * k, h * k)
    ext = ".png" if pictures.see_through(surf) else ".jpg"
    for _ in range(6):
        data = pictures.encode(surf, ext)
        if len(data) <= MAX_BYTES:
            return data, ext, surf.get_size()
        surf = pictures.scaled(surf, surf.get_width() * 3 // 4, surf.get_height() * 3 // 4)
    return None, "too big", ()


def _ok_name(name: str) -> bool:
    return bool(name) and len(name.encode("utf-8", "surrogatepass")) <= MAX_NAME and not name.startswith(".") \
        and ".part" not in name.casefold() and not name.casefold().endswith(".json")


_LISTED: dict = {}


def _names(folder: Path) -> dict:
    """casefolded name -> file, one listing per folder and plan()."""
    key = str(folder)
    if key not in _LISTED:
        try:
            _LISTED[key] = {p.name.casefold(): p for p in folder.iterdir() if p.is_file()}
        except OSError:
            _LISTED[key] = {}
    return _LISTED[key]


def _first(folder: Path, stem: str) -> Path | None:
    """The picture CartShelf would use for <stem> in a flat folder: .png first, then .jpg (any case), then others."""
    names = _names(folder)
    for ext in (".png", ".jpg", ".jpeg", ".webp"):
        hit = names.get((stem + ext).casefold())
        if hit:
            return hit
    return None


def plan(card, sids=None, clips: bool = False) -> Plan:
    """What goes to the phone for these systems' games on this place."""
    from .cards import systems_for
    from cartshelf.clip_file import video_kind, H264
    phone = {s.id for s in phone_systems()}
    data = Path(card.data)
    p = Plan()
    _LISTED.clear()
    for s in systems_for(card):
        if s.id not in phone or (sids and s.id not in sids):
            continue
        for g in scan_system(s, card.roms, data / "labels"):
            stem, before = rom_stem(g.path), len(p.items)
            pics = {}                                          # source picture path -> (rel, w, h): for logo.json
            for kind in FLAT:
                f = _first(data / kind / s.id, stem)
                if f is not None:
                    _add_pic(p, f, f"{kind}/{s.id}/{stem}", pics)
            extra = 0
            for kind in FOLDERED:
                folder = data / kind / s.id / stem
                for f in sorted(folder.iterdir()) if folder.is_dir() else ():
                    if f.is_file() and f.suffix.casefold() in PIC_EXTS:
                        if not _ok_name(f.name):
                            p.skip("a picture name too long for the phone")
                            continue
                        if extra >= PER_GAME:
                            p.skip(f"a picture over {PER_GAME} for one game")
                            continue
                        before = len(p.items)
                        _add_pic(p, f, f"{kind}/{s.id}/{stem}/{f.stem}", pics)
                        extra += len(p.items) - before
            shapes = data / "shapes" / s.id / stem
            if shapes.is_dir():
                for f in sorted(shapes.iterdir()):
                    if f.is_file() and f.stem.casefold() in SHAPE_NAMES and f.suffix.casefold() in PIC_EXTS:
                        _add_pic(p, f, f"shapes/{s.id}/{stem}/{f.stem.casefold()}", pics)
                    elif f.is_file() and f.name.casefold() == "logo.png":
                        _add_pic(p, f, f"shapes/{s.id}/{stem}/logo", pics, want_png=True)
                logo = shapes / "logo.json"
                if logo.is_file():
                    item = _logo_json(logo, data, s.id, stem, pics)
                    if item is None:
                        p.skip("a logo note whose picture isn't going")
                    else:
                        p.items.append(Item(f"shapes/{s.id}/{stem}/logo.json", data=item))
            if clips:
                f = next((data / "videos" / s.id / (stem + e) for e in (".mp4", ".MP4")
                          if (data / "videos" / s.id / (stem + e)).is_file()), None)
                if f is not None:
                    if f.stat().st_size > MAX_CLIP:
                        p.skip("a clip over 150 MB")
                    elif video_kind(f) not in H264:
                        p.skip("a clip the phone can't show (not H.264)")
                    else:
                        p.items.append(Item(f"videos/{s.id}/{stem}.mp4", src=f))
            if len(p.items) > before:
                p.games += 1
    return p


def _add_pic(p: Plan, f: Path, rel_stem: str, pics: dict, want_png: bool = False) -> None:
    data, ext, size = picture(f)
    if data is None:
        p.skip(f"a picture that is {ext}")
        return
    if want_png and ext != ".png":
        p.skip("a logo that isn't a PNG")
        return
    item = Item(rel_stem + ext, src=f if data == _raw(f) else None, data=None if data == _raw(f) else data)
    p.items.append(item)
    pics[os.path.normcase(str(f))] = (item.rel, size)


def _raw(f: Path) -> bytes:
    try:
        return f.read_bytes()
    except OSError:
        return b""


def _logo_json(logo: Path, data: Path, sid: str, stem: str, pics: dict) -> bytes | None:
    """logo.json for the phone: src / size / box for the picture as it is sent (renamed, shrunk), or None."""
    try:
        raw = json.loads(logo.read_text(encoding="utf-8"))
        src, size, box = str(raw["src"]), [int(v) for v in raw["size"]], [float(v) for v in raw["box"]]
        if len(size) != 2 or len(box) != 4 or min(size) <= 0:
            return None
    except (OSError, ValueError, KeyError, TypeError):
        return None
    for kind in FLAT:
        f = data / kind / sid / src
        hit = pics.get(os.path.normcase(str(f)))
        if hit:
            rel, (w, h) = hit
            kx, ky = w / size[0], h / size[1]
            new = [round(box[0] * kx), round(box[1] * ky), round(box[2] * kx), round(box[3] * ky)]
            return json.dumps({"src": rel.rsplit("/", 1)[1], "size": [w, h], "box": new}).encode("utf-8")
    return None


# -- copying ---------------------------------------------------------------------------------------------------------

@dataclass
class Result:
    written: int = 0
    same: int = 0                   # already there, byte for byte
    kept: list = field(default_factory=list)       # different file already there, kept (rel)
    bad: list = field(default_factory=list)        # read back different (rel)
    stopped: bool = False
    message: str = ""

    @property
    def ok(self) -> bool:
        """Everything is there and checked (nothing to copy is ok too); a copy that didn't start or stopped isn't."""
        return not self.bad and not self.stopped


def removable_drives() -> list:
    """Removable drives on this PC ("E:\\"), for "Copy to a drive"; nothing else is offered."""
    import sys
    if sys.platform != "win32":
        return []
    import ctypes
    import string
    k = ctypes.windll.kernel32
    old = k.SetErrorMode(1)
    try:
        mask = k.GetLogicalDrives()
        return [f"{c}:\\" for i, c in enumerate(string.ascii_uppercase)
                if mask >> i & 1 and c not in "AB" and k.GetDriveTypeW(f"{c}:\\") == 2]
    finally:
        k.SetErrorMode(old)


def copy(p: Plan, target_parent: Path, replace: bool = False, cancelled=lambda: False, progress=lambda done, n: None) -> Result:
    """Write `p` into <target_parent>/RetroShelf, then read it all back. Never deletes; never follows a link out."""  # RENAME-STEP2
    root = Path(target_parent) / OUT
    r = Result()
    try:
        free = shutil.disk_usage(target_parent).free
    except OSError as exc:
        r.message, r.stopped = f"Can't write there: {exc.strerror or exc}", True     # nothing copied: never "ok"
        return r
    if free < p.bytes + KEEP_FREE:
        r.message, r.stopped = f"Not enough space there: {p.bytes / 1e6:.0f} MB needed, {free / 1e6:.0f} MB free.", True
        return r
    sums = {}
    for n, item in enumerate(p.items):
        if cancelled():
            r.stopped, r.message = True, "Stopped. Copy again: what is there is checked, not written twice."
            return r
        dst = _inside(root, item.rel)
        body = item.body()
        sums[item.rel] = hashlib.sha256(body).hexdigest()
        if dst.is_file():
            if _same(dst, sums[item.rel]):
                r.same += 1
                progress(n + 1, len(p.items))
                continue
            if not replace:
                r.kept.append(item.rel)
                progress(n + 1, len(p.items))
                continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_name(dst.name + ".rs-part")
        try:
            tmp.write_bytes(body)
            safe_fs.replace(tmp, dst)
        except OSError as exc:
            tmp.unlink(missing_ok=True)
            r.message = f"Writing stopped: {exc.strerror or exc}. Copy again to carry on."
            r.stopped = True
            return r
        r.written += 1
        progress(n + 1, len(p.items))
    for rel, digest in sums.items():                        # the check: everything that should be there, read back
        if rel in r.kept:
            continue
        if not _same(_inside(root, rel), digest):
            r.bad.append(rel)
    try:
        (Path(target_parent) / "RetroShelf-files.txt").write_text(  # RENAME-STEP2
            "".join(f"{d}  {rel}\n" for rel, d in sums.items()), encoding="utf-8")
    except OSError:
        pass
    n = len(sums) - len(r.kept)
    r.message = (f"Checked: {n} files, all the same." if not r.bad
                 else f"{len(r.bad)} of {n} files are not the same: copy again.")
    return r


def _inside(root: Path, rel: str) -> Path:
    if rel.startswith("/") or ".." in rel.split("/") or ":" in rel:
        raise ValueError("not inside the folder")
    dst = root.joinpath(*rel.split("/"))
    real_root = os.path.realpath(root) if root.exists() else str(root)
    probe = dst
    while not probe.exists() and probe != root and probe.parent != probe:
        probe = probe.parent
    if probe.exists() and not os.path.realpath(probe).startswith(real_root):
        raise ValueError("a link leads out of the folder")
    return dst


def _same(path: Path, digest: str) -> bool:
    try:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest() == digest
    except OSError:
        return False
