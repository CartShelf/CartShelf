"""The button mapper's layer (cartshelf/ingame/remap.py): real events in, the copy's events out. No device needed."""
import struct
import unittest

from cartshelf.ingame import pad as P, remap
from cartshelf.ingame.remap import EV_ABS, EV_KEY, Layer

HX, HY = P.ABS_HAT0X, P.ABS_HAT0Y


def press(layer, code, down=1):
    return layer.feed(EV_KEY, code, down)


class LayerTest(unittest.TestCase):
    def test_no_mapping_passes_everything_as_it_is(self):
        L = Layer({})
        self.assertEqual(press(L, P.A), [(EV_KEY, P.A, 1)])
        self.assertEqual(press(L, P.A, 0), [(EV_KEY, P.A, 0)])
        self.assertEqual(L.feed(EV_ABS, HX, -1), [(EV_ABS, HX, -1)])
        self.assertEqual(L.feed(EV_ABS, HX, 0), [(EV_ABS, HX, 0)])

    def test_a_set_to_b(self):
        L = Layer({"A": "B"})
        self.assertEqual(press(L, P.A), [(EV_KEY, P.B, 1)])
        self.assertEqual(press(L, P.A, 0), [(EV_KEY, P.B, 0)])
        self.assertEqual(press(L, P.B), [(EV_KEY, P.B, 1)])        # B is still B: two buttons share one (owner: allowed)

    def test_shared_button_stays_down_until_both_are_up(self):
        L = Layer({"A": "B"})
        self.assertEqual(press(L, P.A), [(EV_KEY, P.B, 1)])
        self.assertEqual(press(L, P.B), [])
        self.assertEqual(press(L, P.A, 0), [])
        self.assertEqual(press(L, P.B, 0), [(EV_KEY, P.B, 0)])

    def test_every_button_to_a(self):
        L = Layer({n: "A" for n in ("B", "X", "Y", "L1", "R1")})
        out = [e for c in (P.B, P.X, P.Y) for e in press(L, c)]
        self.assertEqual(out, [(EV_KEY, P.A, 1)])
        out = [e for c in (P.B, P.X, P.Y) for e in press(L, c, 0)]
        self.assertEqual(out, [(EV_KEY, P.A, 0)])

    def test_menu_and_volume_never_change(self):
        L = Layer({"A": "B"})
        self.assertEqual(remap.codes({"MENU": "A", "A": "B"}), {P.A: P.B})
        self.assertEqual(press(L, P.VOL_UP), [(EV_KEY, P.VOL_UP, 1)])
        self.assertEqual(press(L, P.MENU), [(EV_KEY, P.MENU, 1)])

    def test_with_menu_held_presses_go_through_as_themselves(self):
        L = Layer({"START": "A"})
        press(L, P.MENU)
        self.assertEqual(press(L, P.START), [(EV_KEY, P.START, 1)])     # MENU + START = Knulli's / RetroArch's own combo
        press(L, P.MENU, 0)
        self.assertEqual(press(L, P.START, 0), [(EV_KEY, P.START, 0)])  # let go as what it was pressed as
        self.assertEqual(press(L, P.START), [(EV_KEY, P.A, 1)])

    def test_mapping_change_while_held_never_sticks(self):
        L = Layer({"A": "B"})
        press(L, P.A)
        L.set_mapping({"A": "X"})
        self.assertEqual(press(L, P.A, 0), [(EV_KEY, P.B, 0)])

    def test_dpad_to_button_and_back(self):
        L = Layer({"UP": "A", "B": "LEFT"})
        self.assertEqual(L.feed(EV_ABS, HY, -1), [(EV_KEY, P.A, 1)])
        self.assertEqual(L.feed(EV_ABS, HY, 0), [(EV_KEY, P.A, 0)])
        self.assertEqual(press(L, P.B), [(EV_ABS, HX, -1)])
        self.assertEqual(press(L, P.B, 0), [(EV_ABS, HX, 0)])

    def test_hat_rolls_from_left_to_right(self):
        L = Layer({"A": "B"})
        L.feed(EV_ABS, HX, -1)
        self.assertEqual(L.feed(EV_ABS, HX, 1), [(EV_ABS, HX, 0), (EV_ABS, HX, 1)])

    def test_autorepeat_dropped_and_release_all(self):
        L = Layer({"A": "B"})
        press(L, P.A)
        self.assertEqual(press(L, P.A, 2), [])
        L.feed(EV_ABS, HX, 1)
        self.assertEqual(sorted(L.release_all()), sorted([(EV_KEY, P.B, 0), (EV_ABS, HX, 0)]))
        self.assertEqual(L.release_all(), [])

    def test_unknown_names_ignored(self):
        self.assertEqual(remap.codes({"A": "Q", "Z": "B", "a": "b"}), {P.A: P.B})


class DeviceStructTest(unittest.TestCase):
    def test_user_dev_layout(self):
        b = remap.user_dev(b"Anbernic RG34XX-SP Controller", struct.pack("=4H", 0x19, 1, 1, 0x100),
                           {HX: (0, -1, 1, 0, 0, 0)})
        self.assertEqual(len(b), 80 + 8 + 4 + 4 * 64 * 4)
        mx = struct.unpack_from("=64i", b, 92)
        mn = struct.unpack_from("=64i", b, 92 + 256)
        self.assertEqual((mx[HX], mn[HX]), (1, -1))

    def test_ioctl_numbers(self):
        self.assertEqual(remap.UI_SET_EVBIT, 0x40045564)
        self.assertEqual(remap.UI_SET_KEYBIT, 0x40045565)
        self.assertEqual(remap.UI_DEV_CREATE, 0x5501)
        self.assertEqual(remap.EVIOCGID, 0x80084502)


if __name__ == "__main__":
    unittest.main()
