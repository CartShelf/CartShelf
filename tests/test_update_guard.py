"""The update guard in device/knulli/custom.sh and CartShelf.sh (owner, 2026-12-01): a staged CartShelf update is swapped in before a
start, a new version that fails before its start-up screen is replaced by the previous one, and only then EmulationStation comes,
after the note CartShelf drew ahead (raw framebuffer bytes, no Python). On a fake handheld: a folder as /userdata, a fake python3,
fake Knulli tools, a fake framebuffer. Never a real device."""
import os
import re
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
K = ROOT / "device" / "knulli"
BASH = shutil.which("bash")
BEGIN, END = "# >>> update guard", "# <<< update guard"


def block(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    return text[text.index(BEGIN):text.index(END) + len(END)]


def posix(p) -> str:
    p = str(p)
    if os.name == "nt" and len(p) > 1 and p[1] == ":":             # Git Bash: C:\x -> /c/x
        p = "/" + p[0].lower() + p[2:].replace("\\", "/")
    return p


# The fake CartShelf: each start takes the next line of $FAKE/plan ("ok N": draws its start-up screen (ok-<its version>) and ends
# with N; "die N": ends with N before that; "epoch0 N": like die, its files' times set to 0 as on the SP's /userdata; "stage V": stages version V in app.new and ends with 76) and writes the folder it
# ran from to $FAKE/starts.
FAKE_PY = r'''#!/bin/bash
if [ "$1" = "-c" ]; then [ -f "$FAKE/no-pygame" ] && exit 1; exit 0; fi
echo "$PWD $CARTSHELF_SWAP" >> "$FAKE/starts"
line=$(head -n 1 "$FAKE/plan"); sed -i '1d' "$FAKE/plan"
set -- $line
v=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' cartshelf/__init__.py)
case "$1" in
ok) mkdir -p "$DATA_DIR/update"; cp "$DATA_DIR/update/.start" "$DATA_DIR/update/ok-$v"; exit "$2" ;;
die) exit "$2" ;;
epoch0) touch -d @0 "$DATA_DIR/update/.start" "$DATA_DIR"/update/ok-* 2>/dev/null; exit "$2" ;;   # the SP's exFAT-over-FUSE times
stage) n="$DATA_DIR/app.new"; mkdir -p "$n/cartshelf"; echo 'print()' > "$n/main.py"
	echo "__version__ = \"$2\"" > "$n/cartshelf/__init__.py"; echo "{\"version\": \"$2\"}" > "$n/.ready"; exit 76 ;;
esac
exit 99
'''


@unittest.skipUnless(BASH, "needs bash")
class Guard(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.u = self.tmp / "userdata"
        self.data = self.u / "system" / "cartshelf"
        self.fake = self.tmp / "fake"
        self.bin = self.tmp / "bin"
        for d in (self.data, self.fake, self.bin):
            d.mkdir(parents=True)
        self.app("app", "0.9.3")
        py = self.bin / "python3"
        py.write_bytes(FAKE_PY.encode())
        py.chmod(0o755)

    def app(self, where, version, base=None):
        a = (base or self.data) / where
        (a / "cartshelf").mkdir(parents=True, exist_ok=True)
        (a / "main.py").write_text("print()\n")
        (a / "cartshelf" / "__init__.py").write_text(f'__version__ = "{version}"\n')
        return a

    def stage(self, version):
        n = self.app("app.new", version)
        (n / ".ready").write_text('{"version": "%s", "sha256": "", "from": "0.9.3"}\n' % version)

    def version(self, where="app"):
        f = self.data / where / "cartshelf" / "__init__.py"
        return re.search(r'"(.*)"', f.read_text()).group(1) if f.exists() else None

    def env(self, **extra):
        return {**os.environ, "CARTSHELF_USERDATA": posix(self.u), "FAKE": posix(self.fake),
                "DATA_DIR": posix(self.data), "PATH": posix(self.bin) + ":" + os.environ.get("PATH", ""), **extra}

    def run_block(self, commands, **extra):
        script = block(K / "custom.sh") + "\npick_app\n" + commands + "\n"
        r = subprocess.run([BASH, "-c", script], env=self.env(**extra), capture_output=True, text=True, timeout=60)
        return r.returncode, r.stdout

    # -- the pieces ------------------------------------------------------------------------------------------------------
    def test_the_same_guard_in_both_scripts(self):
        self.assertEqual(block(K / "custom.sh"), block(K / "CartShelf.sh"))
        for name in ("custom.sh", "CartShelf.sh"):
            self.assertNotIn(b"\r", (K / name).read_bytes())

    def test_swap(self):
        self.stage("0.9.4")
        code, out = self.run_block('swap_update; echo "$APP"')
        self.assertEqual(code, 0)
        self.assertTrue(out.strip().endswith("system/cartshelf/app"))
        self.assertEqual((self.version("app"), self.version("app.prev")), ("0.9.4", "0.9.3"))
        self.assertFalse((self.data / "app.new").exists() or (self.data / "app" / ".ready").exists())
        self.assertEqual((self.data / "update" / "trial").read_text(), "0.9.4 from 0.9.3\n")

    def test_nothing_staged_nothing_moves(self):
        (self.data / "app.new").mkdir()                                # half-made (no .ready): left alone
        self.run_block("swap_update")
        self.assertEqual(self.version("app"), "0.9.3")
        self.assertFalse((self.data / "app.prev").exists() or (self.data / "update" / "trial").exists())

    def test_roll_back(self):
        self.stage("0.9.4")
        code, out = self.run_block('swap_update; roll_back 1 && echo back; echo "$APP"')
        self.assertIn("back", out)
        self.assertEqual((self.version("app"), self.version("app.broken-0.9.4")), ("0.9.3", "0.9.4"))
        self.assertFalse((self.data / "app.prev").exists() or (self.data / "update" / "trial").exists())
        self.assertEqual((self.data / "update" / "fell-back").read_text(), "0.9.4 didn't start (exit 1)\n")

    def test_an_old_folder_that_cannot_be_deleted(self):
        """a file still open in it stays on the SP's /userdata (.fuse_hidden...): the update and the way back work all the same"""
        rm = self.bin / "rm"
        rm.write_text('#!/bin/bash\nfor a; do case "$a" in -*) ;; *) [ -d "$a" ] && find "$a" -mindepth 1 -name "*.fuse_hidden*" -prune -o '
                      '-type f -exec /bin/rm -f {} + ; /bin/rm -f "$a" 2>/dev/null; find "$a" -depth -type d -empty -delete 2>/dev/null ;; '
                      'esac; done; exit 0\n')
        rm.chmod(0o755)
        for name, old in (("app.prev", "0.9.2"), ("app.broken-0.9.4", "0.9.4")):
            (self.app(name, old) / "cartshelf" / ".fuse_hidden01").write_text("open")
        self.stage("0.9.4")
        self.run_block("swap_update")
        self.assertEqual((self.version("app"), self.version("app.prev")), ("0.9.4", "0.9.3"))
        code, out = self.run_block('roll_back 1 && echo back; echo "$APP"')
        self.assertEqual(out.split()[0], "back")
        self.assertEqual((self.version("app"), self.version("app.broken-0.9.4")), ("0.9.3", "0.9.4"))
        self.assertTrue((self.data / "app" / "main.py").exists())
        rm.unlink()                                                     # (the helper is gone)
        self.stage("0.9.4")
        self.run_block("swap_update")
        self.assertEqual(sorted(p.name for p in self.data.glob("app*")), ["app", "app.broken-0.9.4", "app.prev"])

    def test_roll_back_to_the_test_build_of_the_same_version(self):
        """its ok mark (written by the test build's own starts) doesn't vouch for the final one (2026-12-16)"""
        self.stage("0.9.3")
        code, out = self.run_block('mkdir -p "$DATA/update"; echo ok > "$DATA/update/ok-0.9.3"; swap_update; '
                                   'roll_back 1 && echo back || echo stays')
        self.assertEqual(out.split()[-1], "back")

    def test_no_roll_back_once_it_had_started(self):
        self.stage("0.9.4")
        code, out = self.run_block('swap_update; mkdir -p "$DATA/update"; echo ok > "$DATA/update/ok-0.9.4"; '
                                   'roll_back 1 && echo back || echo stays')
        self.assertIn("stays", out)
        self.assertEqual(self.version("app"), "0.9.4")
        self.assertFalse((self.data / "update" / "trial").exists())
        code, out = self.run_block("roll_back 1 && echo back || echo stays")      # no trial: nothing to undo
        self.assertIn("stays", out)

    def test_a_swap_cut_short(self):
        self.stage("0.9.4")
        (self.data / "app").rename(self.data / "app.prev")             # power off between the two moves
        self.run_block("swap_update")
        self.assertEqual((self.version("app"), self.version("app.prev")), ("0.9.4", "0.9.3"))
        shutil.rmtree(self.data / "app")
        self.run_block("swap_update")                                   # no app, no app.new: the previous one comes back
        self.assertEqual(self.version("app"), "0.9.3")

    def test_the_updated_copy_beats_an_older_portmaster_copy(self):
        ports = self.app("app", "0.9.3", self.u / "roms" / "ports" / "cartshelf")
        os.utime(ports / "main.py", (time.time() + 5, time.time() + 5))  # newer than the system copy: it starts today
        code, out = self.run_block('echo "$APP"')
        self.assertTrue(out.strip().endswith("roms/ports/cartshelf/app"))
        self.stage("0.9.4")
        os.utime(ports / "main.py", (time.time() - 5, time.time() - 5))
        code, out = self.run_block('swap_update; echo "$APP"')
        self.assertTrue(out.strip().endswith("system/cartshelf/app"))

    def test_started_ok(self):
        code, out = self.run_block('mark_start; started_ok && echo yes || echo no')
        self.assertIn("no", out)
        code, out = self.run_block('mark_start; cp "$DATA/update/.start" "$DATA/update/ok-0.9.3"; started_ok && echo yes || echo no')
        self.assertIn("yes", out)

    def test_no_time_less_touch_on_userdata(self):
        # the SP's /userdata (exFAT through FUSE, 2026-12-02): a plain `touch` gives mtime 0; a write or `touch -d` gets the time.
        # pick_app (main.py -nt) and the loop's handoff-off (main.py -nt it) depend on real times.
        for name in ("custom.sh", "CartShelf.sh", "cartshelf-loop.sh"):
            for n, line in enumerate((K / name).read_text(encoding="utf-8").splitlines(), 1):
                code = line.split("#", 1)[0]
                if re.search(r"\btouch\b", code):
                    with self.subTest(name=name, line=n):
                        self.assertRegex(code, r"\btouch -d ")
                        self.assertNotIn("-newer", code)
        code, out = self.run_block('f="$DATA/x"; : > "$f"; stamp_now "$f"; echo $(( $(date +%s) - $(stat -c %Y "$f") ))')
        self.assertLess(int(out.strip()), 5)

    def test_started_ok_never_looks_at_file_times(self):
        # the SP's /userdata (exFAT through FUSE, 2026-12-02): .start got mtime 0, so an ok-* from an EARLIER start looked newer
        code, out = self.run_block('mark_start; echo an-earlier-start > "$DATA/update/ok-0.9.3"; touch -d @0 "$DATA/update/.start"; '
                                   'started_ok && echo yes || echo no')
        self.assertIn("no", out)
        code, out = self.run_block('mark_start; cp "$DATA/update/.start" "$DATA/update/ok-0.9.3"; '
                                   'touch -d @0 "$DATA/update/.start" "$DATA/update/ok-0.9.3"; started_ok && echo yes || echo no')
        self.assertIn("yes", out)                                       # this start's token: yes, whatever the times say
        code, out = self.run_block('mark_start; a=$(cat "$DATA/update/.start"); mark_start; [ "$a" != "$(cat "$DATA/update/.start")" ] '
                                   '&& echo differs')
        self.assertIn("differs", out)                                   # a new token for every start

    def fb(self, w=4, h=4, bpp=32):
        sysd = self.tmp / "fbsys"
        sysd.mkdir(exist_ok=True)
        (sysd / "virtual_size").write_text(f"{w},{h}\n")
        (sysd / "bits_per_pixel").write_text(f"{bpp}\n")
        return sysd

    def test_the_fail_screen(self):
        sysd, fb = self.fb(), self.tmp / "fb0"
        fb.write_bytes(b"")
        (self.data / "fail-knulli.bgrx").write_bytes(b"\x01" * 64)
        env = dict(CARTSHELF_FB_SYS=posix(sysd), CARTSHELF_FB=posix(fb), CARTSHELF_FAIL_WAIT="0")
        self.run_block("show_fail knulli", **env)
        self.assertEqual(fb.read_bytes(), b"\x01" * 64)
        self.assertIn("showed its note (knulli)", (self.data / "boot.log").read_text())
        fb.write_bytes(b"")
        (self.data / "fail-update.bgrx").write_bytes(b"\x01" * 63)    # not the screen's size: never written
        self.run_block("show_fail update", **env)
        self.assertEqual(fb.read_bytes(), b"")
        code, out = self.run_block("time_s=$SECONDS; show_fail missing; echo $((SECONDS - time_s))", **{**env, "CARTSHELF_FAIL_WAIT": "5"})
        self.assertEqual(out.strip(), "0")                              # no file: no wait

    # -- CartShelf.sh from start to end ----------------------------------------------------------------------------------
    def ports(self, plan, **extra):
        (self.fake / "plan").write_text("\n".join(plan) + "\n")
        r = subprocess.run([BASH, posix(K / "CartShelf.sh")], env=self.env(**extra), capture_output=True, text=True, timeout=60)
        starts = (self.fake / "starts").read_text().splitlines() if (self.fake / "starts").exists() else []
        return r.returncode, starts

    def test_ports_restart_into_a_staged_update(self):
        code, starts = self.ports(["stage 0.9.4", "ok 0"])
        self.assertEqual(code, 0)
        self.assertEqual(len(starts), 2)
        self.assertTrue(all(s.endswith(" 1") for s in starts))         # CARTSHELF_SWAP=1: CartShelf knows 76 is handled
        self.assertEqual((self.version("app"), self.version("app.prev")), ("0.9.4", "0.9.3"))
        self.assertTrue((self.data / "update" / "ok-0.9.4").exists())

    def test_ports_a_broken_update_falls_back(self):
        self.stage("0.9.4")
        code, starts = self.ports(["die 1", "ok 0"])
        self.assertEqual(code, 0)
        self.assertEqual(len(starts), 2)                                # the new one, then the previous one
        self.assertEqual(self.version("app"), "0.9.3")
        self.assertTrue((self.data / "update" / "fell-back").exists())

    def test_ports_both_fail(self):
        self.stage("0.9.4")
        code, starts = self.ports(["die 1", "die 3"])
        self.assertEqual((code, len(starts)), (3, 2))                    # EmulationStation is still behind the Ports menu

    def test_ports_without_pygame(self):
        (self.fake / "no-pygame").write_text("")
        code, starts = self.ports(["ok 0"])
        self.assertEqual((code, starts), (1, []))
        self.assertIn("python3 or pygame", (self.data / "error.log").read_text())

    # -- custom.sh at power-on, from start to EmulationStation -------------------------------------------------------------
    def power_on(self, plan, fail_files=(), no_pygame=False):
        for name, tool in (("knulli-settings-get", 'echo 0\n'),
                           ("knulli-settings-set", 'echo "$*" >> "$FAKE/settings"\n'),
                           ("emulationstation-standalone", 'echo es >> "$FAKE/es"\n')):
            f = self.bin / name
            f.write_bytes(("#!/bin/bash\n" + tool).encode())
            f.chmod(0o755)
        if no_pygame:
            (self.fake / "no-pygame").write_text("")
        sysd, fb = self.fb(), self.tmp / "fb0"
        fb.write_bytes(b"")
        for kind in fail_files:
            (self.data / f"fail-{kind}.bgrx").write_bytes(kind[0].encode() * 64)
        (self.fake / "plan").write_text("\n".join(plan) + "\n")
        tmpd = self.tmp / "t"
        tmpd.mkdir(exist_ok=True)
        env = self.env(CARTSHELF_KNULLI_BIN=posix(self.bin), CARTSHELF_TMP=posix(tmpd), CARTSHELF_FB_SYS=posix(sysd),
                       CARTSHELF_FB=posix(fb), CARTSHELF_FAIL_WAIT="0")
        subprocess.run([BASH, posix(K / "custom.sh"), "start"], env=env, capture_output=True, text=True, timeout=60)
        for _ in range(600):                                            # its work runs in the background
            if (self.fake / "es").exists():
                break
            time.sleep(0.1)
        else:
            self.fail("EmulationStation never started: " + (self.data / "boot.log").read_text())
        starts = (self.fake / "starts").read_text().splitlines() if (self.fake / "starts").exists() else []
        return starts, fb.read_bytes(), (self.data / "boot.log").read_text()

    def test_power_on_a_broken_update_runs_the_previous_version(self):
        self.stage("0.9.4")
        starts, fb, log = self.power_on(["die 1", "ok 0"], fail_files=("update",))
        self.assertEqual(len(starts), 2)
        self.assertEqual(self.version("app"), "0.9.3")
        self.assertTrue((self.data / "update" / "fell-back").exists())
        self.assertEqual(fb, b"")                                       # the previous version started: no note
        self.assertIn("starting the previous CartShelf again", log)

    def test_power_on_a_broken_update_rolls_back_with_mtime_0(self):
        (self.data / "update").mkdir(parents=True)
        (self.data / "update" / "ok-0.9.3").write_text("a token from yesterday's start\n")
        self.stage("0.9.4")
        starts, fb, log = self.power_on(["epoch0 1", "ok 0"], fail_files=("update",))
        self.assertEqual(len(starts), 2)                                # 0.9.4, then 0.9.3 again
        self.assertEqual(self.version("app"), "0.9.3")
        self.assertTrue((self.data / "update" / "fell-back").exists())
        self.assertIn("starting the previous CartShelf again", log)

    def test_power_on_both_versions_fail_note_then_es(self):
        self.stage("0.9.4")
        starts, fb, log = self.power_on(["die 1", "die 2"], fail_files=("update",))
        self.assertEqual(len(starts), 2)
        self.assertEqual(fb, b"u" * 64)
        self.assertIn("showed its note (update)", log)
        self.assertIn("system.es.atstartup 1", (self.fake / "settings").read_text())

    def test_power_on_without_pygame_note_then_es(self):
        starts, fb, log = self.power_on(["ok 0"], fail_files=("update", "knulli"), no_pygame=True)
        self.assertEqual((starts, fb), ([], b"k" * 64))
        self.assertIn("python3 or pygame missing", log)

    def test_power_on_restart_into_an_update(self):
        starts, fb, log = self.power_on(["stage 0.9.4", "ok 0"])
        self.assertEqual(len(starts), 2)
        self.assertTrue(all(st.endswith(" 1") for st in starts))
        self.assertEqual(self.version("app"), "0.9.4")
        self.assertIn("restarts into the update", log)

    def test_power_on_starts_the_wifi_helper_of_the_version_it_swapped_in(self):
        """2026-12-22: started before the swap, the helper ran from the roms/ports folder the update had just replaced"""
        ports = self.app("app", "0.9.3", self.u / "roms" / "ports" / "cartshelf")
        shutil.rmtree(self.data / "app")
        self.stage("0.9.4")
        for a in (ports, self.data / "app.new"):
            (a / "device" / "knulli").mkdir(parents=True)
            (a / "device" / "knulli" / "wifi-wake.sh").write_bytes(b'echo "$0 $*" >> "$FAKE/helper"\n')
        os.utime(ports / "main.py", (time.time() - 5, time.time() - 5))
        self.power_on(["ok 0"])
        self.assertEqual((self.fake / "helper").read_text().splitlines(),
                         [f"{posix(self.data)}/app/device/knulli/wifi-wake.sh run {posix(self.data)}"])

    def test_power_on_a_crash_later_on_starts_it_again(self):
        # 2026-12-10 (owner: EmulationStation never behind CartShelf): a crash after the start-up screen starts CartShelf again
        # (tests/test_es_behind.py); EmulationStation only when it is left on purpose or keeps failing
        starts, fb, log = self.power_on(["ok 1", "ok 0"], fail_files=("update",))
        self.assertEqual((len(starts), fb), (2, b""))                    # it had drawn its start-up screen: no note
        self.assertIn("ended with an error (exit 1): starting it again", log)
        self.assertIn("CartShelf closed (exit 0): starting EmulationStation", log)


if __name__ == "__main__":
    unittest.main()
