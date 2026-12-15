"""Covers the user picked on the Choose page: saved where CartShelf already looks, kept on re-runs, undone on request
(owner's OK of the plan, 2026-11-25; plan part 4).

  A game with no art:   the pick becomes its box art, boxart/<system>/<stem>.png|jpg (kind "label" / "cart" from a
                        ScreenScraper label scan / cart photo go to labels/ / cartphotos/). CartShelf shows it by itself.
  A game that has art:  the pick goes to altart/<system>/<stem>/helper-<source id>.png|jpg, which the Cart Editor lists
                        ("Alt art 2 / 4"), and becomes the game's label in theme.json, exactly as the Cart Editor writes
                        it (cart_games[key]["label"] = the picture's path as CartShelf sees it, "label_shape" = the cart's
                        shape). theme.json is only written while CartShelf isn't running there (it keeps it in memory and
                        saves over it); otherwise the pick waits (`pending`) and the page says to close CartShelf.
Ledger: <data>/scrapehelper_picks.json {game key: {...}}: what was picked, from where (source, author, public link; never
an address with a log-in), the file, the label the game had before, or {"none": true} for "Nothing for this one".
Undo puts the earlier label back only while the label is still our pick (else the user changed it in the Cart Editor:
theirs stays), and removes our picture only while it is unchanged and nothing else uses it.
A re-run never replaces a pick, also with "Replace pictures I already have" (picked_keys()).
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from cartshelf import scraper
from cartshelf.library import rom_stem

LEDGER = "scrapehelper_picks.json"
HANDHELD_DATA = "/userdata/system/cartshelf"           # where a card's data folder is, seen from the handheld
HANDHELD_OLD = "/userdata/system/retroshelf"           # OLD-NAME: a card not moved yet, and paths saved before the move


def _load(path: Path) -> dict:
    """A JSON file as CartShelf reads it (a mark before the text is fine); {} when missing or unreadable."""
    got = _read(path)
    return got if got is not None else {}


def _read(path: Path):
    """The file's settings; {} when it isn't there; None when it is there but can't be read (then nothing may be
    written over it: it would lose everything else in it)."""
    from cartshelf import safe_fs
    try:
        return safe_fs.read_json(path)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        return None


def _write_json(path: Path, data: dict, indent=1) -> None:
    from cartshelf import safe_fs
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    tmp.write_text(json.dumps(data, indent=indent, ensure_ascii=False), encoding="utf-8")
    safe_fs.replace(tmp, path)


def device_path(card, path: Path) -> str:
    """A picture's path as CartShelf on that place sees it: the handheld's for a card, this PC's own for the PC place."""
    if getattr(card, "kind", "card") == "pc":
        return str(Path(path))
    rel = Path(os.path.relpath(path, card.data)).as_posix()
    return f"{handheld_data(card)}/{rel}"


def handheld_data(card) -> str:
    """The card's data folder as the handheld names it: the old one while the card still uses it (not moved yet)."""
    return HANDHELD_OLD if Path(card.data).name == "retroshelf" else HANDHELD_DATA  # OLD-NAME


def cartshelf_running(card, ask=None) -> bool:
    """CartShelf could be holding this place's theme.json: only on this PC (a card in the PC isn't in the handheld).
    Asked through CartShelf's named mutex (cartshelf/pc/running.py: no process is listed). When Windows can't say, it
    counts as running: the pick waits rather than risk being saved over."""
    if getattr(card, "kind", "card") != "pc":
        return False
    if ask is None:
        from cartshelf.pc import running
        ask = running.is_running
    return ask() is not False


