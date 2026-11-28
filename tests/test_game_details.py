"""Info's game details from the user's gamelist.xml (ES-DE gap #4; owner's pick B, side by side, 2026-11-28)."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import game_details, info_page, library, scale, systems  # noqa: E402

LONG = "A parcel pilot takes the long way round a ring of small moons to deliver one letter. " * 40


def entry(path, **fields):
    inner = "".join(f"<{k}>{v}</{k}>" for k, v in fields.items())
    return f"<game><path>{path}</path>{inner}</game>"


def write(folder: Path, *games, raw=None):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "gamelist.xml").write_text(raw if raw is not None else
                                         '<?xml version="1.0"?>\n<gameList>' + "".join(games) + "</gameList>",
                                         encoding="utf-8")


class Reading(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.nes = self.root / "roms" / "nes"
        self.nes.mkdir(parents=True)
        self.rom = self.nes / "Star.nes"
        self.rom.write_bytes(b"x")
        self.extra = mock.patch.object(library, "EXTRA_GAMELISTS", [])
        self.extra.start()

    def tearDown(self):
        self.extra.stop()
        self.tmp.cleanup()

    def game(self, path=None, **kw):
        return NS(path=path or self.rom, title="Star", system=systems.BY_ID["nes"], year=None, key="nes:Star.nes", **kw)

    def test_all_four_cleaned(self):
        write(self.nes, entry("./Star.nes", desc="One\n\n  two &amp; three​", genre="Action", players="1-2",
                              developer="Lantern Works"))
        self.assertEqual(game_details.read(self.game()), {"desc": "One two & three", "genre": "Action",
                                                          "players": "1-2", "developer": "Lantern Works"})

    def test_missing_fields_are_left_out_and_none_is_none(self):
        write(self.nes, entry("./Star.nes", genre="Puzzle", desc="   "))
        self.assertEqual(game_details.read(self.game()), {"genre": "Puzzle"})
        write(self.nes, entry("./Star.nes", name="Star"))
        self.assertIsNone(game_details.read(self.game()))
        write(self.nes, entry("./Other.nes", genre="Puzzle"))
        self.assertIsNone(game_details.read(self.game()))

    def test_no_broken_or_huge_file(self):
        self.assertIsNone(game_details.read(self.game()))
        write(self.nes, raw="<gameList><game>")
        self.assertIsNone(game_details.read(self.game()))
        write(self.nes, entry("./Star.nes", genre="Action"))
        with mock.patch.object(game_details, "MAX_BYTES", 10):
            self.assertIsNone(game_details.read(self.game()))
        with mock.patch.object(library, "cloud_only", lambda p: True):
            self.assertIsNone(game_details.read(self.game()))

    def test_long_values_are_capped(self):
        write(self.nes, entry("./Star.nes", desc="y" * 20000, genre="g" * 900))
        got = game_details.read(self.game())
        self.assertEqual((len(got["desc"]), len(got["genre"])), (game_details.MOST["desc"], game_details.MOST["genre"]))

    def test_game_in_a_subfolder_listed_by_the_system_gamelist(self):
        sub = self.nes / "hacks"
        sub.mkdir()
        (sub / "S.nes").write_bytes(b"x")
        write(self.nes, entry("./hacks/S.nes", genre="Hack"))
        self.assertEqual(game_details.read(self.game(sub / "S.nes")), {"genre": "Hack"})

    def test_esde_gamelist_only_where_the_folder_has_none(self):
        esde = self.root / "esde"
        write(esde / "nes", raw='<alternativeEmulator><label>x</label></alternativeEmulator>\n'
                                "<gameList>" + entry("./Star.nes", genre="From ES-DE") + "</gameList>")
        library.EXTRA_GAMELISTS[:] = [esde]
        self.assertEqual(game_details.read(self.game()), {"genre": "From ES-DE"})
        write(self.nes, entry("./Star.nes", genre="Own"))
        self.assertEqual(game_details.read(self.game()), {"genre": "Own"})
        write(self.nes, entry("./Other.nes", genre="Own"))           # its own list has games: the scan ignores ES-DE
        self.assertIsNone(game_details.read(self.game()))

    def test_link_game_and_odd_input_never_raise(self):
        write(self.nes, entry("./Star.nes", genre="Action"))
        self.assertIsNone(game_details.read(self.game(uri="steam://run/1")))
        self.assertIsNone(game_details.read(NS(path=None)))
        self.assertIsNone(game_details.read(NS()))

    def test_nothing_is_written(self):
        write(self.nes, entry("./Star.nes", genre="Action"))
        before = {p: (p.stat().st_mtime_ns, p.stat().st_size) for p in self.root.rglob("*")}
        game_details.read(self.game())
        self.assertEqual({p: (p.stat().st_mtime_ns, p.stat().st_size) for p in self.root.rglob("*")}, before)

    def test_build_carries_them(self):
        write(self.nes, entry("./Star.nes", genre="Action"))
        state = NS(plays={}, is_favorite=lambda k: False, is_hidden=lambda k: False)
        self.assertEqual(info_page.build(self.game(), state)["about"], {"genre": "Action"})


# canvas sizes (pixels, draw scale): the SP, the PC, a 16:9 handheld, a Flip sideways / upright / cover, 4:3, square
SIZES = {"sp": (720, 480, 1.0), "pc": (1280, 720, 1.5), "retroid": (1280, 720, 1.5), "flip wide": (1680, 720, 1.5),
         "flip upright": (1080, 2520, 1.5), "cover": (1080, 1192, 1.5), "4:3": (1080, 808, 1.5),
         "square": (1080, 1080, 1.5)}

ROWS = [("System", "Nintendo Entertainment System"), ("Year", "1990"), ("File", "A very long file name " * 5),
        ("Size", "384 KB"), ("Play time", "6 h"), ("Started", "12 times"), ("Last played", "yesterday"),
        ("Flags", "Favourite, Hidden"), ("Folders", "Weekend")]


def info(about, **kw):
    return {"title": "Star Courier", "system": "Nintendo", "colour": (196, 58, 58), "rows": ROWS, "status": None,
            "stars": None, "about": about, "page": 0, **kw}


class Drawing(unittest.TestCase):
    def setUp(self):
        pygame.init()
        from cartshelf import art
        art.reset_fonts()

    def tearDown(self):
        scale.set_scale(1.0)

    def draw(self, data, size):
        """Draws and returns (the canvas, the hint words, every blitted text's rectangle)."""
        w, h, k = SIZES[size]
        scale.set_scale(k)
        c = pygame.Surface((w, h))
        c.fill((18, 18, 26))
        from cartshelf import menu_look
        said, boxes = [], []
        real_text = info_page.text

        def spy_text(sz, words, colour):
            said.append(words)
            surf = real_text(sz, words, colour)
            boxes.append((words, surf.get_width()))
            return surf
        keys = []
        real_hints = menu_look.hints

        def spy_hints(canvas, pairs, y=None):
            keys.append((list(pairs), y))
            real_hints(canvas, pairs, y)
        with mock.patch.object(info_page, "text", spy_text), mock.patch.object(menu_look, "hints", spy_hints):
            info_page.draw(c, data)
        self.keys, self.hint_y = keys[-1]
        self.said = said
        for words, width in boxes:
            self.assertLessEqual(width, w - 24, words)
        return c

    def lowest_ink(self, c):
        """The lowest row above the hint line with anything on it."""
        bg = c.get_at((c.get_width() - 1, c.get_height() - 1))
        limit = c.get_height() - int(44 * scale.S)
        for y in range(limit, 0, -1):
            if any(c.get_at((x, y)) != bg for x in range(0, c.get_width(), 3)):
                return y
        return 0

    def test_every_size_card_and_pages_with_and_without_status(self):
        full = {"desc": LONG, "genre": "Action, Adventure, Platform game with a very long name", "players": "1-2",
                "developer": "Lantern Works"}
        for size, (w, h, k) in SIZES.items():
            for kw in ({}, {"status": "Beaten", "stars": 4}):
                with self.subTest(size=size, kw=kw):
                    data = info(full, **kw)
                    c = self.draw(data, size)
                    self.assertIn(("B", "Back"), self.keys)
                    self.assertIn("Genre", self.said)
                    self.assertEqual(data["pages"] > 1, ("< >", "More text") in self.keys)
                    self.assertNotIn("A", [k for k, _ in self.keys])
                    # the last text line stays clear of the hint keys (they start 13 units above their middle)
                    hint_top = (h - 28 * k if self.hint_y is not None else 452 * k) - 13 * k
                    self.assertLess(self.lowest_ink_above(c, hint_top), hint_top)

    def lowest_ink_above(self, c, limit):
        """The lowest inked row in the band just over the hint keys: 4 pixels over them must be empty."""
        bg = (18, 18, 26, 255)
        for y in range(int(limit) - 1, int(limit) - 5, -1):
            if any(tuple(c.get_at((x, y))) != bg for x in range(0, c.get_width(), 2)):
                return limit            # something touches the keys' space
        return limit - 5

    def test_side_by_side_where_wide_and_stacked_where_tall(self):
        def genre_x(size):
            w, h, k = SIZES[size]
            seen = {}
            real = info_page._rows

            def spy(c, rows, x, y, width, *a):
                seen[rows[0][0]] = (x, y, width)
                return real(c, rows, x, y, width, *a)
            with mock.patch.object(info_page, "_rows", spy):
                self.draw(info({"genre": "Action"}), size)
            return seen["System"], seen["Genre"]
        for size in ("sp", "pc", "retroid", "flip wide", "4:3"):
            left, right = genre_x(size)
            self.assertGreater(right[0], left[0] + left[2], size)
            self.assertEqual(right[1], left[1], size)
        for size in ("flip upright", "cover", "square"):
            left, right = genre_x(size)
            self.assertEqual(right[0], left[0], size)
            self.assertGreater(right[1], left[1], size)

    def test_short_description_has_one_page_and_no_page_keys(self):
        data = info({"desc": "Short and sweet."})
        self.draw(data, "sp")
        self.assertEqual(data["pages"], 1)
        self.assertEqual(self.keys, [("B", "Back")])
        for a in ("a", "b", "left", "right", "start"):
            self.assertIsNone(info_page.action(data, a), a)               # nothing of its own: B / START leave

    def test_pages_turn_in_place_with_one_press_and_no_view_to_leave(self):
        data = info({"desc": LONG, "genre": "Action"})
        self.draw(data, "sp")
        pages = data["pages"]
        self.assertGreater(pages, 1)
        words = []
        for page in range(pages):
            self.draw(data, "sp")
            self.assertIn(f"Page {page + 1} of {pages}", self.said)
            self.assertIn("System", self.said)                            # the rows and facts stay: the same page
            self.assertIn("Genre", self.said)
            desc = [s for s in self.said if s in info_page._lines(data, info_page.DESC_SIZE, (720 - 48 - 28) // 2)]
            words += " ".join(desc).split()
            self.assertEqual(info_page.action(data, "right"), "stay")
        self.assertEqual(words, LONG.split())                             # every word, once, in order
        self.assertEqual(data["page"], 0)                                 # round again
        info_page.action(data, "left")
        self.assertEqual(data["page"], pages - 1)
        info_page.action(data, "r")
        self.assertEqual(data["page"], 0)
        info_page.action(data, "l")
        self.assertEqual(data["page"], pages - 1)
        for a in ("a", "b", "start", "up"):
            self.assertIsNone(info_page.action(data, a), a)               # B leaves at once, from any page

    def test_a_tap_on_the_text_turns_the_page(self):
        from cartshelf import pointer
        pointer.enable(True)
        try:
            data = info({"desc": LONG})
            self.draw(data, "sp")
            self.assertIn(("action", "r"), [(k, a) for _, k, a in pointer._hits])
            pointer.enable(True)
            self.draw(info({"desc": "Short."}), "sp")
            self.assertNotIn("action", [k for _, k, _ in pointer._hits])
        finally:
            pointer.enable(False)

    def test_a_page_number_from_a_smaller_screen_is_pulled_back(self):
        data = info({"desc": LONG}, page=999)
        self.draw(data, "sp")
        self.assertEqual(data["page"], data["pages"] - 1)

    def test_text_without_spaces_is_cut_to_fit(self):
        data = info({"desc": "あ" * 900 + " " + "x" * 400, "developer": "d" * 200})
        for size in SIZES:
            self.draw(data, size)
        f = pygame.font.Font(None, 20)
        lines = info_page.wrap_all("x" * 300 + " end", f, 100)
        self.assertTrue(all(f.size(l)[0] <= 100 for l in lines))
        self.assertEqual("".join(lines).replace(" ", ""), "x" * 300 + "end")

    def test_no_details_draws_the_card_as_before(self):
        data = info(None)
        self.draw(data, "sp")
        self.assertEqual(self.keys, [("B", "Back")])
        self.assertIsNone(self.hint_y)
        self.assertIsNone(info_page.action(data, "right"))


class InTheApp(unittest.TestCase):
    def test_open_info_turn_a_page_and_leave_with_one_press(self):
        from cartshelf import config
        from cartshelf.app import App
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            nes = root / "roms" / "nes"
            nes.mkdir(parents=True)
            (nes / "Star.nes").write_bytes(b"x")
            write(nes, entry("./Star.nes", name="Star", desc=LONG, genre="Action"))
            self.addCleanup(pygame.quit)
            app = App(config.load_config(str(root / "roms"), str(root / "data"), dry_run=True, profile="rg34xx-sp"),
                      headless=True)
            game = next(g for g in app.all_games() if g.title == "Star")
            app.open_info(game)
            app.render()
            app.on_action("right")                   # the next page of the text: still the same page
            app.render()
            self.assertIsNotNone(app.page)
            app.on_action("b")                       # one press and out
            self.assertIsNone(app.page)


if __name__ == "__main__":
    unittest.main()
