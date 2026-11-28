"""retroshelf.log on the PC (friend report, 2026-11-28): a new file at about 1 MB, one old one kept; a turn-over Windows refuses loses no line;  [RENAME-STEP2]
the handheld's log unchanged (main.py: PC build only)."""
import logging
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf.pc import log_rotate  # noqa: E402


class Rotate(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "retroshelf.log"  # RENAME-STEP2
        self.log = logging.getLogger(f"test-rotate-{id(self)}")
        self.log.propagate = False
        self.log.setLevel(logging.INFO)

    def handler(self, most):
        h = log_rotate.Handler(self.path, most=most)
        h.setFormatter(logging.Formatter("%(message)s"))
        self.log.addHandler(h)
        self.addCleanup(h.close)
        self.addCleanup(self.log.removeHandler, h)
        return h

    def test_one_old_file_kept(self):
        self.assertEqual((log_rotate.MOST, log_rotate.KEEP), (1 << 20, 1))
        self.handler(1000)
        for i in range(100):
            self.log.info("line %03d %s", i, "x" * 40)
        names = sorted(p.name for p in self.path.parent.iterdir())
        self.assertEqual(names, ["retroshelf.log", "retroshelf.log.1"])  # RENAME-STEP2
        for p in (self.path, self.path.with_name("retroshelf.log.1")):  # RENAME-STEP2
            self.assertLessEqual(p.stat().st_size, 1000)
        self.assertIn("line 099", self.path.read_text(encoding="utf-8"))

    def test_a_refused_turn_over_loses_no_line(self):
        h = self.handler(1000)
        with mock.patch.object(h, "rotate", side_effect=PermissionError("the file is open elsewhere")):
            for i in range(60):
                self.log.info("line %03d %s", i, "x" * 40)
        text = self.path.read_text(encoding="utf-8")
        self.assertEqual([f"line {i:03d}" for i in range(60)], [ln[:8] for ln in text.splitlines()])   # all there, in order
        self.assertFalse(self.path.with_name("retroshelf.log.1").exists())  # RENAME-STEP2
        for i in range(60, 80):                                                     # Windows lets go: it turns over again
            self.log.info("line %03d %s", i, "x" * 40)
        self.assertTrue(self.path.with_name("retroshelf.log.1").exists())  # RENAME-STEP2

    def test_main_uses_it_on_the_pc_only(self):
        src = Path(__file__).resolve().parent.parent.joinpath("main.py").read_text(encoding="utf-8")
        part = src[src.index("cfg.data_dir.mkdir"):src.index("logging.basicConfig(\n        level")]
        self.assertIn('pc_build = getattr(PROFILES.get(cfg.profile), "build", "") == "pc"', part)
        self.assertIn("if pc_build:", part)
        self.assertIn("log_rotate.Handler(", part)
        self.assertIn('logging.FileHandler(cfg.data_dir / cartshelf.LOG_NAME, encoding="utf-8")', part.split("else:")[1])
        self.assertIn("version=%s", src)                                           # (report_zip reads the runs' versions)


if __name__ == "__main__":
    unittest.main()
