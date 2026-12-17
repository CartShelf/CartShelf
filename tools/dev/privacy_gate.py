"""Privacy gate: nothing personal in the committed files or in a built zip / folder. Run before ANY publish.

    python tools/dev/privacy_gate.py [--rev HEAD] [--build PATH ...] [-v]

Checks every byte of every file (text AND binary: PNGs, exes, DLLs, nested zips), case-insensitively,
in ASCII/UTF-8 and in UTF-16 (Windows resources):
  - the words in tools/dev/private_words.txt (gitignored; REQUIRED: a missing or empty list is a FAIL)
  - this PC's own user folder (X:/Users/<USERNAME>, either slash)
  - LAN IPs (10.x, 192.168.x, 172.16-31.x) other than the reviewed examples in tools/dev/example_ips.txt, and
    e-mail addresses other than GitHub noreply / example.com (Windows 'Func@x.dll' imports aren't addresses)
--rev (default HEAD): every file committed at that revision, plus its author and committer; any path in
tools/dev/public_exclude.txt (handheld / Android, not public) is a FAIL.
--build PATH: a built zip (members and zips inside it are opened) or a folder (every file); the zlib
streams inside .exe / .pyz files (PyInstaller's packed modules: our own code) are unpacked and checked too.
In committed files every hit is a FAIL. In builds, private words and the user folder are FAILs;
LAN IPs and e-mail addresses are listed as REVIEW (third-party DLLs carry their own addresses): read
them and confirm each is not yours. Never prints the private words themselves.
Reviewed hits (builds only): tools/dev/reviewed_hits.txt lists third-party files where a private word was found by
coincidence and a person checked it (e.g. inside a book title in CPython's own random.py). An entry pins the
file's SHA-256, the word's NUMBER in the word list (never the word) and every place it was found; it passes only when
all three are exactly so. A changed file, one more place, another word or a reordered word list: FAIL again. A hit in a
committed file is never excused. `--explain` prints, for each private-word hit in a build, the entry a person would add
after checking it (the reason is theirs to write).
Exit 0 = PASS (REVIEW lines may follow), 1 = FAIL, 2 = bad usage.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import os
import re
import subprocess
import sys
import zipfile
import zlib
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
WORDS_FILE = REPO / "tools" / "dev" / "private_words.txt"
# not addresses: GitHub noreply, example.com / .org, and Windows DLL imports such as 'Func@user32.dll' (Inno Setup)
NOREPLY = re.compile(rb"users\.noreply\.github\.com$|@example\.(com|org)$|\.(dll|exe|ocx)$", re.I)
# GitHub's own committer on merges made on its website: allowed as a commit identity only, and only exactly this address
# (in pieces, so this file never trips the gate itself)
GITHUB_IDENTITY = "<noreply" + "@github.com>"
LAN_IP = re.compile(rb"(?<![0-9.])(10\.\d{1,3}\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3}|"
                    rb"172\.(1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3})(?![0-9.])")
EMAIL = re.compile(rb"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
# Example LAN addresses allowed in UI hints and tests (committed, reviewed; push_check reads the same file).
EXAMPLE_IPS_FILE = REPO / "tools" / "dev" / "example_ips.txt"


PUBLIC_EXCLUDE_FILE = REPO / "tools" / "dev" / "public_exclude.txt"
REVIEWED_FILE = REPO / "tools" / "dev" / "reviewed_hits.txt"


def load_reviewed(path: Path | None = None) -> dict:
    """{sha256: {word number: frozenset of places}} from reviewed_hits.txt. A line:
    sha256 | word N | v0@1a2b, v1@3c4d | path (for people) | why it is not personal"""
    path = path or REVIEWED_FILE
    out: dict = {}
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return out
    for line in lines:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        parts = [x.strip() for x in line.split("|")]
        if len(parts) < 5 or not parts[4] or not re.fullmatch(r"[0-9a-f]{64}", parts[0])                 or not re.fullmatch(r"word \d+", parts[1]):
            raise SystemExit(f"{path.name}: bad line (sha256 | word N | places | path | reason): {line[:80]}")
        places = frozenset(x.strip() for x in parts[2].split(",") if x.strip())
        out.setdefault(parts[0], {})[int(parts[1].split()[1])] = places
    return out


def word_places(data: bytes, word: str) -> frozenset:
    """Every place a word is found, as "v<view>@<hex offset>" (view 0 = the bytes, 1 / 2 = their UTF-16 text)."""
    found = set()
    b = word.encode()
    for vi, v in enumerate(views(data)):
        start = v.find(b)
        while start != -1:
            found.add(f"v{vi}@{start:x}")
            start = v.find(b, start + 1)
    return frozenset(found)


def load_public_exclude(path: Path | None = None) -> list[str]:
    """Paths that must never be public (committed list, shared with push_check): 'folder/' or exact files."""
    path = path or PUBLIC_EXCLUDE_FILE
    try:
        return [w.strip() for w in path.read_text(encoding="utf-8").splitlines()
                if w.strip() and not w.lstrip().startswith("#")]
    except OSError:
        return []


def load_example_ips(path: Path | None = None) -> set[bytes]:
    path = path or EXAMPLE_IPS_FILE
    try:
        return {w.strip().encode() for w in path.read_text(encoding="utf-8").splitlines()
                if w.strip() and not w.lstrip().startswith("#")}
    except OSError:
        return set()


def load_words(path: Path | None = None) -> list[str] | None:
    path = path or WORDS_FILE
    try:
        words = [w.strip().lower() for w in path.read_text(encoding="utf-8").splitlines()
                 if w.strip() and not w.lstrip().startswith("#")]
    except OSError:
        return None
    return words or None


def user_folder_rx(user: str | None) -> re.Pattern | None:
    if not user:
        return None
    return re.compile(rb"[a-z]:[/\\]+users[/\\]+" + re.escape(user.lower().encode()) + rb"(?![a-z0-9_.-])")


def views(data: bytes) -> list[bytes]:
    """The blob as lower-case bytes, plus its UTF-16LE text (odd and even alignment) when it has any."""
    out = [data.lower()]
    if b"\x00" in data:
        for start in (0, 1):
            chunk = data[start:]
            chunk = chunk[:len(chunk) - len(chunk) % 2]
            text = chunk.decode("utf-16-le", errors="replace")
            ascii_text = "".join(c if " " <= c <= "~" else "\n" for c in text)
            if len(ascii_text.strip()) > 4:
                out.append(ascii_text.lower().encode("ascii"))
    return out


def check_blob(name: str, data: bytes, words, user_rx, examples: set | None = None, reviewed: dict | None = None,
               notes: list | None = None) -> tuple[list[str], list[str]]:
    """(personal hits, network hits) for one file: kinds only, never the private words. LAN IPs listed in
    `examples` (tools/dev/example_ips.txt) are allowed. `reviewed` (builds only, load_reviewed): a private-word hit
    whose file hash, word number and places are all exactly as reviewed is not a hit; it goes to `notes`."""
    personal, network = [], []
    examples = examples or set()
    for v in views(data):
        if words and any(w.encode() in v for w in words):
            pinned = (reviewed or {}).get(hashlib.sha256(data).hexdigest()) if reviewed else None
            left = [i for i, w in enumerate(words) if word_places(data, w) and
                    not (pinned and pinned.get(i) == word_places(data, w))]
            if left:
                personal.append(f"{name}: private word (from {WORDS_FILE.name})")
            elif notes is not None:
                notes.append(f"{name}: private word, reviewed (tools/dev/{REVIEWED_FILE.name})")
        if user_rx is not None and user_rx.search(v):
            personal.append(f"{name}: this PC's user folder")
        for m in LAN_IP.finditer(v):
            if m.group() not in examples:
                network.append(f"{name}: LAN IP {m.group().decode()}")
        for m in EMAIL.finditer(v):
            if not NOREPLY.search(m.group()):
                network.append(f"{name}: e-mail {m.group().decode(errors='replace')}")
    return sorted(set(personal)), sorted(set(network))


def committed(rev: str):
    """(path, bytes) for every file at rev, read with one git cat-file --batch."""
    names = subprocess.run(["git", "-C", str(REPO), "ls-tree", "-r", "-z", "--name-only", rev],
                           capture_output=True, check=True).stdout.split(b"\0")
    names = [n for n in names if n]
    req = b"".join(rev.encode() + b":" + n + b"\n" for n in names)
    raw = subprocess.run(["git", "-C", str(REPO), "cat-file", "--batch"], input=req,
                         capture_output=True, check=True).stdout
    pos = 0
    for n in names:
        header_end = raw.index(b"\n", pos)
        size = int(raw[pos:header_end].split()[2])
        yield n.decode("utf-8", errors="replace"), raw[header_end + 1:header_end + 1 + size]
        pos = header_end + 1 + size + 1


def build_files(path: Path, depth: int = 0):
    """(name, bytes) for a zip's members (zips inside opened once more) or a folder's files."""
    if path.is_dir():
        for f in sorted(path.rglob("*")):
            if f.is_file():
                yield from _maybe_zip(str(f.relative_to(path)), f.read_bytes(), depth)
    else:
        yield from _maybe_zip(path.name, path.read_bytes(), depth)


ZLIB_HEADS = (b"\x78\x9c", b"\x78\xda", b"\x78\x01", b"\x78\x5e")


def zlib_streams(data: bytes, min_size: int = 16):
    """Every zlib stream inside a blob, decompressed: PyInstaller packs its modules (our own code,
    README text, generated modules) this way inside the .exe and its PYZ archive."""
    for head in ZLIB_HEADS:
        start = data.find(head)
        while start != -1:
            try:
                d = zlib.decompressobj()
                out = d.decompress(data[start:start + 64_000_000])
                if d.eof and len(out) >= min_size:
                    yield start, out
            except zlib.error:
                pass
            start = data.find(head, start + 1)


def _maybe_zip(name: str, data: bytes, depth: int):
    yield name, data
    if depth < 2 and (name.lower().endswith((".exe", ".pyz", ".pkg")) or data[:4] == b"PYZ\x00"):
        for offset, inner in zlib_streams(data):
            yield from _maybe_zip(f"{name}@{offset:x}", inner, depth + 1)
    if depth < 2 and data[:4] == b"PK\x03\x04":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                for info in z.infolist():
                    if not info.is_dir():
                        yield from _maybe_zip(f"{name}!{info.filename}", z.read(info), depth + 1)
        except zipfile.BadZipFile:
            pass


def check_identity(line: str, words, user_rx, examples) -> list:
    """Hits in one "Name <e-mail>" of a commit. GitHub's own address passes; the name beside it is still checked."""
    name = line.split("<")[0].strip()
    if line == f"{name} {GITHUB_IDENTITY}":
        line = name
    p, n = check_blob(f"commit identity {name}", line.encode(), words, user_rx, examples)
    return p + n


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--rev", default="HEAD", help="revision whose committed files are checked (default HEAD)")
    ap.add_argument("--no-rev", action="store_true", help="only check --build paths")
    ap.add_argument("--build", nargs="*", default=[], help="built zip(s) or folder(s) to check too")
    ap.add_argument("--explain", action="store_true",
                    help="for each private-word hit in a build, print the reviewed_hits.txt line to add once checked")
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args(argv)
    words = load_words()
    fails, review = [], []
    if words is None:
        fails.append(f"{WORDS_FILE.relative_to(REPO).as_posix()} missing or empty: the gate needs your private words")
    user_rx = user_folder_rx(os.environ.get("USERNAME") or os.environ.get("USER"))
    examples = load_example_ips()
    count = 0
    if not a.no_rev:
        try:
            who = subprocess.run(["git", "-C", str(REPO), "log", "--format=%an <%ae>%n%cn <%ce>", a.rev],
                                 capture_output=True, text=True, check=True).stdout
        except subprocess.CalledProcessError as exc:
            print(f"FAIL: git error: {exc.stderr.strip()}")
            return 2
        for line in sorted(set(who.splitlines())):
            fails += check_identity(line, words, user_rx, examples)
        not_public = load_public_exclude()
        for name, data in committed(a.rev):
            count += 1
            if any(name.startswith(r) if r.endswith("/") else name == r for r in not_public):
                fails.append(f"{name}: not public (tools/dev/public_exclude.txt)")
            p, n = check_blob(name, data, words, user_rx, examples)
            fails += p + n
    reviewed, notes, entries = load_reviewed(), [], []
    for b in a.build:
        path = Path(b)
        if not path.exists():
            fails.append(f"build not found: {b}")
            continue
        for name, data in build_files(path):
            count += 1
            p, n = check_blob(name, data, words, user_rx, examples, reviewed, notes)
            fails += p
            review += n
            if a.explain and p and words:
                sha = hashlib.sha256(data).hexdigest()
                for i, w in enumerate(words):
                    places = word_places(data, w)
                    if places:
                        entries.append(f"{sha} | word {i} | {', '.join(sorted(places))} | {name} | WHY (yours to write)")
    print(f"{'FAIL' if fails else 'PASS'}: privacy gate, {count} file(s)"
          + ("" if a.no_rev else f" at {a.rev}") + (f" + {len(a.build)} build(s)" if a.build else ""))
    for f in fails:
        print("  FAIL", f)
    for note in sorted(set(notes)):
        print("  REVIEWED", note)
    for e in entries:
        print("  ENTRY", e)
    groups: dict[str, list[str]] = {}
    for r in sorted(set(review)):                      # "<file>: <kind> <value>" -> one line per value
        where, _, what = r.rpartition(": ")
        groups.setdefault(what, []).append(where)
    if groups:
        print(f"  REVIEW {len(groups)} address(es) in the build(s): confirm none is yours or your network's")
    for what, wheres in sorted(groups.items()):
        print(f"  REVIEW {what}  ({len(wheres)} file(s), e.g. {wheres[0]})")
        if a.verbose:
            for w in wheres[1:]:
                print(f"         {w}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
