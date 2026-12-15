"""ROM Tools (romtools/): names, identification, the checks, import plans, the report.
Everything runs on tiny fake ROMs in a temp folder (tests/romtools_fixtures.py)."""
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import romtools_fixtures as fx  # noqa: E402

from romtools import checks, dats, hashing, identify, importer, names, report, scan  # noqa: E402


class NamesTests(unittest.TestCase):
    def test_no_intro_tags(self):
        n = names.parse("Legend of Zelda, The - A Link to the Past (USA, Europe) (Rev 1) [!]")
        self.assertEqual(n.title, "Legend of Zelda, The - A Link to the Past")
        self.assertEqual(n.regions, ("usa", "europe"))
        self.assertEqual(n.revision, "1")
        self.assertIn("verified", n.flags)
        self.assertEqual(names.parse("Final Fantasy VII (USA) (Disc 2)").disc, 2)
        self.assertEqual(names.parse("Pokemon (En,Fr,De)").languages, ("En", "Fr", "De"))

    def test_the_and_patched_keys(self):
        self.assertEqual(names.parse("Legend of Dragoon, The (USA)").key, names.parse("The Legend of Dragoon (Europe)").key)
        self.assertNotEqual(names.parse("Paper Mario (USA)").group_key, names.parse("Paper Mario (USA) (patched)").group_key)

    def test_rank_prefers_usa_and_newer_revision(self):
        a, b, c = (names.parse(s) for s in ("G (Japan)", "G (USA)", "G (USA) (Rev 2)"))
        self.assertEqual(sorted([a, b, c], key=lambda n: n.rank())[0], c)

    def test_name_problems(self):
        self.assertTrue(names.name_problems("Majora's Mask (PC)", "ports"))
        self.assertTrue(names.name_problems("What? (USA)", "gba"))
        self.assertFalse(names.name_problems("Tetris (World)", "gb"))


class SniffTests(unittest.TestCase):
    def test_headers(self):
        self.assertEqual(identify.sniff(fx.nes())[0], "nes")
        self.assertEqual(identify.sniff(fx.gb(0xC0))[0], "gbc")
        self.assertEqual(identify.sniff(fx.gb(0x80))[0], "gbc|gb")
        self.assertEqual(identify.sniff(fx.gb(0))[0], "gb")
        self.assertEqual(identify.sniff(fx.gba())[0], "gba")
        self.assertEqual(identify.sniff(fx.nds())[0], "nds")
        self.assertEqual(identify.sniff(fx.n64())[0], "n64")
        self.assertEqual(identify.sniff(fx.md())[0], "megadrive")
        snes = fx.snes()
        self.assertEqual(identify.sniff(snes[:512], lambda o, n: snes[o:o + n], len(snes))[0], "snes")
        psx = fx.psx_bin()
        self.assertEqual(identify.sniff(psx[:512], lambda o, n: psx[o:o + n], len(psx))[0], "psx")

    def test_folder_aliases(self):
        self.assertEqual(identify.folder_system(("FC",))[0], "nes")
        self.assertEqual(identify.folder_system(("genesis", "sub"))[0], "megadrive")
        for name, sid in (("gg", "gamegear"), ("GameGear", "gamegear"), ("segacd", "segacd"), ("megacd", "segacd"),
                          ("SCD", "segacd")):
            self.assertEqual(identify.folder_system((name,))[0], sid, name)


