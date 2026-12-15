"""tools/make_installer_art.py: the installer's pictures, drawn in code from our own art (2026-11-22)."""
import os
import struct
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import pygame  # noqa: E402
import make_installer_art as mia  # noqa: E402


class InstallerArtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from cartshelf import art                 # (on the path through make_installer_art)
        art.reset_fonts()                         # fonts kept by an earlier test file die with its pygame.quit(): this file runs in any order
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.tmp.name)
        cls.made = mia.write(cls.out)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_all_files_made(self):
        self.assertEqual(sorted(p.name for p in self.made),
                         ["cartshelf.ico", "small-110.bmp", "small-55.bmp", "wizard-164.bmp", "wizard-328.bmp"])

    def test_sizes_and_24_bit_bmp(self):
        for name, size in (("wizard-164.bmp", (164, 314)), ("wizard-328.bmp", (328, 628)),
                           ("small-55.bmp", (55, 55)), ("small-110.bmp", (110, 110))):
            data = (self.out / name).read_bytes()
            self.assertEqual(data[:2], b"BM", name)
            w, h = struct.unpack_from("<ii", data, 18)
            bpp = struct.unpack_from("<H", data, 28)[0]
            self.assertEqual((w, abs(h)), size, name)
            self.assertEqual(bpp, 24, name)          # what Inno Setup reads: no alpha

    def test_icon_is_an_ico(self):
        data = (self.out / "cartshelf.ico").read_bytes()
        self.assertEqual(struct.unpack_from("<HHH", data, 0)[:2], (0, 1))

    def test_carts_are_our_drawn_carts(self):
        # every build shows "CartShelf" wording (2026-11-22): the installer uses the app's own assets/carts
        from cartshelf import art
        for media in ("gb", "snes"):
            img = mia._cart(pygame, media)
            self.assertIsNotNone(img, media)
            self.assertEqual(img.get_size(), art.template(media)[0].get_size(), media)

    def test_the_panel_is_not_empty(self):
        img = pygame.image.load(str(self.out / "wizard-164.bmp"))
        colours = {tuple(img.get_at((x, y))[:3]) for x in range(0, 164, 8) for y in range(0, 314, 8)}
        self.assertGreater(len(colours), 30)        # logo, carts: not a flat fill

    def test_the_scrape_helper_look(self):
        # owner picked "B" (2026-11-22): the Scrape Helper's flat dark #18181e with an amber #f0ba50 shelf line
        img = pygame.image.load(str(self.out / "wizard-164.bmp"))
        self.assertEqual(tuple(img.get_at((2, 2)))[:3], (24, 24, 30))
        amber = [(x, y) for y in range(img.get_height()) for x in range(img.get_width())
                 if tuple(img.get_at((x, y)))[:3] == (240, 186, 80)]
        self.assertGreater(len(amber), 100)
        small = pygame.image.load(str(self.out / "small-55.bmp"))
        self.assertEqual(tuple(small.get_at((0, 0)))[:3], (24, 24, 30))


class InstallerScriptTests(unittest.TestCase):
    """installer/CartShelf-PC.iss: the dark look is only a layer over the normal wizard."""

    @classmethod
    def setUpClass(cls):
        cls.text = (ROOT / "installer" / "CartShelf-PC.iss").read_text(encoding="utf-8")

    def test_welcome_page_is_shown(self):
        self.assertIn("DisableWelcomePage=no", self.text)          # Inno hides it by default: no big picture

    def test_full_dark_wizard_with_our_pictures(self):
        # Inno 6.6+'s own dark wizard (dark buttons / progress bar / title bar), our pictures on top (owner, 2026-11-22)
        self.assertIn("WizardStyle=modern dark", self.text)
        self.assertIn("WizardBackColor=#18181e", self.text)
        self.assertIn("WizardImageFileDynamicDark=", self.text)
        self.assertIn("WizardSmallImageFileDynamicDark=", self.text)
        for label in ("PageNameLabel", "WelcomeLabel1", "FinishedHeadingLabel"):
            self.assertIn(f"{label}.StyleElements := [];", self.text)      # our amber gets through the theme

    def test_high_contrast_keeps_the_plain_wizard(self):
        self.assertIn("IsHighContrast", self.text)
        self.assertIn("if not Dark then Exit;", self.text)          # InitializeWizard and CurPageChanged

    def test_positions_are_scaled_for_dpi(self):
        self.assertIn("ScaleX(", self.text)
        self.assertIn("ScaleY(", self.text)

    def test_dark_title_bar_is_guarded(self):
        i = self.text.index("procedure DarkTitleBar")
        body = self.text[i:self.text.index("procedure InitializeWizard", i)]
        self.assertIn("DwmSetWindowAttribute(Wnd, 20", body)
        self.assertIn("try", body)
        self.assertIn("except", body)                               # an older Windows just keeps the light bar
        self.assertIn("delayload", self.text)
        # only reached when not in high contrast
        self.assertLess(self.text.index("if not Dark then Exit;"), self.text.index("DarkTitleBar(WizardForm.Handle)"))

    def test_scrape_helper_is_an_optional_component(self):
        self.assertIn("[Components]", self.text)
        self.assertIn('Name: "helper"; Description: "Scrape Helper', self.text)
        self.assertIn('Types: full', self.text)                     # ticked by default
        self.assertIn(r'DestDir: "{app}\ScrapeHelper"', self.text)  # its own subfolder
        self.assertIn(r'{autoprograms}\CartShelf Scrape Helper', self.text)
        self.assertIn(r'Excludes: "\ffmpeg\*"', self.text)         # shares CartShelf's ffmpeg: no second copy
        self.assertIn("wpSelectComponents", self.text)               # the Components page is a step chip too

    def test_helper_folder_can_be_overridden(self):
        self.assertIn("#ifndef HelperDir", self.text)               # /DHelperDir=... (its own folder)

    def test_uninstall_asks_before_removing_the_helper_keys(self):
        i = self.text.index("RetroShelfHelper'")  # RENAME-STEP2
        after = self.text[i - 120:i + 400]
        self.assertIn("Asked('Remove the Scrape Helper''s settings", after)     # (silent = No: tests/test_uninstall_list.py)
        asked = self.text[self.text.index("function Asked"):]
        self.assertIn("UninstallSilent", asked[:900])
        self.assertIn("MB_YESNO", asked[:900])

    def test_preview_never_leaks_into_a_real_build(self):
        # the screenshot variant (/DPreview) is an #ifdef branch: not uninstallable, own AppId, one file, a wait
        # command. A real build (no Preview) must still use the real AppId, install everything and never wait.
        real = []
        skip = 0
        for line in self.text.splitlines():
            s = line.strip()
            if s.startswith("#ifdef Preview"):
                skip += 1
            elif s.startswith("#ifndef Preview"):
                pass
            elif s.startswith("#else") and skip:
                skip -= 1
                real.append("#ELSE")
                continue
            elif s.startswith("#endif") and skip:
                skip -= 1
                continue
            if not skip:
                real.append(line)
        body = chr(10).join(real)
        self.assertNotIn("Uninstallable=no", body)
        self.assertNotIn("ping -n", body)
        self.assertIn("9C1D7A42-3B5E-4F0A-8D61-7E2F4B9A1C30", body)
        self.assertIn(r'Source: "{#Src}\*"', body)


if __name__ == "__main__":
    unittest.main()
