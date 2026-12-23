"""The picture sites' log-ins (<data_dir>/accounts.json), moved out of scraper.py (R1, manager 2026-12-03).

App loads them at every start (art_menus.load_accounts). From scraper.py that import also loaded the whole network stack
(http.client, urllib.request, ssl, the email package ...): ~60 ms on the PC, most of the SP's 906 ms "renderer" start-up
step. Here it is a JSON read only; the network code is imported when art is downloaded or a sign-in is tested.
scraper.Accounts is this class, as before. No network module is loaded from here (tests/test_no_network_at_start.py).

The file holds passwords: plain text, chmod 600 where the filesystem allows; its contents are never logged.
"""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path

from .record import field, record

log = logging.getLogger("cartshelf.scraper")   # (its lines read as they did from scraper.py)


@record
class Accounts:
    ss_user: str = ""
    ss_password: str = ""
    ss_devid: str = ""
    ss_devpassword: str = ""
    tgdb_key: str = ""
    sgdb_key: str = ""                       # the person's own SteamGridDB key (posters only, sgdb_art.py)
    path: Path | None = field(default=None, repr=False)

    FIELDS = ("ss_user", "ss_password", "ss_devid", "ss_devpassword", "tgdb_key", "sgdb_key")

    @classmethod
    def load(cls, path: Path) -> "Accounts":
        acc = cls(path=path)
        from . import safe_fs
        try:
            raw = safe_fs.read_json(path, keeps=True)
        except FileNotFoundError:
            return acc
        except (OSError, ValueError) as exc:
            log.error("accounts.json unreadable: %s", exc)
            return acc
        for key in cls.FIELDS:
            if isinstance(raw.get(key), str):
                setattr(acc, key, raw[key])
        return acc

    def save(self, new: bool = False) -> bool:
        """False = not saved (the person is told). `new`: a damaged file gives way to a new one (App.sign_out)."""
        if self.path is None:
            return True
        # keep what else is in the file (RetroAchievements' ra_user / ra_key, ra_progress.py, 2026-11-22):
        # only the scraper's own fields are written over
        from . import safe_fs
        try:
            try:
                data = {} if new else safe_fs.read_json(self.path)
            except (FileNotFoundError, ValueError):
                data = {}
            if new:
                safe_fs.forget(self.path)
            if not isinstance(data, dict):
                data = {}
            data.update({k: getattr(self, k) for k in self.FIELDS})
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
            try:
                os.chmod(tmp, 0o600)
            except OSError:
                pass
            safe_fs.replace(tmp, self.path)   # retried: Windows may hold the file a moment
            safe_fs.save_worked(self.path)
            return True
        except OSError as exc:         # one that can't be read isn't written over (RetroAchievements' log-in is in it too)
            log.error("accounts.json not saved: %s", exc)
            safe_fs.save_failed(self.path)
            try:
                self.path.with_suffix(".tmp").unlink(missing_ok=True)      # log-ins under another name: never left behind
            except OSError:
                pass
            return False

    def clear(self) -> None:
        for key in self.FIELDS:
            setattr(self, key, "")

    @property
    def dev_id(self) -> str:
        """The developer ID sent to ScreenScraper: the one typed on Accounts, else this build's own (ss_app.py)."""
        return self.ss_devid if self.ss_devid and self.ss_devpassword else self.builtin()[0]

    @property
    def dev_password(self) -> str:
        return self.ss_devpassword if self.ss_devid and self.ss_devpassword else self.builtin()[1]

    @staticmethod
    def builtin() -> tuple:
        from . import ss_app
        return ss_app.load()

    @property
    def has_builtin(self) -> bool:
        return all(self.builtin())

    @property
    def ss_ready(self) -> bool:
        """A developer ID to send (typed or this build's): enough to test a sign-in."""
        return bool(self.dev_id and self.dev_password)

    @property
    def ss_use(self) -> bool:
        """Download art asks ScreenScraper: with an ID typed here, or with this build's ID once the user has added their own
        screenscraper.fr account (their quota, not the app's: what CartShelf's ID request promised; others get libretro)."""
        own = bool(self.ss_devid and self.ss_devpassword)
        return own or bool(self.has_builtin and self.ss_user and self.ss_password)

    @property
    def tgdb_ready(self) -> bool:
        return bool(self.tgdb_key)
