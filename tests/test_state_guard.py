"""tests/state_guard.py (2026-11-28): the module state a test module leaves behind (the PC's 1.5x scale, an App's temporary cart folder) is put back
by tools/dev/test_brief.py before the next module; a plain unittest run is unchanged."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "tools" / "dev"))

import state_guard  # noqa: E402
from cartshelf import art, scale  # noqa: E402


class Guard(unittest.TestCase):
    def setUp(self):
        self.addCleanup(scale.set_scale, scale.S, scale.ART)
        self.addCleanup(art.set_cart_dirs, list(art._cart_dirs))

    def test_what_differs_is_put_back(self):
        snap = state_guard.snapshot()
        self.assertEqual(state_guard.restore(snap), [])                         # nothing changed: nothing done
        scale.set_scale(1.5, scale.Art(440, 412, 160))
        art.set_cart_dirs([Path(tempfile.gettempdir()) / "gone" / "carts"] + list(snap["cart_dirs"]))
        self.assertEqual(state_guard.restore(snap), ["scale", "cart_dirs"])
        self.assertEqual((scale.S, scale.ART, list(art._cart_dirs)), (snap["S"], snap["ART"], snap["cart_dirs"]))

    def test_between_modules_in_test_brief(self):
        import types
        import test_brief
        seen = []

        def leaves(self):
            scale.set_scale(1.5, scale.Art(440, 412, 160))

        def finds(self):
            seen.append(scale.S)
        first = types.new_class("Leaves", (unittest.TestCase,), exec_body=lambda ns: ns.update(test_it=leaves, __module__="mod_a"))
        second = types.new_class("Finds", (unittest.TestCase,), exec_body=lambda ns: ns.update(test_it=finds, __module__="mod_b"))
        before = scale.S
        groups = test_brief.by_module([first("test_it"), second("test_it")])
        self.assertEqual([g[0] for g in groups], ["mod_a", "mod_b"])
        suite = test_brief.UntilGameMode(groups, flags=[], where=Path(tempfile.gettempdir()))
        suite.run(unittest.TestResult())
        self.assertEqual(seen, [before])                                         # the next module starts as the run did
        unittest.TestSuite([first("test_it"), second("test_it")]).run(unittest.TestResult())
        self.assertEqual(seen[-1], 1.5)                                          # (plain unittest: as ever)


if __name__ == "__main__":
    unittest.main()
