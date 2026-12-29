"""device/knulli/cartshelf-loop.sh (owner, 2026-11-29, "Close CartShelf while playing"): it runs a game CartShelf handed over and
starts CartShelf again; anything else ends it as before; CartShelf not coming back after a game never leaves a black screen. On a fake
handheld: a fake python3 (what each start of CartShelf does comes from a list), a fake /proc/uptime, a fake /tmp. Never a real device."""
import os
import shutil
import subprocess
import tempfile
import time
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
if [ -n "$CARTSHELF_GO" ]; then                          # (main.py, wait_for_go)
	echo "early $CARTSHELF_HANDOFF $CARTSHELF_AFTER_GAME" >> "$FAKE/early"
	[ -n "$EARLY_DIES" ] && exit 1
	while [ ! -e "$CARTSHELF_GO" ]; do sleep 0.02; done
	ls "$DATA/handoff" > "$FAKE/at_go"; cat "$FAKE/watched" >> "$FAKE/at_go" 2>/dev/null
	cat "$CARTSHELF_CPU/scaling_min_freq" >> "$FAKE/at_go" 2>/dev/null
fi
echo "$CARTSHELF_HANDOFF $CARTSHELF_AFTER_GAME" >> "$FAKE/starts"
echo "${CARTSHELF_GAME:-none}" >> "$FAKE/app_marks"
line=$(head -n 1 "$FAKE/plan"); sed -i '1d' "$FAKE/plan"
set -- $line
H="$DATA/handoff"; mkdir -p "$H"
case "$1" in
game|pressed)
	echo '{"game": "gba:A.gba"}' > "$H/place.json"
	# the game: notes what handoff/playing says while it runs; "pressed": MENU + START was pressed during it
	# (game-exit-key.sh leaves handoff/exit-pressed: Knulli's double press, an emulator's own exit)
	printf '#!/bin/bash\necho run >> "%s/games"\ncat "%s/playing" >> "%s/playing_seen" 2>/dev/null\n' "$FAKE" "$H" "$FAKE" > "$H/run.sh"
	printf 'echo "${CARTSHELF_GAME:-none}" >> "%s/marks"\n' "$FAKE" >> "$H/run.sh"
	[ "$1" = pressed ] && printf ': > "%s/exit-pressed"\n' "$H" >> "$H/run.sh"
	printf 'exit %s\n' "$2" >> "$H/run.sh"
	[ -n "$3" ] && printf '#!/bin/bash\necho plain >> "%s/games"\nexit 0\n' "$FAKE" > "$H/plain.sh"
	[ -n "$REMOTE" ] && echo 1 > "$H/remote"
	exit 75 ;;
exit) exit "$2" ;;
crash)                                                   # crash CODE NOTE [game]: ends with CODE after noting NOTE
	[ "$3" = none ] || echo "$3" > "$H/closing"
	[ -n "$4" ] && printf '#!/bin/bash\necho run >> "%s/games"\n' "$FAKE" > "$H/run.sh"
	exit "$2" ;;
