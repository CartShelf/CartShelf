"""What must never be in this repository, and what must be."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class PublicScope(unittest.TestCase):
    def test_excluded_paths_are_not_here(self):
        rules = [w.strip() for w in (ROOT / "tools/dev/public_exclude.txt").read_text(encoding="utf-8").splitlines()]
        for r in (w for w in rules if w and not w.startswith("#")):
            self.assertFalse((ROOT / r.rstrip("/")).exists(), r)

    def off_test_no_trailer_streaming(self):
        me = Path(__file__).resolve()
        for top in ("retroshelf", "cartshelf", "tools", "scrapehelper", "romtools", "tests"):
            for p in (ROOT / top).rglob("*.py"):
                if p.resolve() == me:
                    continue
                t = p.read_text(encoding="utf-8", errors="replace")
                for bad in ("store.steampowered.com" + "/api", "hls" + "_h264"):
                    self.assertNotIn(bad, t, p)

    def test_handheld_test_hooks_need_their_file(self):
        app = next((ROOT / d / "app.py") for d in ("cartshelf", "retroshelf") if (ROOT / d / "app.py").is_file()).read_text(encoding="utf-8")
        self.assertIn('self.remote_dir = Path("/tmp") if on_device() and (cfg.data_dir / "test-hooks").is_file() else None', app)

    def test_licence_files(self):
        self.assertIn("GNU GENERAL PUBLIC LICENSE", (ROOT / "LICENSE").read_text(encoding="utf-8")[:200])
        for name in ("CREDITS.md", "NOTICE.md", "docs/HANDHELD.md"):
            self.assertTrue((ROOT / name).is_file(), name)


if __name__ == "__main__":
    unittest.main()
