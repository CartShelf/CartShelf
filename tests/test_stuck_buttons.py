"""Stuck buttons (SP 4, 2026-12-15 23:18): Down was held as Strikers closed, and CartShelf kept scrolling afterwards although the
pad read centred. A held / repeating button is now checked against the real pad (real_buttons.py) and let go when the pad has it
up, and on the way back from a game whatever is still down is ignored until it is let go (inputs.Input.settle)."""
import os
import struct
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import inputs, real_buttons as rb  # noqa: E402

SP_MAP = {"h0:up": "up", "h0:down": "down", "h0:left": "left", "h0:right": "right", "b0": "a", "b1": "b",
          "b6": "select", "b7": "start", "b8": "menu", "a0:+": "right", "a0:-": "left"}


def ev(t, **kw):
    return pygame.event.Event(t, **kw)


def hat(x, y):
    return ev(pygame.JOYHATMOTION, hat=0, value=(x, y), instance_id=0, joy=0)


class FakeReal:
    """The real pad: `now` = the signatures down."""
    def __init__(self, now=()):
        self.now = None if now is None else set(now)
        self.looks = 0

    def down(self):
        self.looks += 1
        return None if self.now is None else set(self.now)


def make(real=None):
    inp = inputs.Input(dict(SP_MAP))
    inp.real = real
    return inp


def repeats_for(inp, start, secs, step=0.016):
    out, t = [], start
    while t < start + secs:
        out += inp.repeats(t)
        t += step
    return out


class LostReleaseTests(unittest.TestCase):
    def setUp(self):
        pygame.init()

    def tearDown(self):
        pygame.quit()

    def test_the_sp4_case_a_lost_release_stops_repeating(self):
        real = FakeReal({"h0:down"})
        inp = make(real)
        self.assertEqual(inp.actions(hat(0, -1), 0.0), ["down"])
        self.assertIn("down", repeats_for(inp, 0.0, 1.0))         # really held: it repeats
        real.now = set()                                          # let go, but the release event never comes
        later = repeats_for(inp, 1.0, 1.0)
        self.assertLessEqual(later.count("down"), 3)              # at most the ~0.2 s before two looks agree
        self.assertEqual(repeats_for(inp, 2.0, 5.0), [])
        self.assertFalse(inp.is_down("down"))
        self.assertEqual(inp.actions(hat(0, -1), 7.0), ["down"])  # and a new press works at once
        self.assertEqual(inp.actions(hat(0, 0), 7.1), [])
        self.assertEqual(repeats_for(inp, 7.1, 2.0), [])

    def test_a_real_hold_keeps_repeating(self):
        inp = make(FakeReal({"h0:down"}))
        inp.actions(hat(0, -1), 0.0)
        got = repeats_for(inp, 0.0, 10.0)
        self.assertGreater(got.count("down"), 100)                 # ~14 a second after the first 0.32 s
        self.assertTrue(inp.is_down("down"))

    def test_one_look_that_misses_the_button_does_not_drop_it(self):
        real = FakeReal({"h0:down"})
        inp = make(real)
        inp.actions(hat(0, -1), 0.0)
        repeats_for(inp, 0.0, 0.5)
        real.now = set()
        inp.repeats(0.6)                                          # one look: up (e.g. its release still on its way)
        real.now = {"h0:down"}
        self.assertIn("down", repeats_for(inp, 0.7, 1.0))
        self.assertTrue(inp.is_down("down"))

    def test_any_button_not_only_the_dpad(self):
        real = FakeReal({"b8", "b0"})
        inp = make(real)
        inp.actions(ev(pygame.JOYBUTTONDOWN, button=8, instance_id=0, joy=0), 0.0)
        inp.actions(ev(pygame.JOYBUTTONDOWN, button=0, instance_id=0, joy=0), 0.0)
        self.assertTrue(inp.is_down("menu") and inp.is_down("a"))
        real.now = set()
        repeats_for(inp, 0.0, 0.5)
        self.assertFalse(inp.is_down("menu"))
        self.assertFalse(inp.is_down("a"))

    def test_a_stick_too(self):
        real = FakeReal({"a0:+"})
        inp = make(real)
        self.assertEqual(inp.actions(ev(pygame.JOYAXISMOTION, axis=0, value=0.9, instance_id=0, joy=0), 0.0), ["right"])
        real.now = set()
        repeats_for(inp, 0.0, 0.6)
        self.assertEqual(repeats_for(inp, 0.6, 2.0), [])
        self.assertEqual(inp.actions(ev(pygame.JOYAXISMOTION, axis=0, value=0.9, instance_id=0, joy=0), 3.0), ["right"])

    def test_nothing_held_nothing_read(self):
        real = FakeReal(set())
        inp = make(real)
        repeats_for(inp, 0.0, 5.0)
        self.assertEqual(real.looks, 0)                          # idle: no reads at all (idle CPU)

    def test_looks_are_spaced(self):
        real = FakeReal({"h0:down"})
        inp = make(real)
        inp.actions(hat(0, -1), 0.0)
        repeats_for(inp, 0.0, 1.0, step=0.001)
        self.assertLessEqual(real.looks, 11)

    def test_without_any_pad_state_a_repeat_ends_after_the_blind_limit(self):
        inp = make(FakeReal(None))
        inp.actions(hat(0, -1), 0.0)
        self.assertIn("down", repeats_for(inp, 0.0, 2.0))
        t = inputs.BLIND_HOLD_S + 1
        repeats_for(inp, 2.0, t - 2.0, step=0.05)
        self.assertEqual(repeats_for(inp, t, 2.0), [])

    def test_the_release_still_ends_it_at_once(self):
        inp = make(FakeReal({"h0:up"}))
        inp.actions(hat(0, 1), 0.0)
        inp.actions(hat(0, 0), 0.1)
        self.assertEqual(repeats_for(inp, 0.1, 2.0), [])


