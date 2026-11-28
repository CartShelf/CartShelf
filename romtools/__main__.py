"""python -m romtools                                   the window
python -m romtools --library D:\\ [--source DIR] [--hash --dats DIR] [--report]
                                                     the same checks without the window (read-only)
python -m romtools --source DIR --import-to TARGET [--unzip] [--m3u] [--go]
                                                     import every new game from DIR; without --go it
                                                     only prints the plan

ROM Tools never downloads anything, never deletes and never overwrites.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

if __package__ in (None, ""):          # frozen .exe / run as a script
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    __package__ = "romtools"

from romtools import checks, dats, hashing, importer, lowprio, report, scan  # noqa: E402


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(prog="romtools", description="CartShelf ROM Tools")
    ap.add_argument("--library", help="a card, a copy of one, or a roms folder")
    ap.add_argument("--source", help="a folder of new games")
    ap.add_argument("--hash", action="store_true", help="hash files (slow, lowest priority)")
    ap.add_argument("--dats", help="folder with your own DAT files")
    ap.add_argument("--report", action="store_true", help="write the HTML report + picture")
    ap.add_argument("--import-to", help="copy every new game from --source into this target's roms folder")
    ap.add_argument("--unzip", action="store_true", help="unzip single-game archives when importing")
    ap.add_argument("--m3u", action="store_true", help="write .m3u files for multi-disc games when importing")
    ap.add_argument("--go", action="store_true", help="really do the import (else: plan only)")
    ap.add_argument("--look", choices=("shelf", "light", "cream"))
    a = ap.parse_args(argv)
    if not (a.library or a.source):
        from romtools import ui
        return ui.run(a.look)
    lowprio.process()
    cache = scan.Cache()
    lib = scan.scan(a.library, "library", cache) if a.library else None
    src = scan.scan(a.source, "source", cache) if a.source else None
    hashes, d = {}, None
    if a.hash:
        job = hashing.HashJob([e for s in (lib, src) if s for e in s.entries if e.system != "ports"])
        job.start()
        while job.is_alive():
            print(f"\rhashing {job.done}/{len(job.entries)}  {job.current[:40]:<40}", end="", flush=True)
            job.join(0.5)
        print()
        hashes = job.results
        d = dats.load(a.dats) if a.dats else None
    res = checks.analyse(lib, src, d, hashes)
    for s in (lib, src):
        if s:
            print(f"{s.role}: {s.root}: {len(s.games())} games, {s.read} files read, {s.seconds:.1f} s")
    for p in res.by_severity():
        print(f"[{p.severity:5}] {p.label} | {p.system} | {p.title} | {p.detail}")
    for n in res.notes:
        print("note:", n)
    if a.report:
        got = report.write(res, lib, src)
        print("report:", got["html"], got["png"] or got["note"])
    if a.import_to:
        if not src:
            ap.error("--import-to needs --source")
        new = [p for p in res.problems if p.kind == "new"]
        entries = [e for e in src.games() if any(e.path in p.paths for p in new)]
        plan = importer.plan_import(entries, a.import_to, a.unzip,
                                    [p.m3u for p in res.problems if p.m3u] if a.m3u else ())
        for w in ([plan.blocked] if plan.blocked else []) + plan.warnings:
            print("!", w)
        for act in plan.actions:
            print(" ", act.describe())
        print(f"{len(plan.todo)} to do, {importer.mb(plan.bytes)}")
        if a.go and not plan.blocked:
            log_dir = scan.layout(Path(a.import_to))[1]
            r = importer.Runner(plan, log_dir)
            r.start()
            while r.is_alive():
                print(f"\r{r.done}/{r.total} {r.current[:40]:<40}", end="", flush=True)
                time.sleep(0.3)
            print()
            for line in r.lines:
                print(line)
        elif not a.go:
            print("(plan only: add --go to copy)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
