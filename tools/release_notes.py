"""The GitHub release notes are the one list of what changed (owner, 2026-12-15: "just use GitHub releases ... refer to releases when
looking for the important notable changes for what's new"). Every CartShelf release page carries this part, most important first:

    ## Notable changes
    - **File sharing**: Copy games from your PC over Wi-Fi. *Controls & Wi-Fi > File sharing*
    - **In-game menu**: Change settings or quit without leaving the game. *Press MENU in a game*

    ### Smaller changes
    - **Updates ask first**: Press A on "Download update" to get it. *System > System Information*

A headline of about 3 words, one short sentence, and (in *italics*) where to find it. The handheld's "See what's new" slides
(cartshelf/whats_new.py) are made from these lists: at build time, so the handheld needs no network.

Every bullet also gets a hidden importance score, 1-100, in the notes FILE only (owner, 2026-12-16): how big or important the
change is for someone using CartShelf, comparable across ALL versions, so an update that skips many versions (0.9.5 to 1.8.7)
still shows the 6 most important cards (whats_new.slides_between; a tie: the newer version, then the list's order). It is never
shown: not on a card, not on the release page. Written at the bullet's end:

    - **Time zone**: Pick your time zone, or let CartShelf find it. *System > Advanced > Clock* <!-- importance 70 -->

Rough scale: 85-100 a headline feature most users will use (File sharing 90), 65-84 a big new setting or fix (CPU speed 72),
40-64 a useful smaller feature (Device name 45), 1-39 fixes and polish (Stuck buttons 30). Look at whats_new.json's existing
scores to place the new ones.

RELEASE STEPS (handheld):
    1. Write the notes FILE (Notable changes / Smaller changes), every bullet with its <!-- importance N -->.
    2. python tools/release_notes.py show FILE       the slides, their scores; FAILS when a bullet has no score
    3. python tools/release_notes.py sync --draft VERSION FILE
                                                     cartshelf/whats_new.json from every public release + this one; a page
                                                     without scores (all of them: they're stripped) keeps the scores this
                                                     file already holds. Run before tools/make_port.py.
    4. python tools/release_notes.py body FILE > body.md
                                                     the release page's text: the same notes with the scores taken out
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
IMPORTANCE = re.compile(r"\s*<!--\s*importance\s*:?\s*(\d{1,3})\s*-->\s*", re.I)   # hidden on the release page; 1-100, across versions
BULLET = re.compile(r"^\s*[-*]\s+\*\*(?P<head>.+?)\*\*\s*[:\-–]\s*(?P<line>.+?)(?:\s+[*_](?P<where>[^*_]+)[*_])?\s*$")
ICONS = (("press menu", "controllers"), ("controls & wi-fi", "network"), ("wi-fi", "network"), ("this game", "game"), ("games & library", "game"),
         ("look", "colour"), ("display", "display"), ("accounts", "achievements"), ("system", "info"))
ABOUT = ("Made by tools/release_notes.py sync from the GitHub releases' 'Notable changes' lists: edit the release notes, not this "
         "file. Newest version first; inside a version, most important first. rank 1 = notable, 3 = smaller (shown only after a "
         "one-version update). importance 1-100 = how much a slide matters across versions (a long jump shows the 6 highest): "
         "set in the release's notes file (never shown on the page or a card), then kept here.")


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
        imp = IMPORTANCE.search(line) if inside else None
        if imp:
            line = IMPORTANCE.sub(" ", line).strip()
        m = BULLET.match(line) if inside else None
        if m:
            where = (m.group("where") or "").strip()
            item = {"icon": icon(where), "head": m.group("head").strip(), "line": m.group("line").strip(), "where": where, "rank": rank}
            if imp:
                item["importance"] = max(1, min(100, int(imp.group(1))))
            out.append(item)
    return out


def public_body(text: str) -> str:
    """The notes as the release page shows them: the hidden importance scores taken out (owner, 2026-12-16: never shown)."""
    return "\n".join(IMPORTANCE.sub("", ln).rstrip() if IMPORTANCE.search(ln) else ln for ln in text.splitlines()) + "\n"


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


def build(bodies: dict, before: dict | None = None) -> dict:
    """`before` = the whats_new.json being replaced: a slide whose release page gives no importance keeps the one it had there
    (same version and headline), so ranks set once survive every later sync without editing old release pages."""
    notes = {v: parse(b) for v, b in bodies.items()}
    for v, items in notes.items():
        kept = {i.get("head"): i.get("importance") for i in (before or {}).get(v, []) if isinstance(i, dict) and i.get("importance")}
        for i in items:
            if "importance" not in i and kept.get(i["head"]):
                i["importance"] = kept[i["head"]]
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
    bd = sub.add_parser("body")
    bd.add_argument("file")
    a = ap.parse_args(argv)
    if a.cmd == "body":
        sys.stdout.write(public_body(Path(a.file).read_text(encoding="utf-8")))
        return 0
    if a.cmd == "show":
        items = parse(Path(a.file).read_text(encoding="utf-8"))
        for i in items:
            print(f"[{'notable' if i['rank'] == NOTABLE else 'smaller'}] {i['head']}: {i['line']}  ({i['where'] or '-'}, icon {i['icon'] or 'dot'}, "
                  f"importance {i.get('importance', 'MISSING')})")
        if not items:
            print("no '## Notable changes' list found")
            return 1
        missing = [i["head"] for i in items if "importance" not in i]
        if missing:
            print(f"FAIL: no <!-- importance N --> on: {', '.join(missing)}")
            return 1
        return 0
    bodies = fetch()
    if a.draft:
        bodies[_version(a.draft[0])] = Path(a.draft[1]).read_text(encoding="utf-8")
    try:
        before = json.loads(Path(a.out).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        before = {}
    notes = build(bodies, before)
    Path(a.out).write_text(json.dumps(notes, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    missing = sorted((v for v in bodies if v not in notes), key=_key)
    print(f"wrote {a.out}: {len(notes) - 1} versions with notes" + (f"; no 'Notable changes' list on: {', '.join(missing)}" if missing else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
