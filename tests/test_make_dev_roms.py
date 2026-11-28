"""tools/make_dev_roms.ensure: a fresh clone has no dev_roms/ (gitignored), so the render tools make it first
(the SP guard's --tree snaps failed with "'gba' is not in list" on a fresh clone); an existing folder is left alone."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import make_dev_roms  # noqa: E402


class EnsureTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = make_dev_roms.ROOT
        make_dev_roms.ROOT = Path(self.tmp.name) / "dev_roms"

    def tearDown(self):
        make_dev_roms.ROOT = self.old
        self.tmp.cleanup()

    def test_a_missing_folder_gets_every_sample_shelf(self):
        root = make_dev_roms.ensure()
        self.assertEqual(root, make_dev_roms.ROOT)
        self.assertEqual(sorted(p.name for p in root.iterdir()), sorted(make_dev_roms.GAMES))
        for system, names in make_dev_roms.GAMES.items():
            self.assertEqual(sorted(p.name for p in (root / system).iterdir()), sorted(names))

    def test_an_existing_folder_is_left_alone(self):
        own = make_dev_roms.ROOT / "gb"
        own.mkdir(parents=True)
        (own / "mine.gb").touch()
        make_dev_roms.ensure()
        self.assertEqual([p.name for p in make_dev_roms.ROOT.iterdir()], ["gb"])
        self.assertEqual([p.name for p in own.iterdir()], ["mine.gb"])

    def test_the_render_tools_use_it(self):
        tools = Path(__file__).resolve().parent.parent / "tools"
        for name in ("preview.py", "animation_strips.py"):
            src = (tools / name).read_text(encoding="utf-8")
            self.assertIn("load_config(str(ensure())", src, name)


if __name__ == "__main__":
    unittest.main()