class Group1Tests(unittest.TestCase):
    """Game Gear and Sega CD are known systems now (2026-11-22); unknown ones are still reported as such."""

    def scan(self, *rels, role="library"):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            old = os.environ.get("ROMTOOLS_HOME")
            os.environ["ROMTOOLS_HOME"] = str(root / "home")
            try:
                lib = root / "src"
                for rel in rels:
                    fx.write(lib / rel, bytes(64))
                    if rel.endswith(".cue"):
                        (lib / rel).write_text(f'FILE "{Path(rel).stem}.bin" BINARY\n  TRACK 01 MODE1/2352\n',
                                               encoding="utf-8")
                return {Path(e.rel).name: e for e in scan.scan(lib, role).entries}
            finally:
                os.environ.pop("ROMTOOLS_HOME", None)
                if old is not None:
                    os.environ["ROMTOOLS_HOME"] = old

    def test_gg_files(self):
        for rel in ("Loose (USA).gg", "gg/In Alias (USA).gg", "gamegear/In Folder (USA).gg"):
            e = self.scan(rel, role="source")[Path(rel).name]
            self.assertEqual((e.system, e.other), ("gamegear", ""), rel)

    def test_sega_cd_folders(self):
        for folder in ("segacd", "megacd", "scd"):
            got = self.scan(f"{folder}/A (USA).cue", f"{folder}/A (USA).bin", f"{folder}/B (USA).chd", role="source")
            for name in ("A (USA).cue", "B (USA).chd"):
                self.assertEqual((got[name].system, got[name].other), ("segacd", ""), f"{folder}/{name}")
            self.assertIn(got["A (USA).bin"].system, ("segacd",), f"{folder}: the disc's track")

    def test_sega_cd_is_a_disc_system_and_wants_its_bios(self):
        self.assertIn("segacd", checks.DISC_SYSTEMS)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with mock.patch.dict(os.environ, {"ROMTOOLS_HOME": str(root / "home")}):
                lib = root / "lib"
                fx.write(lib / "roms" / "segacd" / "B (USA).chd", bytes(64))
                (lib / "bios").mkdir()

                def bios():
                    return [p for p in checks.analyse(scan.scan(lib, "library")).problems
                            if p.kind == "bios" and p.system == "segacd"]
                missing = bios()
                self.assertEqual([p.severity for p in missing], ["fix"])
                for name in ("bios_CD_U.bin", "bios_CD_E.bin", "bios_CD_J.bin"):
                    self.assertIn(name, missing[0].detail)
                self.assertIn("not which regions your games need", missing[0].title)   # no region claim
                self.assertNotIn("http", missing[0].detail + missing[0].title)      # never a download link
                for name in ("bios_CD_U.bin", "bios_CD_E.bin", "bios_CD_J.bin"):    # any one region is enough
                    fx.write(lib / "bios" / name, bytes(16))
                    self.assertEqual(bios(), [], name)
                    (lib / "bios" / name).unlink()

    def test_other_systems_still_reported(self):
        for rel, name in (("X (USA).min", "Pokemon Mini"), ("Y (USA).col", "ColecoVision"), ("Z (USA).int", "Intellivision")):
            e = self.scan(rel, role="source")[rel]
            self.assertEqual((e.system, e.other), ("", name))


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        os.environ["ROMTOOLS_HOME"] = str(self.root / "home")
        fx.make_library(self.root / "lib")
        fx.make_source(self.root / "src")
        self.lib = scan.scan(self.root / "lib", "library")
        self.src = scan.scan(self.root / "src", "source")
        self.res = checks.analyse(self.lib, self.src)

    def tearDown(self):
        os.environ.pop("ROMTOOLS_HOME", None)
        self.tmp.cleanup()

    def kinds(self, kind):
        return [p for p in self.res.problems if p.kind == kind]


class ScanTests(Base):
    def test_identifies_and_skips_port_data(self):
        by = {e.rel: e for e in self.lib.entries}
        self.assertEqual(by["gba/Pokemon - Emerald Version (USA, Europe).zip"].system, "gba")
        self.assertEqual(by["gba/Pokemon - Emerald Version (USA, Europe).zip"].inner, "Pokemon - Emerald Version (USA, Europe).gba")
        self.assertEqual(by["gb/Pokemon - Crystal Version (USA).gb"].system, "gbc")
        self.assertTrue(by["psx/Final Fantasy VII (USA) (Disc 1).bin"].part_of)
        self.assertFalse(any("celeste/" in r for r in by))       # PortMaster data is never walked
        self.assertIn("amiga", self.lib.others)

    def test_second_scan_reads_nothing(self):
        again = scan.scan(self.root / "lib", "library")
        self.assertEqual(again.read, 0)
        self.assertEqual(len(again.entries), len(self.lib.entries))


