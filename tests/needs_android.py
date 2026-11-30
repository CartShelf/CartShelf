"""Test parts that need the Android files (cartshelf/android): skipped where they aren't there. The public copy of CartShelf leaves
android/ out (Android and TV builds are for patrons), and a test module that imports cartshelf.android at its top doesn't even load there
(manager, 2026-11-30: 16 such failures in the public candidate's suite). The pattern for every test:

    from needs_android import needs_android

    @needs_android                          # on a test method or a whole TestCase class
    def test_android_lists(self):
        from cartshelf.android import cores   # imported inside, never at the module's top

tests/ is on sys.path under tools/dev/test_brief.py and `python -m unittest discover tests`."""
import unittest
from pathlib import Path

ANDROID = (Path(__file__).resolve().parent.parent / "cartshelf" / "android" / "__init__.py").is_file()
WHY = "needs the Android files (cartshelf/android), not in this repository"

needs_android = unittest.skipUnless(ANDROID, WHY)
