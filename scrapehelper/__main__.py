"""python -m scrapehelper                  the window
python -m scrapehelper --card E:\\ --ports --fit     the same jobs without the window

The SteamGridDB key comes from the helper's settings (saved by the window), or for one run
from the CARTSHELF_SGDB_KEY environment variable (never saved, never printed).
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

if __package__ in (None, ""):          # frozen .exe / run as a script
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    __package__ = "scrapehelper"

from scrapehelper import cards, devkeys, formatter, jobs, sgdb, store  # noqa: E402
from cartshelf.scraper import Accounts  # noqa: E402


def _wait(job):
    job.start()
    try:
        while job.is_alive():
            p = job.progress
            print(f"\r{p.done}/{p.total}  {p.current[:50]:<50}", end="", flush=True)
            time.sleep(0.3)
    except KeyboardInterrupt:
        job.cancel()
        job.join()
    print("\r" + job.progress.message + " " * 40)
    for line in job.lines:
        print("  " + line)
    for row in getattr(job, "results", []):
        if row["status"] != "cart made":
            print(f"  {row['stem']}: {row['status']}")


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")     # game names the console can't show
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(prog="scrapehelper", description="CartShelf Scrape Helper")
    ap.add_argument("--card", help="the SD card (or a copy of its layout): the folder with roms\\ and system\\")
    ap.add_argument("--ports", action="store_true", help="Ports carts from SteamGridDB")
    ap.add_argument("--retro", action="store_true", help="retro systems' art")
    ap.add_argument("--videos", action="store_true", help="retro video snaps (needs ScreenScraper)")
    ap.add_argument("--fit", action="store_true", help="fit pictures and videos for CartShelf")
    ap.add_argument("--covers", action="store_true", help="animated SteamGridDB covers where there's no video")
    ap.add_argument("--trailers", action="store_true", help="Ports: Steam trailer clips where there's no clip")
    ap.add_argument("--replace", action="store_true", help="replace pictures already on the card")
    ap.add_argument("--pc", action="store_true", help="this PC's CartShelf instead of a card")
    ap.add_argument("--quality", choices=sorted(formatter.PROFILES), default="small", help="video size")
    ap.add_argument("--length", type=int, choices=formatter.LENGTHS, default=15, help="loop length, seconds")
    ap.add_argument("--sound", action="store_true", help="keep the videos' sound")
    ap.add_argument("--keep-originals", action="store_true", help="keep the original videos too")
    ap.add_argument("--look", choices=sorted(__import__("scrapehelper.ui").ui.LOOKS), help="window look")
    a = ap.parse_args(argv)
    if not a.card and not a.pc:
        from scrapehelper import ui
        return ui.run(a.look)
    if a.pc:
        card = cards.pc_place()
        if card.roms_dir is None:
            ap.error("CartShelf on this PC has no ROM folder set (Games & Library > ROM folder)")
    else:
        root = Path(a.card)
        if not cards.looks_like_card(root):
            ap.error(f"{root} has no roms and system folders")
        card = cards.Card(root)
    video = formatter.VideoSettings(formatter.PROFILES[a.quality], a.length, a.sound, a.keep_originals)
    settings = store.Settings()
    if a.ports:
        key = os.environ.get("CARTSHELF_SGDB_KEY") or settings["sgdb_key"]
        if not key:
            ap.error("no SteamGridDB key: save one in the window, or set CARTSHELF_SGDB_KEY")
        _wait(jobs.PortsJob(card, sgdb.Client(key, store.cache_dir()), settings["queries"], a.replace))
    since = time.time()
    if a.retro or a.videos:
        _wait(jobs.RetroJob(card, devkeys.for_run(Accounts.load(card.data / "accounts.json")), art=a.retro,
                            videos=a.videos, replace=a.replace, settings=video))
    if a.retro and (os.environ.get("CARTSHELF_SGDB_KEY") or settings["sgdb_key"]):
        from scrapehelper import boxart, covers
        from scrapehelper.cards import systems_for
        sids = [s.id for s in systems_for(card) if s.id in boxart.SYSTEMS]
        if sids:      # Switch / GameCube / Wii games libretro couldn't help
            key = os.environ.get("CARTSHELF_SGDB_KEY") or settings["sgdb_key"]
            _wait(boxart.BoxArtJob(card, sgdb.Client(key, store.cache_dir()), covers.games_for(card, sids),
                                   a.replace, settings["queries"]))
    if a.retro and card.kind == "pc" and (os.environ.get("CARTSHELF_SGDB_KEY") or settings["sgdb_key"]):
        from scrapehelper import boxart, covers
        key = os.environ.get("CARTSHELF_SGDB_KEY") or settings["sgdb_key"]
        _wait(boxart.LinkArtJob(card, sgdb.Client(key, store.cache_dir()),
                                covers.games_for(card, list(boxart.LINK_SYSTEMS)), a.replace))
    if a.trailers:
        from scrapehelper import trailers
        _wait(trailers.TrailersJob(card, trailers.games_for(card), settings=video, replace=a.replace,
                                   queries=settings["queries"]))
    if a.covers:
        key = os.environ.get("CARTSHELF_SGDB_KEY") or settings["sgdb_key"]
        if not key:
            ap.error("no SteamGridDB key: save one in the window, or set CARTSHELF_SGDB_KEY")
        from scrapehelper import covers
        from scrapehelper.cards import systems_for
        sids = [s.id for s in systems_for(card)] + sorted({g.system.id for g in covers.link_games(card)})
        _wait(covers.CoversJob(card, sgdb.Client(key, store.cache_dir()), covers.games_for(card, sids),
                               settings=video, replace=a.replace, queries=settings["queries"]))
    if a.fit:
        _wait(formatter.FormatJob(card, fresh=formatter.fresh_files(card, since), settings=video))
    import pygame
    pygame.quit()
    return 0


if __name__ == "__main__":
    sys.exit(main())
