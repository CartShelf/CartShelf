"""The Scrape Helper works in a public build that leaves cartshelf/android/ out (manager, 2026-11-28: Send to your phone
imported cartshelf.android.clip_file). A separate Python with cartshelf.android blocked imports every helper module and
makes a phone folder plan with a clip in it."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SCRIPT = r'''
import importlib, importlib.abc, os, pkgutil, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
os.environ["CARTSHELF_HELPER_HOME"] = sys.argv[2] + "/home"
os.environ["CARTSHELF_DEV_NOLOG"] = "1"


class NoAndroid(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path=None, target=None):
        if name == "cartshelf.android" or name.startswith("cartshelf.android."):
            raise ImportError("a public build has no " + name)
        return None


sys.meta_path.insert(0, NoAndroid())
import scrapehelper
for m in pkgutil.iter_modules(scrapehelper.__path__):
    importlib.import_module("scrapehelper." + m.name)
from scrapehelper import cards, sendart
root = Path(sys.argv[2]) / "card"
(root / "system").mkdir(parents=True)
card = cards.Card(root)
(card.roms / "gba").mkdir(parents=True)
(card.roms / "gba" / "Game.gba").write_bytes(b"x")
clip = card.data / "videos" / "gba" / "Game.mp4"
clip.parent.mkdir(parents=True)
clip.write_bytes(b"\0" * 64)                      # not a real H.264 clip: it is looked at, and left out
plan = sendart.plan(card, clips=True)
print("OK", len(plan.items), any(m.startswith("cartshelf.android") for m in sys.modules))
'''


class NoAndroidTests(unittest.TestCase):
    def test_the_helper_runs_without_cartshelf_android(self):
        with tempfile.TemporaryDirectory() as t:
            done = subprocess.run([sys.executable, "-c", SCRIPT, str(ROOT), t], capture_output=True, text=True,
                                  timeout=120, cwd=t)
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])
        self.assertIn("OK", done.stdout)
        self.assertTrue(done.stdout.strip().endswith("False"), done.stdout)     # nothing of android/ was loaded

    def test_the_guard_would_catch_it(self):
        bad = SCRIPT.replace("import scrapehelper\n", "import scrapehelper\nimport cartshelf.android.clip_file\n")
        with tempfile.TemporaryDirectory() as t:
            done = subprocess.run([sys.executable, "-c", bad, str(ROOT), t], capture_output=True, text=True,
                                  timeout=120, cwd=t)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("a public build has no cartshelf.android", done.stderr)

    @unittest.skip("needs the Android files, not in this repository")
    def test_android_still_finds_it_where_it_was(self):
        from cartshelf import clip_file
        from cartshelf.android import clip_file as old
        self.assertIs(old.video_kind, clip_file.video_kind)
        self.assertEqual(old.H264, ("avc1", "avc3"))


if __name__ == "__main__":
    unittest.main()
