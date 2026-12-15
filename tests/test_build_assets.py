"""The PC / Windows demo builds' art (tools/make_windows_demo.ASSET_DIRS, also used by make_pc.py):
after the Firefly removal (2026-11-21) they ship the code-drawn carts and console icons only."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT))


class BuildAssetTests(unittest.TestCase):
    def test_build_ships_only_existing_code_drawn_folders(self):
        import make_windows_demo as demo
        self.assertEqual(demo.ASSET_DIRS, ("carts", "consoles_drawn", "demo_labels", "stickers"))
        for sub in demo.ASSET_DIRS:
            self.assertTrue((ROOT / "assets" / sub).is_dir(), sub)
        self.assertFalse({"consoles", "scenes"} & set(demo.ASSET_DIRS))

    def test_every_system_has_its_console_in_the_build(self):
        import make_windows_demo as demo
        from cartshelf.consoles import ICON_OF
        from cartshelf.systems import SYSTEMS
        shipped = {f.stem for sub in demo.ASSET_DIRS if sub.startswith("consoles")
                   for f in (ROOT / "assets" / sub).glob("*.png")}
        for s in SYSTEMS:
            self.assertIn(ICON_OF.get(s.id, s.id), shipped)       # its own, a shared one, or the stand-in it shows until then


if __name__ == "__main__":
    unittest.main()
