"""The graphics chip's speeds and the governors as before a game (2026-12-28, SP 4: something had left the graphics chip's lowest speed at
its top one, 696 MHz; every shelf and every game after it ran hotter, and a port's own slower steps were refused under it).

cpu_boost.py does this for the processor's lowest and highest speed; here is the rest a port may set: every devfreq device's governor,
min_freq and max_freq, and the processor's governor. Noted just before a game, one "path value" a line, in a file in /tmp (gone at a
reboot); written back after it where they differ, however it ended: by the start loop (cartshelf-loop.sh, game_speeds_back) or by CartShelf
itself for a game it stayed open for. A note still there belongs to a game that was never cleaned up after: it is kept, not written over.
The first start since power-on also notes the lowest speeds (`normal`): a lowest one above that, before a game or on the resting menu,
was left behind and goes back to it. Knulli and CartShelf have no setting for the graphics chip, so nobody's choice is lost."""
from __future__ import annotations

import logging
from pathlib import Path

log = logging.getLogger(__name__)

GPUS = "/sys/class/devfreq"


class Speeds:
    def __init__(self, note, normal, gpus=GPUS, policy=None):
        self.note_path, self.normal_path, self.gpus = Path(note), Path(normal), Path(gpus)
        self.policy = Path(policy) if policy else None

    def now(self) -> dict:
        """{path: value} of all that is looked after, governors first (a new governor may set its own speeds)."""
        try:
            devices = sorted(self.gpus.iterdir())
        except OSError:
            devices = []
        paths = [d / "governor" for d in devices] + ([self.policy / "scaling_governor"] if self.policy else [])
        paths += [d / n for d in devices for n in ("min_freq", "max_freq")]
        return {str(p): v for p in paths if (v := _read(p))}

    def first_start(self) -> None:
        """The lowest speeds at the first start since power-on (a game still to be cleaned up after: its note's)."""
        if self.normal_path.exists():
            return
        self._write(self.normal_path, {p: v for p, v in {**self.now(), **(self._noted(self.note_path) or {})}.items() if _lowest(p)})

    def before_game(self) -> None:
        self._put(self._left(), "before a game")     # (it would start hot, and its own slower steps would be refused)
        if self._noted(self.note_path):
            return
        self._write(self.note_path, {**self.now(), **self._left()})

    def after_game(self, when: str) -> None:
        want = self._noted(self.note_path)
        if want and self._put(want, when):
            self.note_path.unlink(missing_ok=True)

    def at_rest(self) -> None:
        self.after_game("at rest, after a game that wasn't cleaned up after")
        self._put(self._left(), "at rest")

    def _left(self) -> dict:
        """The lowest speeds that stand above the normal ones, with the normal value."""
        out, normal = {}, self._noted(self.normal_path) or {}
        for p, v in self.now().items():
            if _lowest(p) and p in normal and v.isdigit() and normal[p].isdigit() and int(v) > int(normal[p]):
                out[p] = normal[p]
        return out

    def _put(self, want: dict, when: str) -> bool:
        """Written where they differ; twice, as a lowest speed over the highest is refused until the other one has moved."""
        was = {p: _read(p) for p in want}
        for _ in range(2):
            for p, v in want.items():
                if _read(p) not in ("", v):
                    try:
                        Path(p).write_text(v)
                    except OSError as exc:
                        log.debug("%s = %s refused: %s", p, v, exc)
        left = [p for p, v in want.items() if _read(p) not in ("", v)]
        for p, v in want.items():
            if was[p] not in ("", v):
                log.warning("speed %s %s: %s (was left at %s)", "not put back" if p in left else "put back", when, f"{_name(p)} {v}", was[p])
        return not left

    @staticmethod
    def _noted(path) -> dict | None:
        try:
            pairs = [line.rsplit(" ", 1) for line in path.read_text().splitlines()]
        except (OSError, ValueError):
            return None
        return {p[0]: p[1] for p in pairs if len(p) == 2 and p[1]} or None

    @staticmethod
    def _write(path, values: dict) -> None:
        if not values:
            return
        try:
            path.write_text("".join(f"{p} {v}\n" for p, v in values.items()))
        except OSError as exc:                       # never in a game's way
            log.warning("speeds not noted: %s", exc)


def _read(path) -> str:
    try:
        v = Path(path).read_text().strip()
    except (OSError, ValueError):
        return ""
    return v if v and not any(c.isspace() for c in v) else ""


def _lowest(path: str) -> bool:
    return path.endswith("/min_freq")


def _name(path: str) -> str:
    return "/".join(path.split("/")[-2:])
