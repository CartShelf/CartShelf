"""The GitHub release notes are the one list of what changed (owner, 2026-12-15: "just use GitHub releases ... refer to releases when
looking for the important notable changes for what's new"). Every CartShelf release page carries this part, most important first:

    ## Notable changes
    - **File sharing**: Copy games from your PC over Wi-Fi. *Controls & Wi-Fi > File sharing*
    - **In-game menu**: Change settings or quit without leaving the game. *Press MENU in a game*

    ### Smaller changes
    - **Updates ask first**: Press A on "Download update" to get it. *System > System Information*

A headline of about 3 words, one short sentence, and (in *italics*) where to find it. The handheld's "See what's new" slides
(cartshelf/whats_new.py) are made from these lists: at build time, so the handheld needs no network.

    python tools/release_notes.py sync [--draft VERSION FILE.md]
        reads every release of the public repo (REPO) and writes cartshelf/whats_new.json; --draft adds the version being released
        from its notes file (it isn't on GitHub yet). Run before tools/make_port.py.
    python tools/release_notes.py show VERSION
        the slides that version's notes make, and any line too long for the handheld
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "cartshelf" / "whats_new.json"
REPO = "CartShelf/CartShelf"                 # the public repo (self_update.REPO)
API = f"https://api.github.com/repos/{REPO}/releases?per_page=100"
TIMEOUT = 20
HANDHELD_TAG = re.compile(r"^v\d+(\.\d+)+$")     # v0.9.9, never windows-v0.9.9 (its own page, the same version number)
NOTABLE, SMALLER = 1, 3                       # whats_new.Slide.rank
BULLET = re.compile(r"^\s*[-*]\s+\*\*(?P<head>.+?)\*\*\s*[:\-–]\s*(?P<line>.+?)(?:\s+[*_](?P<where>[^*_]+)[*_])?\s*$")
ICONS = (("press menu", "controllers"), ("controls & wi-fi", "network"), ("wi-fi", "network"), ("this game", "game"), ("games & library", "game"),
         ("look", "colour"), ("display", "display"), ("accounts", "achievements"), ("system", "info"))
ABOUT = ("Made by tools/release_notes.py sync from the GitHub releases' 'Notable changes' lists: edit the release notes, not this "
         "file. Newest version first; inside a version, most important first. rank 1 = notable, 3 = smaller (shown only after a "
         "one-version update).")


def icon(where: str) -> str:
    w = where.lower()
    return next((name for start, name in ICONS if w.startswith(start)), "")


def parse(body: str) -> list:
    """A release page's "Notable changes" (and its "Smaller changes") as whats_new.json entries, in their order. [] when it has none."""
    out, rank, inside = [], None, False
    for raw in (body or "").splitlines():
        line = raw.strip()
        if line.startswith("#"):
            title = line.lstrip("#").strip().lower()
            if title.startswith("notable changes"):
                inside, rank = True, NOTABLE
            elif inside and title.startswith("smaller changes"):
                rank = SMALLER
            elif inside and line.startswith("## "):
                inside = False                       # the next part of the page
            continue
        m = BULLET.match(line) if inside else None
        if m:
            where = (m.group("where") or "").strip()
            out.append({"icon": icon(where), "head": m.group("head").strip(), "line": m.group("line").strip(), "where": where,
                        "rank": rank})
    return out


def _version(tag: str) -> str:
    m = re.search(r"\d+(?:\.\d+){1,3}", tag or "")
    return m.group(0) if m else ""


def _key(v: str) -> tuple:
    return tuple(int(n) for n in v.split("."))


def fetch(opener=urllib.request.urlopen) -> dict:
    """{version: body} of every published handheld release (drafts, pre-releases and the windows-v... ones left out)."""
    req = urllib.request.Request(API, headers={"Accept": "application/vnd.github+json", "User-Agent": "cartshelf-release-notes"})
    with opener(req, timeout=TIMEOUT) as r:
        rels = json.loads(r.read().decode("utf-8"))
    return {_version(x.get("tag_name", "")): x.get("body") or "" for x in rels
            if not x.get("draft") and not x.get("prerelease") and HANDHELD_TAG.match(x.get("tag_name", ""))}


def build(bodies: dict) -> dict:
    notes = {v: parse(b) for v, b in bodies.items()}
    ordered = {"_about": ABOUT}
    for v in sorted((v for v in notes if notes[v]), key=_key, reverse=True):
        ordered[v] = notes[v]
    return ordered


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sync")
    s.add_argument("--draft", nargs=2, metavar=("VERSION", "FILE"))
    s.add_argument("--out", default=str(OUT))
    sh = sub.add_parser("show")
    sh.add_argument("file")
    a = ap.parse_args(argv)
    if a.cmd == "show":
        items = parse(Path(a.file).read_text(encoding="utf-8"))
        for i in items:
            print(f"[{'notable' if i['rank'] == NOTABLE else 'smaller'}] {i['head']}: {i['line']}  ({i['where'] or '-'}, icon {i['icon'] or 'dot'})")
        if not items:
            print("no '## Notable changes' list found")
            return 1
        return 0
    bodies = fetch()
    if a.draft:
        bodies[_version(a.draft[0])] = Path(a.draft[1]).read_text(encoding="utf-8")
    notes = build(bodies)
    Path(a.out).write_text(json.dumps(notes, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    missing = sorted((v for v in bodies if v not in notes), key=_key)
    print(f"wrote {a.out}: {len(notes) - 1} versions with notes" + (f"; no 'Notable changes' list on: {', '.join(missing)}" if missing else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