class MegaDriveMdTests(unittest.TestCase):
    """A .md is a Mega Drive game inside a Mega Drive folder (megadrive / genesis / md), a text file anywhere else
    (2026-12-02). Made-up files only."""

    def test_md_counts_only_in_mega_drive_folders(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"ROMTOOLS_HOME": str(Path(tmp, "home"))}):
            roms = Path(tmp, "lib", "roms")
            for rel in ("megadrive/Turbo Teapot.md", "genesis/Comet Courier.md", "md/Pixel Knights.md",
                        "gba/README.md", "snes/notes.md", "README.md"):
                f = roms / rel
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_bytes(b"\x00" * 512)
            got = {e.rel: e.system for e in scan.scan(Path(tmp, "lib"), "library").entries}
            self.assertEqual(got, {"megadrive/Turbo Teapot.md": "megadrive", "genesis/Comet Courier.md": "megadrive",
                                   "md/Pixel Knights.md": "megadrive"})

    def test_the_rule_itself(self):
        self.assertFalse(identify.not_a_game(".md", "megadrive"))
        self.assertTrue(identify.not_a_game(".md", "gba"))
        self.assertTrue(identify.not_a_game(".md", ""))
        self.assertTrue(identify.not_a_game(".txt", "megadrive"))
        self.assertFalse(identify.not_a_game(".gen", ""))


