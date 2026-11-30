"""A game closed with MENU + START while CartShelf is closed is a normal quit, not an error (owner, 2026-11-30, "Hold-key way back";
Knulli's own MENU + START double press ends a hung game: knulli-softreset -> knulli-es-swissknife --emukill, TERM then kill -9).
device/knulli/game-exit-key.sh only marks the press while the start loop waits for a game; the key file's rules send MENU + START
(START = BTN_TR on the RG34XX-SP's pad) there and keep Knulli's own; CartShelf's installers copy the script. Nothing real is signalled."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "device" / "knulli" / "game-exit-key.sh"
CONF = ROOT / "device" / "knulli" / "multimedia_keys.conf"
SH = shutil.which("sh")


@unittest.skipUnless(SH, "no sh")
class Press(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name) / "data"
        self.h = self.data / "handoff"
        self.h.mkdir(parents=True)
        self.env = {**__import__("os").environ, "CARTSHELF_DATA": self.data.as_posix()}

    def press(self, *args):
        return subprocess.run([SH, str(SCRIPT), *args], env=self.env, capture_output=True, timeout=20).returncode

    def test_a_press_during_a_handed_over_game_is_marked(self):
        (self.h / "playing").write_text("40\n", newline="\n")
        self.assertEqual(self.press("pressed"), 0)
        self.assertTrue((self.h / "exit-pressed").exists())
        self.assertEqual(sorted(p.name for p in self.h.iterdir()), ["exit-pressed", "playing"])   # nothing else touched

    def test_nothing_when_cartshelf_is_in_front(self):
        self.assertEqual(self.press("pressed"), 0)                   # (CartShelf's own MENU + START, Stay open's games)
        self.assertFalse((self.h / "exit-pressed").exists())
        shutil.rmtree(self.data)
        self.assertEqual(self.press("pressed"), 0)                   # no data folder at all: still quiet

    def test_usage(self):
        self.assertEqual(self.press("sideways"), 1)
        self.assertEqual(self.press(), 1)

    def test_the_script_s_folder_is_the_data_folder(self):
        """On the SP the rules run /userdata/system/cartshelf/game-exit-key.sh: its own folder holds handoff/."""
        copy = self.data / "game-exit-key.sh"
        copy.write_bytes(SCRIPT.read_bytes())
        (self.h / "playing").write_text("40\n", newline="\n")
        env = {k: v for k, v in self.env.items() if k != "CARTSHELF_DATA"}
        self.assertEqual(subprocess.run([SH, copy.as_posix(), "pressed"], env=env, timeout=20).returncode, 0)
        self.assertTrue((self.h / "exit-pressed").exists())


class Rules(unittest.TestCase):
    def test_the_key_file_sends_menu_start_here_and_keeps_knulli_s(self):
        conf = CONF.read_text(encoding="utf-8")
        self.assertNotIn("\r", conf)
        self.assertNotIn(b"\r", SCRIPT.read_bytes())
        rules = {}
        for line in conf.splitlines():
            if line and not line.startswith("#"):
                trigger, value, cmd = line.split(None, 2)
                rules.setdefault((trigger, value), []).append(cmd)
        script = "/userdata/system/cartshelf/game-exit-key.sh"
        # the RG34XX-SP's pad (SP operator, Knulli's es_input.cfg): START = BTN_TR (311), MENU = BTN_TL2 (312); either order
        for trigger in ("BTN_TR+BTN_TL2", "BTN_TL2+BTN_TR"):
            cmds = rules[(trigger, "1")]
            self.assertEqual(len(cmds), 1, trigger)
            self.assertIn(f"exec /bin/sh {script} pressed'", cmds[0])
            self.assertIn(f"[ -f {script} ] &&", cmds[0])          # no script (CartShelf removed): nothing happens
        self.assertEqual(len([c for cs in rules.values() for c in cs if script in c]), 2)   # presses only: no rule on every release
        self.assertEqual(rules[("BTN_TR+BTN_TL2+", "1")], ["/usr/bin/knulli-softreset"])   # Knulli's MENU + START double press, untouched
        self.assertFalse([t for t, _ in rules if "BTN_START" in t])   # BTN_START is the R2 trigger on this pad
        self.assertNotIn("kill", SCRIPT.read_text(encoding="utf-8").split("Undo:")[1])   # it never ends anything itself

    def test_the_installers_copy_the_script(self):
        from unittest import mock
        import sys
        sys.path.insert(0, str(ROOT))
        from cartshelf import device
        self.assertIn("game-exit-key.sh", device.KEY_SCRIPTS)
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            with mock.patch.object(device, "CUSTOM_SH", t / "custom.sh"), mock.patch.object(device, "KEYS_CONF", t / "configs" / "keys.conf"):
                self.assertEqual(device.install_boot(ROOT, t / "data"), "")
            self.assertEqual((t / "data" / "game-exit-key.sh").read_bytes(), SCRIPT.read_bytes())
            self.assertEqual((t / "configs" / "keys.conf").read_bytes(), CONF.read_bytes())
        self.assertIn('"game-exit-key.sh"', (ROOT / "tools" / "install_to_card.py").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
