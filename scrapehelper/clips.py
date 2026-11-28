"""Whose clip is it? Your own clips always win and are never downloaded over (owner, 2026-11-23).

The helper only ever writes videos/<shelf>/<name>.mp4. It remembers each one it downloaded or made
(videos/_helper.json: size and date). Everything else in videos/ is the user's own: any .mkv / .webm /
.avi, and any .mp4 that isn't exactly the file the helper left there (so pasting your own clip over one of
its covers makes it yours). A clip from before this list existed counts as the user's own too.

An animated cover made before the list is the one unclear case: it may be replaced by a real video, but a
copy is kept in videos/_originals/ first.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

MADE = "_helper.json"
ORIGINALS = "_originals"
OWN_EXTS = (".mkv", ".webm", ".avi")      # the helper never writes these
DATE_SLACK_S = 3                          # SD cards keep dates coarsely


def _load(f: Path) -> dict:
    try:
        raw = json.loads(f.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except (OSError, ValueError):
        return {}


class Clips:
    def __init__(self, vdir: Path):
        self.vdir = Path(vdir)
        self.made = _load(self.vdir / MADE)
        self.covers = _load(self.vdir / "_animated.json")
        self.dirty = False

    def beside(self, rel: str) -> Path | None:
        """The user's clip in another format than the helper's .mp4, or None."""
        mp4 = self.vdir / rel
        return next((f for e in OWN_EXTS if (f := mp4.with_suffix(e)).is_file()), None)

    def is_made(self, rel: str) -> bool:
        """The .mp4 there is exactly the one the helper left."""
        want = self.made.get(rel)
        try:
            st = (self.vdir / rel).stat()
            return bool(want) and st.st_size == want[0] and abs(st.st_mtime - want[1]) <= DATE_SLACK_S
        except (OSError, TypeError, ValueError, IndexError, KeyError):
            return False

    def unclear(self, rel: str) -> bool:
        """A cover from before the list: probably the helper's, not certainly."""
        return rel in self.covers and rel not in self.made and (self.vdir / rel).is_file()

    def own(self, rel: str) -> bool:
        if self.beside(rel):
            return True
        return (self.vdir / rel).is_file() and not self.is_made(rel) and not self.unclear(rel)

    def add(self, rel: str) -> None:
        try:
            st = (self.vdir / rel).stat()
        except OSError:
            return
        self.made[rel] = [st.st_size, st.st_mtime]
        self.dirty = True

    def disown(self, rel: str) -> None:
        """The .mp4 there is the user's: a listed entry that matches no file (so an old cover's record
        can't make it unclear)."""
        if rel in self.covers or rel in self.made:
            self.made[rel] = [-1, 0]
            self.dirty = True

    def save(self) -> None:
        if not self.dirty:
            return
        from cartshelf import safe_fs
        self.vdir.mkdir(parents=True, exist_ok=True)
        tmp = self.vdir / (MADE + ".part")
        tmp.write_text(json.dumps(self.made, indent=0, ensure_ascii=False), encoding="utf-8")
        safe_fs.replace(tmp, self.vdir / MADE)
        self.dirty = False

    def keep_copy(self, src: Path, shelf: str) -> Path:
        """A copy in videos/_originals/<shelf>/, never over another one there."""
        folder = self.vdir / ORIGINALS / shelf
        folder.mkdir(parents=True, exist_ok=True)
        dst, n = folder / src.name, 2
        while dst.exists():
            dst, n = folder / f"{src.stem} ({n}){src.suffix}", n + 1
        shutil.copy2(str(src), str(dst))
        return dst
