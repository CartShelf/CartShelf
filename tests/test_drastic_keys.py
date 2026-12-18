"""DS (DraStic) MENU + button shortcuts in drastic.cfg (cartshelf/drastic_keys.py), against SP 4's real file (2026-12-18)."""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cartshelf import drastic_keys as dk  # noqa: E402

SP4 = Path(__file__).resolve().parent / "data" / "drastic-sp4.cfg"


class DrasticKeys(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.cfg = self.dir / "drastic.cfg"
        shutil.copy(SP4, self.cfg)

    def test_reads_sp4(self):
        c = dk.read(self.cfg)
        self.assertTrue(dk.usable(c))
        self.assertEqual(dk.buttons(c), {"save": "y", "load": "x", "ff": "right", "layout_next": "up", "layout_prev": "down",
                                         "cursor": None, "pixels": "a", "menu": "b", "quit": "start"})

    def test_move_to_a_free_button_and_swap(self):
        c = dk.read(self.cfg)
        c2 = dk.move(c, "cursor", "select")
        self.assertEqual(dk.buttons(c2)["cursor"], "select")
        c3 = dk.move(c2, "save", "x")                     # Load was there: it takes Save's old Y
        b = dk.buttons(c3)
        self.assertEqual((b["save"], b["load"]), ("x", "y"))
        c4 = dk.move(c3, "save", "left")                  # Theme (not shown) was on Left: it takes X
        self.assertEqual(c4["CONTROL_INDEX_HOT_CHANGE_THEME"], dk.CODES["x"])

    def test_write_changes_only_those_lines(self):
        before = self.cfg.read_bytes().splitlines()
        c = dk.move(dk.read(self.cfg), "cursor", "select")
        self.assertTrue(dk.write(c, self.cfg))
        after = self.cfg.read_bytes().splitlines()
        changed = [i for i, (x, y) in enumerate(zip(before, after)) if x != y]
        self.assertEqual(len(before), len(after))
        self.assertEqual(len(changed), 1)
        self.assertIn(b"HOT_TOGGLE_DPAD_MOUSE] = 1033", after[changed[0]])

    def test_waits_while_drastic_runs(self):
        c = dk.move(dk.read(self.cfg), "save", "l2")
        dk.queue(self.dir, c, self.cfg)
        self.assertEqual(dk.buttons(dk.current(self.dir, self.cfg))["save"], "l2")
        self.assertFalse(dk.apply(self.dir, self.cfg, running=lambda: True))
        self.assertEqual(dk.buttons(dk.read(self.cfg))["save"], "y")      # file untouched
        self.assertTrue(dk.apply(self.dir, self.cfg, running=lambda: False))
        self.assertEqual(dk.buttons(dk.read(self.cfg))["save"], "l2")
        self.assertEqual(dk.pending(self.dir), {})

    def test_set_row_blocks_a_shown_row_and_reset(self):
        from unittest import mock
        with mock.patch.object(dk, "CFG", self.cfg), mock.patch.object(dk, "drastic_running", lambda: False):
            self.assertEqual(dk.set_row(self.dir, "save", "x"), "Load state")
            self.assertEqual(dk.set_row(self.dir, "cursor", "select"), "")
            self.assertEqual(dk.now(self.dir)["cursor"], "select")
            self.assertEqual(dk.buttons(dk.read(self.cfg))["cursor"], "select")   # written: DraStic isn't running
            self.assertTrue(dk.changed(dk.now(self.dir), "cursor"))
            dk.reset_all(self.dir)
            self.assertEqual(dk.now(self.dir), dk.DEFAULTS)

    def test_no_file(self):
        self.assertEqual(dk.read(self.dir / "none.cfg"), {})
        self.assertFalse(dk.usable({}))


if __name__ == "__main__":
    unittest.main()
