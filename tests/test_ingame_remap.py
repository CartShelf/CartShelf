"""The button mapper's layer (cartshelf/ingame/remap.py): real events in, the copy's events out. No device needed."""
import os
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


class Recovery(unittest.TestCase):
    """A layer that died (kill -9, the OOM killer) left the real pad hidden: after the game its nodes are made again and announced
    to udev, so a game that watches for pads opens them (SP 4 test 2026-12-17: RetroArch never reopened a node made by mknod alone)."""

    def setUp(self):
        import tempfile
        self.root = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, self.root, True)
        self.dev = os.path.join(self.root, "dev")
        self.sys = os.path.join(self.root, "sys")
        os.makedirs(self.dev)
        for name, nums in (("event0", "13:64"), ("event1", "13:65"), ("js0", "13:0"), ("input3", None)):
            os.makedirs(os.path.join(self.sys, name))
            if nums:
                with open(os.path.join(self.sys, name, "dev"), "w") as f:
                    f.write(nums + "\n")
            with open(os.path.join(self.sys, name, "uevent"), "w") as f:
                f.write("")
        os.mkfifo(os.path.join(self.dev, "event0"))                # (there: left alone; no plain file, as a real node)

    def test_missing_nodes_are_made_and_announced(self):
        if os.geteuid() != 0:
            self.skipTest("mknod needs root")
        made = remap.restore_missing(self.dev, self.sys)
        self.assertEqual(made, ["event1", "js0"])
        st = os.stat(os.path.join(self.dev, "event1"))
        self.assertEqual((os.major(st.st_rdev), os.minor(st.st_rdev), st.st_mode & 0o777), (13, 65, 0o660))
        self.assertEqual(os.stat(os.path.join(self.dev, "js0")).st_mode & 0o777, 0o664)
        with open(os.path.join(self.sys, "event1", "uevent")) as f:
            self.assertEqual(f.read(), "add")
        with open(os.path.join(self.sys, "event0", "uevent")) as f:
            self.assertEqual(f.read(), "")
        self.assertEqual(remap.restore_missing(self.dev, self.sys), [])

    def test_a_plain_file_in_the_nodes_place_is_no_pad(self):
        """A program writing to the hidden node by its path makes a plain file there: the real node must still come back."""
        path = os.path.join(self.dev, "event1")
        with open(path, "w") as f:
            f.write("a key press")
        self.assertTrue(remap.make_room(path))
        self.assertFalse(os.path.exists(path))
        self.assertTrue(remap.make_room(path))                      # (nothing there)
        os.mkfifo(path)                                             # (anything but a plain file is left alone, as a real node)
        self.assertFalse(remap.make_room(path))
        self.assertTrue(os.path.exists(path))

    def test_end_without_a_layer_only_tidies(self):
        data = os.path.join(self.root, "data")
        os.makedirs(os.path.join(data, "ingame"))
        for name in (remap.PID, remap.READY, remap.MAP):
            with open(os.path.join(data, "ingame", name), "w") as f:
                f.write("999999999")
        self.assertFalse(remap.end(data))
        self.assertEqual(os.listdir(os.path.join(data, "ingame")), [])

    def test_a_layer_is_left_over_only_when_no_game_needs_it(self):
        """SP 4 2026-12-24: CartShelf and the watcher killed hard, the layer ran on. A running game or CartShelf keeps it."""
        import fcntl
        from unittest import mock
        from cartshelf.ingame import leftovers
        with mock.patch.object(leftovers, "find", return_value=[]) as find, mock.patch.object(remap, "end", return_value=True) as end, \
                mock.patch.object(remap, "_only_ours", return_value=True) as only_ours, mock.patch("time.sleep"), \
                mock.patch.object(remap.wait_unused, "__defaults__", (0.0,)):
            remap.main(["--data", self.root, "--end", "idle"])
            self.assertEqual(end.call_count, 1)
            find.return_value = [(5, "retroarch")]                     # a game with its mark
            only_ours.return_value = False
            remap.main(["--data", self.root, "--end", "idle"])
            self.assertEqual(end.call_count, 1)
            find.return_value = []
            with open(os.path.join(self.root, "cartshelf.lock"), "a") as held:         # another CartShelf runs
                fcntl.flock(held, fcntl.LOCK_EX)
                remap.main(["--data", self.root, "--end", "idle"])
                self.assertEqual(end.call_count, 1)
            remap.main(["--data", self.root, "--end", "now"])          # after a handed-over game: always
            self.assertEqual(end.call_count, 2)

    def test_a_layer_in_use_at_the_start_is_ended_once_the_game_is_gone(self):
        """SP 4 2026-12-24 11:34: a game closed slowly after a heat stop; nothing asked again and the next game found no pad."""
        from unittest import mock
        from cartshelf.ingame import leftovers
        game = [(5, "game")]
        with mock.patch.object(leftovers, "find") as find, mock.patch.object(remap, "end", return_value=True) as end, \
                mock.patch.object(remap, "_only_ours", return_value=False), mock.patch("time.sleep"), \
                mock.patch.object(remap.wait_unused, "__defaults__", (0.0,)), mock.patch.object(remap, "layer_pid") as layer:
            find.return_value, layer.return_value = game, 77
            self.assertEqual(remap.main(["--data", self.root, "--end", "idle"]), remap.IN_USE)
            layer.return_value = None                                   # (no layer runs: nothing to ask again about)
            self.assertEqual(remap.main(["--data", self.root, "--end", "idle"]), 0)
            end.assert_not_called()
            layer.return_value, find.side_effect = 77, [game, [], game, [], []]
            self.assertTrue(remap.end_late(self.root))
            self.assertEqual((find.call_count, end.call_count), (7, 1))
            find.side_effect, layer.side_effect = lambda _t: [], [77, 88]          # a new game's layer meanwhile: left alone
            self.assertFalse(remap.end_late(self.root))
            self.assertEqual(end.call_count, 1)

    def test_the_game_log_of_an_ended_game_is_no_game(self):
        """SP 4 2026-12-24: the wrapper lives ~10 s longer than its game, with the game's mark."""
        proc = os.path.join(self.root, "proc")

        def process(pid, ppid, state, *argv):
            os.makedirs(os.path.join(proc, str(pid)), exist_ok=True)
            with open(os.path.join(proc, str(pid), "cmdline"), "wb") as f:
                f.write(b"\0".join(a.encode() for a in argv) + b"\0")
            with open(os.path.join(proc, str(pid), "stat"), "w") as f:
                f.write(f"{pid} (x) {state} {ppid} 1 1 0\n")
        process(50, 1, "S", "python3", "-S", "/userdata/system/cartshelf/app/cartshelf/gamelog.py", "--data", "/x")
        process(51, 50, "S", "retroarch", "game.nes")
        self.assertFalse(remap._only_ours(50, proc))                 # the game runs under it
        self.assertFalse(remap._only_ours(51, proc))
        process(51, 50, "Z", "")
        self.assertTrue(remap._only_ours(50, proc))                  # ended: only the report is written now
        process(52, 1, "S", "python3", "-S", "-m", "cartshelf.ingame.remap", "--data", "/x")
        self.assertTrue(remap._only_ours(52, proc))
        self.assertTrue(remap._only_ours(99, proc))                  # gone meanwhile

    def test_send_map_writes_the_file_the_layer_reads(self):
        data = os.path.join(self.root, "data")
        os.makedirs(os.path.join(data, "ingame"))
        self.assertFalse(remap.send_map(data, 999999999, {"A": "B"}))   # (no such process: said so)
        self.assertEqual(remap.read_map(data), {"A": "B"})


if __name__ == "__main__":
    unittest.main()
