"""Owner 2026-12-02: "why is the default ports color blue? make it black pls". The built-in look (first_run) no longer gives the
Ports carts a colour (as drawn: the Deck's black); an install that has the blue it wrote loses it once; a colour the user picked
stays. Temp folders only."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf import first_run, shells, theme as theme_mod  # noqa: E402
from cartshelf.theme import Theme  # noqa: E402

BLUE = {"colour": "#2f6fd8", "finish": "solid"}
PORT = SimpleNamespace(key="ports:x.sh", system=SimpleNamespace(id="ports", media="port"))


class PortsBlack(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "theme.json"

    def write(self, **data):
        self.path.write_text(json.dumps(data), encoding="utf-8")

    def saved(self):
        return json.loads(self.path.read_text(encoding="utf-8"))

    def test_a_new_install_gets_no_ports_colour(self):
        self.assertNotIn("ports", first_run.THEME.get("cart_systems", {}))
        self.assertEqual(first_run.THEME["preset"], "desk")                      # the rest of the built-in look stays
        self.assertEqual(shells.resolve(Theme(**{k: v for k, v in first_run.THEME.items()}), PORT), ("original", "solid"))

    def test_the_built_in_blue_goes_once(self):
        self.write(preset="desk", cart_systems={"ports": BLUE, "n64": {"colour": "#112233"}})
        t = Theme.load(self.path)
        self.assertNotIn("ports", t.cart_systems)
        self.assertEqual(t.cart_systems["n64"], {"colour": "#112233"})           # another system's colour stays
        self.assertEqual(shells.resolve(t, PORT), ("original", "solid"))          # as drawn: black
        saved = self.saved()
        self.assertNotIn("ports", saved["cart_systems"])                          # saved at once
        self.assertIn(theme_mod.PORTS_BLUE, saved["done"])

    def test_its_shelf_shape_stays(self):
        self.write(cart_systems={"ports": {**BLUE, "shape": "gba"}})
        self.assertEqual(Theme.load(self.path).cart_systems["ports"], {"shape": "gba"})

    def test_a_colour_the_user_picked_stays(self):
        for own in ({"colour": "#c8352e", "finish": "solid"}, {"colour": "#2f6fd8", "finish": "glossy"},
                    {"colour": "#2f6fd8", "finish": "solid", "hsv": [217, 78, 85]}):
            self.write(cart_systems={"ports": own})
            self.assertEqual(Theme.load(self.path).cart_systems["ports"], own, own)

    def test_only_once_a_later_blue_pick_stays(self):
        self.write(cart_systems={"ports": BLUE})
        t = Theme.load(self.path)
        t.cart_systems["ports"] = dict(BLUE)                                      # the user picks that blue themselves
        t.save()
        self.assertEqual(Theme.load(self.path).cart_systems["ports"], BLUE)

    def test_no_file_yet_nothing_to_take_off_later(self):
        t = Theme.load(self.path)                                                  # (no theme.json)
        t.cart_systems["ports"] = dict(BLUE)
        t.save()
        self.assertEqual(Theme.load(self.path).cart_systems["ports"], BLUE)

    def test_a_text_path_works_too(self):
        """SP install check 2026-12-02: Theme.load(str) crashed in the one-time save (str has no .parent)."""
        self.write(cart_systems={"ports": BLUE})
        t = Theme.load(str(self.path))
        self.assertIsInstance(t.path, Path)
        self.assertNotIn("ports", t.cart_systems)
        self.assertNotIn("ports", self.saved()["cart_systems"])                  # saved, no crash
        self.path.unlink()
        fresh = Theme.load(str(self.path))                                         # no file yet: save() writes it
        fresh.save()
        self.assertIn(theme_mod.PORTS_BLUE, self.saved()["done"])

    def test_a_preset_keeps_the_mark(self):
        self.write(cart_systems={"ports": BLUE})
        t = Theme.load(self.path)
        t.apply_preset("midnight")
        self.assertIn(theme_mod.PORTS_BLUE, t.done)


if __name__ == "__main__":
    unittest.main()