class SettleTests(unittest.TestCase):
    def setUp(self):
        pygame.init()

    def tearDown(self):
        pygame.quit()

    def test_down_held_as_the_game_closes_does_nothing(self):
        real = FakeReal({"h0:down"})
        inp = make(real)
        inp.actions(hat(0, -1), 0.0)                              # before the game: held (its release lost in the game)
        self.assertEqual(inp.settle(), {"h0:down"})
        self.assertFalse(inp.is_down("down"))
        self.assertEqual(inp.actions(hat(0, -1), 1.0), [])        # SDL catching up with the hat: no press
        self.assertEqual(repeats_for(inp, 1.0, 3.0), [])          # and no scrolling
        real.now = set()
        self.assertEqual(inp.actions(hat(0, 0), 4.0), [])         # let go
        self.assertEqual(inp.actions(hat(0, -1), 5.0), ["down"])  # pressed again: works
        self.assertEqual(inp.actions(hat(0, 0), 5.1), [])
        self.assertEqual(repeats_for(inp, 5.1, 2.0), [])

    def test_a_button_held_from_the_game_presses_nothing_until_let_go(self):
        real = FakeReal({"b0"})
        inp = make(real)
        inp.settle()
        self.assertEqual(inp.actions(ev(pygame.JOYBUTTONDOWN, button=0, instance_id=0, joy=0), 0.5), [])
        self.assertEqual(inp.actions(ev(pygame.JOYBUTTONUP, button=0, instance_id=0, joy=0), 0.6), [])
        self.assertEqual(inp.actions(ev(pygame.JOYBUTTONDOWN, button=0, instance_id=0, joy=0), 0.7), ["a"])

    def test_a_lost_release_of_an_ignored_button_is_found_too(self):
        real = FakeReal({"h0:down"})
        inp = make(real)
        inp.settle()
        real.now = set()                                          # let go; the event lost again
        repeats_for(inp, 0.0, 0.5)
        self.assertEqual(inp.ignore, set())
        self.assertEqual(inp.actions(hat(0, -1), 1.0), ["down"])

    def test_settle_without_pad_state_is_a_plain_reset(self):
        inp = make(None)
        inp.actions(hat(0, -1), 0.0)
        self.assertEqual(inp.settle(), set())
        self.assertFalse(inp.is_down("down"))
        self.assertEqual(inp.actions(hat(0, -1), 1.0), ["down"])


class KeyboardTests(unittest.TestCase):
    def setUp(self):
        pygame.init()

    def tearDown(self):
        pygame.quit()

    def test_a_key_the_keyboard_has_up_is_let_go(self):
        inp = make(FakeReal(set()))
        inp._keys_down = lambda: {pygame.K_DOWN: True}            # down at its press: the keyboard state follows it
        self.assertEqual(inp.actions(ev(pygame.KEYDOWN, key=pygame.K_DOWN, mod=0), 0.0), ["down"])
        inp._keys_down = lambda: {pygame.K_DOWN: False}
        repeats_for(inp, 0.0, 0.5)
        self.assertFalse(inp.is_down("down"))

    def test_a_held_key_keeps_repeating(self):
        inp = make(FakeReal(set()))
        inp.actions(ev(pygame.KEYDOWN, key=pygame.K_DOWN, mod=0), 0.0)
        inp._keys_down = lambda: {pygame.K_DOWN: True}
        self.assertGreater(repeats_for(inp, 0.0, 2.0).count("down"), 10)


def button(n, down=True):
    return ev(pygame.JOYBUTTONDOWN if down else pygame.JOYBUTTONUP, button=n, instance_id=0, joy=0)


