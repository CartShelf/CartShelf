"""tools/dev/privacy_gate.py: finds private words, user folders, LAN IPs and e-mails in text AND binary
files (case-insensitive, UTF-16 too), in committed files and in built zips. Planted values are built at
run time so this file never trips the gate itself."""
import io
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools" / "dev"))
import privacy_gate as gate  # noqa: E402

WORD = "zq" + "xsecretname"
IP = ".".join(["10", "9", "8", "7"])
MAIL = "someone" + "@" + "mail.test"
USER = "zq" + "user"


class PrivacyGateTests(unittest.TestCase):
    def hits(self, data, words=(WORD,), user=USER):
        return gate.check_blob("f", data, list(words), gate.user_folder_rx(user))

    def test_private_word_any_case_in_binary_and_utf16(self):
        self.assertTrue(self.hits(b"\x89PNG\x00\xff" + WORD.upper().encode() + b"\x00")[0])
        self.assertTrue(self.hits(b"MZ\x00\x00" + ("Hi " + WORD.title()).encode("utf-16-le"))[0])
        self.assertEqual(self.hits(b"nothing to see here")[0], [])

    def test_hit_lines_never_print_the_word(self):
        personal, _ = self.hits(WORD.encode())
        self.assertNotIn(WORD, " ".join(personal))

    def test_user_folder_either_slash_but_not_a_longer_name(self):
        self.assertTrue(self.hits(f"C:\\Users\\{USER}\\x".encode(), words=())[0])
        self.assertTrue(self.hits(f"d:/users/{USER.upper()}/x".encode(), words=())[0])
        self.assertEqual(self.hits(f"C:/Users/{USER}abc/x".encode(), words=())[0], [])

    def test_lan_ip_and_email_but_not_noreply_or_versions(self):
        _, net = self.hits(f"ip {IP} mail {MAIL}".encode(), words=())
        self.assertTrue(any("LAN IP" in n for n in net) and any("e-mail" in n for n in net))
        noreply = "1+x" + "@users.noreply.github.com"
        _, net = self.hits(f"{noreply} a@example.com v10.0.19041.1 110.1.2.3".encode(), words=())
        self.assertEqual(net, [])

    def test_githubs_own_commit_identity_passes_and_nothing_near_it(self):
        def identity(line):
            return gate.check_identity(line, [WORD], gate.user_folder_rx(USER), set())
        github = "noreply" + "@" + "github.com"
        self.assertEqual(identity(f"GitHub <{github}>"), [])
        self.assertTrue(identity(f"{WORD} <{github}>"))                  # the name is still checked
        for near in ("x" + github, "no" + github, github + ".test", github.replace("noreply", "someone"), MAIL):
            self.assertTrue(identity(f"GitHub <{near}>"), near)
        self.assertTrue(self.hits(github.encode())[1])                   # in a file it is still a hit

    def test_dll_imports_are_not_emails_and_listed_example_ips_pass(self):
        line = "external 'SystemParametersInfoW@user32.dll stdcall'; Func@kernel32.DLL"
        self.assertEqual(self.hits(line.encode(), words=())[1], [])
        example = ".".join(["192", "168", "1", "50"])
        _, net = gate.check_blob("f", f"hint {example} and {IP}".encode(), [], None, {example.encode()})
        self.assertEqual(net, [f"f: LAN IP {IP}"])                            # the listed one passes, others don't
        self.assertIn(b"192.168.1.50", gate.load_example_ips())              # the repo's reviewed list

    def test_build_zip_members_and_nested_zips_are_opened(self):
        inner = io.BytesIO()
        with zipfile.ZipFile(inner, "w") as z:
            z.writestr("deep.pyc", b"\x00" + WORD.encode())
        outer = io.BytesIO()
        with zipfile.ZipFile(outer, "w") as z:
            z.writestr("app/base_library.zip", inner.getvalue())
            z.writestr("app/ok.txt", b"fine")
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "b.zip"
            p.write_bytes(outer.getvalue())
            names = [n for n, data in gate.build_files(p) if WORD.encode() in data]
        self.assertIn("b.zip!app/base_library.zip!deep.pyc", names)

    def test_packed_modules_inside_an_exe_are_unpacked(self):
        import zlib
        pyz = b"PYZ\x00" + b"\x00" * 12 + zlib.compress(b"\xe3code " + WORD.encode() + b" more bytes here")
        exe = b"MZ\x90\x00" + b"\x00" * 64 + zlib.compress(pyz) + b"\x00trailer"
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d) / "RetroShelf"
            folder.mkdir()
            (folder / "RetroShelf.exe").write_bytes(exe)
            hits = [n for n, data in gate.build_files(folder)
                    if gate.check_blob(n, data, [WORD], None)[0]]
        self.assertTrue(any(n.count("@") == 2 for n in hits), hits)   # exe -> PYZ -> module

    def test_committed_files_and_missing_word_list_fail(self):
        with tempfile.TemporaryDirectory() as d:
            repo = Path(d)
            run = lambda *a: subprocess.run(["git", "-C", d, *a], check=True, capture_output=True)  # noqa: E731
            run("init", "-q")
            (repo / "a.bin").write_bytes(b"\x00\x01" + IP.encode())
            (repo / "b.txt").write_text("clean\n")
            (repo / "android").mkdir()
            (repo / "android" / "stage.py").write_text("x = 1\n")        # an excluded path: refused
            (repo / "project-notes").mkdir()
            (repo / "project-notes" / "a.md").write_text("clean\n")     # ... and the working notes, however clean
            (repo / "START-HERE.md").write_text("clean\n")
            run("add", "-A")
            run("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "t")
            old_repo, old_words = gate.REPO, gate.WORDS_FILE
            try:
                gate.REPO = repo
                gate.WORDS_FILE = repo / "words.txt"
                out = io.StringIO()
                sys.stdout, real = out, sys.stdout
                try:
                    code_missing = gate.main([])
                    gate.WORDS_FILE.write_text("# mine\n" + WORD + "\n")
                    code = gate.main([])
                finally:
                    sys.stdout = real
            finally:
                gate.REPO, gate.WORDS_FILE = old_repo, old_words
        text = out.getvalue()
        self.assertIn("android/", gate.load_public_exclude())               # the repo's committed list
        self.assertEqual(code_missing, 1)
        self.assertIn("missing or empty", text)
        self.assertEqual(code, 1)
        self.assertIn("a.bin: LAN IP", text)
        for name in ("android/stage.py", "project-notes/a.md", "START-HERE.md"):
            self.assertIn(f"{name}: not public", text)
        self.assertNotIn("b.txt", text)


class ReviewedHitTests(unittest.TestCase):
    """tools/dev/reviewed_hits.txt: a checked third-party hit in a BUILD passes only when file hash, word number and
    places are all exactly as reviewed."""

    def setUp(self):
        self.data = b"\x00third party\x00" + WORD.encode() + b"son & co\x00"
        self.sha = gate.hashlib.sha256(self.data).hexdigest()
        self.places = gate.word_places(self.data, WORD)
        self.words = ["other" + "zqword", WORD]                      # WORD is number 1

    def check(self, data, reviewed):
        notes = []
        personal, _ = gate.check_blob("f", data, self.words, None, None, reviewed, notes)
        return personal, notes

    def test_an_exact_entry_passes_and_says_so(self):
        personal, notes = self.check(self.data, {self.sha: {1: self.places}})
        self.assertEqual(personal, [])
        self.assertTrue(notes and "reviewed" in notes[0])

    def test_a_changed_file_another_place_or_another_number_fails_again(self):
        for data, reviewed in ((self.data + b"x", {self.sha: {1: self.places}}),                          # the file changed
                               (self.data + WORD.encode(), {self.sha: {1: self.places}}),                 # one more place
                               (self.data, {self.sha: {0: self.places}}),                                 # another word number
                               (self.data, {self.sha: {1: frozenset({"v0@0"})}})):                        # other places
            self.assertTrue(self.check(data, reviewed)[0], reviewed)

    def test_entry_lines_hold_no_word_and_need_a_reason(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "reviewed_hits.txt"
            places = ", ".join(sorted(self.places))
            f.write_text(f"# note\n{self.sha} | word 1 | {places} | some/file.bin | third-party, checked\n", encoding="utf-8")
            self.assertEqual(gate.load_reviewed(f), {self.sha: {1: self.places}})
            f.write_text(f"{self.sha} | word 1 | {places} | some/file.bin |\n", encoding="utf-8")
            with self.assertRaises(SystemExit):
                gate.load_reviewed(f)
        self.assertIsInstance(gate.load_reviewed(), dict)                    # the repo's own list reads cleanly

    def test_a_committed_file_is_never_excused_and_explain_never_prints_the_word(self):
        with tempfile.TemporaryDirectory() as d:
            repo = Path(d)
            run = lambda *a: subprocess.run(["git", "-C", d, *a], check=True, capture_output=True)  # noqa: E731
            run("init", "-q")
            (repo / "lib.bin").write_bytes(self.data)
            run("add", "-A")
            run("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "t")
            build = repo / "build"
            build.mkdir()
            (build / "lib.bin").write_bytes(self.data)
            old = gate.REPO, gate.WORDS_FILE, gate.REVIEWED_FILE
            try:
                gate.REPO, gate.WORDS_FILE, gate.REVIEWED_FILE = repo, repo / "w.txt", repo / "r.txt"
                gate.WORDS_FILE.write_text("\n".join(self.words) + "\n")
                gate.REVIEWED_FILE.write_text(f"{self.sha} | word 1 | {', '.join(sorted(self.places))} | lib.bin | checked\n")
                out = io.StringIO()
                sys.stdout, real = out, sys.stdout
                try:
                    code_rev = gate.main([])                                          # committed: still a FAIL
                    code_build = gate.main(["--no-rev", "--build", str(build)])       # built: reviewed, PASS
                    gate.REVIEWED_FILE.write_text("")
                    code_explain = gate.main(["--no-rev", "--build", str(build), "--explain"])
                finally:
                    sys.stdout = real
            finally:
                gate.REPO, gate.WORDS_FILE, gate.REVIEWED_FILE = old
        text = out.getvalue()
        self.assertEqual((code_rev, code_build, code_explain), (1, 0, 1))
        self.assertIn(f"ENTRY {self.sha} | word 1 |", text)
        self.assertNotIn(WORD, text)


if __name__ == "__main__":
    unittest.main()