class Picks:
    def __init__(self, card, running=None):
        self.card = card
        self.file = Path(card.data) / LEDGER
        self.entries = _load(self.file)
        self.running = running or (lambda: cartshelf_running(card))

    # -- what is there ---------------------------------------------------------------------------------------------
    def get(self, key: str) -> dict:
        e = self.entries.get(key)
        return e if isinstance(e, dict) else {}

    def picked_keys(self) -> set:
        return {k for k, e in self.entries.items() if isinstance(e, dict) and (e.get("file") or e.get("none"))}

    def pending(self) -> list:
        return [k for k, e in self.entries.items() if isinstance(e, dict) and e.get("pending")]

    def save(self) -> None:
        _write_json(self.file, self.entries)

    # -- picking -----------------------------------------------------------------------------------------------------
    def pick(self, game, cand, has_art: bool) -> str:
        """Save `cand` (candidates.Candidate, its picture fetched) for `game`. Returns what the page says."""
        data = cand.full()
        stem = rom_stem(game.path)
        labels = Path(self.card.data) / "labels"
        old = self.get(game.key)
        if old.get("file"):
            self.undo(game)                    # one pick per game: the last one wins, the earlier one is undone first
        if not has_art:
            path = scraper.save_label(labels, game, data, cand.kind)
            entry = {"file": self._rel(path), "where": "main"}
            said = "Saved. CartShelf shows it after START › Rescan games."
        else:
            ext = scraper.image_ext(data)
            folder = Path(self.card.data) / "altart" / game.system.id / stem
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / f"helper-{cand.ident}{ext}"
            tmp = folder / f"helper-{cand.ident}.part{ext}"
            tmp.write_bytes(data)
            from cartshelf import safe_fs
            safe_fs.replace(tmp, path)
            entry = {"file": self._rel(path), "where": "alt", "label": device_path(self.card, path),
                     "shape": game.system.media}
            said = self._set_label(game.key, entry)
        st = path.stat()
        entry.update({"source": cand.source, "what": cand.what, "name": cand.name, "author": cand.author,
                      "link": cand.link, "bytes": st.st_size, "mtime": st.st_mtime, "date": time.strftime("%Y-%m-%d")})
        self.entries[game.key] = entry
        self._manifest(path, add=True)
        self.save()
        return said

    def nothing(self, game) -> None:
        """"Nothing for this one": not listed again."""
        if self.get(game.key).get("file"):
            self.undo(game)
        self.entries[game.key] = {"none": True, "date": time.strftime("%Y-%m-%d")}
        self.save()

    def _rel(self, path) -> str:
        return Path(os.path.relpath(path, self.card.data)).as_posix()

    def _manifest(self, path, add: bool) -> None:
        from . import tidy
        m = tidy.Manifest(self.card)
        (m.add(path, "pick") if add else m.forget(path))
        try:
            m.save()
        except OSError:
            pass

    # -- theme.json ----------------------------------------------------------------------------------------------------
    def _theme_file(self) -> Path:
        return Path(self.card.data) / "theme.json"

    def _set_label(self, key: str, entry: dict) -> str:
        if self.running():
            entry["pending"] = True
            return "Saved, but CartShelf is open: close it and press Put picks on."
        theme = _read(self._theme_file())
        if theme is None:
            entry["pending"] = True
            return "Saved, but theme.json can't be read, so it wasn't changed: the pick waits (Put picks on)."
        games = theme.setdefault("cart_games", {})
        if not isinstance(games, dict):
            games = theme["cart_games"] = {}
        own = games.get(key) if isinstance(games.get(key), dict) else {}
        entry["before"] = {k: own[k] for k in ("label", "label_shape") if k in own}
        own = dict(own)
        own["label"], own["label_shape"] = entry["label"], entry["shape"]
        games[key] = own
        self._backup()
        _write_json(self._theme_file(), theme)
        entry.pop("pending", None)
        return "Saved as this game's label. CartShelf shows it after START › Rescan games."

    def _backup(self) -> None:
        """The theme.json from before the helper's first pick, kept once beside it."""
        f, b = self._theme_file(), Path(self.card.data) / "theme.json.before-helper-picks"
        if f.is_file() and not b.exists():
            try:
                b.write_bytes(f.read_bytes())
            except OSError:
                pass

    def apply_pending(self) -> int:
        """Put waiting picks into theme.json now (CartShelf is closed). Returns how many."""
        if self.running():
            return 0
        n = 0
        for key in self.pending():
            e = self.entries[key]
            if (Path(self.card.data) / e.get("file", "")).is_file():
                self._set_label(key, e)
                n += 0 if e.get("pending") else 1
        if n:
            self.save()
        return n

    # -- undo ----------------------------------------------------------------------------------------------------------
    def undo(self, game) -> str:
        e = self.get(game.key)
        if not e:
            return ""
        if e.get("where") == "alt" and not e.get("pending"):
            if self.running():
                return "Close CartShelf first: it would save over the change."
            theme = _read(self._theme_file())
            if theme is None:
                return "theme.json can't be read: nothing was changed."
            own = (theme.get("cart_games") or {}).get(game.key)
            if isinstance(own, dict) and own.get("label") == e.get("label"):      # still ours: put the earlier one back
                for k in ("label", "label_shape"):
                    own.pop(k, None)
                own.update(e.get("before") or {})
                if not own:
                    theme["cart_games"].pop(game.key, None)
                _write_json(self._theme_file(), theme)
        path = Path(self.card.data) / e.get("file", "")
        if e.get("file") and self._unchanged(path, e) and not self._in_theme(path):
            try:
                path.unlink()
                self._manifest(path, add=False)
            except OSError:
                pass
        self.entries.pop(game.key, None)
        self.save()
        return "Undone."

    @staticmethod
    def _unchanged(path: Path, e: dict) -> bool:
        try:
            st = path.stat()
        except OSError:
            return False
        return st.st_size == e.get("bytes") and abs(st.st_mtime - float(e.get("mtime", 0))) <= 3

    def _in_theme(self, path: Path) -> bool:
        want = device_path(self.card, path)
        games = _load(self._theme_file()).get("cart_games") or {}
        return any(isinstance(v, dict) and v.get("label") == want for v in games.values())
