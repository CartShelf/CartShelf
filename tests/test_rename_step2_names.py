"""Rename step 2 (2026-12-05): the build guards forbid today's log name as well as the old one, and code that keeps the old
name on purpose is marked OLD-NAME (RENAME-STEP2 = still to do)."""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import make_windows_demo as demo  # noqa: E402

# frozen for the running SP install (manager, 2026-12-05): their markers are changed after it
FROZEN = {"cartshelf/backup.py", "cartshelf/app.py", "cartshelf/menus.py", "cartshelf/remote_cmd.py"}


class NamesTests(unittest.TestCase):
    def test_the_build_guards_forbid_both_log_names(self):
        self.assertLessEqual({"cartshelf.log", "retroshelf.log"}, demo.FORBIDDEN_NAMES)   # make_pc's scan reads this set too

    def test_old_names_kept_on_purpose_are_old_name(self):
        """An OLD_* constant or a one-time move reads the old name for good: not a step-2 leftover."""
        kept = re.compile(r"^\s*(_?OLD_[A-Z_]*\s*=|.*move_once\()")
        bad = []
        for py in list((ROOT / "cartshelf").rglob("*.py")) + list((ROOT / "scrapehelper").rglob("*.py")) + \
                list((ROOT / "romtools").rglob("*.py")):
            for n, line in enumerate(py.read_text(encoding="utf-8").splitlines(), 1):
                if kept.match(line) and "RENAME-STEP2" in line and py.relative_to(ROOT).as_posix() not in FROZEN:
                    bad.append(f"{py.relative_to(ROOT)}:{n}")
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