class CheckTests(Base):
    def test_the_problems_the_11_21_clean_up_found(self):
        wrong = {Path(p.paths[0]).name: p.move_to for p in self.kinds("wrong-folder")}
        self.assertEqual(wrong.get("Super Metroid (Japan, USA) (En,Ja).sfc"), "snes")
        self.assertEqual(wrong.get("Pokemon - Crystal Version (USA).gb"), "gbc")
        zips = {p.title for p in self.kinds("zip-and-plain")}
        self.assertIn("Pokemon - Emerald Version (USA, Europe)", zips)
        self.assertIn("Castlevania (USA)", zips)
        # owner's rule "zip when it runs zipped": GBA / NES run on libretro cores, so the plain copy goes
        extra = {p.title: Path(p.extra[0]).suffix for p in self.kinds("zip-and-plain")}
        self.assertEqual(extra["Castlevania (USA)"], ".nes")
        self.assertEqual(extra["Pokemon - Emerald Version (USA, Europe)"], ".gba")
        self.assertTrue(all("runs it zipped" in p.detail for p in self.kinds("zip-and-plain")))
        same = self.kinds("same-file")[0]
        self.assertEqual([Path(x).parent.name for x in same.extra], ["gba"])     # the copy in the wrong folder

    def test_formats_discs_bios_names(self):
        fmt = {(p.system, p.severity) for p in self.kinds("format")}
        self.assertIn(("psp", "fix"), fmt)
        self.assertIn(("nds", "check"), fmt)
        self.assertIn(("n64", "info"), fmt)
        self.assertTrue(any("Crash Bandicoot" in p.title for p in self.kinds("missing-parts")))
        md = [p for p in self.kinds("multi-disc") if "Final Fantasy VII" in p.title][0]
        self.assertEqual(md.m3u["name"], "Final Fantasy VII (USA).m3u")
        self.assertFalse([p for p in self.kinds("bios") if p.system == "psx"])     # scph5501.bin is there
        self.assertTrue(any("Majora" in p.title for p in self.kinds("names")))
        self.assertTrue(self.res.no_art)

    def test_n64_zip_with_standalone_mupen_is_a_fix(self):
        conf = self.root / "lib" / "system" / "knulli.conf"
        conf.write_text('n64["Dr. Mario 64 (USA).zip"].emulator=mupen64plus\n', encoding="utf-8")
        res = checks.analyse(scan.scan(self.root / "lib", "library"))
        self.assertTrue(any(p.kind == "format" and p.system == "n64" and p.severity == "fix" for p in res.problems))

    def test_duplicate_rule_keeps_unzipped_where_the_emulator_needs_it(self):
        lib = self.root / "lib" / "roms"
        fx.write(lib / "n64" / "Dr. Mario 64 (USA).z64", fx.n64(9))
        fx.write(lib / "nds" / "New Super Mario Bros. (USA).nds", fx.nds(8))
        fx.zipped(lib / "n64" / "Banjo-Tooie (USA).zip", "Banjo-Tooie (USA).z64", fx.n64(40))
        fx.write(lib / "n64" / "Banjo-Tooie (USA).z64", fx.n64(40))
        (self.root / "lib" / "system" / "batocera.conf").write_text(
            'n64["Dr. Mario 64 (USA).z64"].emulator=mupen64plus\n', encoding="utf-8")
        res = checks.analyse(scan.scan(self.root / "lib", "library"))
        rows = {p.title: p for p in res.problems if p.kind == "zip-and-plain"}
        dr = rows["Dr. Mario 64 (USA)"]
        self.assertEqual(Path(dr.extra[0]).suffix, ".zip")           # per-game standalone mupen64plus
        self.assertIn("emulator needs unzipped", dr.detail)
        self.assertIn("mupen64plus", dr.detail)
        ds = rows["New Super Mario Bros. (USA)"]
        self.assertEqual(Path(ds.extra[0]).suffix, ".zip")           # DS on drastic
        self.assertIn("emulator needs unzipped", ds.detail)
        self.assertEqual(Path(rows["Banjo-Tooie (USA)"].extra[0]).suffix, ".z64")   # parallel_n64 runs zips

    def test_full_library_false_alarms_2026_11_22(self):
        lib = self.root / "lib" / "roms"
        fx.write(lib / "pico8" / "celeste_classic_2-5.p8.png", bytes([0x89]) + b"PNG" + bytes(64))
        with zipfile.ZipFile(lib / "psx" / "Crash Bandicoot (USA).zip", "w") as z:     # cue + bin in a sub-folder
            z.writestr("Crash Bandicoot (USA)/", b"")
            z.writestr("Crash Bandicoot (USA)/Crash Bandicoot (USA).bin", fx.psx_bin(50))
            z.writestr("Crash Bandicoot (USA)/Crash Bandicoot (USA).cue", 'FILE "Crash Bandicoot (USA).bin" BINARY')
        fx.write(lib / "psp" / "Persona (USA).7z", bytes(4096))                        # never-finished download
        for f in ("_info.txt", "metadata.txt", "systeminfo.txt"):                       # Knulli's empty folders
            fx.write(lib / "zxspectrum" / f, b"x")
        fx.write(lib / "ps2" / "Shadow of the Colossus (USA).iso", bytes(64))
        res = checks.analyse(scan.scan(self.root / "lib", "library"))
        about = lambda name: [p for p in res.problems if p.title.startswith(name)]
        self.assertEqual(about("celeste_classic_2"), [])
        self.assertFalse([p for p in about("Crash Bandicoot (USA)") if p.kind == "unknown"])
        persona = about("Persona (USA)")
        self.assertEqual([p.kind for p in persona], ["archive"])
        self.assertIn("incomplete download", persona[0].detail)
        others = {p.system for p in res.problems if p.kind == "other-system"}
        self.assertIn("ps2", others)
        self.assertNotIn("zxspectrum", others)

    def test_needs_unzipped(self):
        self.assertTrue(checks.needs_unzipped("", "psp", ("a.zip",)))
        self.assertFalse(checks.needs_unzipped("", "gba", ("a.zip",)))
        self.assertTrue(checks.needs_unzipped("n64.emulator=mupen64plus\n", "n64", ("a.zip",)))
        self.assertFalse(checks.needs_unzipped("nds.emulator=libretro\n", "nds", ("a.zip",)))
        self.assertFalse(checks.needs_unzipped('psp["x.zip"].emulator=libretro\n', "psp", ("x.zip",)))

    def test_source_new_and_already_have(self):
        new = {Path(p.paths[0]).name for p in self.kinds("new")}
        self.assertIn("Metroid Fusion (USA).gba", new)
        self.assertIn("Mystery Game.bin", new)                    # .bin told apart by its Mega Drive header
        self.assertNotIn("Tetris (World) (Rev 1).gb", new)
        self.assertTrue(any("Tetris" in p.title for p in self.kinds("already-have")))
        self.assertTrue(any("Pokemon Mini" in p.detail for p in self.kinds("other-system")))
        broken = [p for p in self.kinds("archive") if "Broken Download" in p.title]
        self.assertTrue(broken and broken[0].severity == "fix" and "damaged" in broken[0].detail)


