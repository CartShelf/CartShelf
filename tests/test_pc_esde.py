"""pc/esde.py (PC/Lite split step 12, 2026-11-22): a made-up ES-DE install shaped like EmuDeck's portable one."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from cartshelf.pc import emulators as em
from cartshelf.pc import esde

BUNDLED_SYSTEMS = """<?xml version="1.0"?>
<systemList>
  <system><name>gc</name><path>%ROMPATH%\\gc</path><extension>.iso .ISO .rvz .RVZ</extension>
    <command label="Dolphin">%EMULATOR_RETROARCH% -L %CORE_RETROARCH%\\dolphin_libretro.dll %ROM%</command>
    <command label="Dolphin (Standalone)">%EMULATOR_DOLPHIN% -b -e %ROM%</command></system>
  <system><name>ps3</name><extension>.iso</extension>
    <command label="Old">%EMULATOR_RPCS3% %ROM%</command></system>
</systemList>"""
CUSTOM_SYSTEMS = """<?xml version="1.0"?>
<systemList>
  <system><name>ps3</name><extension>.ps3 .iso</extension>
    <command label="RPCS3 Directory (Standalone)">%EMULATOR_RPCS3% --no-gui %ROM%</command></system>
  <!-- <system><command>%EMULATOR_X% --no-gui %ROM%</command></system> -->
</systemList>"""
RULES = """<?xml version="1.0"?>
<ruleList>
  <emulator name="RETROARCH"><rule type="staticpath"><entry>%ESPATH%\\..\\Emulators\\RetroArch\\retroarch.exe</entry></rule>
    <rule type="winregistrypath"><entry>retroarch.exe</entry></rule></emulator>
  <core name="RETROARCH"><rule type="corepath"><entry>%EMUPATH%\\cores</entry></rule></core>
  <emulator name="DOLPHIN"><rule type="systempath"><entry>dolphin-emu</entry></rule>
    <rule type="staticpath"><entry>%ESPATH%\\..\\Emulators\\Dolphin-x64\\Dolphin.exe</entry></rule></emulator>
  <emulator name="RPCS3"><rule type="winregistryvalue"><entry>Software\\RPCS3\\Path|\\rpcs3.exe</entry></rule></emulator>
</ruleList>"""
SETTINGS = """<?xml version="1.0"?>
<string name="MediaDirectory" value="" />
<string name="ROMDirectory" value="%ESPATH%\\..\\roms" />
<string name="ScreenScraperUsername" value="someone" />
<string name="ScreenScraperPassword" value="secret-pw" />
"""
GAMELIST = """<?xml version="1.0"?>
<alternativeEmulator>
\t<label>Dolphin (Standalone)</label>
</alternativeEmulator>
<gameList>
  <game><path>./Odd Game.iso</path><name>Odd &amp; Game</name><altemulator>Dolphin</altemulator></game>