class MenuHeldTests(unittest.TestCase):
    """SP, 2026-12-17 (0.9.12): holding MENU no longer showed the controls overlay, and MENU + Left / Right no longer changed
    the night light: the hold was let go after ~0.2 s because the real state didn't show the button. A hold is now only
    checked against a real state that showed that button down at its press."""

    def setUp(self):
        pygame.init()

    def tearDown(self):
        pygame.quit()

    def test_menu_the_real_state_never_shows_stays_held(self):
        real = FakeReal(set())                                    # the pad reading can't see MENU (b8)
        inp = make(real)
        self.assertEqual(inp.actions(button(8), 0.0), ["menu"])
        repeats_for(inp, 0.0, 3.0)
        self.assertTrue(inp.is_down("menu"))                      # still held: overlay at 0.4 s, MENU + Left / Right work
        self.assertEqual(inp.actions(hat(-1, 0), 3.0), ["left"])
        self.assertTrue(inp.is_down("menu"))
        inp.actions(hat(0, 0), 3.1)
        inp.actions(button(8, False), 3.2)                        # its release still ends it
        self.assertFalse(inp.is_down("menu"))

    def test_menu_the_real_state_shows_is_checked_as_before(self):
        real = FakeReal({"b8"})
        inp = make(real)
        inp.actions(button(8), 0.0)
        repeats_for(inp, 0.0, 2.0)
        self.assertTrue(inp.is_down("menu"))
        real.now = set()                                          # lost release
        repeats_for(inp, 2.0, 0.5)
        self.assertFalse(inp.is_down("menu"))

    def test_trust_follows_the_last_press(self):
        real = FakeReal(set())
        inp = make(real)
        inp.actions(button(8), 0.0)
        inp.actions(button(8, False), 0.1)
        real.now = {"b8"}
        inp.actions(button(8), 1.0)                               # now seen: checked again
        real.now = set()
        repeats_for(inp, 1.0, 0.5)
        self.assertFalse(inp.is_down("menu"))

    def test_a_press_that_ends_a_long_gap_is_not_ignored(self):
        real = FakeReal({"b8"})
        inp = make(real)
        events = [button(8)]
        self.assertEqual(inp.settle(inp.fresh(events)), set())
        self.assertEqual(inp.actions(events[0], 5.0), ["menu"])
        self.assertTrue(inp.is_down("menu"))

    def test_fresh_reads_only(self):
        inp = make(FakeReal(set()))
        events = [hat(0, -1), ev(pygame.JOYAXISMOTION, axis=0, value=0.9, instance_id=0, joy=0)]
        self.assertEqual(inp.fresh(events), {"h0:down", "a0:+"})
        self.assertEqual(inp.actions(events[0], 0.0), ["down"])  # the press itself still happens
        self.assertEqual(inp.actions(events[1], 0.0), ["right"])

    def test_settle_leaves_out_what_the_real_state_misreads(self):
        real = FakeReal(set())
        inp = make(real)
        inp.actions(button(8), 0.0)                               # not shown at its press: not trusted
        inp.actions(button(8, False), 0.1)
        real.now = {"b8", "h0:down"}
        self.assertEqual(inp.settle(), {"h0:down"})


