"""Resume / Start over (resume.py): state detection, the switch, move-aside, launch args, the page; all headless."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import resume, scale  # noqa: E402
from cartshelf.device import BatoceraConf  # noqa: E402


def setUpModule():
    pygame.init()
    from cartshelf import art
    art.reset_fonts()      # other test modules quit pygame; cached fonts would be dead
    art._texts.clear()


class Base(unittest.TestCase):
    def setUp(self):
        from cartshelf import art
        pygame.init()
        art.reset_fonts()
        art._texts.clear()
        scale.set_scale(1.0)
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.cfg = SimpleNamespace(data_dir=self.root, profile="desktop-dev")
        self.conf = BatoceraConf(self.root / "batocera.conf")
        self.game = SimpleNamespace(system=SimpleNamespace(id="psx"), path=Path("/roms/psx/Crash Bandicoot (USA).chd"),
                                    title="Crash Bandicoot")
        self.saves = self.root / "saves" / "psx"
        self.saves.mkdir(parents=True)
        self.state = self.saves / "Crash Bandicoot (USA).state.auto"

    def tearDown(self):
        scale.set_scale(1.0)
        self.tmp.cleanup()

    def make_state(self, data=b"x" * 100, picture=True):
        self.state.write_bytes(data)
        if picture:
            surf = pygame.Surface((8, 6))
            surf.fill((200, 50, 50))
            pygame.image.save(surf, str(self.state) + ".png")


class Switch(Base):
    def test_default_is_off(self):
        self.assertFalse(resume.autosave_on(self.conf))

    def test_set_and_read_back(self):
        resume.set_autosave(self.conf, True)
        self.assertEqual(self.conf.get("global.autosave"), "1")
        self.assertTrue(resume.autosave_on(self.conf, "psx"))
        resume.set_autosave(self.conf, False)
        self.assertFalse(resume.autosave_on(self.conf, "psx"))

    def test_system_key_wins(self):
        self.conf.set("global.autosave", "1")
        self.conf.set("psx.autosave", "0")
        self.assertFalse(resume.autosave_on(self.conf, "psx"))
        self.assertTrue(resume.autosave_on(self.conf, "gba"))

    def test_other_lines_kept(self):
        (self.root / "batocera.conf").write_text("# note\nglobal.ratio=4/3\n", encoding="utf-8")
        resume.set_autosave(self.conf, True)
        text = (self.root / "batocera.conf").read_text(encoding="utf-8")
        self.assertIn("# note", text)
        self.assertIn("global.ratio=4/3", text)


class Finding(Base):
    def test_path_uses_rom_stem(self):
        self.assertEqual(resume.state_path(self.root / "saves", self.game), self.state)

    def test_none_without_file_and_with_stub(self):
        self.assertIsNone(resume.find_state(self.root / "saves", self.game))
        self.make_state(b"")
        self.assertIsNone(resume.find_state(self.root / "saves", self.game))

    def test_found(self):
        self.make_state()
        st = resume.find_state(self.root / "saves", self.game)
        self.assertEqual(st.path, self.state)
        self.assertEqual(st.picture.name, self.state.name + ".png")

    def test_saves_dir(self):
        self.assertEqual(resume.saves_dir(self.cfg), self.root / "saves")
        self.assertEqual(resume.saves_dir(SimpleNamespace(data_dir=self.root, profile="rg34xx-sp")),
                         Path("/userdata/saves"))

    def test_age_words(self):
        n = 1_000_000.0
        self.assertEqual(resume.age_words(n - 30, n), "just now")
        self.assertEqual(resume.age_words(n - 600, n), "10 minutes ago")
        self.assertEqual(resume.age_words(n - 3600, n), "1 hour ago")
        self.assertEqual(resume.age_words(n - 86400 * 1.2, n), "yesterday")
        self.assertEqual(resume.age_words(n - 86400 * 4, n), "4 days ago")
        self.assertEqual(resume.age_words(n - 86400 * 21, n), "3 weeks ago")
        self.assertEqual(resume.age_words(n - 86400 * 90, n), "3 months ago")


class Check(Base):
    def setUp(self):
        super().setUp()
        self.make_state()
        resume.set_autosave(self.conf, True)

    def test_prompt_when_on_and_state(self):
        p = resume.check(self.cfg, self.conf, self.game)
        self.assertIsNotNone(p)
        self.assertEqual(p.title, "Crash Bandicoot")

    def test_no_prompt_when_off(self):
        resume.set_autosave(self.conf, False)
        self.assertIsNone(resume.check(self.cfg, self.conf, self.game))

    def test_no_prompt_without_state(self):
        self.state.unlink()
        self.assertIsNone(resume.check(self.cfg, self.conf, self.game))

    def test_no_prompt_for_links_scripts_ports_and_pc(self):
        link = SimpleNamespace(system=self.game.system, path=self.game.path, title="x", uri="steam://1")
        self.assertIsNone(resume.check(self.cfg, self.conf, link))
        script = SimpleNamespace(system=self.game.system, path=Path("/roms/psx/x.sh"), title="x")
        self.assertIsNone(resume.check(self.cfg, self.conf, script))
        ports = SimpleNamespace(system=SimpleNamespace(id="ports"), path=self.game.path, title="x")
        self.assertIsNone(resume.check(self.cfg, self.conf, ports))
        pc = SimpleNamespace(data_dir=self.root, profile="pc")
        self.assertIsNone(resume.check(pc, self.conf, self.game))


class StartOver(Base):
    def setUp(self):
        super().setUp()
        self.make_state()
        self.prompt = resume.ResumePrompt(
            "Crash", resume.find_state(self.root / "saves", self.game))

    def test_moves_state_and_picture_aside_never_deletes(self):
        data = self.state.read_bytes()
        new = resume.move_aside(self.prompt.state, now=1_700_000_000)
        self.assertFalse(self.state.exists())
        self.assertEqual(new.read_bytes(), data)
        self.assertTrue(Path(str(new) + ".png").exists())
        self.assertFalse(Path(str(self.state) + ".png").exists())
        self.assertIn(".state.auto.old-", new.name)

    def test_never_overwrites_an_earlier_backup(self):
        first = resume.move_aside(self.prompt.state, now=1_700_000_000)
        self.make_state(b"y" * 50)
        second = resume.move_aside(resume.find_state(self.root / "saves", self.game), now=1_700_000_000)
        self.assertNotEqual(first, second)
        self.assertEqual(first.read_bytes(), b"x" * 100)
        self.assertEqual(second.read_bytes(), b"y" * 50)

    def test_state_without_picture(self):
        Path(str(self.state) + ".png").unlink()
        new = resume.move_aside(self.prompt.state)
        self.assertTrue(new.exists())

    def test_apply_start_over_moves_and_adds_autosave(self):
        cmd, err = resume.apply(["/usr/bin/emulatorlauncher", "-system", "psx", "-rom", "r"], resume.START_OVER,
                                self.prompt)
        self.assertIsNone(err)
        self.assertEqual(cmd[:3], ["/usr/bin/emulatorlauncher", "-autosave", "1"])
        self.assertFalse(self.state.exists())

    def test_apply_resume_leaves_everything(self):
        cmd, err = resume.apply(["emulatorlauncher", "-system", "psx"], resume.RESUME, self.prompt)
        self.assertIsNone(err)
        self.assertIn("-autosave", cmd)
        self.assertTrue(self.state.exists())

    def test_failed_move_blocks_the_launch(self):
        real = Path.rename

        def boom(self_, target):
            raise PermissionError("read-only")
        Path.rename = boom
        try:
            cmd, err = resume.apply(["emulatorlauncher"], resume.START_OVER, self.prompt)
        finally:
            Path.rename = real
        self.assertIsNone(cmd)
        self.assertIn("nothing was started", err)
        self.assertTrue(self.state.exists())

    def test_picture_failure_puts_state_back(self):
        real = Path.rename
        calls = []

        def flaky(self_, target):
            calls.append(self_.name)
            if self_.name.endswith(".png"):
                raise PermissionError("no")
            return real(self_, target)
        Path.rename = flaky
        try:
            with self.assertRaises(OSError):
                resume.move_aside(self.prompt.state)
        finally:
            Path.rename = real
        self.assertTrue(self.state.exists())

    def test_with_autosave_only_touches_emulatorlauncher(self):
        self.assertEqual(resume.with_autosave(["/bin/sh", "x.sh"]), ["/bin/sh", "x.sh"])
        once = resume.with_autosave(["emulatorlauncher", "-rom", "a"])
        self.assertEqual(resume.with_autosave(once), once)


class Prune(Base):
    def backup(self, stamp, n=None, png=True):
        name = f"{self.state.name}.old-{stamp}" + (f"-{n}" if n else "")
        (self.saves / name).write_bytes(b"o")
        if png:
            (self.saves / (name + ".png")).write_bytes(b"p")
        return name

    def names(self):
        return sorted(f.name for f in self.saves.iterdir())

    def test_keeps_three_newest_and_removes_older_sets_with_pictures(self):
        for st in ("20261101-100000", "20261102-100000", "20261103-100000", "20261104-100000", "20261105-100000"):
            self.backup(st)
        removed = resume.prune_backups(self.state)
        self.assertEqual(len(removed), 4)          # two oldest sets x (state + png)
        left = self.names()
        self.assertEqual(len(left), 6)
        self.assertFalse(any("20261101" in n or "20261102" in n for n in left))

    def test_same_second_suffix_counts_as_newer(self):
        a = self.backup("20261101-100000")
        b = self.backup("20261101-100000", 2)
        c = self.backup("20261101-100000", 3)
        d = self.backup("20261101-100000", 4)
        resume.prune_backups(self.state)
        left = self.names()
        self.assertNotIn(a, left)
        for n in (b, c, d):
            self.assertIn(n, left)

    def test_never_touches_live_state_srm_or_lookalikes(self):
        self.make_state()
        srm = self.saves / "Crash Bandicoot (USA).srm"
        srm.write_bytes(b"s")
        other = self.saves / "Other Game.state.auto.old-20200101-000000"      # another game's backup
        other.write_bytes(b"o")
        odd = self.saves / (self.state.name + ".old-notes.txt")                # not our pattern
        odd.write_bytes(b"o")
        manual = self.saves / (self.state.name + ".old-20200101-000000.zip")   # not our pattern
        manual.write_bytes(b"o")
        for st in ("20261101-100000", "20261102-100000", "20261103-100000", "20261104-100000"):
            self.backup(st)
        resume.prune_backups(self.state)
        for f in (self.state, Path(str(self.state) + ".png"), srm, other, odd, manual):
            self.assertTrue(f.exists(), f.name)

    def test_fewer_than_three_untouched(self):
        self.backup("20261101-100000")
        self.backup("20261102-100000", png=False)
        self.assertEqual(resume.prune_backups(self.state), [])

    def test_missing_folder_is_fine(self):
        self.assertEqual(resume.prune_backups(self.root / "nope" / "x.state.auto"), [])

    def test_start_over_prunes_after_moving(self):
        for st in ("20261101-100000", "20261102-100000", "20261103-100000"):
            self.backup(st)
        self.make_state()
        prompt = resume.ResumePrompt("Crash", resume.find_state(self.root / "saves", self.game))
        cmd, err = resume.apply(["emulatorlauncher"], resume.START_OVER, prompt, now=1_800_000_000)
        self.assertIsNone(err)
        olds = [n for n in self.names() if ".old-" in n and not n.endswith(".png")]
        self.assertEqual(len(olds), 3)
        self.assertFalse(any("20261101" in n for n in olds))     # the oldest went
        self.assertFalse(self.state.exists())


class Page(Base):
    def setUp(self):
        super().setUp()
        self.make_state()
        self.prompt = resume.ResumePrompt("Crash Bandicoot", resume.find_state(self.root / "saves", self.game))

    def test_buttons(self):
        p = self.prompt
        self.assertEqual(p.choice, resume.RESUME)       # the safe default
        self.assertIsNone(p.handle("down"))
        self.assertEqual(p.choice, resume.START_OVER)
        self.assertIsNone(p.handle("down"))
        self.assertEqual(p.choice, resume.RESUME)       # wraps
        self.assertEqual(p.handle("a"), "resume")
        p.handle("right")
        self.assertEqual(p.handle("a"), "start_over")
        self.assertEqual(p.handle("b"), "cancel")
        self.assertIsNone(p.handle("x"))

    def draw(self, w, h, k):
        scale.set_scale(k)
        c = pygame.Surface((w, h))
        c.fill((90, 60, 30))
        self.prompt.draw(c)
        return c

    def test_draws_at_both_scales_with_and_without_picture(self):
        a = self.draw(720, 480, 1.0)
        self.assertNotEqual(a.get_at((360, 240))[:3], (90, 60, 30))
        self.assertNotEqual(a.get_at((5, 5))[:3], (90, 60, 30))   # dimmed behind the card
        self.draw(1280, 720, 1.5)
        Path(str(self.state) + ".png").unlink()
        self.prompt._thumb_done = False
        self.draw(852, 480, 1.0)

    def test_long_title_fits(self):
        self.prompt.title = "A very long game title " * 6
        self.draw(720, 480, 1.0)


if __name__ == "__main__":
    unittest.main()
