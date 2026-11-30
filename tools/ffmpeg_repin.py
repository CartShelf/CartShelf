"""Move CartShelf's FFmpeg pin (cartshelf/ffmpeg_get.py, the PIN block) to a newer dated FFmpeg-Builds release.

    python tools/ffmpeg_repin.py --tag autobuild-2026-11-30-12-40 --series 9.1   shows the new pin (reads GitHub:
                                                                            the release's list and its checksums.sha256)
    python tools/ffmpeg_repin.py --tag ... --write                         writes it into cartshelf/ffmpeg_get.py
    python tools/ffmpeg_repin.py --tag ... --release-json r.json --checksums checksums.sha256 [--write]
                                                                            the same from files (no network)

Only ever: a dated autobuild-YYYY-MM-DD-HH-MM release (never "latest": its files change every day, a hash on them would
break), exactly one win64 LGPL *shared* zip of the chosen release line in it (--series, e.g. 9.1: since 2026-11 every
release carries two lines, 8.1 and 9.x; without --series a release must have only one; never a GPL build), its size from the release and its sha256 from
FFmpeg-Builds' own checksums.sha256 (64 hex digits, the line for that exact file). Anything else stops with a sentence
and nothing is written. Downloads nothing big: the ~80 MB zip itself is only fetched by CartShelf on a user's Yes (and a
real test download only with the owner's OK).
After --write: run tests/test_ffmpeg_get.py + test_compile_all, tell the public-repo session (docs/FFMPEG.md names the
version), and do the real download test once the owner says yes.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODULE = ROOT / "cartshelf" / "ffmpeg_get.py"
REPO = "FFmpeg-Builds/FFmpeg-Builds"
API = f"https://api.github.com/repos/{REPO}/releases/tags/{{tag}}"
DOWNLOAD = f"https://github.com/{REPO}/releases/download/{{tag}}/{{name}}"
START, END = "# -- PIN (tools/ffmpeg_repin.py rewrites these lines only) --\n", "# -- end of PIN --\n"
TAG = re.compile(r"^autobuild-(\d{4})-(\d\d)-(\d\d)-\d\d-\d\d$")
ZIP = re.compile(r"^ffmpeg-(n\d+(?:\.\d+)+-\d+-g([0-9a-f]{7,40}))-win64-lgpl-shared-(\d+(?:\.\d+)*)\.zip$")
SERIES = re.compile(r"^\d+\.\d+$")
MOST = 1 << 20                     # bytes of a release list / checksums file (both are a few kB)


class Bad(ValueError):
    pass


@dataclass(frozen=True)
class Pin:
    version: str
    built: str
    url: str
    size: int
    sha256: str
    commit: str


def pick(tag: str, release: dict, checksums: str, series: str | None = None) -> Pin:
    m = TAG.match(tag or "")
    if not m:
        raise Bad(f"{tag!r} isn't a dated FFmpeg-Builds release (autobuild-YYYY-MM-DD-HH-MM; never 'latest')")
    if series is not None and not SERIES.match(series):
        raise Bad(f"{series!r} isn't a release line (like 9.1)")
    if not isinstance(release, dict) or release.get("tag_name") != tag:
        raise Bad("the release list isn't this release's")
    assets = [a for a in release.get("assets") or [] if isinstance(a, dict) and ZIP.match(str(a.get("name", "")))
              and (series is None or ZIP.match(str(a["name"])).group(3) == series)]
    if len(assets) != 1:
        line = f" of line {series}" if series else ""
        hint = "" if series else " (choose one with --series)"
        raise Bad(f"expected exactly one win64 LGPL shared zip{line} in {tag}, found {len(assets)}{hint}")
    a = assets[0]
    name, size = a["name"], a.get("size")
    if not isinstance(size, int) or size < 10_000_000:
        raise Bad(f"{name}: no believable size in the release ({size!r})")
    lines = [ln.split() for ln in checksums.splitlines() if ln.strip()]
    sums = [p[0].lower() for p in lines if len(p) == 2 and p[1].lstrip("*") == name]
    if len(sums) != 1 or not re.fullmatch(r"[0-9a-f]{64}", sums[0]):
        raise Bad(f"{name}: no single sha256 line for it in checksums.sha256")
    zm = ZIP.match(name)
    return Pin(version=zm.group(1), built="-".join(m.groups()), url=DOWNLOAD.format(tag=tag, name=name), size=size,
               sha256=sums[0], commit=zm.group(2))


def render(pin: Pin) -> str:
    """The PIN block exactly as ffmpeg_get.py writes it."""
    head, tail = pin.url.rsplit("/", 1)
    return (START
            + f'VERSION = "{pin.version}"\n'
            + f'BUILT = "{pin.built}"\n'
            + f'URL = ("{head}/"\n       "{tail}")\n'
            + f"SIZE = {pin.size:_}\n"
            + f'SHA256 = "{pin.sha256}"   # FFmpeg-Builds\' own checksums.sha256\n'
            + f'SOURCE_CODE = "https://github.com/FFmpeg/FFmpeg/tree/{pin.commit}"\n'
            + END)


def rewrite(src: str, block: str) -> str:
    if src.count(START) != 1 or src.count(END) != 1 or src.index(START) > src.index(END):
        raise Bad("cartshelf/ffmpeg_get.py has no single PIN block")
    i, j = src.index(START), src.index(END) + len(END)
    return src[:i] + block + src[j:]


def _get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "CartShelf-repin", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = r.read(MOST + 1)
    if len(data) > MOST:
        raise Bad(f"{url}: a too big answer")
    return data


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--tag", required=True)
    ap.add_argument("--release-json", help="the release's JSON from a file instead of GitHub's API")
    ap.add_argument("--checksums", help="checksums.sha256 from a file instead of the release")
    ap.add_argument("--series", help="the FFmpeg release line, e.g. 9.1 (needed when a release carries several)")
    ap.add_argument("--write", action="store_true", help="write the new pin into cartshelf/ffmpeg_get.py")
    a = ap.parse_args(argv)
    try:
        release = json.loads(Path(a.release_json).read_text(encoding="utf-8") if a.release_json
                             else _get(API.format(tag=a.tag)).decode("utf-8"))
        sums = (Path(a.checksums).read_text(encoding="utf-8") if a.checksums
                else _get(DOWNLOAD.format(tag=a.tag, name="checksums.sha256")).decode("utf-8", "replace"))
        pin = pick(a.tag, release, sums, a.series)
        src = MODULE.read_text(encoding="utf-8")
        new = rewrite(src, render(pin))
    except (Bad, OSError, ValueError) as exc:
        print(f"NOT RE-PINNED: {exc}")
        return 1
    print(render(pin), end="")
    if new == src:
        print("(already this pin)")
    elif a.write:
        MODULE.write_text(new, encoding="utf-8", newline="\n")
        print(f"written to {MODULE.relative_to(ROOT)}. Next: tests, docs/FFMPEG.md (public repo), the real download test "
              "with the owner's yes.")
    else:
        print("(not written: add --write)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
