"""Emulator choices (settings self-test on the RG SP, 2026-11-22: WARN "PICO-8 > Emulator value
'lexaloffle/pico8_official' isn't one of the menu's choices")."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf import device, menus  # noqa: E402

KNULLI = """<systemList>
 <system><name>pico8</name><emulators>
  <emulator name="libretro"><cores><core default="true">fake08</core><core>retro8</core></cores></emulator>
  <emulator name="lexaloffle"><cores><core>pico8_official</core></cores></emulator>
 </emulators></system>
 <system><name>nes</name><emulators>
  <emulator name="libretro"><cores><core default="true">fceumm</core><core>nestopia</core></cores></emulator>
 </emulators></system>
</systemList>"""
USER = """<systemList>
 <system><name>nes</name><emulators>
  <emulator name="libretro"><cores><core default="true">mesen</core></cores></emulator>
 </emulators></system>
</systemList>"""


class CoresTests(unittest.TestCase):
    def test_knulli_list_with_the_users_file_over_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            knulli, user = Path(tmp) / "knulli.cfg", Path(tmp) / "user.cfg"
            knulli.write_text(KNULLI, encoding="utf-8")
            user.write_text(USER, encoding="utf-8")
            with mock.patch.object(device, "ES_SYSTEMS", (user, knulli)):      # user file first, as on the SP
                cores = device.Device(Path(tmp), live=False).cores()
        self.assertIn(("lexaloffle", "pico8_official"), cores["pico8"])     # no longer hidden by the user file
        self.assertEqual(cores["pico8"][0], ("libretro", "fake08"))          # default first
        self.assertEqual(cores["nes"], [("libretro", "mesen")])              # the user's file wins for its systems

    def test_only_knulli_or_only_the_user_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            knulli = Path(tmp) / "knulli.cfg"
            knulli.write_text(KNULLI, encoding="utf-8")
            with mock.patch.object(device, "ES_SYSTEMS", (Path(tmp) / "none.cfg", knulli)):
                self.assertIn("nes", device.Device(Path(tmp), live=False).cores())


class SavedChoiceTests(unittest.TestCase):
    def conf(self, values):
        return SimpleNamespace(get=lambda k, d=None: values.get(k, ""), set=lambda k, v: values.__setitem__(k, v))

    def test_a_saved_emulator_es_systems_doesnt_list_is_a_choice(self):
        values = {"pico8.emulator": "lexaloffle", "pico8.core": "pico8_official"}
        app = SimpleNamespace(device=SimpleNamespace(conf=self.conf(values),
                                                     cores=lambda: {"pico8": [("libretro", "fake08")]}))
        page = menus.system_settings(app, "pico8")
        item = page.items[0]
        item.load()
        self.assertEqual(item.value, "lexaloffle/pico8_official")
        self.assertIn(("lexaloffle/pico8_official", "pico8_official (lexaloffle)"), item.options)
        self.assertEqual(item.shown(), "pico8_official (lexaloffle)")
        self.assertEqual(menus.with_saved([("a/b", "b (a)")], "a/b"), [("a/b", "b (a)")])   # listed: no copy
        self.assertEqual(menus.with_saved([("a/b", "b (a)")], ""), [("a/b", "b (a)")])

    def test_the_self_test_sees_no_warning(self):
        from cartshelf import selftest
        values = {"pico8.emulator": "lexaloffle", "pico8.core": "pico8_official"}
        app = SimpleNamespace(device=SimpleNamespace(conf=self.conf(values),
                                                     cores=lambda: {"pico8": [("libretro", "fake08")]}))
        page = menus.system_settings(app, "pico8")
        result = selftest.Result()
        selftest.read_setting(page, page.items[0], result)
        self.assertEqual(result.lines[0][0], "PASS")


if __name__ == "__main__":
    unittest.main()
