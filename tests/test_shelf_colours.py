"""The Cart Editor's Whole shelf row (owner 2026-12-02, picture B "always shown", "Ask once", "Match labels"): every cart of the shelf in
the chips' colour, from its own label, or shuffled; carts with their own colour asked about once. Made-up games, temp folders only."""
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import pygame  # noqa: E402

from cartshelf import pointer, shells, shelf_colours as sc, studio  # noqa: E402
from cartshelf.scale import px as P  # noqa: E402
from test_cart_reset import Base  # noqa: E402
from tests.still_clock import setUpModule, tearDownModule  # noqa: E402,F401

RED = {"colour": "#c8352e", "finish": "solid"}


class Row(Base):
    def shell(self, sid="ports", own=None, i=0):
        st = self.open(sid, own, i, pictures=False)
        st.page = "shell"
        return st

    def chip(self, st, name):
        i = [n for n, *_ in st.shell_items()].index(name)
        st.pick_colour(i)
        return i

    def game(self, title):
        return next(g for g in self.app.library["ports"] if g.title == title)

    def colour(self, title):
        return shells.resolve(self.app.theme, self.game(title))

    def test_down_from_the_last_chips_and_up_again(self):
        st = self.shell()
        self.chip(st, "Gold")                                         # not the last row: Down moves on the chips
        st.action("down")
        self.assertIsNone(st.row)
        self.chip(st, "Sapphire")                                     # the last row
        st.action("down")
        self.assertEqual(st.row, 0)
        st.action("right")
        self.assertEqual(st.row, 1)
        st.action("up")
        self.assertIsNone(st.row)
        self.assertEqual(st.page, "shell")
        st.action("down"); st.action("b")                             # B on the row: back to the chips, not out
        self.assertEqual((st.row, st.page), (None, "shell"))

    def test_the_pick_stays_on_the_way_down(self):
        """Owner 2026-12-24: black couldn't be given to the whole shelf, each chip passed on the way down was picked. A picks now."""
        st = self.shell(own=dict(RED))
        self.assertEqual(st.pick[0], "Pokemon Red")                   # opens on what the cart has
        names = [n for n, *_ in st.shell_items()]
        at = {n: i for i, n in enumerate(names)}
        st.grid = at["Clear Black"] - 1
        file, before = self.data / "theme.json", self.own()
        with mock.patch.object(type(self.app.theme), "save", side_effect=AssertionError("saved while only looking")):
            st.action("right")
            self.assertEqual((st.shell_name(), self.own()), ("Clear Black", before))
            self.assertEqual(shells.resolve(self.app.theme, st.game)[0], "#1c1c20")               # the cart shows it ...
            self.assertEqual(shells.resolve(self.app.theme, st.game, saved=True)[0], "#c8352e")   # ... and keeps its own
        st.action("a")                                                 # picked: saved, still on the page
        self.assertEqual((self.own()["colour"], st.page, st.row), ("#1c1c20", "shell", None))
        self.assertIn("#1c1c20", file.read_text(encoding="utf-8"))
        while st.row is None:
            st.action("down")
            self.assertEqual(self.own()["colour"], "#1c1c20")
        self.assertEqual(shells.TRIED, {})                             # on the row the cart is black again
        self.assertEqual(sc.choices(st)[0], ("one", "Clear Black", (0x1c, 0x1c, 0x20)))
        st.row = 0
        st.action("a")
        self.assertEqual(self.app.theme.cart_systems["ports"]["colour"], "#1c1c20")
        for t in ("F", "G", "H"):
            self.assertEqual(self.colour(t)[0], "#1c1c20", t)
        st.action("up")                                                # back on the chip it came from: looked at again
        self.assertNotEqual(st.shell_name(), "Clear Black")
        self.assertEqual(list(shells.TRIED), [st.game.key])
        st.action("b")                                                 # out without A: nothing kept of it
        self.assertEqual((shells.TRIED, st.page), ({}, "list"))
        self.assertEqual(self.colour("F")[0], "#1c1c20")

    def test_a_on_the_picked_one_goes_down_to_the_row(self):
        st = self.shell(own=dict(RED))
        i = [n for n, *_ in st.shell_items()].index("Pokemon Red")
        self.assertEqual(st.grid, i)
        st.action("a")
        self.assertEqual((st.row, st.page, sc.choices(st)[0][1]), (0, "shell", "Pokemon Red"))
        with mock.patch.object(studio.Studio, "on_home_shelf", new_callable=mock.PropertyMock, return_value=False):
            st.row = None
            st.action("a")                                             # no row there: done
            self.assertEqual(st.page, "list")

    def test_a_colour_only_tried_goes_with_the_editor(self):
        st = self.shell()
        st.action("right")
        self.assertTrue(shells.TRIED)
        self.app.close_studio()
        self.assertEqual(shells.TRIED, {})

    def test_opens_on_the_shelf_s_colour(self):
        self.app.theme.cart_systems["ports"] = {"colour": "#1c1c20", "finish": "solid"}
        st = self.shell()
        self.assertEqual((st.shell_name(), st.pick[0]), ("Clear Black", "Clear Black"))

    def test_the_black_chip_is_seen_and_the_picked_one_is_marked(self):
        st = self.shell(own={"colour": "#1c1c20", "finish": "solid"})
        i = st.grid
        st.action("down")                                              # the ring is elsewhere now
        c = pygame.Surface((P(720), P(480)))
        studio.draw(self.app.renderer, c, self.app, st)
        x = P(studio.PANEL_MID) + (i % studio.COLS - 2) * P(studio.CHIP_STEP)
        y = P(130) + i // studio.COLS * P(studio.CHIP_STEP)
        self.assertGreater(sum(c.get_at((x, y + P(studio.CHIP) - 1))[:3]), 250)                       # its edge
        self.assertGreater(min(c.get_at((x + P(studio.CHIP) + P(2), y - P(studio.CHIP) + P(3)))[:3]), 180)      # the badge

    def test_only_on_the_game_s_own_shelf(self):
        st = self.shell()
        with mock.patch.object(studio.Studio, "on_home_shelf", new_callable=mock.PropertyMock, return_value=False):
            self.chip(st, "Sapphire")
            st.action("down")
            self.assertIsNone(st.row)
            self.assertFalse(sc.here(st))

    def test_one_colour_for_all(self):
        st = self.shell()
        self.chip(st, "Sapphire")
        st.action("down"); st.action("a")
        self.assertEqual(self.app.theme.cart_systems["ports"], {"colour": "#2a4ab0", "finish": "solid"})
        for t in ("F", "G", "H"):
            self.assertEqual(self.colour(t), ("#2a4ab0", "solid"), t)
        self.assertNotIn("colour", self.app.theme.cart_games.get(self.game("F").key, {}))      # the edited one follows it
        saved = json.loads((self.data / "theme.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["cart_systems"]["ports"]["colour"], "#2a4ab0")

    def test_their_own_colour_asked_once(self):
        self.app.theme.cart_games[self.game("G").key] = dict(RED)
        st = self.shell()
        self.chip(st, "Sapphire")
        st.action("down"); st.action("a")
        self.assertEqual(st.row_ask, "one")                            # asked: 1 has its own
        self.assertNotIn("ports", self.app.theme.cart_systems)         # nothing yet
        st.action("a")                                                 # Keep theirs (first)
        self.assertIsNone(st.row_ask)
        self.assertEqual(self.colour("G"), ("#c8352e", "solid"))
        self.assertEqual(self.colour("H"), ("#2a4ab0", "solid"))
        st.action("right"); st.action("a")                            # Match labels: asked again; All
        st.action("right"); st.action("a")
        self.assertEqual(self.app.theme.cart_systems["ports"]["colour"], "label")
        self.assertNotIn(self.game("G").key, self.app.theme.cart_games)
        st.action("left"); st.action("a")                             # nobody has their own now: no question
        self.assertIsNone(st.row_ask)

    def test_b_on_the_question_changes_nothing(self):
        self.app.theme.cart_games[self.game("G").key] = dict(RED)
        st = self.shell()
        self.chip(st, "Sapphire")
        before = json.dumps(self.app.theme.cart_systems, sort_keys=True)
        st.action("down"); st.action("a"); st.action("b")
        self.assertEqual((st.row_ask, st.row), (None, 0))
        self.assertEqual(json.dumps(self.app.theme.cart_systems, sort_keys=True), before)

    def test_auto_takes_the_shelf_colour_off(self):
        self.app.theme.cart_systems["ports"] = {"colour": "#2a4ab0", "finish": "glossy", "shape": "gba"}
        st = self.shell()
        self.chip(st, "Auto")                                          # (its chip is on the first row: the row by hand)
        st.row = 0
        st.action("a")
        self.assertEqual(self.app.theme.cart_systems["ports"], {"shape": "gba"})                 # the shelf's shape stays

    def test_shuffle_is_offered_on_the_handheld_only_for_its_bench(self):
        st = self.shell()
        self.assertEqual([w for w, *_ in sc.choices(st)], ["one", "labels"])
        (self.data / sc.BENCH_FILE).write_text("", encoding="utf-8")
        self.assertEqual([w for w, *_ in sc.choices(st)], ["one", "labels", "shuffle"])
        self.assertEqual(sc.choices(st)[1][1], "Match labels")

    def test_shuffle(self):
        (self.data / sc.BENCH_FILE).write_text("", encoding="utf-8")
        st = self.shell()
        st.rng.seed(4)
        self.chip(st, "Sapphire")
        st.action("down"); st.action("right"); st.action("right"); st.action("a")
        hexes = {v for _, v in studio.SHELL_COLOURS if v.startswith("#")}
        got = [self.app.theme.cart_games[self.game(t).key] for t in ("F", "G", "H")]
        for entry in got:
            self.assertIn(entry["colour"], hexes)
            self.assertTrue(entry[sc.SHUFFLED])
        self.assertNotEqual(got[0]["colour"], got[1]["colour"])         # A-Z neighbours differ
        self.assertNotEqual(got[1]["colour"], got[2]["colour"])
        self.assertEqual(sc.games(st)[1], [])                          # shuffled colours aren't "their own"
        st.action("left"); st.action("left"); st.action("a")          # One colour after it: no question, all follow
        self.assertIsNone(st.row_ask)
        self.assertEqual(self.colour("H"), ("#2a4ab0", "solid"))

    def test_shuffle_makes_the_shells_at_the_deal(self):
        """SP check 2026-12-02: the colour Shuffle tinted while the shelf scrolled (5 x ~94 ms); now behind "Shuffling..." as the
        shape Shuffle does (shuffle_prep; a headless run makes them inline)."""
        from cartshelf import shuffle_prep
        (self.data / sc.BENCH_FILE).write_text("", encoding="utf-8")
        st = self.shell()
        st.rng.seed(4)
        self.chip(st, "Sapphire")
        shells.SHELLS.clear()                                          # (test_shuffle dealt the same colours: none kept from it)
        self.addCleanup(shells.SHELLS.clear)
        notes = []
        real = self.app.notify
        with mock.patch.object(self.app, "notify", side_effect=lambda text, *a, **k: (notes.append(text), real(text, *a, **k))):
            st.action("down"); st.action("right"); st.action("right"); st.action("a")
        self.assertEqual(notes[0], shuffle_prep.NOTE)
        self.assertRegex(notes[-1], r"^\d+ carts: Shuffle")
        self.assertEqual(shuffle_prep.wanted(self.app, [self.game(t) for t in ("F", "G", "H")]), {})   # all made already

    def test_a_pick_on_a_shuffled_cart_is_its_own(self):
        st = self.shell(own={"colour": "#e0782c", "finish": "solid", sc.SHUFFLED: True})
        self.assertFalse(sc.has_own(self.own()))
        self.chip(st, "Teal")
        self.assertNotIn(sc.SHUFFLED, self.own())
        self.assertIn(sc.SHUFFLED, studio.STYLE)                       # (and Reset takes the mark off)

    def test_the_row_fits_one_line(self):
        (self.data / sc.BENCH_FILE).write_text("", encoding="utf-8")
        st = self.shell()
        self.chip(st, "Game Boy Black")                                # the widest name
        c = pygame.Surface((P(720), P(480)))
        pointer.ACTIVE[0] = True
        self.addCleanup(pointer.ACTIVE.__setitem__, 0, pointer.ACTIVE[0])
        pointer._hits.clear()
        st.action("down")
        studio.draw(self.app.renderer, c, self.app, st)
        rects = [r for r, kind, _ in pointer._hits if kind == "press" and r.h == P(34)]
        self.assertEqual(len(rects), 3)
        self.assertEqual(len({r.y for r in rects}), 1)                 # one line
        left = P(studio.PANEL_X) + studio._off(c)
        self.assertTrue(all(left <= r.x and r.right <= c.get_width() for r in rects), rects)

    def test_every_shell_colour_name_fits_whole(self):
        """At the SP's size with Shuffle there: no colour name of the chips is shortened (the padding gave way, not the text)."""
        from cartshelf.art import ellipsize, font
        (self.data / sc.BENCH_FILE).write_text("", encoding="utf-8")
        st = self.shell()
        shortened = []
        real = sc.__dict__.get("ellipsize")
        with mock.patch("cartshelf.art.ellipsize", side_effect=lambda w, f, n: shortened.append(w) or ellipsize(w, f, n)):
            for name, value in studio.SHELL_COLOURS:
                st.pick_colour([n for n, *_ in st.shell_items()].index(name))
                st.row = 0
                studio.draw(self.app.renderer, pygame.Surface((P(720), P(480))), self.app, st)
        self.assertEqual(shortened, [])


class PcRow(Base):
    """The PC (no Ports shelf there: the N64's): Shuffle always offered, the row on one line at 1280 x 720."""
    profile = "pc"

    def test_shuffle_offered_and_one_line(self):
        st = self.open("n64", pictures=False)
        st.page = "shell"
        self.assertEqual([w for w, *_ in sc.choices(st)], ["one", "labels", "shuffle"])
        st.pick_colour([n for n, *_ in st.shell_items()].index("Pokemon Yellow"))
        c = pygame.Surface((P(852), P(480)))
        pointer.ACTIVE[0] = True
        self.addCleanup(pointer.ACTIVE.__setitem__, 0, pointer.ACTIVE[0])
        pointer._hits.clear()
        st.action("down")
        studio.draw(self.app.renderer, c, self.app, st)
        rects = [r for r, kind, _ in pointer._hits if kind == "press" and r.h == P(34)]
        self.assertEqual((len(rects), len({r.y for r in rects})), (3, 1))
        left = P(studio.PANEL_X) + studio._off(c)
        self.assertTrue(all(left <= r.x and r.right <= c.get_width() for r in rects), rects)


if __name__ == "__main__":
    unittest.main()