hang) exec sleep 30 ;;                                    # never shows a first frame (killed by the loop)
frame) : > "$H/first-frame"; sleep "$3"; exit "$2" ;;    # shows its first frame, then runs on for $3 s
ramframe) : > "$CARTSHELF_FIRST_FRAME"; sleep "$3"; exit "$2" ;;   # the same, telling only through RAM (the card can't be written)
slow) sleep "$3"; exit "$2" ;;                           # no first frame for $3 s
esac
exit 99
'''


# The in-game menu's fake watcher: says it started, says it was stopped (TERM), waits in between.
WATCH = b"""#!/bin/bash
echo "start $*" >> "$FAKE/watched"
trap 'echo stopped >> "$FAKE/watched"; exit 0' TERM
while :; do sleep 0.05; done
"""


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
        self.py.chmod(0o755)                                     # (Linux: not runnable without it, 126; Git Bash didn't care)

    def run_loop(self, plan, **env):
        (self.fake / "plan").write_text("\n".join(plan) + "\n")
        for f in self.fake.iterdir():                            # the fakes runnable (Linux: 126 without it; Git Bash didn't care)
            if f.is_file() and f.read_bytes()[:2] == b"#!":
                f.chmod(0o755)
        e = {**os.environ, "FAKE": self.posix(self.fake), "DATA": self.posix(self.data), "CARTSHELF_PYTHON": self.posix(self.py),
             "CARTSHELF_PROC": self.posix(self.proc), "CARTSHELF_TMP": self.posix(self.tmpdir),
             "CARTSHELF_DMESG": "false", **env}                                # (never this PC's own kernel log)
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

    def test_a_cartshelf_that_died_leaves_no_clock_behind(self):
        """Killed or crashed at rest (or during a press) it can't put its CPU values back: the loop does, before anything else starts."""
        cpu = self.tmp / "policy0"
        cpu.mkdir()
        top, low = cpu / "scaling_max_freq", cpu / "scaling_min_freq"
        notes = self.tmpdir / "cartshelf_cpu_top", self.tmpdir / "cartshelf_cpu_floor"
        for now, want in (("792000", "1512000"), ("1200000", "1200000")):      # the rest cap; someone else's later step stays
            with self.subTest(now=now):
                top.write_text(now + "\n")
                low.write_text("1008000\n")
                notes[0].write_text("1512000")
                notes[1].write_text("480000")
                self.assertEqual(self.run_loop(["exit 139"], CARTSHELF_CPU=self.posix(cpu)), 139)
                self.assertEqual((top.read_text().strip(), low.read_text().strip()), (want, "480000"))
                self.assertFalse(any(n.exists() for n in notes))
        warm = self.tmpdir / "cartshelf_cpu_warm"
        for now, want in (("1008000", "1512000"), ("1200000", "1200000")):     # the gentler clock of a warm start (cpu_boost.py)
            with self.subTest(warm=now):
                top.write_text(now + "\n")
                warm.write_text("1512000 1008000")
                self.assertEqual(self.run_loop(["exit 139"], CARTSHELF_CPU=self.posix(cpu)), 139)
                self.assertEqual(top.read_text().strip(), want)
                self.assertFalse(warm.exists())
        top.write_text("792000\n")                                             # no note: not ours to touch
        self.assertEqual(self.run_loop(["exit 0"], CARTSHELF_CPU=self.posix(cpu)), 0)
        self.assertEqual(top.read_text().strip(), "792000")

    def test_a_second_start_leaves_the_running_ones_clocks_alone(self):
        cpu = self.tmp / "policy0"
        cpu.mkdir()
        (cpu / "scaling_max_freq").write_text("1512000\n")
        (cpu / "scaling_min_freq").write_text("1008000\n")
        note = self.tmpdir / "cartshelf_cpu_floor"
        note.write_text("480000")
        self.assertEqual(self.run_loop(["exit 77"], CARTSHELF_CPU=self.posix(cpu)), 77)
        self.assertEqual((cpu / "scaling_min_freq").read_text().strip(), "1008000")
        self.assertTrue(note.exists())

    def early(self, plan, **env):
        (self.proc / "meminfo").write_text("MemAvailable:     409600 kB\n")
        (self.app / "cartshelf" / "ingame").mkdir(parents=True, exist_ok=True)
        (self.app / "cartshelf" / "ingame" / "watcher.py").write_text("# there\n")
        (self.fake / "watch").write_bytes(WATCH)
        cpu = self.tmp / "policy0"
        cpu.mkdir(exist_ok=True)
        (cpu / "scaling_max_freq").write_text("1512000\n")
        (cpu / "scaling_min_freq").write_text("1008000\n")                    # (left so by the game)
        (self.tmpdir / "cartshelf_game_clocks").write_text("480000 1512000\n")
        code = self.run_loop(plan, CARTSHELF_WATCH=self.posix(self.fake / "watch"), CARTSHELF_CPU=self.posix(cpu), **env)
        self.assertEqual(list(self.tmpdir.glob("cartshelf_go*")), [])
        return code

    def test_started_early_it_goes_on_only_when_all_is_cleaned_up(self):
        self.assertEqual(self.early(["game 0", "ramframe 0 0"]), 0)
        self.assertEqual((self.fake / "early").read_text().split("\n")[:-1], ["early 1 1"])
        self.assertEqual(self.starts(), ["1 0", "1 1"])                       # (one CartShelf after the game, not two)
        at_go = (self.fake / "at_go").read_text().split("\n")
        self.assertIn("result", at_go)                                        # the game's record is written
        self.assertIn("stopped", at_go)                                       # its menu is gone
        self.assertIn("480000", at_go)                                        # the clocks are back
        self.assertNotIn("playing", at_go)
        self.assertIn("CartShelf started early", (self.data / "boot.log").read_text())

    def test_an_early_start_that_ends_is_made_again(self):
        self.assertEqual(self.early(["game 0", "ramframe 0 0"], EARLY_DIES="1"), 0)
        self.assertEqual(self.starts(), ["1 0", "1 1"])
        self.assertIn("early start ended by itself", (self.data / "boot.log").read_text())
        self.assertFalse((self.data / "handoff-off").exists())

    def test_no_early_start_for_a_power_off_or_with_little_memory(self):
        (self.tmpdir / "shutdown.please").write_text("")
        self.assertEqual(self.early(["game 0"]), 0)
        self.assertEqual(self.starts(), ["1 0"])
        self.assertFalse((self.fake / "early").exists())
        (self.tmpdir / "shutdown.please").unlink()
        (self.fake / "starts").unlink()
        self.assertEqual(self.early(["game 0", "ramframe 0 0"], CARTSHELF_EARLY_KB="500000"), 0)
        self.assertEqual(self.starts(), ["1 0", "1 1"])
        self.assertFalse((self.fake / "early").exists())

    def test_a_hang_after_an_early_start_is_seen(self):
        self.assertEqual(self.early(["game 0", "hang", "exit 0"], CARTSHELF_FIRST_FRAME_S="1"), 0)
        self.assertEqual(self.starts(), ["1 0", "1 1", "1 0"])

    def test_the_graphics_chips_speeds_go_back_after_a_game(self):
        gpu, note = self.tmp / "devfreq" / "gpu", self.tmpdir / "cartshelf_game_speeds"
        gpu.mkdir(parents=True)
        right = {"governor": "simple_ondemand", "min_freq": "0", "max_freq": "696000000"}
        for plan, code, back in ((["game 143", "exit 0"], 0, True), (["exit 139"], 139, True), (["exit 143"], 143, False)):
            with self.subTest(plan=plan):
                (self.fake / "starts").unlink(missing_ok=True)
                for n, v in (("governor", "performance"), ("min_freq", "696000000"), ("max_freq", "696000000")):
                    (gpu / n).write_text(v + "\n")
                (self.tmpdir / "other").write_text("mine\n")
                note.write_text("".join(f"{self.posix(gpu / n)} {v}\n" for n, v in right.items()) + f"{self.posix(self.tmpdir / 'other')} x\n")
                self.assertEqual(self.run_loop(plan), code)
                self.assertEqual((gpu / "min_freq").read_text().strip(), "0" if back else "696000000")
                self.assertEqual((gpu / "governor").read_text().strip(), "simple_ondemand" if back else "performance")
                self.assertEqual(note.exists(), not back)
                self.assertEqual((self.tmpdir / "other").read_text(), "mine\n")     # (only ever a speed or a governor)
        self.assertIn("speed put back after the game: gpu/min_freq 0 (was left at 696000000)", (self.data / "boot.log").read_text())

    def test_the_clocks_go_back_after_a_game_however_it_ended(self):
        cpu = self.tmp / "policy0"
        cpu.mkdir()
        top, low, note = cpu / "scaling_max_freq", cpu / "scaling_min_freq", self.tmpdir / "cartshelf_game_clocks"
        for plan, code, back in ((["game 0", "exit 0"], 0, True), (["game 143", "exit 0"], 0, True),     # ended, its launcher killed
                                 (["exit 139"], 139, True),          # CartShelf crashed with a game it had stayed open for
                                 (["exit 143"], 143, False)):        # stopped on purpose: that game may play on
            with self.subTest(plan=plan):
                low.write_text("1008000\n")
                top.write_text("1200000\n")
                note.write_text("480000 1512000")
                self.assertEqual(self.run_loop(plan, CARTSHELF_CPU=self.posix(cpu)), code)
                self.assertEqual((low.read_text().strip(), top.read_text().strip()),
                                 ("480000", "1512000") if back else ("1008000", "1200000"))
                self.assertEqual(note.exists(), not back)
        for bad in ("", "x y", "480000", "1512000 480000"):          # a broken note touches nothing and is gone
            with self.subTest(bad=bad):
                note.write_text(bad)
                self.run_loop(["game 0", "exit 0"], CARTSHELF_CPU=self.posix(cpu))
                self.assertEqual((low.read_text().strip(), top.read_text().strip()), ("1008000", "1200000"))
                self.assertFalse(note.exists())

    def test_a_kill_after_a_game_is_no_failed_return(self):
        # SP 2 2026-12-10: a runner's KILL ~20 s after a game wrote handoff-off; 137 / 143 are stops on purpose (custom.sh starts it again)
        for code in (137, 143):
            with self.subTest(code=code):
                self.assertEqual(self.run_loop(["game 0", f"exit {code}"]), code)
                self.assertFalse((self.data / "handoff-off").exists())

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

    def test_the_loop_runs_no_charger_watch(self):
        """Sleep after ..., not charging: CartShelf starts the watcher itself, only with that choice (the no-overhead rule, 2026-12-01)."""
        self.assertNotIn("charger-pause", LOOP.read_text(encoding="utf-8"))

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

    def test_after_the_game_the_memory_left_and_the_kernels_out_of_memory_lines(self):
        # owner 2026-12-03: StS2 ended with 247 (signal 9) and no MENU + START press, then CartShelf hung; the kernel's log was gone
        (self.proc / "meminfo").write_text("MemAvailable:     409600 kB\n")
        (self.fake / "dmesg").write_text("[  100.000001] Out of memory: Killed process 7 (old) total-vm:1kB\n"
                                         "[ 4999.500000] usb 1-1: new device\n")
        (self.fake / "dmesg.after").write_text("[ 5100.250000] sts2 invoked oom-killer: gfp_mask=0x140cca\n"
                                               "[ 5100.300000] wlan0: link up\n"
                                               "[ 5100.400000] Out of memory: Killed process 4242 (SlayTheSpire2) total-vm:900000kB\n")
        fake = self.fake / "fake_dmesg"            # the first read (before the game) sees the old log; later ones the game's lines too
        fake.write_text('#!/bin/bash\nn=$(cat "$FAKE/dmesg_n" 2>/dev/null || echo 0); echo $((n + 1)) > "$FAKE/dmesg_n"\n'
                        'cat "$FAKE/dmesg"\n[ "$n" -ge 1 ] && cat "$FAKE/dmesg.after"\nexit 0\n')
        fake.chmod(0o755)
        self.assertEqual(self.run_loop(["game 247", "exit 0"], CARTSHELF_DMESG=self.posix(fake)), 0)
        log = (self.data / "boot.log").read_text()
        self.assertIn("the game ended (exit 247): 400 MB available", log)
        self.assertIn("kernel during the game: [ 5100.250000] sts2 invoked oom-killer", log)
        self.assertIn("kernel during the game: [ 5100.400000] Out of memory: Killed process 4242 (SlayTheSpire2)", log)
        self.assertNotIn("(old)", log)                                  # from before this game
        self.assertNotIn("wlan0", log)                                  # only the out-of-memory lines
        self.assertEqual((self.fake / "dmesg_n").read_text().strip(), "2")   # once before the game, once after: nothing during it
        self.assertEqual(self.starts(), ["1 0", "1 1"])                 # CartShelf comes back as ever

    def test_no_first_frame_after_a_game_ends_it_and_starts_it_the_old_way(self):
        # owner 2026-12-03: after StS2's 20:01 end CartShelf hung before its first frame, until a power-off
        self.assertEqual(self.run_loop(["game 0", "hang", "game 0", "exit 0"], CARTSHELF_FIRST_FRAME_S="2"), 0)
        self.assertEqual(self.starts(), ["1 0", "1 1", "1 0", "1 1"])              # the old way once, then games as ever
        log = (self.data / "boot.log").read_text()
        self.assertEqual(log.count("showed nothing within 2 s after the game"), 1)
        self.assertFalse((self.data / "handoff-off").exists())                     # (a hang may be the game's memory)
        self.assertTrue((self.data / "handoff" / "place.failed.json").exists())    # its record set aside
        self.assertEqual(self.games(), ["run", "run"])

    def test_a_first_frame_in_time_is_never_cut_off(self):
        self.assertEqual(self.run_loop(["game 0", "frame 0 3", "exit 0"], CARTSHELF_FIRST_FRAME_S="1"), 0)
        self.assertEqual(self.starts(), ["1 0", "1 1"])                            # it ran on past the limit: the frame counts
        self.assertNotIn("showed nothing", (self.data / "boot.log").read_text() if (self.data / "boot.log").exists() else "")
        self.assertFalse((self.data / "handoff" / "first-frame").exists())

    def test_a_first_frame_told_only_through_ram_counts(self):
        """Manager 2026-12-03 (d): with the card full or read-only, DATA/handoff/first-frame can't be written; /tmp still can."""
        self.assertEqual(self.run_loop(["game 0", "ramframe 0 3", "exit 0"], CARTSHELF_FIRST_FRAME_S="1"), 0)
        self.assertEqual(self.starts(), ["1 0", "1 1"])                            # never ended
        self.assertNotIn("showed nothing", (self.data / "boot.log").read_text())
        self.assertFalse((self.tmpdir / "cartshelf_first_frame").exists())        # cleared after

    def test_a_second_hang_since_power_on_keeps_games_inside_cartshelf(self):
        """Never a restart after every game: the second hang writes handoff-off, as when CartShelf didn't come back."""
        self.assertEqual(self.run_loop(["game 0", "hang", "game 0", "hang", "exit 0"], CARTSHELF_FIRST_FRAME_S="1"), 0)
        self.assertEqual(self.starts(), ["1 0", "1 1", "1 0", "1 1", "0 0"])       # after the second: no handoff
        log = (self.data / "boot.log").read_text()
        self.assertEqual(log.count("showed nothing within 1 s after the game"), 2)
        self.assertIn("hung after a game for the second time since power-on", log)
        self.assertTrue((self.data / "handoff-off").exists())

    def test_never_a_limit_before_a_game(self):
        self.assertEqual(self.run_loop(["slow 0 3"], CARTSHELF_FIRST_FRAME_S="1"), 0)   # the first start: as slow as it is
        self.assertEqual(self.starts(), ["1 0"])

    def test_no_kernel_log_changes_nothing(self):
        self.assertEqual(self.run_loop(["game 0", "exit 0"], CARTSHELF_DMESG="/nonexistent/dmesg"), 0)
        self.assertIn("the game ended (exit 0)\n", (self.data / "boot.log").read_text())
        self.assertNotIn("kernel", (self.data / "boot.log").read_text())
        self.assertEqual(self.starts(), ["1 0", "1 1"])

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

    def test_a_restart_into_an_update_right_after_a_game_is_no_failure(self):
        self.assertEqual(self.run_loop(["game 0", "exit 76"]), 76)          # the start script restarts it (update guard)
        self.assertEqual(self.starts(), ["1 0", "1 1"])                      # no fallback start
        self.assertFalse((self.data / "handoff-off").exists())

    def test_that_failing_too_ends_the_loop_with_its_code(self):
        self.assertEqual(self.run_loop(["game 0", "exit 1", "exit 7"]), 7)   # custom.sh starts EmulationStation then

    def test_anything_else_ends_as_before(self):
        self.assertEqual(self.run_loop(["exit 0"]), 0)
        self.assertEqual(self.run_loop(["exit 5"]), 5)
        self.assertEqual(self.starts(), ["1 0", "1 0"])
        self.assertEqual(self.games(), [])
        self.assertFalse((self.data / "handoff" / "result").exists())

    def test_76_goes_up_to_the_start_script(self):
        # the System Information row's "Restart to use X" (self_update.restart): the loop hands 76 to custom.sh / CartShelf.sh,
        # which swap app.new in and start it (tests/test_update_guard.py power-on and Ports tests)
        self.assertEqual(self.run_loop(["exit 76"]), 76)
        self.assertEqual(self.starts(), ["1 0"])
        self.assertFalse((self.data / "handoff-off").exists())

    def test_75_without_a_game_is_just_an_end(self):
        self.assertEqual(self.run_loop(["exit 75"]), 75)
        self.assertEqual(self.games(), [])

    def test_a_crash_after_everything_was_saved_changes_nothing(self):
        """exit 139 as CartShelf closed (2026-12-25): the game that was being started starts, once, and CartShelf comes back after it."""
        self.assertEqual(self.run_loop(["crash 139 75 game", "exit 0"]), 0)
        self.assertEqual(self.games(), ["run"])
        self.assertFalse((self.data / "handoff" / "closing").exists())
        self.assertIn("crashed while closing (exit 139)", (self.data / "boot.log").read_text())
        for note in ("0", "76", "143"):
            with self.subTest(note=note):
                self.assertEqual(self.run_loop([f"crash 139 {note}"]), int(note))

    def test_any_other_crash_counts_as_before(self):
        for line, want in (("crash 139 none", 139), ("crash 139 nonsense", 139), ("crash 1 75 game", 1), ("crash 137 0", 137)):
            with self.subTest(line=line):
                self.assertEqual(self.run_loop([line]), want)
                self.assertEqual(self.games(), [])
        (self.data / "handoff").mkdir(exist_ok=True)
        (self.data / "handoff" / "closing").write_text("75\n")      # an old note never counts for a new CartShelf
        self.assertEqual(self.run_loop(["crash 139 none"]), 139)

    def test_a_game_that_never_starts_cant_loop(self):
        """The crash says 75 but no game is there: the loop ends, as it always did."""
        self.assertEqual(self.run_loop(["crash 139 75", "exit 0"]), 75)
        self.assertEqual(len(self.starts()), 1)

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


    def test_the_in_game_menus_watcher_runs_beside_the_game_only(self):
        """The in-game menu (owner, 2026-12-01): the loop starts its watcher with the game and stops it (TERM) when the game ends."""
        (self.app / "cartshelf" / "ingame").mkdir(parents=True)
        (self.app / "cartshelf" / "ingame" / "watcher.py").write_text("# the real one is never run here\n")
        watch = self.fake / "watch"
        watch.write_bytes(WATCH)
        self.assertEqual(self.run_loop(["game 0", "exit 0"], CARTSHELF_WATCH=self.posix(watch)), 0)
        lines = (self.fake / "watched").read_text().split("\n")
        self.assertEqual(lines[0], f"start --data {self.posix(self.data)}")
        self.assertEqual(lines[1], "stopped")
        self.assertEqual(self.games(), ["run"])
        self.assertEqual(self.starts(), ["1 0", "1 1"])

    def test_the_menus_layer_is_switched_off_when_the_watcher_died_hard(self):
        """The in-game menu on the hardware layer (2026-12-04): a watcher killed with -9 (or by the OOM killer) can't switch its layer
        off; the loop does (layer.py --off) when the watcher didn't end with 0. A watcher stopped normally: nothing extra runs."""
        ingame = self.app / "cartshelf" / "ingame"
        ingame.mkdir(parents=True)
        for name in ("watcher.py", "layer.py"):
            (ingame / name).write_text("# the real one is never run here\n")
        off = self.fake / "layer-off"
        off.write_bytes(b'#!/bin/bash\necho "off $*" >> "$FAKE/layer"\n')
        watch, dead = self.fake / "watch", self.fake / "dead"
        watch.write_bytes(WATCH)
        dead.write_bytes(b'#!/bin/bash\necho "start $*" >> "$FAKE/watched"\nkill -9 $$\n')
        self.assertEqual(self.run_loop(["game 0", "exit 0"], CARTSHELF_WATCH=self.posix(watch), CARTSHELF_LAYER_OFF=self.posix(off)), 0)
        self.assertFalse((self.fake / "layer").exists())                    # stopped with TERM: it switched its layer off itself
        self.assertEqual(self.run_loop(["game 0", "exit 0"], CARTSHELF_WATCH=self.posix(dead), CARTSHELF_LAYER_OFF=self.posix(off)), 0)
        self.assertEqual((self.fake / "layer").read_text(), "off \n")
        self.assertIn("in-game watcher ended with 137: hardware layer off", (self.data / "boot.log").read_text())
        (ingame / "layer.py").unlink()                                      # an app without the layer: nothing to switch off
        (self.fake / "layer").unlink()
        self.assertEqual(self.run_loop(["game 0", "exit 0"], CARTSHELF_WATCH=self.posix(dead), CARTSHELF_LAYER_OFF=self.posix(off)), 0)
        self.assertFalse((self.fake / "layer").exists())

    def test_each_game_carries_its_own_mark_and_what_outlives_it_is_ended_after_the_watcher(self):
        """G3 2026-12-04 (SlayTheSpire2 left running after a Quit): each game runs with its own CARTSHELF_GAME mark; after it,
        once the watcher has ended (it finishes a Quit's close sweep first), the loop ends what still carries the mark
        (leftovers.py) and logs it. CartShelf itself never gets a mark."""
        ingame = self.app / "cartshelf" / "ingame"
        ingame.mkdir(parents=True)
        (ingame / "watcher.py").write_text("# the real one is never run here\n")
        watch, left = self.fake / "watch", self.fake / "leftovers"
        watch.write_bytes(WATCH)
        left.write_bytes(b'#!/bin/bash\necho "sweep $*" >> "$FAKE/watched"\n'
                         b'[ -e "$FAKE/marks" ] && echo "the old game\'s processes still running after it ended: 500 SlayTheSpire2 '
                         b'(kill -9)"\n')
        self.assertEqual(self.run_loop(["game 0", "game 3", "exit 0"], CARTSHELF_WATCH=self.posix(watch),
                                       CARTSHELF_LEFTOVERS=self.posix(left)), 0)
        marks = (self.fake / "marks").read_text().split()
        self.assertEqual(len(marks), 2)
        self.assertNotIn("none", marks)
        self.assertNotEqual(marks[0], marks[1])                             # one of its own for each game
        lines = (self.fake / "watched").read_text().splitlines()
        self.assertEqual([ln for ln in lines if not ln.startswith("start")],
                         ["stopped", f"sweep {marks[0]}", "stopped", f"sweep {marks[1]}"])     # the watcher first, then the sweep
        self.assertEqual(set((self.fake / "app_marks").read_text().split()), {"none"})
        self.assertEqual((self.data / "boot.log").read_text().count("500 SlayTheSpire2 (kill -9)"), 2)

    HEAD = "Filename\t\t\t\tType\t\tSize\tUsed\tPriority\n"

    def swaps_run(self, plan, before="", after="", note=None):
        """The loop with a fake /proc/swaps: `before` is on until the game runs, `after` once it has. The python calls it made."""
        ingame = self.app / "cartshelf" / "ingame"
        ingame.mkdir(parents=True, exist_ok=True)
        (ingame / "swaps.py").write_text("")
        (self.proc / "swaps").write_text(self.HEAD + before)
        (self.fake / "after").write_text(self.HEAD + after)
        if note is not None:
            (self.tmpdir / "cartshelf_swaps").write_text(self.HEAD + note)
        self.py.write_text(FAKE_PY.replace("#!/bin/bash\n", """#!/bin/bash
case "$*" in *ingame.swaps*) shift 3; cp "$1" "$FAKE/note"; echo "$(cat "$FAKE/games" 2>/dev/null | wc -l) $2" >> "$FAKE/swaps"
	[ -n "$SLOW" ] && [ "$2" != --now ] && sleep 2; rm -f "$1"; echo "swap left on by a game turned off"; exit 0 ;; esac
""", 1).replace("exit %s\\n' \"$2\"", "cp \"%s/after\" \"%s/swaps\"; exit %s\\n' \"$FAKE\" \"$CARTSHELF_PROC\" \"$2\"", 1))
        self.assertEqual(self.run_loop(plan), 0)
        end = time.time() + 5
        while time.time() < end and after != before and not (self.fake / "swaps").exists():
            time.sleep(0.05)
        f = self.fake / "swaps"
        return f.read_text().splitlines() if f.exists() else []

    ZRAM = "/dev/zram0                              partition\t524284\t100\t100\n"

    def test_a_swap_the_game_left_on_is_seen_to(self):
        """SP 4, 2026-12-28: a port whose launcher was killed left 512 MB of zram on, and the next game took it for its own."""
        self.assertEqual(self.swaps_run(["game 0", "exit 0"], after=self.ZRAM), ["1 "])
        self.assertEqual((self.fake / "note").read_text(), self.HEAD)             # (it goes by what was on before the game)

    def test_no_swap_of_the_game_s_nothing_starts(self):
        file = "/swapfile                               file\t\t900000\t0\t-2\n"
        self.assertEqual(self.swaps_run(["game 0", "exit 0"], before=self.ZRAM, after=self.ZRAM), [])       # the system's own
        self.assertEqual(self.swaps_run(["game 0", "exit 0"], after=file), [])                               # a file: never ours
        self.assertFalse((self.tmpdir / "cartshelf_swaps").exists())

    def test_what_couldn_t_go_is_tried_again_before_the_next_game(self):
        got = self.swaps_run(["game 0", "exit 0"], before=self.ZRAM, after=self.ZRAM, note="")
        self.assertEqual(got, ["0 --now"])                                        # before the game, by the old note
        self.assertEqual((self.fake / "note").read_text(), self.HEAD)

    def test_a_crash_ends_every_marked_game_before_anything_else_starts(self):
        """Gift SP 3, 2026-12-14 (reproduced on SP 4): CartShelf segfaulted (139) during a RetroArch game it had started itself
        ("Stay open"); RetroArch kept running and EmulationStation drew into the same screen. After CartShelf ends with an error
        the loop runs leftovers --any (every game mark) once; never after 0, 77 (another CartShelf) or 137 / 143 (stopped on
        purpose: the game plays on)."""
        left = self.fake / "leftovers"
        left.write_bytes(b'#!/bin/bash\necho "sweep $*" >> "$FAKE/swept"\n'
                         b'echo "the old game\'s processes still running after it ended: 4998 retroarch (TERM)"\n')
        for code in (139, 135, 1):
            with self.subTest(code=code):
                (self.fake / "swept").unlink(missing_ok=True)
                self.assertEqual(self.run_loop([f"exit {code}"], CARTSHELF_LEFTOVERS=self.posix(left)), code)
                self.assertEqual((self.fake / "swept").read_text().split("\n")[:-1], ["sweep --any"])
                self.assertIn(f"CartShelf ended with {code}: the old game's processes still running after it ended: 4998 retroarch",
                              (self.data / "boot.log").read_text())
        for code in (0, 77, 137, 143):
            with self.subTest(code=code):
                (self.fake / "swept").unlink(missing_ok=True)
                self.assertEqual(self.run_loop([f"exit {code}"], CARTSHELF_LEFTOVERS=self.posix(left)), code)
                self.assertFalse((self.fake / "swept").exists())
        # a game handed over, then CartShelf doesn't come back (error at once): swept, then the old way once more
        (self.fake / "swept").unlink(missing_ok=True)
        self.assertEqual(self.run_loop(["game 0", "exit 139", "exit 0"], CARTSHELF_LEFTOVERS=self.posix(left)), 0)
        self.assertEqual((self.fake / "swept").read_text().count("sweep --any"), 1)   # (and the game's own sweep)

    def test_a_layer_left_by_a_killed_cartshelf_is_ended(self):
        """SP 4 2026-12-24: CartShelf and the watcher killed hard during a game: the button layer ran on, the real pad hidden."""
        ingame = self.app / "cartshelf" / "ingame"
        ingame.mkdir(parents=True)
        (ingame / "remap.py").write_text("")
        (self.data / "ingame").mkdir()
        real = self.py.read_text().replace("#!/bin/bash\n", '#!/bin/bash\ncase "$*" in *ingame.remap*) echo "$*" >> "$FAKE/remap"; '
                                           'rm -f "$DATA/ingame/layer.pid"; echo "layer ended"; exit 0 ;; esac\n', 1)
        self.py.write_text(real)
        self.run_loop(["exit 0"])
        self.assertFalse((self.fake / "remap").exists())                       # none left: nothing extra starts
        (self.data / "ingame" / "layer.pid").write_text("123")
        self.run_loop(["exit 0"])
        self.assertIn("--end idle", (self.fake / "remap").read_text())
        self.assertEqual(len((self.fake / "remap").read_text().splitlines()), 1)          # before CartShelf started
        self.assertIn("layer ended", (self.data / "boot.log").read_text())

    def test_a_layer_still_in_use_is_asked_about_again(self):
        """SP 4 2026-12-24 11:34: a game still closing when CartShelf started again."""
        ingame = self.app / "cartshelf" / "ingame"
        ingame.mkdir(parents=True)
        (ingame / "remap.py").write_text("")
        (self.data / "ingame").mkdir()
        (self.data / "ingame" / "layer.pid").write_text("123")
        self.py.write_text(self.py.read_text().replace("#!/bin/bash\n", '#!/bin/bash\ncase "$*" in *"--end idle"*) echo "$*" >> "$FAKE/remap"; '
                                                       'exit 3 ;; *"--end late"*) echo "$*" >> "$FAKE/remap"; rm -f "$DATA/ingame/layer.pid"; '
                                                       'echo "layer ended late"; exit 0 ;; esac\n', 1))
        self.assertEqual(self.run_loop(["exit 0"]), 0)
        for _ in range(50):
            if "layer ended late" in (self.data / "boot.log").read_text():
                break
            time.sleep(0.1)
        self.assertIn("layer ended late", (self.data / "boot.log").read_text())
        self.assertIn("--end late", (self.fake / "remap").read_text())

    def test_no_watcher_file_no_watcher(self):
        watch = self.fake / "watch"
        watch.write_bytes(WATCH)
        self.assertEqual(self.run_loop(["game 0", "exit 0"], CARTSHELF_WATCH=self.posix(watch)), 0)
        self.assertFalse((self.fake / "watched").exists())



@unittest.skipUnless(BASH, "needs bash")
class LayerWait(unittest.TestCase):
    """layer_wait: the game starts once the watcher says its button layer is up (or that there is none), and its launch names the
    copy where it named the real pad, whose node is hidden then."""

    def run_it(self, before: str, gone: bool = True):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "ingame").mkdir()
            (d / "handoff").mkdir()
            pad = "/dev/input/event9871" if gone else "/dev/null"
            (d / "handoff" / "run.sh").write_text(f"exec emulatorlauncher -p1devicepath {pad} -p2devicepath {pad}2 -rom x\n")
            text = LOOP.read_text(encoding="utf-8")
            func = text[text.index("layer_wait() {"):text.index("watch_stop() {")]
            script = (f'DATA="{d}"; H="$DATA/handoff"; WATCH=""; log() {{ echo "$*" >> "$DATA/log"; }}\n{func}\n'
                      f'sleep 30 & wpid=$!\n{before}\nlayer_wait\nkill $wpid 2>/dev/null\ntrue\n')
            start = time.monotonic()
            subprocess.run([BASH, "-c", script], check=True, timeout=20, stderr=subprocess.DEVNULL)
            log = (d / "log").read_text() if (d / "log").exists() else ""
            return (d / "handoff" / "run.sh").read_text(), log, time.monotonic() - start

    def test_the_launch_names_the_copy(self):
        run, log, _ = self.run_it('( sleep 0.3; echo /dev/input/event2 > "$DATA/ingame/layer-ready" ) &')
        self.assertIn("-p1devicepath /dev/input/event2 ", run)
        self.assertIn("the layer's copy /dev/input/event2", log)

    def test_a_node_that_is_there_stays(self):
        run, _, _ = self.run_it('echo /dev/input/event2 > "$DATA/ingame/layer-ready"', gone=False)
        self.assertIn("-p1devicepath /dev/null ", run)

    def test_no_layer_no_wait(self):
        for before in (': > "$DATA/ingame/layer-none"', "kill $wpid; wait $wpid"):
            with self.subTest(before=before):
                run, log, secs = self.run_it(before)
                self.assertIn("event9871 ", run)
                self.assertEqual(log, "")
                self.assertLess(secs, 2)

    def test_a_layer_that_never_comes_never_stops_the_game(self):
        run, log, secs = self.run_it("true")
        self.assertIn("event9871 ", run)
        self.assertIn("not ready", log)
        self.assertLess(secs, 10)


if __name__ == "__main__":
    unittest.main()