class ImportTests(Base):
    def test_plan_copy_verify_never_overwrite(self):
        target = self.root / "target"
        (target / "roms" / "gba").mkdir(parents=True)
        (target / "roms" / "gba" / "Metroid Fusion (USA).gba").write_bytes(b"theirs")
        entries = [e for e in self.src.games() if e.system]
        sets = [p.m3u for p in self.kinds("multi-disc") if p.paths[0].startswith(str(self.root / "src"))]
        plan = importer.plan_import(entries, target, unzip=True, m3u_sets=sets)
        skipped = [a for a in plan.actions if a.kind == "skip"]
        self.assertTrue(any("Metroid Fusion" in a.dst for a in skipped))
        r = importer.Runner(plan, target)
        r.run()
        self.assertEqual((target / "roms" / "gba" / "Metroid Fusion (USA).gba").read_bytes(), b"theirs")
        self.assertTrue((target / "roms" / "snes" / "Super Mario World (USA).sfc").is_file())     # unzipped
        m3u = (target / "roms" / "psx" / "Legend of Dragoon, The (USA).m3u").read_text(encoding="utf-8")
        self.assertEqual(m3u.splitlines(), ["Legend of Dragoon, The (USA) (Disc 1).cue", "Legend of Dragoon, The (USA) (Disc 2).cue"])
        self.assertTrue((self.root / "src" / "Metroid Fusion (USA).gba").is_file())       # copied, not moved
        self.assertFalse(list(target.rglob("*.part")))
        self.assertTrue(list(target.glob("IMPORTED-*.txt")))

    def test_target_without_roms_is_refused(self):
        plan = importer.plan_import(self.src.games(), self.root / "nowhere")
        self.assertTrue(plan.blocked)

    def test_to_remove_moves_inside_the_library_only(self):
        extra = [x for p in self.kinds("zip-and-plain") for x in p.extra]
        plan = importer.plan_to_remove(extra + [str(self.root / "src" / "Metroid Fusion (USA).gba")], self.root / "lib")
        self.assertTrue(any(a.kind == "skip" and "not inside" in a.note for a in plan.actions))
        importer.Runner(plan, self.root / "lib" / "to-remove", "MOVED").run()
        self.assertTrue((self.root / "lib" / "to-remove" / "roms" / "nes" / "Castlevania (USA).nes").is_file())
        self.assertFalse((self.root / "lib" / "roms" / "nes" / "Castlevania (USA).nes").exists())
        self.assertTrue((self.root / "lib" / "roms" / "nes" / "Castlevania (USA).zip").is_file())   # runs zipped

    def test_m3u_in_place(self):
        plan = importer.plan_m3u(self.kinds("multi-disc"))
        importer.Runner(plan).run()
        self.assertTrue((self.root / "lib" / "roms" / "psx" / "Final Fantasy VII (USA).m3u").is_file())
        again = scan.scan(self.root / "lib", "library")
        self.assertFalse([p for p in checks.analyse(again).problems if p.kind == "multi-disc"])


class DatAndReportTests(Base):
    def test_hash_and_dat_match(self):
        e = next(e for e in self.src.games() if e.rel == "Metroid Fusion (USA).gba")
        h = hashing.hash_entry(e)
        d = dats.from_text(f'game ( name "Metroid Fusion (USA)" rom ( name "Metroid Fusion (USA).gba" size {e.size} '
                           f'crc {h["crc"]} sha1 {h["sha1"]} ) )')
        res = checks.analyse(None, self.src, d, {e.path: h})
        dat = [p for p in res.problems if p.kind == "dat" and p.title == "Metroid Fusion (USA).gba"]
        self.assertEqual(dat, [])          # matched under the same name: nothing to say
        other = [p for p in res.problems if p.kind == "dat" and "Chrono" in p.title]
        self.assertEqual(other, [])        # not hashed: not judged

    def test_html_report(self):
        got = report.write(self.res, self.lib, self.src, self.root / "rep", picture=False)
        text = Path(got["html"]).read_text(encoding="utf-8")
        self.assertIn("In the wrong system folder", text)
        self.assertIn("Super Metroid", text)
        self.assertTrue(Path(got["no_art"]).is_file())


if __name__ == "__main__":
    unittest.main()