def _bitbytes(codes, size):
    b = bytearray(size)
    for c in codes:
        b[c // 8] |= 1 << (c % 8)
    return bytes(b)


class FakeEvdev:
    """An RG SP-like pad: A B X Y L R SELECT START MENU (BTN_SOUTH..BTN_MODE) + volume keys, the D-pad as HAT0, one stick."""
    KEYS = [0x130, 0x131, 0x133, 0x134, 0x136, 0x137, 0x13A, 0x13B, 0x13C, 114, 115]
    ABS = [0x00, 0x10, 0x11]

    def __init__(self):
        self.keys_down = set()
        self.values = {0x00: 0, 0x10: 0, 0x11: 0}

    def __call__(self, fd, req, arg):
        nr, size = req & 0xFF, (req >> 16) & 0x3FFF
        if nr == 0x20 + rb.EV_KEY:
            return _bitbytes(self.KEYS, size)
        if nr == 0x20 + rb.EV_ABS:
            return _bitbytes(self.ABS, size)
        if nr == 0x18:
            return _bitbytes(self.keys_down, size)
        if 0x40 <= nr < 0x80:
            code = nr - 0x40
            lo, hi = (-1, 1) if code in (0x10, 0x11) else (-32768, 32767)
            return rb.ABSINFO.pack(self.values[code], lo, hi, 0, 0, 0)
        raise OSError("no such ioctl")


class DeviceTests(unittest.TestCase):
    def test_numbered_like_sdl(self):
        k = FakeEvdev()
        d = rb.Device("/dev/input/event1", ioctl=k, opener=lambda p, f: 99)
        d.fd = None   # (nothing real to close)
        # joystick buttons first (BTN_SOUTH = b0 ...), then the volume keys below BTN_JOYSTICK
        self.assertEqual(d.buttons[:3], [0x130, 0x131, 0x133])
        self.assertEqual(d.buttons[-2:], [114, 115])
        self.assertEqual(d.counts(), (11, 1, 1))
        self.assertEqual(d.down(), set())
        k.values[0x11] = 1                                       # D-pad down
        self.assertEqual(d.down(), {"h0:down"})
        k.values[0x11], k.values[0x10] = -1, -1                  # up-left
        self.assertEqual(d.down(), {"h0:up", "h0:left"})
        k.values[0x11] = k.values[0x10] = 0
        k.keys_down = {0x130, 0x13C}                             # A and MENU
        self.assertEqual(d.down(), {"b0", "b8"})
        k.keys_down = set()
        k.values[0x00] = 30000
        self.assertEqual(d.down(), {"a0:+"})
        k.values[0x00] = -30000
        self.assertEqual(d.down("bh"), set())                    # only the kinds asked
        self.assertEqual(d.down("a"), {"a0:-"})

    def test_event_paths_by_name_with_a_js_handler(self):
        text = ('I: Bus=0019\nN: Name="axp2202-pek"\nH: Handlers=kbd event0\n\n'
                'I: Bus=0003\nN: Name="Anbernic RG34XX-SP Controller"\nH: Handlers=event1 js0\n\n'
                'I: Bus=0003\nN: Name="Anbernic RG34XX-SP Controller"\nH: Handlers=kbd event5\n\n')
        with tempfile.NamedTemporaryFile("w", delete=False, suffix=".txt") as f:
            f.write(text)
        try:
            self.assertEqual(rb.event_paths("Anbernic RG34XX-SP Controller", f.name), ["/dev/input/event1"])
            self.assertEqual(rb.event_paths("nobody", f.name), [])
        finally:
            os.unlink(f.name)
        self.assertEqual(rb.event_paths("x", "/nonexistent/devices"), [])


class FakeJoy:
    def __init__(self, name="Anbernic RG34XX-SP Controller", counts=(11, 1, 1)):
        self.name, self.counts = name, counts
        self.buttons, self.hats, self.axes = [0] * counts[0], [(0, 0)] * counts[2], [0.0] * counts[1]

    def get_name(self):
        return self.name

    def get_numbuttons(self):
        return self.counts[0]

    def get_numaxes(self):
        return self.counts[1]

    def get_numhats(self):
        return self.counts[2]

    def get_button(self, i):
        return self.buttons[i]

    def get_hat(self, i):
        return self.hats[i]

    def get_axis(self, i):
        return self.axes[i]


class RealPadsTests(unittest.TestCase):
    def setUp(self):
        text = 'N: Name="Anbernic RG34XX-SP Controller"\nH: Handlers=event1 js0\n\n'
        with tempfile.NamedTemporaryFile("w", delete=False, suffix=".txt") as f:
            f.write(text)
        self.devices = f.name
        self.k = FakeEvdev()

    def tearDown(self):
        os.unlink(self.devices)

    def pads(self, joy):
        r = rb.RealPads(devices=self.devices, opener=lambda p, f: -1, ioctl=self.k)
        r.open([joy])
        for _j, devs, _k in r.pads:
            for d in devs:
                d.fd = None
        return r

    def test_the_kernel_wins_over_a_stale_sdl_state(self):
        joy = FakeJoy()
        joy.hats = [(0, -1)]                                     # SDL still thinks Down is held
        r = self.pads(joy)
        self.assertEqual(r.pads[0][2], "bah")
        self.assertEqual(r.down(), set())                         # the pad itself has it up
        self.k.values[0x11] = 1
        self.assertEqual(r.down(), {"h0:down"})

    def test_a_kind_whose_count_differs_falls_back_to_sdl(self):
        joy = FakeJoy(counts=(12, 1, 1))                         # SDL counts another button: buttons from SDL
        joy.buttons[3] = 1
        r = self.pads(joy)
        self.assertEqual(r.pads[0][2], "ah")
        self.assertEqual(r.down(), {"b3"})

    def test_no_event_device_means_sdl_state(self):
        joy = FakeJoy(name="Some other pad")
        joy.hats = [(1, 0)]
        r = self.pads(joy)
        self.assertEqual(r.down(), {"h0:right"})

    def test_no_pads_means_unknown(self):
        r = rb.RealPads(devices=self.devices)
        r.open([])
        self.assertIsNone(r.down())

    def test_a_broken_device_read_falls_back(self):
        joy = FakeJoy()
        r = self.pads(joy)

        def broken(fd, req, arg):
            raise OSError("gone")
        for _j, devs, _k in r.pads:
            for d in devs:
                d._ioctl = broken
        joy.buttons[0] = 1
        self.assertEqual(r.down(), {"b0"})


if __name__ == "__main__":
    unittest.main()
