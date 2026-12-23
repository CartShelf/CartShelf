"""tools/public_art.py: public media (README GIFs) must never show brand art (2026-11-22; one icon set,
console icons: CartShelf wording only; carts: the real words or none)."""
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import public_art  # noqa: E402


def cfg(**kw):
    return types.SimpleNamespace(**{"console_art": "cartshelf", "cart_art": "cartshelf", **kw})


class PublicArtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        render, consoles = public_art._studio()
        cls.tmp = Path(tempfile.mkdtemp())
        cls.carts = cls.tmp / "carts"
        cls.icons = cls.tmp / "consoles"
        render.export(render.load(public_art.spec_media()["gb"]), cls.carts, media="gb")
        consoles.export_consoles(cls.icons, only=["gb"])

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def problems(self, carts=None, icons=None, cart_dirs=None, console_dirs=None, **kw):
        carts, icons = carts or self.carts, icons or self.icons
        return public_art.check(cart_dirs or [carts], console_dirs or [icons], cfg(**kw), carts_dir=carts,
                                consoles_dir=icons, only_carts=["gb"], only_consoles=["gb"])

    def test_fresh_exports_pass(self):
        self.assertEqual(self.problems(), [])

    def test_the_renderer_never_draws_a_brand_word(self):
        render, _ = public_art._studio()
        spec = {"wording": [{"text": "GAME BOY"}, {"text": "RetroShelf"}]}
        self.assertEqual([w["text"] for w in render.wording_lines(spec, "on")], ["RetroShelf"])

    def test_the_value_from_before_the_rename_is_refused(self):
        """The app reads only "cartshelf" as its own carts (an old "retroshelf" set in memory = photos with real logos on)."""
        got = self.problems(cart_art="retroshelf", console_art="retroshelf")  # OLD-NAME: the value before the rename
        self.assertTrue(any("cart_art" in p for p in got) and any("console_art" in p for p in got), got)
        for tool in ("record_gifs.py", "record_demo.py", "demo_main.py", "demo_library.py"):     # they set today's value
            if not (ROOT / "tools" / tool).is_file():
                continue                                    # a private tool, not in this repository
            text = (ROOT / "tools" / tool).read_text(encoding="utf-8")
            self.assertNotRegex(text, r"_art\W+=?\s*[\"']retroshelf[\"']|_art[\"']:\s*[\"']retroshelf[\"']", tool)  # OLD-NAME

    def test_a_stale_cart_is_refused(self):
        old = self.tmp / "old-carts"
        shutil.copytree(self.carts, old)
        shutil.copy2(ROOT / "assets" / "carts" / "port.png", old / "gb.png")   # anything but its spec's render
        self.assertTrue(any("gb.png" in p for p in self.problems(carts=old)))

    def test_a_stale_console_icon_is_refused(self):
        old = self.tmp / "old-icons"
        shutil.copytree(self.icons, old)
        shutil.copy2(self.carts / "gb.png", old / "gb.png")
        self.assertTrue(any("consoles_drawn/gb.png" in p for p in self.problems(icons=old)))

    def test_no_spec_carries_brand_wording(self):
        render, consoles = public_art._studio()
        specs = list(public_art.spec_media().values()) + sorted(consoles.SPECS.glob("*.json"))
        for path in specs:
            spec = render.load(path)
            self.assertNotIn("wording_public", spec, path.name)
            for line in spec.get("wording") or []:
                self.assertEqual(render.brand_words(str(line.get("text", ""))), [], f"{path.name}: {line}")

    def test_every_spec_made_picture_in_the_repo_redraws_from_its_spec(self):
        """assets/carts + assets/consoles_drawn ARE the public art: none may be stale (old wording)."""
        self.assertEqual(public_art.stale(), [])

    def test_other_folders_own_photos_and_skraper_carts_are_refused(self):
        self.assertTrue(self.problems(console_dirs=[self.tmp / "own", self.icons]))
        self.assertTrue(self.problems(cart_dirs=[self.tmp / "data-carts", self.carts]))
        self.assertTrue(self.problems(console_art="own"))
        self.assertTrue(self.problems(cart_art="skraper"))


if __name__ == "__main__":
    unittest.main()
