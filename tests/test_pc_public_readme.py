"""The README in the public PC zip (tools/make_pc.py): today's names, and where things really are."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
import make_pc  # noqa: E402
from cartshelf import profiles, rom_setup  # noqa: E402
from cartshelf.pc import report_zip  # noqa: E402


class PublicReadmeTests(unittest.TestCase):
    def both(self):
        return [make_pc.readme(False), make_pc.readme(True)]

    def test_no_old_name_and_no_config_file_to_edit(self):
        for text in self.both():
            self.assertNotIn("retroshelf", text.lower())
            self.assertNotIn("config.json", text)
            self.assertNotIn("roms_dir", text)
            self.assertNotIn("@", text)                       # every placeholder filled

    def test_it_names_what_the_program_really_uses(self):
        self.assertEqual(profiles.PC.data_dir.name, "CartShelf")
        for text in self.both():
            self.assertIn("%APPDATA%" + chr(92) + profiles.PC.data_dir.name, text)
            self.assertIn(report_zip.NAME, text)
            self.assertIn("START > Games & Library >" + chr(10) + rom_setup.TITLE + ".", text)

    def test_it_says_it_is_not_signed(self):
        for text in self.both():
            for words in ("isn't signed", '"More info", then "Run anyway"', "don't switch" + chr(10) + "your protection off",
                          "https://github.com/CartShelf/CartShelf/issues"):
                self.assertIn(words, text)


if __name__ == "__main__":
    unittest.main()
