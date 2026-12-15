"""Kiosk mode on the PC (owner, 2026-11-25, after a friend was locked out): it turns on once the buttons or keys have worked, and the keyboard's keys
stand beside the controller's buttons in the notice, the choosing page and the row's help. The handheld and the phone are as they were."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import hint_keys, inputs, kiosk as K, kiosk_look, menus, pointer, rom_setup  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402

SPOKEN = {pygame.K_RETURN: "Enter", pygame.K_ESCAPE: "Esc", pygame.K_SPACE: "Space", pygame.K_TAB: "Tab"}


class Base(unittest.TestCase):
    def setUp(self):
        from cartshelf import scale
        self.addCleanup(scale.set_scale, scale.S, scale.ART)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.roms, self.data = Path(tmp.name) / "roms", Path(tmp.name) / "data"
        (self.roms / "gba").mkdir(parents=True)
        (self.roms / "gba" / "A.gba").write_bytes(b"x")
        for p in (mock.patch("cartshelf.pc.installed_launchers", lambda: set()), mock.patch("cartshelf.pc.sources", return_value=[]),
                  mock.patch.object(rom_setup, "candidates", lambda: []), mock.patch.object(pygame.mouse, "set_visible")):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(menus.KIOSK.__setitem__, 0, None)
        self.addCleanup(pointer.enable, False)
        self.addCleanup(hint_keys.DEVICE.__setitem__, 0, "pad")

    def make(self, profile="pc"):
        a = App(load_config(str(self.roms), str(self.data), dry_run=True, windowed=True, profile=profile), headless=True)
        a.cfg.animations = False
        return a

    def page(self, a):
        """Its page, as START > System > Advanced opens it."""
        a.open_menu()
        while a.menu.parent is not None:
            a.menu = a.menu.parent
        for name in ("System", "Advanced", *(("Security",) if a.build == "lite" else ()), "Kiosk mode"):   # handheld: under Security (2026-12-08)
            a.open_submenu(next(i for i in a.menu.items if i.label == name).action())
        return a.menu

    def turn_on(self, a):
        menu = self.page(a)
        menu.sel = 0
        a.on_action("a")
        a.render()
        return menu

    def press(self, a, *keys):
        """Keys of the keyboard, down one after the other and held."""
        for k in keys:
            for action in a.input.actions(pygame.event.Event(pygame.KEYDOWN, key=k, mod=0, unicode="", scancode=0), 0.0):
                a.on_action(action)

    def release(self, a, *keys):
        for k in keys:
            a.input.actions(pygame.event.Event(pygame.KEYUP, key=k, mod=0, scancode=0), 0.0)

    def words(self, draw):
        with mock.patch.object(kiosk_look, "text", wraps=kiosk_look.text) as drawn:
            draw()
        return [c.args[1] for c in drawn.call_args_list]


class TryItOnce(Base):
    def test_nothing_is_on_before_it_worked(self):
        a = self.make()
        menu = self.turn_on(a)
        self.assertEqual(a.kiosk_screen, "try")
        self.assertFalse(a.kiosk.enabled)
        self.assertFalse(self.make().cfg.kiosk)                               # nor saved
        for press in ("a", "x", "y", "l", "r", "l2", "r2", "select", "up", "down", "left", "right", "start"):
            a.on_action(press)                                                 # START without the buttons too
            a.render()
            self.assertEqual((a.kiosk_screen, a.kiosk.enabled), ("try", False), press)
        a.on_action("b")
        self.assertIsNone(a.kiosk_screen)
        self.assertIs(a.menu, menu)
        self.assertFalse(menu.items[0].value)                                  # the row says Off
        self.assertFalse(a.kiosk.enabled)

    def test_with_the_keyboard(self):
        a = self.make()
        self.turn_on(a)
        self.press(a, pygame.K_v, pygame.K_1, pygame.K_2, pygame.K_TAB)
        self.assertTrue(a.kiosk.locked)
        self.assertEqual((a.kiosk_screen, a.menu), ("notice", None))
        self.release(a, pygame.K_TAB, pygame.K_2, pygame.K_1, pygame.K_v)
        a.render()
        self.press(a, pygame.K_RETURN)
        self.assertIsNone(a.kiosk_screen)
        again = self.make()
        self.assertTrue(again.cfg.kiosk and again.kiosk.locked)                # saved
        again.mode = "home"
        self.press(again, pygame.K_v, pygame.K_1, pygame.K_2, pygame.K_TAB)    # and the same keys unlock it
        self.assertFalse(again.kiosk.locked)

    def test_with_m_as_start_and_with_a_controller(self):
        a = self.make()
        self.turn_on(a)
        self.press(a, pygame.K_v, pygame.K_1, pygame.K_2, pygame.K_m)
        self.assertTrue(a.kiosk.locked)
        b = self.make()
        b.kiosk.set_enabled(False)
        self.turn_on(b)
        for x in ("y", "l2", "r2", "start"):
            b.input.down.add(x)
            b.on_action(x)
        self.assertTrue(b.kiosk.locked)

    def test_a_keyboard_that_can_t_hold_three_keys(self):
        """Only two of them arrive: it never turns on; Cancel, choose others, try those."""
        a = self.make()
        self.turn_on(a)
        self.press(a, pygame.K_v, pygame.K_1, pygame.K_TAB)
        self.assertEqual((a.kiosk_screen, a.kiosk.enabled), ("try", False))
        self.release(a, pygame.K_v, pygame.K_1, pygame.K_TAB)
        self.press(a, pygame.K_ESCAPE)
        self.release(a, pygame.K_ESCAPE)
        self.assertIsNone(a.kiosk_screen)
        a.ask_kiosk_combo()
        self.press(a, pygame.K_q, pygame.K_w)
        a.update(1 / 60, 0)
        a.render()
        self.press(a, pygame.K_TAB)
        self.release(a, pygame.K_TAB, pygame.K_q, pygame.K_w)
        self.assertEqual(a.kiosk.combo, ("l", "r"))
        a.menu = None
        self.turn_on(a)
        self.press(a, pygame.K_q, pygame.K_w, pygame.K_TAB)
        self.assertTrue(a.kiosk.locked)

    def test_a_key_too_many_doesn_t_count(self):
        a = self.make()
        self.turn_on(a)
        self.press(a, pygame.K_v, pygame.K_1, pygame.K_2, pygame.K_c, pygame.K_TAB)
        self.assertFalse(a.kiosk.enabled)

    def test_buttons_with_b_among_them(self):
        a = self.make()
        a.kiosk.set_combo(("b", "x"))
        self.turn_on(a)
        a.input.down.update({"x", "b"})
        a.on_action("b")                                                       # held as one of them: not Cancel
        self.assertEqual(a.kiosk_screen, "try")
        a.input.down.add("start")
        a.on_action("start")
        self.assertTrue(a.kiosk.locked)

    def test_a_locked_one_from_before_stays(self):
        a = self.make()
        a.save_kiosk(K.Kiosk(True, ("a", "x")))
        b = self.make()
        self.assertTrue(b.kiosk.locked)
        self.assertEqual((b.kiosk.combo, b.kiosk_screen), (("a", "x"), None))

    def test_off_needs_no_trying_and_on_again_does(self):
        a = self.make()
        a.kiosk.set_enabled(True)
        a.kiosk.unlocked = True
        menu = self.page(a)
        a.on_action("a")
        self.assertEqual((a.kiosk.enabled, a.kiosk_screen), (False, None))
        self.assertIs(a.menu, menu)
        a.on_action("a")
        self.assertEqual(a.kiosk_screen, "try")

    def test_the_mouse(self):
        a = self.make()
        self.assertIsNotNone(a.pointer)
        menu = self.turn_on(a)
        a.render()
        kinds = [(k, x) for _, k, x in pointer._hits]
        self.assertEqual(kinds, [("panel", None), ("hint", "B")])              # nothing of the menu under it
        at = next(r.center for r, k, x in pointer._hits if k == "hint")
        for pos, left in (((20, 20), "try"), (at, None)):
            for t in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
                a.pointer.handle(a, pygame.event.Event(t, pos=pos, button=1, touch=False))
            self.assertEqual(a.kiosk_screen, left, pos)
        self.assertIs(a.menu, menu)
        self.assertFalse(a.kiosk.enabled)


class FastMouse(Base):
    """A click before the card's first (and second) frame: never on the menu that was drawn before it."""
    def click(self, a, pos):
        for t in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
            a.pointer.handle(a, pygame.event.Event(t, pos=pos, button=1, touch=False))

    def test_try_notice_and_choosing(self):
        for frames in (0, 1):
            for what in ("try", "notice", "choose"):
                a = self.make()
                menu = self.page(a)
                menu.sel = 0
                for _ in range(2):
                    a.render()
                at = [r.center for r, k, x in pointer._shown if k in ("row", "value", "hint")]
                if what == "choose":
                    a.ask_kiosk_combo()
                else:
                    a.kiosk_screen = what
                for _ in range(frames):
                    a.render()
                for pos in at:
                    hint = frames and any(r.collidepoint(pos) for r, k, x in pointer._hits if k == "hint")
                    if not hint:                                # (one of the card's own may lie there)
                        self.click(a, pos)
                self.assertEqual((a.kiosk_screen, a.combo_entry is not None, menu.sel), (None if what == "choose" else what, what == "choose", 0), (frames, what))
                self.assertFalse(a.kiosk.enabled)


