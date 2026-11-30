"""device/knulli/cartshelf-loop.sh (owner, 2026-11-29, "Close CartShelf while playing"): it runs a game CartShelf handed over and
starts CartShelf again; anything else ends it as before; CartShelf not coming back after a game never leaves a black screen. On a fake
handheld: a fake python3 (what each start of CartShelf does comes from a list), a fake /proc/uptime, a fake /tmp. Never a real device."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOOP = ROOT / "device" / "knulli" / "cartshelf-loop.sh"
BASH = shutil.which("bash")

# Each start of the fake CartShelf takes the next line of $FAKE/plan:
#   "game N"  hand a game over (run.sh ends with N; it writes down that it ran) and end with 75
#   "exit N"  end with N
# and writes "HANDOFF AFTER_GAME" to $FAKE/starts.
FAKE_PY = r'''#!/bin/bash
echo "$CARTSHELF_HANDOFF $CARTSHELF_AFTER_GAME" >> "$FAKE/starts"
line=$(head -n 1 "$FAKE/plan"); sed -i '1d' "$FAKE/plan"
set -- $line
H="$DATA/handoff"; mkdir -p "$H"
case "$1" in
game|pressed)
	echo '{"game": "gba:A.gba"}' > "$H/place.json"
	# the game: notes what handoff/playing says while it runs; "pressed": MENU + START was pressed during it
	# (game-exit-key.sh leaves handoff/exit-pressed: Knulli's double press, an emulator's own exit)
	printf '#!/bin/bash\necho run >> "%s/games"\ncat "%s/playing" >> "%s/playing_seen" 2>/dev/null\n' "$FAKE" "$H" "$FAKE" > "$H/run.sh"
	[ "$1" = pressed ] && printf ': > "%s/exit-pressed"\n' "$H" >> "$H/run.sh"
	printf 'exit %s\n' "$2" >> "$H/run.sh"
	[ -n "$3" ] && printf '#!/bin/bash\necho plain >> "%s/games"\nexit 0\n' "$FAKE" > "$H/plain.sh"
	[ -n "$REMOTE" ] && echo 1 > "$H/remote"
	exit 75 ;;
exit) exit "$2" ;;
esac
exit 99
'''


@unittest.skipUnless(BASH, "needs bash")
class Loop(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.fake, self.app, self.data = self.tmp / "fake", self.tmp / "app", self.tmp / "data"
        self.proc, self.tmpdir = self.tmp / "proc", self.tmp / "tmp"
        for d in (self.fake, self.app, self.data, self.proc, self.tmpdir):
            d.mkdir()
        (self.app / "main.py").write_text("# the real one is never run here\n")
        os.utime(self.app / "main.py", (1_000_000, 1_000_000))
        (self.proc / "uptime").write_text("5000.25 9000.00\n")
        self.py = self.fake / "python3"
        self.py.write_bytes(FAKE_PY.encode())

    def run_loop(self, plan, **env):
        (self.fake / "plan").write_text("\n".join(plan) + "\n")
        e = {**os.environ, "FAKE": self.posix(self.fake), "DATA": self.posix(self.data), "CARTSHELF_PYTHON": self.posix(self.py),
             "CARTSHELF_PROC": self.posix(self.proc), "CARTSHELF_TMP": self.posix(self.tmpdir), **env}
        r = subprocess.run([BASH, self.posix(LOOP), self.posix(self.app), self.posix(self.data)], env=e, capture_output=True,
                           text=True, timeout=60)
        return r.returncode

    @staticmethod
    def posix(p):
        p = str(p)
        if os.name == "nt" and len(p) > 1 and p[1] == ":":          # Git Bash: C:\x -> /c/x
            p = "/" + p[0].lower() + p[2:].replace("\\", "/")
        return p

    def starts(self):
        f = self.fake / "starts"
        return f.read_text().split("\n")[:-1] if f.exists() else []

    def games(self):
        f = self.fake / "games"
        return f.read_text().split() if f.exists() else []

    def test_a_handed_over_game_runs_and_cartshelf_comes_back(self):
        self.assertEqual(self.run_loop(["game 0", "exit 0"]), 0)
        self.assertEqual(self.starts(), ["1 0", "1 1"])                 # the second start knows it is after a game
        self.assertEqual(self.games(), ["run"])
        h = self.data / "handoff"
        self.assertEqual((h / "result").read_text(), "code=0 start=5000.25 end=5000.25\n")
        self.assertFalse((h / "run.sh").exists())
        self.assertTrue((h / "place.json").exists())                   # for CartShelf to pick up (it removes it)

    def test_the_running_game_is_marked_for_the_key_script(self):
        (self.data / "handoff").mkdir()
        for stale in ("playing", "exit-pressed"):                       # (a power cut during a game left them)
            (self.data / "handoff" / stale).write_text("1\n")
        self.assertEqual(self.run_loop(["game 3", "exit 0"]), 0)
        seen = (self.fake / "playing_seen").read_text().split()
        self.assertEqual(len(seen), 1)
        self.assertTrue(seen[0].isdigit() and seen[0] != "1")          # the loop's own pid while the game ran
        h = self.data / "handoff"
        self.assertFalse((h / "playing").exists() or (h / "exit-pressed").exists())
        self.assertEqual((h / "result").read_text(), "code=3 start=5000.25 end=5000.25\n")   # the old mark wasn't this game's

    def test_a_close_with_menu_start_skips_the_plain_retry(self):
        self.assertEqual(self.run_loop(["pressed 2 plain", "exit 0"]), 0)
        self.assertEqual(self.games(), ["run"])                         # exit 2 within 5 s, but closed on purpose: no plain retry
        h = self.data / "handoff"
        self.assertEqual((h / "result").read_text(), "code=2 start=5000.25 end=5000.25 forced=1\n")
        self.assertFalse((h / "exit-pressed").exists() or (h / "playing").exists())
        self.assertIn("closed with MENU + START (exit 2)", (self.data / "boot.log").read_text())
        self.assertEqual(self.starts(), ["1 0", "1 1"])                 # CartShelf comes back

    def test_menu_start_then_an_error_end_is_a_close_not_an_error(self):
        self.assertEqual(self.run_loop(["pressed 143", "exit 0"]), 0)          # Knulli's double press: TERM / kill -9 to the tree
        h = self.data / "handoff"
        self.assertEqual((h / "result").read_text(), "code=143 start=5000.25 end=5000.25 forced=1\n")
        self.assertFalse((h / "exit-pressed").exists())
        self.assertEqual(self.run_loop(["pressed 0", "exit 0"]), 0)            # RetroArch's own MENU + START exit: a normal end
        self.assertEqual((h / "result").read_text(), "code=0 start=5000.25 end=5000.25\n")
        self.assertEqual(self.run_loop(["game 3", "exit 0"]), 0)               # an error with no press: still an error
        self.assertEqual((h / "result").read_text(), "code=3 start=5000.25 end=5000.25\n")

    def test_memavailable_before_the_game_goes_into_the_result(self):
        (self.proc / "meminfo").write_text("MemTotal:        1000000 kB\nMemFree:           50000 kB\nMemAvailable:     204800 kB\n")
        self.assertEqual(self.run_loop(["game 0", "exit 0"]), 0)
        self.assertEqual((self.data / "handoff" / "result").read_text(), "code=0 start=5000.25 end=5000.25 avail=204800\n")
        self.assertIn("CartShelf closed while it runs (200 MB available)", (self.data / "boot.log").read_text())
        import sys
        sys.path.insert(0, str(ROOT))
        from cartshelf import handoff                                    # ...which CartShelf reads back as a number
        cfg = type("Cfg", (), {"data_dir": self.data})()
        (self.data / "handoff" / "place.json").write_text('{"game": "gba:A.gba", "mem": 150.0}')
        record = handoff.after_game(cfg, {"CARTSHELF_AFTER_GAME": "1"})
        self.assertEqual(record["result"]["avail"], 204800.0)

    def test_a_damaged_meminfo_leaves_avail_out(self):
        (self.proc / "meminfo").write_text("MemAvailable: lots kB\n")
        self.assertEqual(self.run_loop(["game 0", "exit 0"]), 0)
        self.assertEqual((self.data / "handoff" / "result").read_text(), "code=0 start=5000.25 end=5000.25\n")

    def test_the_game_s_exit_code_and_a_remote_launch_s_answer(self):
        self.assertEqual(self.run_loop(["game 3", "exit 0"], REMOTE="1"), 0)
        self.assertIn("code=3 ", (self.data / "handoff" / "result").read_text())
        self.assertEqual((self.tmpdir / "cartshelf_launch.result").read_text(), "exited 3\n")

    def test_refused_controller_arguments_run_the_plain_command(self):
        self.run_loop(["game 2 plain", "exit 0"])
        self.assertEqual(self.games(), ["run", "plain"])
        self.assertIn("code=0 ", (self.data / "handoff" / "result").read_text())

    def test_a_power_off_from_the_game_starts_nothing_again(self):
        (self.tmpdir / "shutdown.please").write_text("")
        self.assertEqual(self.run_loop(["game 0", "exit 0"]), 0)
        self.assertEqual(self.starts(), ["1 0"])

    def test_cartshelf_not_coming_back_falls_back_to_the_old_way(self):
        self.assertEqual(self.run_loop(["game 0", "exit 1", "exit 0"]), 0)
        self.assertEqual(self.starts(), ["1 0", "1 1", "0 0"])          # once more, no handoff, no record
        self.assertTrue((self.data / "handoff-off").exists())
        self.assertTrue((self.data / "handoff" / "place.failed.json").exists())
        self.assertIn("didn't start again after a game", (self.data / "boot.log").read_text())

    def test_that_failing_too_ends_the_loop_with_its_code(self):
        self.assertEqual(self.run_loop(["game 0", "exit 1", "exit 7"]), 7)   # custom.sh starts EmulationStation then

    def test_anything_else_ends_as_before(self):
        self.assertEqual(self.run_loop(["exit 0"]), 0)
        self.assertEqual(self.run_loop(["exit 5"]), 5)
        self.assertEqual(self.starts(), ["1 0", "1 0"])
        self.assertEqual(self.games(), [])
        self.assertFalse((self.data / "handoff" / "result").exists())

    def test_75_without_a_game_is_just_an_end(self):
        self.assertEqual(self.run_loop(["exit 75"]), 75)
        self.assertEqual(self.games(), [])

    def test_handoff_off_until_a_newer_app(self):
        off = self.data / "handoff-off"
        off.write_text("")
        os.utime(off, (2_000_000, 2_000_000))                          # newer than main.py
        self.run_loop(["exit 0"])
        self.assertEqual(self.starts(), ["0 0"])
        os.utime(self.app / "main.py", (3_000_000, 3_000_000))          # an install re-dates main.py
        self.run_loop(["exit 0"])
        self.assertEqual(self.starts(), ["0 0", "1 0"])
        self.assertFalse(off.exists())

    def test_the_start_scripts_use_it_when_it_is_there(self):
        for name in ("custom.sh", "CartShelf.sh"):
            text = (ROOT / "device" / "knulli" / name).read_text(encoding="utf-8")
            self.assertIn('"$APP/device/knulli/cartshelf-loop.sh" "$APP" "$DATA"', text, name)
            self.assertIn("python3 main.py", text, name)               # ...and the old start without it
        self.assertNotIn(b"\r", LOOP.read_bytes())


if __name__ == "__main__":
    unittest.main()
