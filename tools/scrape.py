"""Download cart label art on a PC, with the device's SD card plugged in.

    python tools/scrape.py --card E:\\
    python tools/scrape.py --card E:\\ --system gba --force

--card is the SD card's SHARE partition (the one holding roms/ and system/).
Accounts come from system/cartshelf/accounts.json on the card (system/retroshelf on a card not moved yet), the same
file the Accounts screen on the device writes. With no account it still
downloads box art from libretro's free thumbnail server.
"""
import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf.library import scan  # noqa: E402
from cartshelf.profiles import card_data  # noqa: E402
from cartshelf.scraper import Accounts, ScrapeJob  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser(description="Download CartShelf cart art")
    p.add_argument("--card", help="SD card SHARE partition, e.g. E:\\")
    p.add_argument("--roms", help="ROM folder (default: <card>/roms)")
    p.add_argument("--data", help="CartShelf data folder (default: <card>/system/cartshelf, or the card's old system/retroshelf)")
    p.add_argument("--system", action="append", help="only this system id (repeatable)")
    p.add_argument("--force", action="store_true", help="replace art that already exists")
    args = p.parse_args()

    if not (args.card or (args.roms and args.data)):
        p.error("give --card, or both --roms and --data")
    roms = Path(args.roms) if args.roms else Path(args.card) / "roms"
    data = Path(args.data) if args.data else card_data(args.card)

    accounts = Accounts.load(data / "accounts.json")
    library = scan(roms, data / "labels")
    games = [g for sid, gs in library.items() if not args.system or sid in args.system for g in gs]
    print(f"{len(games)} games; using "
          + " then ".join(n for n, ok in (("ScreenScraper", accounts.ss_ready),
                                          ("TheGamesDB", accounts.tgdb_ready),
                                          ("libretro box art", True)) if ok))

    job = ScrapeJob(games, data / "labels", accounts, force=args.force)
    job.start()
    try:
        while job.is_alive():
            pr = job.progress
            print(f"\r{pr.done}/{pr.total}  found {pr.found}  missing {pr.missing}  "
                  f"{pr.current[:40]:<40}", end="", flush=True)
            time.sleep(0.5)
    except KeyboardInterrupt:
        job.cancel()
        job.join()
    print("\n" + job.progress.message)
    return 0


if __name__ == "__main__":
    sys.exit(main())