class DarkScreen(Base):
    def test_the_page_says_what_wakes_a_dark_screen(self):
        for profile, want in (("pc", (menus.KIOSK_DARK,)), ("rg34xx-sp", ())):
            a = self.make(profile)
            m = self.page(a)
            self.assertEqual((m.title, m.paragraph), ("Kiosk mode", want), profile)
            a.render()


class Words(Base):
    def test_the_keys_are_the_keyboard_s(self):
        for b in (*K.COMBO_BUTTONS, "start"):
            names = set()
            for k in (k for k, action in inputs.KEYMAP.items() if action == b):
                name = pygame.key.name(k)
                names.add(SPOKEN.get(k, name.upper() if len(name) == 1 else name))
            self.assertIn(K.key_name(b), names, b)
        self.assertEqual(K.keys_text(K.DEFAULT_COMBO), "V + 1 + 2")

    def test_the_rows_help(self):
        a = self.make()
        rows = self.page(a).items
        self.assertEqual(rows[0].help, "Hides settings and editing. Unlock: hold V + 1 + 2, then press Tab (controller: hold Y + L2 + R2, then START).")
        self.assertIn("V + 1 + 2 + Tab", rows[1].help)
        from cartshelf import menu_look as ml
        from cartshelf.art import font
        from cartshelf.scale import px as P
        for r in rows:
            self.assertLessEqual(len(ml.wrap(r.help, font(P(15)), a.canvas.get_width() - P(80))), 2, r.help)

    def test_the_cards(self):
        a = self.make()
        k = a.kiosk
        for draw, must in ((lambda: kiosk_look.draw_try(a.canvas, k), ("Try it once", "V", "Tab", "L2", "START")),
                           (lambda: kiosk_look.draw_notice(a.canvas, k, True), ("Kiosk mode is on", "V", "Tab", "R2", "START")),
                           (lambda: kiosk_look.draw_combo_entry(a.canvas, K.ComboEntry(k), True), ("Choose your unlock buttons", "V", "Y"))):
            said = self.words(draw)
            for w in must:
                self.assertIn(w, said)
            self.assertFalse([w for w in said if w.endswith("...")], said)       # nothing cut short

    def test_four_of_the_widest(self):
        a = self.make()
        a.kiosk.set_combo(("select", "l2", "r2", "x"))
        for draw in (lambda: kiosk_look.draw_try(a.canvas, a.kiosk), lambda: kiosk_look.draw_notice(a.canvas, a.kiosk, True),
                     lambda: kiosk_look.draw_combo_entry(a.canvas, K.ComboEntry(a.kiosk), True)):
            with mock.patch.object(kiosk_look, "_row", wraps=kiosk_look._row) as rows:
                draw()
            for call in rows.call_args_list:
                parts = call.args[1]
                wide = sum((kiosk_look.text(kiosk_look.Px(p[2]), p[1], (0, 0, 0)).get_width() if p[0] == "t" else
                            (kiosk_look._cap_w if p[0] == "cap" else kiosk_look._chip_w)(p[1])) for p in parts) + kiosk_look.Px(8) * (len(parts) - 1)
                self.assertLess(wide, kiosk_look.Px(kiosk_look.KEY_W) - kiosk_look.Px(20), parts)

    def test_the_message_after_choosing(self):
        a = self.make()
        a.ask_kiosk_combo()
        a.input.down.update({"l", "r"})
        a.update(1 / 60, 0)
        a.on_action("start")
        self.assertEqual(a.toast[0], "Unlock: hold Q + W, then press Tab (controller: hold L1 + R1, then START)")

    def test_at_both_sizes_and_with_either_hints(self):
        for device in ("pad", "keyboard"):
            hint_keys.DEVICE[0] = device
            a = self.make()
            for size in ((1280, 720), (1120, 720)):
                c = pygame.Surface(size)
                kiosk_look.draw_try(c, a.kiosk)
                kiosk_look.draw_notice(c, a.kiosk, True)
                e = K.ComboEntry(a.kiosk)
                kiosk_look.draw_combo_entry(c, e, True)
                e.held, e.message = ("y", "l2"), "Hold at least 2 buttons."
                kiosk_look.draw_combo_entry(c, e, True)


class Handheld(Base):
    def test_as_it_was(self):
        a = self.make("rg34xx-sp")
        menu = self.page(a)
        self.assertEqual(menu.items[0].help, "Hides settings and editing. Unlock: hold Y + L2 + R2, then press START.")
        self.assertEqual(menu.items[1].help, "Now Y + L2 + R2 + START. Choose your own.")
        a.on_action("a")
        self.assertEqual((a.kiosk_screen, a.kiosk.enabled), ("notice", True))
        self.assertIn("then press START.", self.words(a.render))
        a.on_action("a")
        a.kiosk.unlocked = True
        a.ask_kiosk_combo()
        self.assertIn("A, B, X, Y, L1, R1, L2, R2 and SELECT can be used.", self.words(a.render))
        a.input.down.update({"l", "r"})
        a.update(1 / 60, 0)
        a.on_action("start")
        self.assertEqual(a.toast[0], "Unlock: hold L1 + R1, then START")


del Base

if __name__ == "__main__":
    unittest.main()
