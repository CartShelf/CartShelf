"""Kiosk mode logic: defaults, allow-list, combo unlock, combo entry, config round trip."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf import kiosk as K  # noqa: E402


def down(*names):
    return lambda b: b in names


class FakeItem:
    def __init__(self, label):
        self.label = label


class KioskTests(unittest.TestCase):
    def test_off_by_default_and_everything_allowed(self):
        k = K.from_config({})
        self.assertFalse(k.enabled)
        self.assertFalse(k.locked)
        self.assertTrue(k.allowed("Accounts", "Anything"))
        for f in K.FEATURES:
            self.assertTrue(k.allows(f))

    def test_from_config_object_and_dict(self):
        class Cfg:
            kiosk = True
            kiosk_combo = ["a", "b"]
        k = K.from_config(Cfg())
        self.assertTrue(k.locked)
        self.assertEqual(k.combo, ("a", "b"))
        self.assertEqual(K.from_config({"kiosk": True}).combo, K.DEFAULT_COMBO)

    def test_locked_allow_list(self):
        k = K.Kiosk(True)
        self.assertTrue(k.allowed("Main Menu", "This game"))
        self.assertTrue(k.allowed("This game", "Favorite"))
        self.assertTrue(k.allowed("Display & Sound", "Volume"))
        self.assertTrue(k.allowed("System", "Power off"))
        for page, item in [("Main Menu", "Accounts"), ("Main Menu", "Look"), ("Main Menu", "Games & Library"),
                           ("Main Menu", "Controls & Wi-Fi"), ("This game", "Hide this game"),
                           ("This game", "Cart colour"), ("This game", "Emulator"),
                           ("System", "Quit CartShelf"), ("System", "Exit to EmulationStation"),
                           ("System", "Advanced"), ("Games & Library", "Download art"),
                           ("This folder", "Delete it"), ("Brand new page", "Anything")]:
            self.assertFalse(k.allowed(page, item), (page, item))
        for f in K.FEATURES:
            self.assertFalse(k.allows(f))
        with self.assertRaises(KeyError):
            k.allows("nonsense")

    def test_filter_items(self):
        k = K.Kiosk(True)
        items = [FakeItem(n) for n in ("Look", "Display & Sound", "Accounts", "System")]
        self.assertEqual([i.label for i in k.filter_items("Main Menu", items)], ["Display & Sound", "System"])
        k.unlocked = True
        self.assertEqual(k.filter_items("Main Menu", items), items)

    def test_unlock_needs_exact_combo_then_start(self):
        k = K.Kiosk(True)
        self.assertFalse(k.on_start(down()))
        self.assertFalse(k.on_start(down("l2", "r2")))               # one missing
        self.assertFalse(k.on_start(down("l2", "r2", "y", "a")))     # extra button (mashing)
        self.assertTrue(k.locked)
        self.assertTrue(k.on_start(down("l2", "r2", "y")))
        self.assertFalse(k.locked)
        k.relock()
        self.assertTrue(k.locked)

    def test_on_start_when_off_does_nothing(self):
        self.assertFalse(K.Kiosk(False).on_start(down("l2", "r2", "y")))

    def test_turning_on_locks_and_reports_notice(self):
        k = K.Kiosk(False)
        self.assertTrue(k.set_enabled(True))
        self.assertTrue(k.locked)
        self.assertFalse(k.set_enabled(True))    # already on: no second notice
        self.assertFalse(k.set_enabled(False))
        self.assertFalse(k.locked)

    def test_combo_validation(self):
        self.assertEqual(K.normalize_combo("y + L2,r2"), ("y", "l2", "r2"))
        for bad in (None, [], ["a"], ["start", "a"], ["up", "a"], ["a", "b", "x", "y", "l"], 5, ["zz", "a"]):
            self.assertEqual(K.normalize_combo(bad), K.DEFAULT_COMBO, bad)
        k = K.Kiosk(True)
        self.assertIsNotNone(k.set_combo(["a"]))
        self.assertEqual(k.combo, K.DEFAULT_COMBO)
        self.assertIsNone(k.set_combo(["select", "a"]))
        self.assertEqual(k.combo, ("a", "select"))
        self.assertEqual(K.combo_text(("a", "l2")), "A + L2")

    def test_to_config_round_trip(self):
        k = K.Kiosk(True, ("b", "x"))
        k2 = K.from_config(k.to_config())
        self.assertTrue(k2.enabled)
        self.assertEqual(k2.combo, ("b", "x"))
        self.assertFalse(k2.unlocked)      # the unlock is never saved

    def test_combo_entry(self):
        k = K.Kiosk(True)
        e = K.ComboEntry(k)
        self.assertFalse(e.confirm())      # nothing held
        self.assertTrue(e.message)
        e.update(down("a"))
        self.assertFalse(e.confirm())      # one button
        e.update(down("x", "l"))
        e.update(down("x"))                # let go of one before START: the bigger set counts
        self.assertTrue(e.confirm())
        self.assertEqual(k.combo, ("x", "l"))
        self.assertTrue(e.done)

    def test_combo_entry_ignores_dpad_and_start(self):
        e = K.ComboEntry(K.Kiosk(True))
        e.update(down("up", "start", "a", "b"))
        self.assertEqual(e.held, ("a", "b"))

    def test_menu_items(self):
        k = K.Kiosk(False)

        class App:
            noticed = 0
            saved = 0

            def show_kiosk_notice(self):
                App.noticed += 1

            def save_kiosk(self, kk):
                App.saved += 1
        items = k.menu_items(App())
        self.assertEqual([i.label for i in items], ["Kiosk mode", "Unlock buttons"])     # Lock now only while it is on (owner, 2026-11-30)
        items[0].change(True)
        self.assertTrue(k.enabled)
        self.assertEqual((App.noticed, App.saved), (1, 1))
        self.assertEqual([i.label for i in k.menu_items(App())], ["Kiosk mode", "Unlock buttons", "Lock now"])
        self.assertIn("L2", items[0].help)



class LockNowTests(unittest.TestCase):
    """Owner's pick A, 2026-11-30 (review-kiosk-lock-now-before-after.png): "Lock now" only while kiosk mode is on; turned off on its page, the
    row goes at once."""

    def test_the_row_goes_when_it_is_turned_off_on_its_page(self):
        from types import SimpleNamespace as NS
        from cartshelf.menus import Menu
        k = K.Kiosk()
        k.set_enabled(True)
        k.unlocked = True                                     # (opened with the combo)
        app = NS(build="pc", save_kiosk=lambda kk: None, show_kiosk_notice=lambda: None, try_kiosk_touch=lambda: False, menu=None)
        page = app.menu = Menu(K.PAGE, k.menu_items(app)).load()
        self.assertEqual([i.label for i in page.items], ["Kiosk mode", "Unlock buttons", "Lock now"])
        page.items[0].change(False)
        self.assertFalse(k.enabled)
        self.assertEqual([i.label for i in app.menu.items], ["Kiosk mode", "Unlock buttons"])
        self.assertIs(app.menu, page)                         # the same page, its rows again
        self.assertEqual(page.sel, 0)


if __name__ == "__main__":
    unittest.main()