</gameList>
"""


class EsdeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.prog = base / "EmuDeck" / "EmulationStation-DE"
        data = self.prog / "ES-DE"
        files = {
            self.prog / "ES-DE.exe": "",
            self.prog / "resources" / "systems" / "windows" / "es_systems.xml": BUNDLED_SYSTEMS,
            self.prog / "resources" / "systems" / "windows" / "es_find_rules.xml": RULES,
            data / "custom_systems" / "es_systems.xml": CUSTOM_SYSTEMS,
            data / "settings" / "es_settings.xml": SETTINGS,
            data / "gamelists" / "gc" / "gamelist.xml": GAMELIST,
            base / "EmuDeck" / "Emulators" / "Dolphin-x64" / "Dolphin.exe": "",
            base / "EmuDeck" / "Emulators" / "RetroArch" / "retroarch.exe": "",
            base / "EmuDeck" / "Emulators" / "RetroArch" / "cores" / "dolphin_libretro.dll": "",
        }
        for p, text in files.items():
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")
        (base / "EmuDeck" / "roms" / "gc").mkdir(parents=True)
        self.base = base
        self.inst = esde.find([self.prog], home=base / "home")

    def test_found_portable(self):
        self.assertEqual(self.inst.es_path, self.prog)
        self.assertEqual(self.inst.data, self.prog / "ES-DE")
        self.assertIsNone(esde.find([self.base / "nothing"], home=self.base / "home"))

    def test_only_the_two_folders_are_read(self):
        roms, media = esde.folders(self.inst)
        self.assertEqual(roms, Path(os.path.normpath(self.base / "EmuDeck" / "roms")))
        self.assertEqual(media, self.inst.data / "downloaded_media")
        t = esde.table(self.inst)
        self.assertNotIn("secret-pw", repr(t))
        self.assertNotIn("someone", repr(t))

    def test_systems_custom_replaces_bundled(self):
        t = esde.table(self.inst)
        self.assertEqual(t.systems["ps3"], [("RPCS3 Directory (Standalone)", "%EMULATOR_RPCS3% --no-gui %ROM%")])
        self.assertEqual(t.extensions["gc"], (".iso", ".rvz"))
        self.assertEqual(t.find["DOLPHIN"][0], "path:dolphin-emu")
        # ES-DE's registry rules, as its es_find_rules_installer.xml writes them (checked 2026-11-22)
        self.assertEqual(t.find["RPCS3"], ["reg:HKEY_CURRENT_USER\\Software\\RPCS3|Path|\\rpcs3.exe",
                                           "reg:HKEY_LOCAL_MACHINE\\Software\\RPCS3|Path|\\rpcs3.exe"])
        self.assertEqual(t.find["RETROARCH"][1], "reg:HKEY_CURRENT_USER\\SOFTWARE\\Microsoft\\Windows\\"
                                                 "CurrentVersion\\App Paths\\retroarch.exe||")
        self.assertEqual(t.cores["RETROARCH"], ["%EMUPATH%\\cores"])

    def test_registry_rules_resolve(self):
        exe = self.base / "RPCS3 folder" / "rpcs3.exe"
        exe.parent.mkdir()
        exe.write_bytes(b"")
        seen = []

        def fake(key, value):
            seen.append((key, value))
            return str(exe.parent) if key.endswith("RPCS3") and value == "Path" else None
        with mock.patch.object(em, "_registry", fake):
            got = em.find_exe(em.registry_value_rules("Software\\RPCS3\\Path|\\rpcs3.exe"))
            self.assertEqual(got, Path(os.path.normpath(exe)))
            app = em.find_exe(em.app_paths_rules("retroarch.exe"))
        self.assertIsNone(app)
        self.assertIn(("HKEY_LOCAL_MACHINE\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\App Paths\\retroarch.exe", ""),
                      seen)

    def test_choices_from_two_root_gamelists(self):
        t = esde.table(self.inst)
        self.assertEqual(t.defaults["gc"], "Dolphin (Standalone)")
        rom = os.path.normpath(str(self.base / "EmuDeck" / "roms" / "gc" / "Odd Game.iso"))
        self.assertEqual(t.games[rom], "Dolphin")

    def test_es_choices_drive_the_launch(self):
        full = em.Table.builtin()
        full.merge(esde.table(self.inst))
        f = em.Finder(full, which=lambda n: None)
        roms, _ = esde.folders(self.inst)
        normal = em.resolve(full, "gc", roms / "gc" / "Other.iso", f)
        self.assertEqual((normal.label, Path(normal.argv[0]).name), ("Dolphin (Standalone)", "Dolphin.exe"))
        odd = em.resolve(full, "gc", Path(os.path.normpath(roms / "gc" / "Odd Game.iso")), f)
        self.assertEqual(odd.label, "Dolphin")
        self.assertTrue(odd.argv[2].endswith("dolphin_libretro.dll"))

    def test_nothing_is_written(self):
        before = {p: p.stat().st_mtime_ns for p in self.prog.rglob("*") if p.is_file()}
        esde.table(self.inst)
        esde.folders(self.inst)
        after = {p: p.stat().st_mtime_ns for p in self.prog.rglob("*") if p.is_file()}
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()
