"""Editing on the Info card (owner's pick A, 2026-11-28): name, status, stars and this game's file-name line, in place
(fewest clicks: the "About this game" page's rows)."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import config, info_page, menu_look, menus, pointer, scale  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.state import State  # noqa: E402

LONG = "A parcel pilot takes the long way round a ring of small moons to deliver one letter. " * 30
SIZES = {"sp": (720, 480, 1.0), "pc": (1280, 720, 1.5), "flip upright": (1080, 2520, 1.5), "cover": (1080, 1192, 1.5),
         "4:3": (1080, 808, 1.5)}


class Base(unittest.TestCase):
    DESC = LONG

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        nes = self.root / "roms" / "nes"
        nes.mkdir(parents=True)
        (nes / "Star (USA).nes").write_bytes(b"x")
        (nes / "gamelist.xml").write_text(
            "<gameList><game><path>./Star (USA).nes</path><name>Star</name>"
            + (f"<desc>{self.DESC}</desc>" if self.DESC else "") + "</game></gameList>", encoding="utf-8")
        pygame.init()
        from cartshelf import art
        art.reset_fonts()
        self.addCleanup(pygame.quit)
        self.addCleanup(scale.set_scale, 1.0)
        self.addCleanup(menus.KIOSK.__setitem__, 0, None)
        self.app = App(config.load_config(str(self.root / "roms"), str(self.root / "data"), dry_run=True,
                                          profile="rg34xx-sp"), headless=True)
        self.game = next(g for g in self.app.all_games() if g.title == "Star")
        self.addCleanup(pointer.enable, False)

    def open(self):
        seen = []
        real = info_page.for_app

        def spy(app, game):
            seen.append(real(app, game))
            return seen[-1]
        with mock.patch.object(info_page, "for_app", spy):
            self.app.open_info(self.game)
        self.app.render()
        return seen[0]

    def press(self, *actions):
        for a in actions:
            self.app.on_action(a)
            self.app.render()

    def saved(self) -> State:
        return State.load(self.app.cfg.data_dir / "state.json")

    def spot(self, card):
        return card["edit"][card["at"]][0]

    def keys(self, card):
        got = []
        real = menu_look.hints

        def spy(c, pairs, y=None):
            got.append(list(pairs))
            real(c, pairs, y)
        with mock.patch.object(menu_look, "hints", spy):
            info_page.draw(self.app.canvas, card)
        return got[-1]


class Editing(Base):
    def test_status_is_chosen_at_once_and_one_press_changes_it(self):
        card = self.open()
        self.assertEqual([s for s, _ in card["edit"]], ["name", "status", "stars", "file"])
        self.assertEqual(self.spot(card), "status")
        self.assertIsNone(card["status"])
        self.press("right")
        self.assertTrue(card["status"])
        self.assertTrue(self.saved().status.get(self.game.key))
        self.assertIsNotNone(self.app.page)
        self.press("left")
        self.assertIsNone(card["status"])
        self.assertFalse(self.saved().status.get(self.game.key))

    def test_stars_both_ways_and_round(self):
        card = self.open()
        self.press("down")
        self.assertEqual(self.spot(card), "stars")
        self.press("right", "right", "right")
        self.assertEqual((card["stars"], int(self.saved().stars.get(self.game.key))), (3, 3))
        self.press("left", "left", "left", "left")                # round the end: five
        self.assertEqual(card["stars"], 5)

    def test_the_file_name_line_of_this_game(self):
        from cartshelf import file_names
        card = self.open()
        self.press("down", "down")
        self.assertEqual(self.spot(card), "file")
        self.assertFalse(file_names.shown(self.app, self.game))
        self.press("right")
        self.assertIs(self.saved().file_names.get(self.game.key), True)
        self.assertTrue(file_names.shown(self.app, self.game))
        self.press("left")
        self.assertNotIn(self.game.key, self.saved().file_names)

    def test_up_down_go_round_and_b_leaves_with_one_press(self):
        card = self.open()
        self.press("up")
        self.assertEqual(self.spot(card), "name")
        self.press("up")
        self.assertEqual(self.spot(card), "file")
        self.press("down")
        self.assertEqual(self.spot(card), "name")
        self.press("b")
        self.assertIsNone(self.app.page)

    def test_start_leaves_too(self):
        self.open()
        self.press("start")
        self.assertIsNone(self.app.page)

    def test_l_r_turn_the_text_and_left_right_do_not(self):
        card = self.open()
        self.assertGreater(card["pages"], 1)
        self.press("r")
        self.assertEqual(card["page"], 1)
        self.press("right")
        self.assertEqual(card["page"], 1)                          # it changed the status, not the page
        self.press("l")
        self.assertEqual(card["page"], 0)

    def test_the_hints_say_what_the_chosen_thing_does(self):
        card = self.open()
        self.assertEqual(self.keys(card), [("< >", "Change"), ("L / R", "More text"), ("B", "Back")])
        card["at"] = 0
        self.assertEqual(self.keys(card)[0], ("A", "Rename"))

    def test_a_does_nothing_away_from_the_title(self):
        self.open()
        self.press("a")
        self.assertIsNotNone(self.app.page)
        self.assertIsNone(self.app.entry)


class Renaming(Base):
    def type_over(self, words):
        self.app.entry.value = ""
        self.app.entry.type_text(words)

    def test_the_keyboard_comes_up_over_the_card_and_gets_the_buttons(self):
        card = self.open()
        self.press("up")
        under = pygame.image.tobytes(self.app.canvas, "RGB")
        self.press("a")
        self.assertIsNotNone(self.app.entry)
        self.assertEqual(self.app.entry.value, "Star")
        self.assertNotEqual(pygame.image.tobytes(self.app.canvas, "RGB"), under)      # it is on the screen
        where = (self.app.entry.row, self.app.entry.col)
        self.press("right")
        self.assertNotEqual((self.app.entry.row, self.app.entry.col), where)          # the keys moved, not the card
        self.assertEqual(self.spot(card), "name")
        self.press("b")                                             # B = delete a letter: the card stays
        self.assertEqual(self.app.entry.value, "Sta")
        self.assertIsNotNone(self.app.page)

    def test_a_new_name_is_saved_and_shown_on_the_card_at_once(self):
        card = self.open()
        self.press("up", "a")
        self.type_over("Star Courier")
        before = pygame.image.tobytes(self.app.canvas, "RGB")
        self.press("start")                                         # OK
        self.assertIsNone(self.app.entry)
        self.assertIsNotNone(self.app.page)
        self.assertEqual(card["title"], "Star Courier")
        self.assertEqual(self.saved().names[self.game.key], "Star Courier")
        self.assertNotEqual(pygame.image.tobytes(self.app.canvas, "RGB"), before)
        self.press("a")                                             # rename again, and empty it: its own name again
        self.type_over("")
        self.press("start")
        self.assertEqual(card["title"], "Star")
        self.assertNotIn(self.game.key, self.saved().names)

    def test_cancel_keeps_the_name_and_returns_to_the_card(self):
        card = self.open()
        self.press("up", "a")
        self.type_over("Nope")
        self.press("select")
        self.assertIsNone(self.app.entry)
        self.assertEqual(card["title"], "Star")
        self.press("b")
        self.assertIsNone(self.app.page)


class ReadOnly(Base):
    def test_a_locked_kiosk_reads_and_never_changes(self):
        with mock.patch.object(type(self.app.kiosk), "locked", True, create=True):
            card = self.open()
        self.assertNotIn("edit", card)
        self.press("down", "right", "a")
        self.assertIsNone(self.app.entry)
        self.assertFalse(self.saved().status.get(self.game.key))
        self.press("b")
        self.assertIsNone(self.app.page)

    def test_only_what_a_game_offers_can_be_chosen(self):
        from cartshelf import file_names
        with mock.patch.object(file_names, "offered", lambda g: False):
            card = self.open()
        self.assertEqual([s for s, _ in card["edit"]], ["name", "status", "stars"])
        self.assertEqual(self.spot(card), "status")


class NoDetails(Base):
    DESC = ""

    def test_a_game_without_gamelist_details_can_be_edited_too(self):
        card = self.open()
        self.assertIsNone(card["about"])
        self.assertEqual(self.keys(card), [("< >", "Change"), ("B", "Back")])
        self.press("right")
        self.assertTrue(card["status"])


class LayoutAndTouch(Base):
    def test_every_size_every_chosen_spot_fits(self):
        card = self.open()
        card["stars"], card["status"] = 5, "Plan to play"
        for size, (w, h, k) in SIZES.items():
            for at in range(len(card["edit"])):
                with self.subTest(size=size, spot=card["edit"][at][0]):
                    scale.set_scale(k)
                    card["at"], card["page"] = at, 0
                    pointer.enable(True)
                    c = pygame.Surface((w, h))
                    c.fill((18, 18, 26))
                    info_page.draw(c, card)
                    hints = [r for r, kind, _ in pointer._hits if kind == "hint"]
                    ours = [r for r, kind, _ in pointer._hits if kind in ("press", "action")]
                    self.assertTrue(ours)
                    for r in ours:
                        self.assertTrue(c.get_rect().contains(r), (size, r))
                        self.assertLess(r.bottom, min(x.top for x in hints), (size, r))     # clear of the hint keys
                    page = menu_look.font(int(round(14 * k))).size(f"Page 1 of {card['pages']}")[0] if card["pages"] > 1 else 0
                    self.assertLess(max(x.right for x in hints), w - 24 * k - page, size)    # ...and of "Page 1 of n"

    def test_a_tap_chooses_and_then_its_halves_change_it(self):
        card = self.open()
        card["at"] = 1                                              # status chosen: stars are not
        pointer.enable(True)
        info_page.draw(self.app.canvas, card)
        hits = pointer._hits
        self.assertEqual([a for _, kind, a in hits if kind == "action" and a in ("left", "right")], ["left", "right"])
        self.assertIn("r", [a for _, kind, a in hits if kind == "action"])      # the text turns with R, never changes
        chooser = [a for _, kind, a in hits if kind == "press"]
        self.assertEqual(len(chooser), 3)                           # title, stars, File row
        chooser[1]()                                                # the stars
        self.assertEqual(self.spot(card), "stars")
        self.assertIsNotNone(self.app.page)
        pointer.enable(True)
        info_page.draw(self.app.canvas, card)
        right = [r for r, kind, a in pointer._hits if kind == "action" and a == "right"][0]
        self.assertGreater(right.w, 20)


if __name__ == "__main__":
    unittest.main()
