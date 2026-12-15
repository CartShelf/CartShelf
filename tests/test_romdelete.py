"""Moving a game's files to the trash and back (owner, 2026-11-23). Temporary folders ONLY: the guard in setUp fails any
test whose files would lie elsewhere, and os.unlink / os.rename / os.replace outside the folder raise."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf import romdelete as rd  # noqa: E402
from cartshelf.systems import BY_ID  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(os.path.realpath(tmp.name))
        self.roms = self.tmp / "roms"
        (self.roms / "psx").mkdir(parents=True)
        (self.roms / "nes").mkdir()
        for name in ("unlink", "rename", "replace", "rmdir"):     # nothing outside the temporary folder, ever
            real = getattr(os, name)

            def guarded(*args, _real=real, _name=name, **kw):
                for a in args[:2 if _name in ("rename", "replace") else 1]:
                    if isinstance(a, (str, os.PathLike)):
                        here = os.path.realpath(os.path.dirname(os.path.abspath(os.fspath(a))))
                        self.assertTrue(os.path.normcase(here + os.sep).startswith(os.path.normcase(str(self.tmp) + os.sep)),
                                        (_name, a))
                return _real(*args, **kw)
            p = mock.patch.object(rd.os, name, guarded)
            p.start()
            self.addCleanup(p.stop)

    def put(self, rel, data=b"x"):
        p = self.roms / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data if isinstance(data, bytes) else data.encode())
        return p

    def plan(self, rel, others=()):
        return rd.plan(self.roms / rel, [self.roms], others)

    def names(self, p):
        return [p.relative(f) for f in p.files]

    def tree(self):
        return {str(p.relative_to(self.roms)).replace(os.sep, "/"): p.read_bytes() for p in self.roms.rglob("*")
                if p.is_file() and rd.TRASH not in p.parts}

    def refused(self, words, work):
        before = self.tree()
        with self.assertRaises(rd.Refused) as got:
            work()
        self.assertIn(words, str(got.exception))
        self.assertEqual(self.tree(), before)                    # nothing changed

    def disc(self, name="Echo", tracks=3):
        out = [self.put(f"psx/{name} (Track {i}).bin", f"{name}{i}" * i) for i in range(1, tracks + 1)]
        cue = "".join(f'FILE "{name} (Track {i}).bin" BINARY\n  TRACK {i:02} MODE2/2352\n' for i in range(1, tracks + 1))
        return self.put(f"psx/{name}.cue", cue), out


class PlanTests(Base):
    def test_plain_file(self):
        self.put("nes/A.nes", b"12345")
        p = self.plan("nes/A.nes")
        self.assertEqual((self.names(p), p.size, p.left), (["nes/A.nes"], 5, []))

    def test_cue_takes_its_tracks_and_goes_last(self):
        self.disc()
        p = self.plan("psx/Echo.cue")
        self.assertEqual(self.names(p), [f"psx/Echo (Track {i}).bin" for i in (1, 2, 3)] + ["psx/Echo.cue"])

    def test_cue_spellings(self):
        for text in ("FILE Echo.bin BINARY", 'file "ECHO.BIN" binary', '  FILE "./Echo.bin" BINARY',
                     '\ufeffFILE "Echo.bin" BINARY'):
            self.put("psx/Echo.bin", b"d")
            self.put("psx/Echo.cue", text)
            self.assertEqual([n.lower() for n in self.names(self.plan("psx/Echo.cue"))], ["psx/echo.bin", "psx/echo.cue"], text)
        self.put("psx/Pok\u00e9.bin", b"d")
        self.put("psx/Pok.cue", 'FILE "Pok\u00e9.bin" BINARY'.encode("cp1252"))
        self.assertEqual(len(self.plan("psx/Pok.cue").files), 2)

    def test_gdi(self):
        self.put("dreamcast/a/track01.bin")
        self.put("dreamcast/a/track 02.raw")
        self.put("dreamcast/a/disc.gdi", '2\n1 0 4 2352 track01.bin 0\n2 756 0 2352 "track 02.raw" 0\n')
        self.assertEqual(self.names(self.plan("dreamcast/a/disc.gdi")),
                         ["dreamcast/a/track01.bin", "dreamcast/a/track 02.raw", "dreamcast/a/disc.gdi"])

    def test_m3u_with_cues_and_a_sub_folder(self):
        self.disc("D1", 1)
        self.disc("D2", 2)
        self.put("psx/hidden/D3.chd")
        self.put("psx/Game.m3u", "#EXTM3U\nD1.cue\nD2.cue\n\nhidden/D3.chd\n")
        self.assertEqual(self.names(self.plan("psx/Game.m3u")),
                         ["psx/D1 (Track 1).bin", "psx/D1.cue", "psx/D2 (Track 1).bin", "psx/D2 (Track 2).bin", "psx/D2.cue",
                          "psx/hidden/D3.chd", "psx/Game.m3u"])

    def test_ccd_and_toc(self):
        for n in ("S.ccd", "S.IMG", "S.sub", "S.cue2"):
            self.put(f"segacd/{n}")
        self.assertEqual(self.names(self.plan("segacd/S.ccd")), ["segacd/S.IMG", "segacd/S.sub", "segacd/S.ccd"])
        self.put("psx/T.bin")
        self.put("psx/T.toc", 'CD_ROM\nTRACK MODE1\nDATAFILE "T.bin"\n')
        self.assertEqual(self.names(self.plan("psx/T.toc")), ["psx/T.bin", "psx/T.toc"])

    def test_missing_and_escaping_names_stay(self):
        out = self.tmp / "secret.bin"
        out.write_bytes(b"s")
        self.put("nes/Other.nes")
        self.put("psx/ok.bin")
        self.put("psx/E.cue", 'FILE "ok.bin" BINARY\nFILE "gone.bin" BINARY\nFILE "../nes/Other.nes" BINARY\n'
                 f'FILE "{out}" BINARY\nFILE "..\\\\..\\\\secret.bin" BINARY\nFILE "/etc/passwd" BINARY\n')
        p = self.plan("psx/E.cue")
        self.assertEqual(self.names(p), ["psx/ok.bin", "psx/E.cue"])
        self.assertEqual(len(p.left), 5)
        self.assertIn("gone.bin: not found", p.left)

    def test_a_list_that_names_itself_a_folder_or_is_huge(self):
        self.put("psx/L.m3u", "L.m3u\n")
        self.assertEqual(self.names(self.plan("psx/L.m3u")), ["psx/L.m3u"])
        self.put("psx/sub/x.chd")
        self.put("psx/F.m3u", "sub\n")
        self.assertIn("sub: not an ordinary file", self.plan("psx/F.m3u").left[0])
        self.put("psx/Big.cue", b"x" * (rd.MAX_LIST + 2))
        self.refused("too big", lambda: self.plan("psx/Big.cue"))

    def test_shared_files_refuse(self):
        self.put("psx/S.bin")
        self.put("psx/One.cue", 'FILE "S.bin" BINARY')
        two = self.put("psx/Two.cue", 'FILE "s.BIN" BINARY')
        self.refused("also used by Two.cue", lambda: self.plan("psx/One.cue"))
        two.unlink()
        self.assertEqual(len(self.plan("psx/One.cue").files), 2)
        self.put("psx/Set.m3u", "One.cue\n")                       # a list no shelf may show
        self.refused("also used by Set.m3u", lambda: self.plan("psx/One.cue"))
        self.put("psx/X.iso")
        self.put("psx/X.cue", 'FILE "X.iso" BINARY')
        self.refused("is also used by X.cue", lambda: self.plan("psx/X.iso"))
        (self.roms / "psx" / "Set.m3u").unlink()
        self.refused("a game of its own", lambda: self.plan("psx/X.cue", [self.roms / "psx" / "X.iso"]))

    def test_outside_and_odd_places_refuse(self):
        (self.tmp / "x.nes").write_bytes(b"x")
        self.refused("isn't in your ROMs folder", lambda: rd.plan(self.tmp / "x.nes", [self.roms]))
        self.refused("isn't in your ROMs folder", lambda: rd.plan(self.roms / "nes" / ".." / ".." / "x.nes", [self.roms]))
        self.put("loose.nes")
        self.refused("isn't in a system's folder", lambda: self.plan("loose.nes"))
        (self.roms / "psx" / "dir.cue").mkdir()
        with self.assertRaises(rd.Refused):
            self.plan("psx/dir.cue")
        (self.roms / "psx" / "folder.chd").mkdir()                 # (a folder that isn't a list either)
        self.refused("isn't an ordinary file", lambda: self.plan("psx/folder.chd"))
        with self.assertRaises(rd.Refused):
            self.plan("nes/none.nes")

    def test_links_refuse(self):
        away = self.tmp / "away"
        away.mkdir()
        (away / "G.nes").write_bytes(b"x")
        if os.name == "nt":                                       # a junction needs no rights
            r = subprocess.run(["cmd", "/c", "mklink", "/J", str(self.roms / "gb"), str(away)], capture_output=True)
            self.assertEqual(r.returncode, 0, r.stderr)
        else:
            os.symlink(away, self.roms / "gb", target_is_directory=True)
        self.refused("a link leads to it", lambda: self.plan("gb/G.nes"))
        self.assertTrue((away / "G.nes").exists())
        try:
            os.symlink(away / "G.nes", self.roms / "nes" / "L.nes")
        except (OSError, NotImplementedError):
            return                                                # no right to make symlinks on this PC
        self.refused("link", lambda: self.plan("nes/L.nes"))

    def test_the_roms_folder_itself_may_be_a_link(self):
        self.put("nes/A.nes")
        link = self.tmp / "link"
        if os.name == "nt":
            subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(self.roms)], capture_output=True, check=True)
        else:
            os.symlink(self.roms, link, target_is_directory=True)
        p = rd.plan(link / "nes" / "A.nes", [link])
        e = rd.to_trash(p, "A")
        self.assertFalse((self.roms / "nes" / "A.nes").exists())
        rd.put_back(e)
        self.assertTrue((self.roms / "nes" / "A.nes").exists())

    def test_the_closest_root_counts(self):
        card = self.roms / "psx"
        (card / "nes").mkdir()
        (card / "nes" / "A.nes").write_bytes(b"x")
        self.assertEqual(rd.plan(card / "nes" / "A.nes", [self.roms, card]).root, str(card))

    def test_offered(self):
        def game(sid, name="A.nes", **kw):
            return SimpleNamespace(system=SimpleNamespace(id=sid), path=Path(name), **kw)
        self.assertTrue(rd.offered(game("nes")))
        self.assertTrue(rd.offered(game("pico8", "A.p8.png")))
        for g in (game("ports", "A.sh"), game("steam"), game("epic"), game("minecraft"), game("moonlight"), game("user-u1"),
                  game("mame", "a.zip"), game("ps2", "A.lnk"), game("nes", uri="steam://1"), game("nes", "A.sh"),
                  SimpleNamespace(system=None, path=None)):
            self.assertFalse(rd.offered(g), g)
        from cartshelf import record
        shaped = record.replace(BY_ID["ports"], media="snes")
        self.assertFalse(rd.offered(SimpleNamespace(system=shaped, path=Path("A.sh"))))

    def test_busy(self):
        def app(**kw):
            return SimpleNamespace(**{"kiosk": SimpleNamespace(locked=False), "game_running": False, "pending": None, "loading": None,
                                      "scanning": None, "_quiet": None, "cfg": SimpleNamespace(demo=False, dry_run=False), **kw})
        self.assertEqual(rd.busy(app()), "")
        for kw in ({"kiosk": SimpleNamespace(locked=True)}, {"game_running": True}, {"pending": (1, 2)}, {"loading": {"game": 1}},
                   {"scanning": object()}, {"_quiet": object()}, {"android_game": ("k", 1)},
                   {"cfg": SimpleNamespace(demo=True, dry_run=False)}, {"cfg": SimpleNamespace(demo=False, dry_run=True)}):
            self.assertTrue(rd.busy(app(**kw)), kw)


class TrashTests(Base):
    def moved(self, name="Echo"):
        self.disc(name)
        before = self.tree()
        e = rd.to_trash(self.plan(f"psx/{name}.cue"), name, "psx", f"psx:{name}.cue", now=1_700_000_000)
        return e, before

    def test_there_and_back_byte_for_byte(self):
        self.put("nes/Keep.nes", b"keep")
        e, before = self.moved()
        self.assertEqual(self.tree(), {"nes/Keep.nes": b"keep"})
        (got,) = rd.entries([self.roms])
        self.assertEqual((got.title, got.system, got.key, got.state, got.problem, len(got.items)),
                         ("Echo", "psx", "psx:Echo.cue", "trash", "", 4))
        self.assertEqual(got.size, sum(len(v) for k, v in before.items() if "Echo" in k))
        self.assertEqual(sorted(p.name for p in Path(got.folder, "files").iterdir()), [f"{i:04}.trashed" for i in range(1, 5)])
        self.assertTrue((self.roms / rd.TRASH / ".nomedia").is_file())
        self.assertEqual(len(rd.put_back(got)), 4)
        self.assertEqual(self.tree(), before)
        self.assertEqual(rd.entries([self.roms]), [])
        self.assertEqual([p.name for p in (self.roms / rd.TRASH).iterdir()], [".nomedia"])

    def test_cartshelfs_scan_never_sees_the_trash(self):
        from cartshelf import library
        self.put("nes/A.nes")
        rd.to_trash(self.plan("nes/A.nes"), "A")
        self.put("nes/B.nes")
        games = library.scan(self.roms, self.tmp / "labels")
        self.assertEqual([g.title for v in games.values() for g in v], ["B"])

    def test_changed_since_the_page_opened(self):
        _, tracks = self.disc()
        p = self.plan("psx/Echo.cue")
        tracks[1].write_bytes(b"something longer than before")
        self.refused("changed in the meantime", lambda: rd.to_trash(p, "Echo"))
        self.assertEqual(rd.entries([self.roms]), [])

    def test_another_disk_refuses_and_nothing_is_copied(self):
        self.disc()
        p = self.plan("psx/Echo.cue")
        with mock.patch.object(rd, "_device", side_effect=lambda f: 2 if f.endswith("2).bin") else 1):
            self.refused("another disk", lambda: rd.to_trash(p, "Echo"))
        with mock.patch.object(rd.os, "rename", side_effect=OSError(18, "Invalid cross-device link")):
            self.refused("nothing was changed", lambda: rd.to_trash(p, "Echo"))
        self.assertEqual(rd.entries([self.roms]), [])

    def test_a_disk_error_half_way_undoes_everything(self):
        self.disc()
        p = self.plan("psx/Echo.cue")
        for bad in (1, 2, 3, 4):
            n, real = [0], rd.os.rename

            def rename(a, b):
                if rd.TRASH in str(b) and rd.TRASH not in str(a):
                    n[0] += 1
                    if n[0] == bad:
                        raise OSError(5, "Input/output error")
                return real(a, b)
            with mock.patch.object(rd.os, "rename", rename):
                self.refused("nothing was changed", lambda: rd.to_trash(p, "Echo"))
            self.assertEqual(rd.entries([self.roms]), [], bad)

    def test_a_read_only_place_refuses(self):
        self.put("nes/A.nes")
        p = self.plan("nes/A.nes")
        with mock.patch.object(rd.os, "mkdir", side_effect=PermissionError(13, "Permission denied")):
            self.refused("nothing was changed", lambda: rd.to_trash(p, "A"))

    def test_an_unwritable_record_refuses_before_anything_moves(self):
        self.disc()
        p = self.plan("psx/Echo.cue")
        with mock.patch.object(rd.os, "fsync", side_effect=OSError(28, "No space left on device")), \
                mock.patch.object(rd.os, "rename", side_effect=AssertionError("moved")):
            self.refused("nothing was changed", lambda: rd.to_trash(p, "Echo"))
        self.assertEqual(rd.recover([self.roms]), 0)
        self.assertEqual(len(self.tree()), 4)

    def crash(self, at, where="to_trash", entry=None, name="Echo"):
        """Power cut after `at` renames: the next one, and everything after it, never happens."""
        class Cut(BaseException):
            pass
        n, real = [0], rd.os.rename

        def rename(a, b):
            n[0] += 1
            if n[0] > at:
                raise Cut()
            return real(a, b)
        with mock.patch.object(rd.os, "rename", rename), self.assertRaises(Cut):
            if where == "to_trash":
                rd.to_trash(self.plan(f"psx/{name}.cue"), name)
            else:
                rd.put_back(entry)

    def test_power_cut_while_moving(self):
        for at in range(4):
            self.disc()
            before = self.tree()
            self.crash(at)
            self.assertEqual(len(self.tree()), 4 - at)
            self.assertEqual(rd.recover([self.roms]), 1, at)
            self.assertEqual(self.tree(), before, at)
            self.assertEqual(rd.entries([self.roms]), [], at)
        self.assertEqual(rd.recover([self.roms]), 0)

    def test_power_cut_after_the_last_file_before_the_record(self):
        self.disc()
        before = self.tree()
        real, n = rd._write, [0]

        def write(e):
            n[0] += 1
            if n[0] == 2:
                raise KeyboardInterrupt
            return real(e)
        with mock.patch.object(rd, "_write", write), self.assertRaises(KeyboardInterrupt):
            rd.to_trash(self.plan("psx/Echo.cue"), "Echo")
        self.assertEqual(rd.recover([self.roms]), 1)
        self.assertEqual(self.tree(), before)

    def test_power_cut_while_putting_back(self):
        for at in range(4):
            e, before = self.moved()
            self.crash(at, "put_back", e)
            self.assertEqual(rd.recover([self.roms]), 1, at)
            (e,) = rd.entries([self.roms])
            self.assertEqual((e.state, e.problem), ("trash", ""), at)
            self.assertEqual(self.tree(), {}, at)
            rd.put_back(e)
            self.assertEqual(self.tree(), before, at)
            for f in (self.roms / "psx").iterdir():
                f.unlink()

    def test_recover_never_moves_over_a_new_file(self):
        self.disc()
        self.crash(2)
        new = self.put("psx/Echo (Track 1).bin", b"NEW")
        rd.recover([self.roms])
        self.assertEqual(new.read_bytes(), b"NEW")
        (e,) = rd.entries([self.roms])
        self.assertEqual((e.problem, e.state), ("partly", "trash"))
        self.assertEqual(self.tree()["psx/Echo (Track 2).bin"], b"Echo2Echo2")        # the rest is back on the shelf
        self.assertEqual(rd.recover([self.roms]), 0)                                   # and it isn't tried again
        self.refused("missing from the trash", lambda: rd.put_back(e))
        self.assertEqual(Path(e.folder, "files", "0001.trashed").read_bytes(), b"Echo1")     # ours is still there

    def test_put_back_never_overwrites(self):
        e, _ = self.moved()
        self.put("psx/Echo (Track 3).bin", b"mine")
        self.refused("already a file called Echo (Track 3).bin", lambda: rd.put_back(e))
        self.assertEqual(rd.entries([self.roms])[0].problem, "")
        (self.roms / "psx" / "Echo (Track 3).bin").unlink()
        self.put("psx/ECHO.CUE", b"case")
        self.refused("already a file called Echo.cue", lambda: rd.put_back(e))        # (one name on the SP's card)

    def test_put_back_names_that_differ_only_in_case(self):
        """On a disk that tells them apart (Linux): the SP's and Windows' don't, so it refuses everywhere."""
        e, _ = self.moved()
        self.put("psx/ECHO.CUE", b"case")
        real = os.path.lexists

        def exact(p):
            p = os.fspath(p)
            return real(p) and (os.path.basename(p) in os.listdir(os.path.dirname(p)) if os.path.dirname(p) else True)
        with mock.patch.object(rd.os.path, "lexists", exact):
            self.refused("already a file called Echo.cue", lambda: rd.put_back(e))

    def test_a_rename_never_replaces_even_if_the_check_was_passed(self):
        a, b = self.put("nes/a"), self.put("nes/b", b"b")
        with self.assertRaises(FileExistsError):
            rd._rename(str(a), str(b))
        self.assertEqual(b.read_bytes(), b"b")

    def test_put_back_folders(self):
        self.put("psx/sub/deep/G.chd", b"g")
        e = rd.to_trash(self.plan("psx/sub/deep/G.chd"), "G")
        (self.roms / "psx" / "sub" / "deep").rmdir()
        (self.roms / "psx" / "sub").rmdir()
        rd.put_back(e)
        self.assertEqual((self.roms / "psx" / "sub" / "deep" / "G.chd").read_bytes(), b"g")
        self.put("gone/G.chd")
        e = rd.to_trash(self.plan("gone/G.chd"), "G")
        (self.roms / "gone").rmdir()
        self.refused("The folder gone is gone", lambda: rd.put_back(e))
        (self.roms / "gone").write_bytes(b"now a file")
        self.refused("isn't an ordinary folder", lambda: rd.put_back(e))

    def test_a_disk_error_while_putting_back_undoes(self):
        e, before = self.moved()
        n, real = [0], rd.os.rename

        def rename(a, b):
            if rd.TRASH in str(a) and rd.TRASH not in str(b):
                n[0] += 1
                if n[0] == 3:
                    raise OSError(5, "Input/output error")
            return real(a, b)
        with mock.patch.object(rd.os, "rename", rename):
            self.refused("nothing was changed", lambda: rd.put_back(e))
        rd.put_back(rd.entries([self.roms])[0])
        self.assertEqual(self.tree(), before)

    def test_a_tampered_record_can_do_nothing(self):
        e, _ = self.moved()
        path = Path(e.folder, "manifest.json")
        good = json.loads(path.read_text())
        for src in ("../x.bin", "psx/../../x.bin", "/etc/x", "C:/x.bin", "x.bin", f"{rd.TRASH}/a/b", "psx//x", "psx\\..\\x"):
            bad = json.loads(json.dumps(good))
            bad["items"][0]["from"] = src
            path.write_text(json.dumps(bad))
            (got,) = rd.entries([self.roms])
            self.assertEqual(got.problem, "unknown", src)
            self.refused("can't tell", lambda: rd.put_back(got))
        for dst in ("../manifest.json", "files/../../x", "files/1.trashed", "manifest.json"):
            bad = json.loads(json.dumps(good))
            bad["items"][0]["to"] = dst
            path.write_text(json.dumps(bad))
            self.assertEqual(rd.entries([self.roms])[0].problem, "unknown", dst)
        for text in ("", "{", "[]", "null", '{"items": []}'):
            path.write_text(text)
            self.assertEqual(rd.entries([self.roms])[0].problem, "unknown", text)
        self.assertEqual(rd.recover([self.roms]), 0)
        n, freed, left = rd.empty([self.roms])
        self.assertEqual((n, freed, len(left)), (0, 0, 1))                          # unknown ones are never emptied
        self.assertEqual(len(list(Path(e.folder, "files").iterdir())), 4)
        path.write_text(json.dumps(good))
        rd.put_back(rd.entries([self.roms])[0])

    def test_names_never_clash(self):
        ids = set()
        for i in range(3):
            self.put("nes/A.nes", b"x" * (i + 1))
            ids.add(rd.to_trash(self.plan("nes/A.nes"), "A", now=1_700_000_000).id)
        self.assertEqual(len(ids), 3)
        self.assertEqual(sorted(e.size for e in rd.entries([self.roms])), [1, 2, 3])

    def test_delete_for_good(self):
        self.put("nes/Keep.nes")
        e, _ = self.moved()
        self.moved("Other")
        self.assertEqual(rd.delete_entry(e), e.size)
        self.assertEqual([x.title for x in rd.entries([self.roms])], ["Other"])
        n, freed, left = rd.empty([self.roms])
        self.assertEqual((n, left), (1, []))
        self.assertGreater(freed, 0)
        self.assertEqual(list(self.tree()), ["nes/Keep.nes"])
        self.assertEqual(rd.empty([self.roms]), (0, 0, []))

    def test_deleting_leaves_what_cartshelf_didnt_put_there(self):
        e, _ = self.moved()
        (Path(e.folder, "files") / "extra").mkdir()
        self.refused("didn't put there", lambda: rd.delete_entry(e))
        self.assertEqual(len(list(Path(e.folder, "files").iterdir())), 5)
        n, freed, left = rd.empty([self.roms])
        self.assertEqual((n, len(left)), (0, 1))

    def test_deleting_never_follows_a_link(self):
        e, _ = self.moved()
        away = self.tmp / "away"
        away.mkdir()
        (away / "precious").write_bytes(b"p")
        files = Path(e.folder, "files")
        for f in files.iterdir():
            f.unlink()
        files.rmdir()
        if os.name == "nt":
            subprocess.run(["cmd", "/c", "mklink", "/J", str(files), str(away)], capture_output=True, check=True)
        else:
            os.symlink(away, files, target_is_directory=True)
        with self.assertRaises(rd.Refused):
            rd.delete_entry(e)
        self.assertEqual((away / "precious").read_bytes(), b"p")

    def test_a_trash_folder_that_is_a_link_is_refused(self):
        away = self.tmp / "away"
        away.mkdir()
        if os.name == "nt":
            subprocess.run(["cmd", "/c", "mklink", "/J", str(self.roms / rd.TRASH), str(away)], capture_output=True, check=True)
        else:
            os.symlink(away, self.roms / rd.TRASH, target_is_directory=True)
        self.put("nes/A.nes")
        p = self.plan("nes/A.nes")
        self.refused("isn't an ordinary folder", lambda: rd.to_trash(p, "A"))
        self.assertEqual(list(away.iterdir()), [])
        self.assertEqual(rd.entries([self.roms]), [])

    def test_a_locked_file_while_deleting(self):
        e, _ = self.moved()
        real = rd.os.unlink

        def unlink(p, *a, **k):
            if str(p).endswith("0003.trashed"):
                raise PermissionError(13, "Permission denied")
            return real(p, *a, **k)
        with mock.patch.object(rd.os, "unlink", unlink), self.assertRaises(rd.Refused) as got:
            rd.delete_entry(e)
        self.assertIn("the rest is still in the trash", str(got.exception))
        (e,) = rd.entries([self.roms])
        self.assertEqual(e.problem, "partly")
        rd.delete_entry(e)
        self.assertEqual(rd.entries([self.roms]), [])

    def test_a_delete_stopped_before_its_first_file_is_a_normal_entry_again(self):
        e, before = self.moved()
        with mock.patch.object(rd.os, "unlink", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            rd.delete_entry(e)
        rd.recover([self.roms])
        rd.put_back(rd.entries([self.roms])[0])
        self.assertEqual(self.tree(), before)

    def test_several_roots_newest_first(self):
        card = self.tmp / "card"
        (card / "nes").mkdir(parents=True)
        (card / "nes" / "C.nes").write_bytes(b"c")
        self.put("nes/A.nes")
        rd.to_trash(self.plan("nes/A.nes"), "A", now=1000)
        rd.to_trash(rd.plan(card / "nes" / "C.nes", [self.roms, card]), "C", now=2000)
        self.assertEqual([e.title for e in rd.entries([self.roms, card])], ["C", "A"])
        self.assertTrue((card / rd.TRASH).is_dir())
        self.assertEqual(rd.entries([self.tmp / "nothing"]), [])


class RecycleTests(Base):
    class Api:
        def __init__(self, fixed=True, limit=(True, None), keep=(), ok=True):
            self.fixed, self.limit, self.keep, self.ok, self.asked = fixed, limit, keep, ok, []

        def fixed_drive(self, path):
            return self.fixed

        def bin_limit(self, path):
            return self.limit

        def delete(self, paths):
            self.asked.append(list(paths))
            for p in paths:
                if os.path.basename(p) not in self.keep and self.ok is not None:
                    Path(p).unlink()
            return bool(self.ok)

    def test_only_to_the_bin_never_for_good(self):
        self.disc()
        p = self.plan("psx/Echo.cue")
        for api, words in ((self.Api(fixed=False), "no Recycle Bin for this drive"), (self.Api(limit=(False, None)), "off or too small"),
                           (self.Api(limit=(True, 3)), "off or too small")):
            self.refused(words, lambda: rd.recycle(p, api))
            self.assertEqual(api.asked, [])                       # Windows wasn't even asked
        self.refused("didn't move the files", lambda: rd.recycle(p, self.Api(ok=None)))
        api = self.Api(limit=(True, 10 ** 9))
        rd.recycle(p, api)
        self.assertEqual(len(api.asked[0]), 4)
        self.assertEqual(self.tree(), {})
        self.assertFalse((self.roms / rd.TRASH).exists())         # the PC never makes CartShelf's trash

    def test_a_part_is_said(self):
        self.disc()
        with self.assertRaises(rd.Refused) as got:
            rd.recycle(self.plan("psx/Echo.cue"), self.Api(keep=("Echo.cue",), ok=False))
        self.assertIn("1 of 4 files are still there", str(got.exception))

    def test_changed_files_refuse(self):
        _, tracks = self.disc()
        p = self.plan("psx/Echo.cue")
        tracks[0].write_bytes(b"other contents")
        api = self.Api()
        self.refused("changed in the meantime", lambda: rd.recycle(p, api))
        self.assertEqual(api.asked, [])

    @unittest.skipIf(sys.platform == "win32", "Windows has one")
    def test_not_on_other_systems(self):
        self.put("nes/A.nes")
        self.refused("Only Windows", lambda: rd.recycle(self.plan("nes/A.nes")))

    @unittest.skipUnless(sys.platform == "win32", "Windows only")
    def test_windows_answers_without_deleting_anything(self):
        w = rd._Windows()
        self.assertIn(w.fixed_drive(str(self.tmp)), (True, False))
        self.assertFalse(w.fixed_drive("\\\\server\\share\\x"))
        on, limit = w.bin_limit(str(self.tmp))
        self.assertIn(bool(on), (True, False))
        import inspect
        source = inspect.getsource(rd._Windows.delete)
        self.assertIn("0x40 | 0x10 | 0x4000", source)             # undo + ask before anything permanent; not silent


if __name__ == "__main__":
    unittest.main()
