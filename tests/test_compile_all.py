"""Every tracked Python file compiles with warnings as errors.

The SP's Python 3.12 printed "scraper.py:334: SyntaxWarning: invalid escape sequence '\\|'" at start-up (3.11 on
the PC only warns quietly, as a DeprecationWarning). Newer Pythons will make these errors, so any warning raised
while compiling fails here, on the PC, before an install.
"""
import subprocess
import sys
import unittest
import warnings
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))


def python_files():
    """The repo's tracked .py files (git), else every .py outside build / cache / venv folders."""
    try:
        out = subprocess.run(["git", "-C", str(REPO), "ls-files", "*.py"], capture_output=True, text=True,
                             check=True).stdout.split()
        if out:
            return [REPO / f for f in out]
    except (OSError, subprocess.CalledProcessError):
        pass
    skip = {"dist", "build", "dev_data", "venv", ".venv", "__pycache__", ".git"}
    return [p for p in REPO.rglob("*.py") if not skip & set(p.relative_to(REPO).parts)]


class CompileAllTests(unittest.TestCase):
    def test_every_file_compiles_without_warnings(self):
        files = python_files()
        self.assertGreater(len(files), 100)
        bad = []
        for path in files:
            if not path.is_file():                     # tracked but deleted in the working tree
                continue
            source = path.read_text(encoding="utf-8")
            with warnings.catch_warnings():
                warnings.simplefilter("error")         # SyntaxWarning / DeprecationWarning -> exception
                try:
                    compile(source, str(path), "exec")
                except (SyntaxError, SyntaxWarning, DeprecationWarning) as exc:
                    bad.append(f"{path.relative_to(REPO).as_posix()}:{getattr(exc, 'lineno', '?')}: {exc}")
        self.assertEqual(bad, [], "\n" + "\n".join(bad))

    def test_libretro_illegal_characters_unchanged(self):
        # the scraper.py:334 fix must replace exactly the same characters as before, backslash included
        from cartshelf import scraper
        self.assertEqual(sorted(chr(k) for k in scraper._ILLEGAL), sorted('"&*/:<>?\\`|'))
        self.assertEqual("a\\b|c?".translate(scraper._ILLEGAL), "a_b_c_")


if __name__ == "__main__":
    unittest.main()
