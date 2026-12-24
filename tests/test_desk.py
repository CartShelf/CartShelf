"""Desk stickers and the desk editor (owner, 2026-11-22: chose "A, free placement")."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import desk  # noqa: E402

P = desk.Placement


class StorageTests(unittest.TestCase):
    def test_round_trip_snaps_and_drops_bad_or_repeated(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = desk.path_for(tmp)
            self.assertEqual(desk.load(path), [])
            desk.save(path, [P("heart", 100, 120, 30, True)])
            got = desk.load(path)[0]
            self.assertEqual((got.sticker, got.x, got.y, got.angle, got.peel), ("heart", 96, 120, 30, True))
            path.write_text(json.dumps({"stickers": [
                {"sticker": "ghost", "x": 9999, "y": -5}, {"sticker": "ghost", "x": 100, "y": 100},
                {"sticker": "nope", "x": 1, "y": 1}, {"x": 1}, "junk"]}), encoding="utf-8")
            got = desk.load(path)
            self.assertEqual([(p.sticker, p.x, p.y) for p in got], [("ghost", desk.RIGHT, desk.TOP)])
            path.write_text("{oops", encoding="utf-8")
            self.assertEqual(desk.load(path), [])


class EditorTests(unittest.TestCase):
    def test_empty_desk_opens_on_the_sheet_and_a_takes_a_sticker(self):
        e = desk.Editor([])
        self.assertTrue(e.sheet)
        e.action("right"); e.action("right")
        self.assertEqual(e.sheet_sel, 2)
        e.action("a")
        self.assertFalse(e.sheet)
        self.assertTrue(e.held)
        self.assertEqual(e.chosen.sticker, "rocket")
        self.assertEqual((e.chosen.x % desk.GRID, e.chosen.y % desk.GRID), (0, 0))

    def wall(self):
        return desk.Editor([P("rocket", 600, 120, 30, True), P("poster:gba/a", 200, 120, 5, size=1.2),
                            P("poster:gba/b", 400, 200, shape="record", art="b.png")], posters=["gba/a", "gba/b"], styles=True)

    def test_x_never_takes_anything_off_the_wall(self):
        for name in ("poster:gba/a", "poster:gba/b", "rocket"):
            for held in (False, True):
                e = self.wall()
                before = {p.sticker: desk.asdict(p) for p in e.placements}
                e.selected = next(i for i, p in enumerate(e.placements) if p.sticker == name)
                if held:
                    e.action("a")
                for _ in range(3):
                    e.action("x")
                after = {p.sticker: desk.asdict(p) for p in e.placements}
                self.assertEqual(set(after), set(before), (name, held))
                if name == "rocket":
                    self.assertEqual(after, before)
                else:                                          # only its style is another one
                    self.assertNotEqual(after[name]["shape"], before[name]["shape"])
                    for d in (after[name], before[name]):
                        d.pop("shape")
                    self.assertEqual(after, before)

    def test_x_right_after_remove_puts_it_back(self):
        e = self.wall()
        before = [desk.asdict(p) for p in e.placements]
        for n in (1, 2, 3):                                    # also the last ones, when the sheet has opened
            for _ in range(n):
                e.action("y")
            self.assertEqual(len(e.placements), 3 - n)
            for _ in range(n):
                e.action("x")
            self.assertEqual([desk.asdict(p) for p in e.placements], before)
            self.assertFalse(e.sheet or e.held)

    def test_after_going_on_x_is_the_next_style_again(self):
        e = self.wall()
        e.selected = 0
        e.action("y")
        e.action("l")
        left = [p.sticker for p in e.placements]
        e.action("x")
        self.assertEqual([p.sticker for p in e.placements], left)

    def test_held_moves_on_the_grid_and_glides(self):
        t = [0.0]
        e = desk.Editor([], clock=lambda: t[0])
        e.action("a")
        p = e.chosen
        x0 = p.x
        e.action("right")
        self.assertEqual(p.x, x0 + desk.GRID)
        for _ in range(11):
            t[0] += 0.07                               # input repeats while the D-pad is held
            e.action("right")
        # 12 presses in a row: 3 x 8, 3 x 16, 3 x 32, 3 x 48 = 312, clamped to the desk
        self.assertEqual(p.x, min(desk.RIGHT, x0 + 312))
        self.assertEqual(p.x % desk.GRID, 0)
        t[0] += 0.07
        e.action("left")                               # a new direction starts slow again
        self.assertEqual(p.x, min(desk.RIGHT, x0 + 312) - desk.GRID)

    def test_quick_taps_stay_slow(self):
        t = [0.0]
        e = desk.Editor([], clock=lambda: t[0])
        e.action("a")
        p = e.chosen
        x0 = p.x
        for _ in range(6):
            t[0] += 0.25                               # separate taps, not a held D-pad
            e.action("right")
        self.assertEqual(p.x, x0 + 6 * desk.GRID)

    def test_turn_set_down_remove(self):
        e = desk.Editor([])
        e.action("a")
        p = e.chosen
        e.action("r"); e.action("r"); e.action("l")
        self.assertEqual(p.angle, desk.TURN)
        e.action("a")
        self.assertFalse(e.held)
        e.action("y")
        self.assertEqual(e.placements, [])
        self.assertTrue(e.sheet)                       # nothing left: back to the sheet
        self.assertTrue(e.changed)

    def test_x_does_nothing_to_a_sticker(self):
        # the peel was removed (owner, 2026-12-22); one saved peeled keeps its value for the file
        for peel in (False, True):
            e = desk.Editor([P("heart", 80, 80, 0, peel)])
            e.action("x")                              # chosen
            e.action("a")
            e.action("x")                              # held
            self.assertEqual((e.chosen.peel, e.changed, e.message), (peel, False, ""))

    def test_each_sticker_once(self):
        e = desk.Editor([P("heart", 80, 80)])
        e.action("select")                             # open the sheet
        self.assertTrue(e.sheet)
        e.action("a")                                  # heart again: lifts the one on the desk
        self.assertEqual(len(e.placements), 1)
        self.assertTrue(e.held)
        self.assertIn("Already", e.message)

    def test_dpad_picks_the_nearest_sticker_that_way(self):
        e = desk.Editor([P("heart", 360, 200), P("star5", 600, 216), P("ghost", 120, 96),
                         P("alien", 400, 360)])
        self.assertEqual(e.chosen.sticker, "heart")    # nearest the middle
        e.action("right")
        self.assertEqual(e.chosen.sticker, "star5")
        e.action("left")
        self.assertEqual(e.chosen.sticker, "heart")
        e.action("left")
        self.assertEqual(e.chosen.sticker, "ghost")
        e.action("down")                               # everything lower counts now (so every one can be reached): the heart first
        self.assertEqual(e.chosen.sticker, "heart")
        e.action("down")
        self.assertEqual(e.chosen.sticker, "alien")
        e.action("down")                               # below the lowest: the sheet
        self.assertTrue(e.sheet)
        e.action("up")
        self.assertFalse(e.sheet)

    def test_lifting_puts_it_on_top_and_b_leaves(self):
        e = desk.Editor([P("heart", 360, 200), P("star5", 600, 216)])
        e.action("a")
        self.assertEqual(e.placements[-1].sticker, "heart")
        e.action("left")
        self.assertEqual(e.action("b"), "close")       # held: it stays where it is
        self.assertTrue(e.changed)

    def test_sheet_b_only_closes_the_sheet(self):
        e = desk.Editor([P("heart", 360, 200)])
        e.action("select")
        self.assertIsNone(e.action("b"))
        self.assertFalse(e.sheet)
        self.assertEqual(e.action("b"), "close")


class AppTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        (roms / "gb").mkdir(parents=True)
        (roms / "gb" / "A.gb").write_bytes(b"x")
        from cartshelf.app import App
        from cartshelf.config import load_config
        self.data = Path(self.tmp.name) / "data"
        cfg = load_config(str(roms), str(self.data), dry_run=True, windowed=True)
        self.app = App(cfg, headless=True)

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def test_editor_takes_the_buttons_and_saves_on_leaving(self):
        app = self.app
        app.open_desk_editor()
        self.assertTrue(app.desk_editor.sheet)
        app.on_action("a")                             # take the heart
        app.on_action("right")                         # move it (X / L / R don't reach the shelf)
        app.on_action("a")
        app.render()
        app.on_action("start")                         # leave: saved
        self.assertIsNone(app.desk_editor)
        self.assertIsNone(app.menu)                    # START didn't open the menu
        self.assertEqual([p.sticker for p in app.desk], ["heart"])
        self.assertEqual(len(desk.load(desk.path_for(self.data))), 1)

    def test_leaving_without_changes_writes_nothing(self):
        self.app.open_desk_editor()
        self.app.on_action("start")
        self.assertFalse(desk.path_for(self.data).exists())


if __name__ == "__main__":
    unittest.main()


class ReachEveryOneTest(unittest.TestCase):
    """SP 6 12-24: a sticker only L / R reached. From any one, the D-pad reaches every sticker and poster, in random layouts,
    close together or on top of each other too."""

    def test_random_layouts(self):
        import random
        rng = random.Random(12)
        for _ in range(3000):
            n = rng.randint(2, 12)
            tight = rng.random() < 0.5
            ps = [P("heart", rng.randrange(200, 330, 8) if tight else rng.randrange(40, 680, 8),
                    rng.randrange(150, 230, 8) if tight else rng.randrange(40, 360, 8)) for _ in range(n)]
            e = desk.Editor(ps)
            for start in range(n):
                seen, todo = {start}, [start]
                while todo:
                    i = todo.pop()
                    for a in ("up", "down", "left", "right"):
                        e.selected = i
                        j = e._nearest_towards(a)
                        if j is not None and j not in seen:
                            seen.add(j)
                            todo.append(j)
                self.assertEqual(len(seen), n, [(q.x, q.y) for q in e.placements])
