"""game_defaults.py: rewind on out of the box, once, a person's own choice kept (owner 2026-12-18)."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from cartshelf import game_defaults
from cartshelf.device import BatoceraConf


class GameDefaultsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.path = self.dir / "knulli.conf"
        self.path.write_text("# Knulli\nglobal.ratio=auto\n", encoding="utf-8")
        self.conf = BatoceraConf(self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_an_unset_rewind_is_turned_on_and_the_ds_left_off(self):
        self.assertEqual(game_defaults.apply(self.conf, self.dir), ["global.rewind=1", "nds.rewind=0"])
        self.assertEqual(self.conf.get("global.rewind"), "1")
        self.assertEqual(self.conf.get("nds.rewind"), "0")
        self.assertIn("# Knulli", self.path.read_text(encoding="utf-8"))      # the rest of the file kept
        self.assertEqual(json.loads((self.dir / "defaults.json").read_text())["game_settings"], 1)

    def test_a_persons_own_off_stays(self):
        self.conf.set("global.rewind", "0")
        self.conf.set("nds.rewind", "1")
        self.assertEqual(game_defaults.apply(self.conf, self.dir), [])
        self.assertEqual((self.conf.get("global.rewind"), self.conf.get("nds.rewind")), ("0", "1"))

    def test_only_once_a_later_default_choice_is_not_undone(self):
        game_defaults.apply(self.conf, self.dir)
        self.conf.set("global.rewind", "")                 # Game Settings > Rewind > Default
        self.assertEqual(game_defaults.apply(self.conf, self.dir), [])
        self.assertEqual(self.conf.get("global.rewind"), "")

    def test_only_on_a_live_handheld(self):
        app = SimpleNamespace(device=SimpleNamespace(live=False, conf=self.conf), cfg=SimpleNamespace(data_dir=self.dir),
                              build="lite")
        game_defaults.at_start(app)
        self.assertEqual(self.conf.get("global.rewind"), "")
        app.device.live, app.build = True, "pc"
        game_defaults.at_start(app)
        self.assertEqual(self.conf.get("global.rewind"), "")
        app.build = "lite"
        game_defaults.at_start(app)
        self.assertEqual(self.conf.get("global.rewind"), "1")


if __name__ == "__main__":
    unittest.main()
