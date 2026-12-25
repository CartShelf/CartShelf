"""Cart Editor > Label looks for more labels while it is open (owner 2026-12-24). A fake fetch; made-up names."""
import os
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf import art, label_search, poster_pick, redraw, scraper  # noqa: E402
from tests import test_cart_pick  # noqa: E402


class Slow(test_cart_pick.Fetch):
    """...whose pictures are there while it still runs."""
    def __init__(self, dest):
        super().__init__(dest)
        self.finished = False


class Tests(test_cart_pick.Tests):
    def open(self, wait=True):
        self.app.fx.clear()
        self.app.open_studio()
        st = self.app.studio
        st.sel = st.options().index("printer")
        st.action("a")
        self.until(lambda: st.search is not None and (not wait or not st.search.words))
        return st

    def found(self, st):
        return [st.search.names[p] for k, p in st.choices if p in st.search.names]

    def pick(self, st, i=0):
        st.printer = st.choices.index(("alt", st.search.shown[i]))
        cut = st.search.shown[i]
        st.action("a")
        self.until(lambda: st.search.putting is None)
        return cut

    def test_the_games_own_first_then_what_fits_as_it_comes(self):
        own = None
        with mock.patch.object(scraper, "fetch_art", lambda app, game, kinds, dest, more=False, fan_made_kinds=None: Slow(dest)):
            self.app.fx.clear()
            self.app.open_studio()
            own = list(self.app.studio.choices)
            self.app.close_studio()
            st = self.open(wait=False)
            self.assertEqual(st.choices[:len(own)], own)
            self.until(lambda: len(st.choices) > len(own))
            self.assertEqual(st.search.words, "Looking for more")          # still running, and shown already
            self.assertIsNotNone(redraw.live(self.app, time.monotonic()))
            self.assertEqual(st.choices[:len(own)], own)
            self.assertEqual(st.printer, len(own) - 1)                   # the frame stays where it was
            st.search.flow.job.finished = True
            self.until(lambda: not st.search.words)
        self.assertTrue(all(n.startswith("Fan-made") for n in self.found(st)))
        self.assertNotIn("sgdb-wide", [p.stem for p in st.search.shown])      # (a Game Boy label is nearly square)
        for _ in range(12):
            self.app.render()

    def test_only_the_one_picked_stays_when_the_page_is_left(self):
        st = self.open()
        cut = self.pick(st)
        kind, path = art.label_choice(self.app.theme, self.game)
        self.assertEqual((kind, path.parent.name), ("alt", "Sky Quest (USA)"))
        self.assertEqual(st.choices[st.printer], (kind, path))
        self.assertIsNotNone(st.peel)
        self.assertNotIn(("alt", cut), st.choices)                       # once, not twice
        st.peel = None
        self.pick(st)                                                    # another one instead
        last = art.label_choice(self.app.theme, self.game)[1]
        self.assertNotEqual(last, path)
        st.peel = None
        st.action("b")
        self.until(lambda: st.search is None)
        self.assertFalse(self.fetched.exists())
        self.assertEqual(list(last.parent.iterdir()), [last])
        self.assertEqual([p for k, p in self.game.choices if k == "alt"], [last])
        self.assertIn(("alt", last), st.choices)

    def test_a_full_card_is_said_once(self):
        def full(app, game, kinds, dest, more=False, fan_made_kinds=None):
            job = Slow(dest)
            job.found, job.finished, job.message = {}, True, scraper.CARD_FULL
            return job
        with mock.patch.object(scraper, "fetch_art", full), mock.patch.object(self.app, "notify") as said:
            st = self.open()
            for _ in range(5):
                st.search.tick()
        self.assertEqual([c.args[0] for c in said.call_args_list], [scraper.CARD_FULL])

    def test_leaving_without_a_pick_changes_nothing(self):
        was = self.game.choices, art.label_choice(self.app.theme, self.game)
        for leave in (lambda st: st.action("b"), lambda st: self.app.close_studio()):
            st = self.open()
            leave(st)
            self.until(lambda: st.search is None)
            self.assertEqual((self.game.choices, art.label_choice(self.app.theme, self.game)), was)
            self.assertFalse(self.fetched.exists())
            self.app.close_studio()

    def test_picked_and_gone_at_once_still_counts(self):
        st = self.open()

        class Never:
            done, cut = False, b""
        with mock.patch.object(poster_pick, "_Full", lambda *a: Never()):
            st.printer = st.choices.index(("alt", st.search.shown[0]))
            st.action("a")
        self.assertEqual(st.search.words, "Getting it")
        self.app.close_studio()
        kind, path = art.label_choice(self.app.theme, self.game)
        self.assertEqual(kind, "alt")
        self.assertTrue(path.is_file())
        self.assertFalse(self.fetched.exists())

    def test_load_more_is_there_only_while_there_are_more(self):
        st = self.open()
        self.assertNotIn(label_search.MORE, st.choices)
        with mock.patch.object(poster_pick, "can_load_more", lambda flow: flow.job is None), \
                mock.patch.object(poster_pick, "_load_more") as load:
            self.app.step()
            self.assertEqual(st.choices[-1], label_search.MORE)
            st.printer = len(st.choices) - 1
            self.app.render()
            st.action("a")
            load.assert_called_once()

    def test_nothing_is_looked_for_without_a_file_of_its_own(self):
        self.assertTrue(label_search.wanted(self.app, self.game))
        with mock.patch.object(self.game, "uri", "steam://x", create=True):
            self.assertFalse(label_search.wanted(self.app, self.game))


for _name in [n for n in dir(test_cart_pick.Tests) if n.startswith("test_")]:
    if _name not in vars(Tests):
        setattr(Tests, _name, None)                     # (those run in their own file)
del _name


if __name__ == "__main__":
    unittest.main()
