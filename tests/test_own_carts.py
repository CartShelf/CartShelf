"""Interface > Cart pictures > Your own pictures (stored "skraper", the default; owner, 2026-11-28: "can I get real carts on
non real games?", "there is already a skraper setting just name it your own pics"): a game's Skraper photo of its real cart,
else the user's own blank-cart photo <data_dir>/carts/<shape>.png with the game's label, else CartShelf's drawn cart;
"CartShelf" = the drawn carts for every game. carts.json beside the photos is optional (the built-in label area of that
shape otherwise); bad files are skipped."""
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
import pygame  # noqa: E402

from cartshelf import art  # noqa: E402
from cartshelf.config import PROJECT_ROOT, shown_folder  # noqa: E402
from needs_android import needs_android  # Android-only parts: skipped where cartshelf/android isn't there (the public copy)  # noqa: E402

BUILT_IN = PROJECT_ROOT / "assets" / "carts"


def photo(path: Path, size=(200, 130), colour=(30, 30, 34)) -> Path:
    """A stand-in for a user's photo: a plain picture of its own size (never one of ours)."""
    s = pygame.Surface(size, pygame.SRCALPHA)
    s.fill(colour)
    path.parent.mkdir(parents=True, exist_ok=True)
    pygame.image.save(s, str(path))
    return path


class _Folders(unittest.TestCase):
    def setUp(self):
        pygame.init()
        self.tmp = Path(tempfile.mkdtemp())
        self.own = self.tmp / "data" / "carts"
        self.own.mkdir(parents=True)
        from cartshelf import scale
        self.kept = list(art._cart_dirs), art.CART_PHOTOS["on"], (scale.S, scale.ART)

    def tearDown(self):
        from cartshelf import scale
        dirs, photos, (s, a) = self.kept
        art.set_cart_dirs(dirs)
        art.use_cart_photos(photos)
        scale.set_scale(s, a)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def builtin_label(self, media):
        return tuple(json.loads((BUILT_IN / "carts.json").read_text(encoding="utf-8-sig"))[media]["label"])


class SpecTests(_Folders):
    def test_without_carts_json_the_built_in_label_area_is_used(self):
        self.assertEqual(tuple(art.cart_spec(self.own, "gba")["label"]), self.builtin_label("gba"))

    def test_a_carts_json_beside_the_pictures_wins(self):
        (self.own / "carts.json").write_text(json.dumps({"gba": {"label": [0.125, 0.2125, 0.7486, 0.6675]}}), encoding="utf-8")
        self.assertEqual(art.cart_spec(self.own, "gba")["label"], [0.125, 0.2125, 0.7486, 0.6675])
        self.assertEqual(tuple(art.cart_spec(self.own, "gb")["label"]), self.builtin_label("gb"))   # other shapes: built-in

    def test_a_broken_or_odd_carts_json_falls_back_quietly(self):
        for text in ("{not json", "[1, 2]", json.dumps({"gba": "oops"}), json.dumps({"gba": {"label": []}})):
            (self.own / "carts.json").write_text(text, encoding="utf-8")
            self.assertEqual(tuple(art.cart_spec(self.own, "gba")["label"]), self.builtin_label("gba"), text)

    def test_an_unknown_shape_has_no_label_area(self):
        self.assertIsNone(art.cart_spec(self.own, "toaster"))

    def test_own_shapes_counts_only_usable_pictures(self):
        photo(self.own / "gba.png")
        photo(self.own / "nes.png")
        photo(self.own / "toaster.png")                       # no such shape
        (self.own / "gb.txt").write_text("x", encoding="utf-8")
        (self.own / "snes.png").mkdir()                       # a folder, not a picture
        self.assertEqual(art.own_shapes(self.own), ["gba", "nes"])
        self.assertEqual(art.own_shapes(self.tmp / "missing"), [])


