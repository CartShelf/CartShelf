"""Download art by itself while a page is open: it doesn't wait for it to close."""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf.app import App  # noqa: E402


class ArtWhileAPageIsOpen(unittest.TestCase):
    """A later start: its rescan is over, and the first page (or any other) is still open."""

    def app(self, changed):
        game = mock.Mock(key="nes:One.nes", uri="")
        a = mock.Mock(spec=App, _quiet={"result": {"nes": [game]}, "done": True, "base": 1, "changed": changed},
                      _quiet_steps=None, library=1, job=None, scanning=None,
                      pending=None, playing=None, accounts=mock.Mock(ss_use=False), _auto_art_at=0.0, _auto_art_seen=set(), _art_rescan=False,
                      cfg=mock.Mock(auto_art=True, dry_run=False), _signin_result=None, _auto_art_found=0)
        a._quiet_ok.return_value = False
        a._asked_now.return_value = set()
        a.all_games.return_value = [game]
        return a

    def test_nothing_changed(self):
        a = self.app([])
        App._finish_quiet_scan(a)
        self.assertIsNone(a._quiet)

    def test_new_shelves_wait_but_the_art_does_not(self):
        a = self.app(["nes:One.nes"])
        App._finish_quiet_scan(a)
        self.assertIsNotNone(a._quiet)
        with mock.patch("cartshelf.scraper.ScrapeJob") as job:
            App._auto_art(a, 1.0)
        self.assertEqual([g.key for g in job.call_args[0][0]], ["nes:One.nes"])
        a._quiet["done"] = False
        a.job, a._auto_art_at, a._auto_art_seen = None, 0.0, set()
        with mock.patch("cartshelf.scraper.ScrapeJob") as job:
            App._auto_art(a, 1.0)
        job.assert_not_called()

    def test_found_art_is_shown_after_them(self):
        a = self.app(["nes:One.nes"])
        a.job = mock.Mock(auto=True, asked=[], progress=mock.Mock(finished=True, found=1, message=""))
        App._poll_art(a)
        a._start_quiet_scan.assert_not_called()
        a._quiet = None
        App._poll_art(a)
        a._start_quiet_scan.assert_called_once()
        self.assertFalse(a._art_rescan)


if __name__ == "__main__":
    unittest.main()
