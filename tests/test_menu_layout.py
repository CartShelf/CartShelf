"""START menu layout "A" (owner, 2026-11-21: "dislikes scrolling; long lists feel overwhelming"):
at most 8 tiles on START (12 on the handheld since 2026-12-18: the grid's 4 x 3, still no scrolling) and 7 rows on every page, every setting of the old menu still reachable,
handheld-only pages hidden on the PC build, and START reopens where you left off."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import menus  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402
from cartshelf.systems import BY_ID, SYSTEMS  # noqa: E402

# every setting / button / line of the menu before the change (walked 2026-11-21, a PC dry run, a
# game selected); per-system pages as "<system>|label". "Controller N" lines became one "Controllers".
OLD = {
    "24-hour clock", "<system>|Aspect ratio", "<system>|Resume prompt", "<system>|Brightness",
    "<system>|Colour", "<system>|Emulator", "<system>|Finish", "<system>|Hue", "<system>|Integer scaling",
    "<system>|Reset", "<system>|Rewind", "<system>|Richness", "<system>|Shader", "<system>|Smooth picture",
    "Animations", "Aspect ratio", "Resume prompt", "Background", "Bar colour", "Bar hue",
    "Battery", "Bottom bar", "Brightness", "Button hints", "Cart pictures", "Choose network>", "Colour",
    "Console pictures", "Desk brightness", "Desk colour", "Stickers & posters", "Desk wood", "Developer ID",
    "Developer password", "Download art: <shelf>", "Download art: all systems", "Emulator", "Enable",
    "Fast start-up", "Favorite", "Finish", "Games", "Games size", "Glow", "Hardcore mode", "Highlight",
    "Highlight colour", "Hue", "IP address", "Integer scaling", "Interface sounds", "Knulli", "Network",
    "Night light", "Password", "Preset", "Quit CartShelf", "Replace all art", "Rescan games",
    "Reset this cart", "Reset to Classic", "CartShelf", "Rewind", "Richness", "Run diagnostics",
    "Run settings self-test", "Background", "User", "Set up controller",
    "Shader", "Sharp scaling", "Shelf", "Shelf brightness", "Shelf colour", "Shelf name", "Shelf richness",
    "Systems without games", "Show framerate", "Sign out", "Smooth picture", "Start on",
    "Storage", "Systems size", "Test sign-in", "TheGamesDB key", "Use for all <system>",
    "Username (for games)", "Video snaps", "Volume", "Wall colour", "Wall richness", "Wi-Fi", "Controllers",
}
# (2026-11-22: Game Settings' "Auto save / load" is the "Resume prompt" switch now, the same global.autosave key)
# (2026-11-30, owner's pick A: a system's own "Auto save / load" is "Resume prompt" too, Default = as in Game Settings)
# (2026-11-30, owner's pick A: the handheld's RetroAchievements rows say what they are for: "Username (for games)" ...)
# (2026-11-30, owner's pick A: "Show empty systems" is "Systems without games", Shelves' one row with Add a system and Demo games)
# (2026-11-30, owner's pick A: ScreenScraper's page holds the sign-in and the keys; "ScreenScraper user" / "Test ScreenScraper sign-in" are
#  "User" / "Test sign-in" there, its "Password" is one of the old "Password" rows)
# handheld-only (owner, 2026-11-21: hidden on the PC build)
HANDHELD_ONLY = {
    "<system>|Aspect ratio", "<system>|Resume prompt", "<system>|Emulator", "<system>|Integer scaling",
    "<system>|Rewind", "<system>|Shader", "<system>|Smooth picture", "Aspect ratio", "Resume prompt",
    "Integer scaling", "Rewind", "Shader", "Smooth picture", "Show framerate", "Volume",
    "Wi-Fi", "Choose network>", "Network", "Enable", "Username (for games)", "Password", "Password (for games)", "Hardcore mode",
}



EIGHT_ROW_PAGES = ("This game", "Advanced", "Game Settings", "Display & Sound",
                   "Game Boy", "Game Boy Color", "Game Boy Advance")
NINE_ROW_PAGES = ("Game Settings",    # the handheld's RetroArch menu row, 9th, scrolls (owner 2026-12-19)
                  "Display & Sound")  # "Let CartShelf control dimming and sleep", 9th, scrolls (2026-12-21: the welcome choice, Off again)

class LayoutTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.roms = Path(self.tmp.name) / "roms"
        for s in SYSTEMS:                               # all 17 systems: the grouped pages
            (self.roms / s.id).mkdir(parents=True)
            ext = s.extensions[0] if getattr(s, "extensions", None) else ".zip"
            (self.roms / s.id / f"Game{ext}").write_bytes(b"x")

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def app(self, profile):
        cfg = load_config(str(self.roms), str(Path(self.tmp.name) / f"data-{profile}"), dry_run=True,
                          windowed=True, profile=profile)
        app = App(cfg, headless=True)
        app.mode = "home"
        app.enter_shelf([s.id for s in app.shelves].index("nes"))      # a game selected
        return app

    @staticmethod
    def leaves(app):
        names = {s.name for s in BY_ID.values()}
        out = set()
        looks = []                                   # Theme > Background shows the chosen look's rows only: walk each look
        for scene in ("shelf", "wall", "desk"):
            app.theme.scene, app.theme.desk_style = scene, "wood"
            looks += list(menus.walk_items(app))
        app.theme.scene = "shelf"
        for page, item in looks:
            if item.kind == "submenu":
                if item.label in menus.NO_WALK:
                    out.add(item.label + ">")
                continue
            label = item.label
            if label.startswith("Download art: ") and label != "Download art: all systems":
                label = "Download art: <shelf>"
            if label.startswith("Use for all "):
                label = "Use for all <system>"
            out.add(f"<system>|{label}" if page.title in names else label)
        return out

    def check_sizes(self, app):
        pages = {}
        for page, item in menus.walk_items(app):
            pages[id(page)] = page
        for page in pages.values():
            # Owner 2026-12-01: "we can allow scrolling on sp menus if we must, I just want to avoid it where possible". So 8 rows
            # only where the owner allowed it ("Allow 8 rows"): This game, System > Advanced, Game Settings (CPU speed,
            # 2026-12-16), Display & Sound (Closing the lid, 2026-12-16) and the Game Boy / Game Boy Color / Game Boy Advance
            # pages (colour rows, 2026-12-16). Every other page stays at 7.
            limit = 12 if page.tiles else 9 if page.title in NINE_ROW_PAGES else 8 if page.title in EIGHT_ROW_PAGES else 7     # (START: 12 tiles fill the 4 x 3 grid, 2026-12-18)
            if getattr(page, "ctx", None) is not None and page.title not in ("This game", "This system"):
                # a game's / system's Settings, Controls and Shortcuts (game_pages.py, owner 2026-12-18/19): every setting its emulator
                # really reads (PS1 / N64 have 10 - 11), every button; they scroll ("allow scrolling if we must", owner 2026-12-01)
                continue
            self.assertLessEqual(len(page.items), limit, f"{page.title}: {[i.label for i in page.items]}")
        return pages

    def test_nothing_scrolls_on_any_build(self):
        for profile, device in (("rg34xx-sp", True), ("rg34xx-sp", False), ("desktop-dev", False), ("pc", False)):
            with mock.patch("cartshelf.menus.on_device", return_value=device):
                app = self.app(profile)
                pages = self.check_sizes(app)
                self.assertTrue(any(p.title == "Nintendo" for p in pages.values()))   # 17 systems: groups
                main = menus.main_menu(app)
                self.assertTrue(main.tiles)
                pygame.quit()

    def test_every_old_setting_is_still_reachable_on_the_handheld(self):
        app = self.app("rg34xx-sp")
        old = OLD - {"Storage"} | {"Free space"}         # (Storage is a tile of its own since 2026-12-18; its first row says the free space)
        missing = old - self.leaves(app)
        self.assertEqual(missing, set())

    def test_pc_hides_handheld_only_pages_and_keeps_the_rest(self):
        app = self.app("pc")
        got = self.leaves(app)
        self.assertEqual(OLD - HANDHELD_ONLY - got, set())
        self.assertEqual(got & HANDHELD_ONLY - {"Password"}, set())      # (the PC's ScreenScraper page has a "Password" of its own, 2026-11-30)
        self.assertEqual({m.title for m, i in menus.walk_items(app) if i.label == "Password"}, {"ScreenScraper"})   # and only there
        tiles = [i.label for i in menus.main_menu(app).items]
        self.assertNotIn("Game Settings", tiles)
        self.assertEqual([i.label for i in menus.display_sound(app).items],
                         ["Interface sounds", "Night light", "Screensaver", "Text size", "Window", "Pause CartShelf"])   # PC only
        self.assertIn("Controls", tiles)

    def test_handheld_tiles_and_descriptions(self):
        app = self.app("rg34xx-sp")
        main = menus.main_menu(app)
        self.assertEqual([i.label for i in main.items],          # 12 tiles, 4 x 3 (owner's order, 2026-12-18)
                         ["This game", "Game Settings", "Display & Sound", "Controls",
                          "Look", "Games & Library", "Wi-Fi", "Storage",
                          "Accounts", "Updates", "Power", "System"])
        self.assertEqual([i.label for i in menus.system_menu(app).items], ["Advanced", "Checks", "Backup & restore"])   # (RetroArch menu moved to Game Settings: owner 2026-12-19)
        with mock.patch("cartshelf.menus.on_device", return_value=True):
            self.assertEqual([i.label for i in menus.power_page(app).items],
                             ["Sleep", "Reboot", "Power off", "Exit to EmulationStation"])
        self.assertNotIn("Storage", [i.label for i in menus.system_info(app, "Updates").items])
        self.assertEqual(menus.storage_page(app).items[0].label, "Free space")
        helps = {i.label: i.help for i in main.items}
        self.assertEqual(menus._rows_help(lambda: [menus.Item("Set up buttons")], "Button setup", (("Vibration", "vibration"),)),
                         "Button setup.")                                  # an older build without the row: not named (SP 5)
        self.assertIn("vibration", helps["Controls"])
        with mock.patch("cartshelf.samba_switch.here", return_value=True):     # (a handheld whose Knulli has Samba)
            self.assertIn("file sharing", {i.label: i.help for i in menus.main_menu(app).items}["Wi-Fi"])
        for page, item in menus.walk_items(app):
            if item.kind == "submenu" and page.title not in {"Per-system settings", "Cart & console colours"} \
                    and page.title not in {name for name, _ in menus.SYSTEM_GROUPS}:
                self.assertTrue(item.help, f"{page.title} > {item.label} has no description")

    def test_every_page_draws(self):
        from cartshelf import menu_look
        app = self.app("rg34xx-sp")
        for page, item in menus.walk_items(app):
            app.menu = page.load()
            app.renderer._backdrop = None
            app.render()
        app.menu = None
        self.assertIsNotNone(menu_look)

    def test_start_reopens_where_you_left_off_until_a_game(self):
        app = self.app("rg34xx-sp")

        def go(label):
            app.menu.sel = [i.label for i in app.menu.items].index(label)
            app.on_action("a")
        app.open_menu()
        go("Look")
        go("Theme")
        go("Background")
        app.menu.sel = [i.label for i in app.menu.items].index("Glow")
        app.on_action("down")
        app.on_action("up")
        app.on_action("start")                       # close
        self.assertIsNone(app.menu)
        app.open_menu()
        self.assertEqual(app.menu.title, "Background")
        self.assertEqual(app.menu.items[app.menu.sel].label, "Glow")
        self.assertTrue(app.menu.preview)
        app.on_action("b")
        self.assertEqual(app.menu.title, "Theme")    # the way back is there too
        app.on_action("b")
        app.on_action("b")
        self.assertEqual((app.menu.title, app.menu.items[app.menu.sel].label), ("Main Menu", "Look"))
        app.on_action("b")                           # closed from START itself
        app.open_menu()
        self.assertEqual((app.menu.title, app.menu.items[app.menu.sel].label), ("Main Menu", "Look"))
        app.on_action("start")
        with mock.patch("cartshelf.launcher.run", return_value=(True, "")):
            app.launch(app.game)                     # a game: back to the top
        app.open_menu()
        self.assertEqual((app.menu.title, app.menu.sel), ("Main Menu", 0))

    def test_reopen_stops_where_the_page_changed(self):
        app = self.app("rg34xx-sp")
        menu = menus.reopen(app, ["This game", "Settings", "Emulator", "Emulator"])     # (Emulator is on Settings, 2026-12-19)
        self.assertEqual((menu.title, menu.items[menu.sel].label), ("Emulator", "Emulator"))   # (This game lost Cart colour, 2026-11-28)
        app.mode = "home"                            # no game chosen: no "This game" tile
        app.state.positions.clear()
        with mock.patch.object(type(app), "game", new_callable=mock.PropertyMock, return_value=None):
            menu = menus.reopen(app, ["This game", "Emulator", "Emulator"])
        self.assertEqual((menu.title, menu.sel), ("Main Menu", 0))
        menu = menus.reopen(app, ["Wi-Fi", "Choose network", "x"])   # never scans by itself
        self.assertEqual((menu.title, menu.items[menu.sel].label), ("Wi-Fi", "Choose network"))
        self.assertEqual(menus.reopen(app, None).title, "Main Menu")


if __name__ == "__main__":
    unittest.main()