class TemplateTests(_Folders):
    def test_the_users_picture_comes_first_with_the_built_in_label_area(self):
        photo(self.own / "gba.png", size=(240, 150))
        art.set_cart_dirs([self.own, BUILT_IN])
        img, label, mode = art.template("gba")
        self.assertEqual(img.get_size(), (240, 150))
        self.assertEqual(label, self.builtin_label("gba"))
        self.assertEqual(mode, "rect")
        self.assertEqual(art.template("nes")[0].get_size(), pygame.image.load(str(BUILT_IN / "nes.png")).get_size())

    def test_a_bad_picture_is_skipped_for_the_built_in_one(self):
        (self.own / "gba.png").write_bytes(b"not a png")
        art.set_cart_dirs([self.own, BUILT_IN])
        with self.assertLogs("cartshelf", level="WARNING"):
            img, _, _ = art.template("gba")
        self.assertEqual(img.get_size(), pygame.image.load(str(BUILT_IN / "gba.png")).get_size())

    def test_the_label_lands_on_the_photos_label_area(self):
        photo(self.own / "gba.png", size=(400, 260), colour=(10, 10, 10))
        art.set_cart_dirs([self.own, BUILT_IN])
        label = pygame.Surface((50, 50))
        label.fill((250, 0, 0))
        cart = art.render_from_template("gba", label, "Anguna", "GBA", 130)
        fx, fy, fw, fh = self.builtin_label("gba")
        w, h = cart.get_size()
        mid = cart.get_at((int(w * (fx + fw / 2)), int(h * (fy + fh / 2))))
        self.assertGreater(mid.r, 150)                        # the game's label, in the middle of the label area
        self.assertLess(cart.get_at((2, h // 2)).r, 60)       # the photo's dark edge outside it

    def test_switching_folders_forgets_kept_carts(self):
        art.set_cart_dirs([BUILT_IN])
        builtin = art.template("gba")[0].get_size()
        photo(self.own / "gba.png", size=(240, 150))
        art._standins[("gba", "GBA", 99)] = pygame.Surface((1, 1))
        art.set_cart_dirs([self.own, BUILT_IN])
        self.assertNotEqual(art.template("gba")[0].get_size(), builtin)
        self.assertNotIn(("gba", "GBA", 99), art._standins)

    def test_the_stand_in_disk_key_follows_the_folders(self):
        art.set_cart_dirs([BUILT_IN])
        a = art._standin_key("gba", "GBA", 120)
        art.set_cart_dirs([self.own, BUILT_IN])
        self.assertNotEqual(art._standin_key("gba", "GBA", 120), a)


class ShownFolderTests(unittest.TestCase):
    def test_a_handhelds_card_path_from_its_root(self):
        self.assertEqual(shown_folder(Path("/userdata/system/cartshelf"), "carts"), "system/cartshelf/carts")

    def test_the_pcs_appdata_folder(self):
        from unittest import mock
        with mock.patch.dict(os.environ, {"APPDATA": str(Path("C:/Users/someone/AppData/Roaming"))}):
            p = Path("C:/Users/someone/AppData/Roaming/CartShelf")
            self.assertEqual(shown_folder(p, "consoles"), "%APPDATA%\\" + str(Path("CartShelf/consoles")))
            self.assertEqual(shown_folder(p, "carts"), "%APPDATA%\\" + str(Path("CartShelf/carts")))

    def test_androids_files_folder(self):
        self.assertEqual(shown_folder(Path("/storage/emulated/0/Android/data/app.cartshelf/files/CartShelf"), "carts"),
                         "CartShelf/carts")
        self.assertEqual(shown_folder(Path("/data/user/0/app.cartshelf/files/CartShelf"), "consoles"), "CartShelf/consoles")

    def test_elsewhere_the_full_path(self):
        from unittest import mock
        p = Path(tempfile.gettempdir()) / "CartShelf"
        with mock.patch.dict(os.environ, {"APPDATA": str(Path(tempfile.gettempdir()) / "elsewhere")}):
            self.assertEqual(shown_folder(p, "consoles"), str(p / "consoles"))


class SettingTests(_Folders):
    """The setting end to end, through the app (headless, temp folders)."""

    def make_app(self, cart_art="skraper"):
        from cartshelf.app import App
        from cartshelf.config import load_config
        roms = self.tmp / "roms" / "gba"
        roms.mkdir(parents=True, exist_ok=True)
        (roms / "Anguna.gba").touch()
        cfg = load_config(str(self.tmp / "roms"), str(self.tmp / "data"), dry_run=True, windowed=True)
        cfg.cart_art = cart_art
        app = App(cfg, headless=True)
        self.toasts = []
        app.notify = lambda text, *a, **k: self.toasts.append(text)
        return app

    def test_your_own_pictures_is_the_default_and_reads_the_users_folder(self):
        photo(self.own / "gba.png", size=(240, 150))
        app = self.make_app()
        self.assertEqual(app.cfg.cart_art, "skraper")
        self.assertEqual(art._cart_dirs, [self.own, BUILT_IN])
        self.assertEqual(app.renderer.cart_dirs(), [self.own, BUILT_IN])
        self.assertEqual(art.template("gba")[0].get_size(), (240, 150))
        self.assertTrue(art.CART_PHOTOS["on"])                 # a game's Skraper photo still wins

    def test_cartshelf_leaves_the_users_folder_alone(self):
        photo(self.own / "gba.png", size=(240, 150))
        self.make_app("cartshelf")
        self.assertEqual(art._cart_dirs, [BUILT_IN])
        self.assertNotEqual(art.template("gba")[0].get_size(), (240, 150))
        self.assertFalse(art.CART_PHOTOS["on"])

    def test_switching_says_how_many_shapes_and_back(self):
        photo(self.own / "gba.png", size=(240, 150))
        photo(self.own / "nes.png")
        app = self.make_app("cartshelf")
        app.set_cart_art("skraper")
        self.assertEqual(self.toasts, ["Own carts: 2 shapes"])
        self.assertEqual(art._cart_dirs, [self.own, BUILT_IN])
        self.assertEqual(art.template("gba")[0].get_size(), (240, 150))
        self.assertTrue(art.CART_PHOTOS["on"])
        app.set_cart_art("cartshelf")
        self.assertEqual(art._cart_dirs, [BUILT_IN])
        self.assertFalse(art.CART_PHOTOS["on"])
        self.assertNotEqual(art.template("gba")[0].get_size(), (240, 150))
        self.assertEqual(len(self.toasts), 1)                   # only Your own pictures says anything

    def test_one_shape_and_an_empty_folder(self):
        app = self.make_app("cartshelf")
        app.set_cart_art("skraper")
        self.assertEqual(self.toasts[-1], f"No cart pictures in {shown_folder(app.cfg.data_dir, 'carts')}: CartShelf's stay")
        photo(self.own / "gba.png")
        app.set_cart_art("skraper")
        self.assertEqual(self.toasts[-1], "Own carts: 1 shape")

    def test_the_console_toast_names_the_real_folder(self):
        app = self.make_app()
        app.set_console_art("own")
        self.assertTrue(self.toasts and shown_folder(app.cfg.data_dir, "consoles") in self.toasts[-1], self.toasts)
        app.set_console_art("cartshelf")

    def test_the_menu_offers_it_with_one_paragraph_of_help(self):
        from cartshelf import menus
        app = self.make_app()
        item = next(i for i in menus.look(app).items if i.label == "Cart pictures")
        self.assertEqual(item.options, [("skraper", "Your own pictures"), ("cartshelf", "CartShelf")])
        own = next(i for i in menus.look(app).items if i.label == "Console pictures").options
        self.assertIn(("own", "Your own pictures"), own)                     # the two read the same
        self.assertIn(shown_folder(app.cfg.data_dir, "carts"), item.help)
        self.assertNotIn("\n", item.help)
        console = next(i for i in menus.look(app).items if i.label == "Console pictures")
        self.assertIn(shown_folder(app.cfg.data_dir, "consoles"), console.help)
        self.assertNotIn("retroshelf", console.help.lower())


    @needs_android
    def test_on_android_the_folder_on_this_device_and_this_phone_in_the_hand(self):
        from unittest import mock
        from cartshelf import menus
        from cartshelf.android import help_texts
        app = self.make_app()
        app.cfg.data_dir = Path("/storage/emulated/0/Android/data/app.cartshelf/files/CartShelf")
        with mock.patch.object(menus, "android_build", lambda app: True):
            items = {i.label: i.help for i in menus.look(app).items}
        self.assertIn("in CartShelf/carts on this device.", items["Cart pictures"])
        self.assertTrue(items["Console pictures"].endswith("pictures in CartShelf/consoles on this device."))
        self.assertTrue(help_texts.phone(items["Console pictures"]).endswith("pictures in CartShelf/consoles on this phone."))
        self.assertNotIn("Nicer pictures", items["Cart pictures"] + items["Console pictures"])

if __name__ == "__main__":
    unittest.main()
