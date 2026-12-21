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


class TextSizeOnceTests(unittest.TestCase):
    """Large text by default, once per handheld (owner 2026-12-20); any size picked afterwards stays."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def cfg(self, size=100):
        from cartshelf.config import Config
        return Config(roms_dir=self.dir, data_dir=self.dir, dry_run=True, fullscreen=False, text_size=size)

    def saved(self):
        return json.loads((self.dir / "config.json").read_text())["text_size"]

    def test_an_update_from_medium_becomes_large_and_is_saved(self):
        cfg = self.cfg(100)
        self.assertTrue(game_defaults.text_size_once(cfg))
        self.assertEqual((cfg.text_size, self.saved()), (110, 110))
        self.assertEqual(json.loads((self.dir / "defaults.json").read_text())["text_size"], 1)

    def test_a_smaller_size_picked_afterwards_stays(self):
        game_defaults.text_size_once(self.cfg(120))
        cfg = self.cfg(90)                               # Look > Text size > Small, then a restart
        self.assertFalse(game_defaults.text_size_once(cfg))
        self.assertEqual(cfg.text_size, 90)

    def test_the_rewind_mark_is_kept_beside_it(self):
        (self.dir / "defaults.json").write_text('{"game_settings": 1}')
        game_defaults.text_size_once(self.cfg())
        self.assertEqual(json.loads((self.dir / "defaults.json").read_text()), {"game_settings": 1, "text_size": 1})

    def test_only_on_a_live_handheld(self):
        cfg = self.cfg()
        app = SimpleNamespace(device=SimpleNamespace(live=False), cfg=cfg, build="lite")
        game_defaults.text_at_start(app)
        app.device.live, app.build = True, "pc"
        game_defaults.text_at_start(app)
        self.assertEqual(cfg.text_size, 100)
        app.build = "lite"
        game_defaults.text_at_start(app)
        self.assertEqual(cfg.text_size, 110)


if __name__ == "__main__":
    unittest.main()
