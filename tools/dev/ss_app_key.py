"""Put CartShelf's own ScreenScraper developer ID into a BUILD (cartshelf/ss_app.py; owner 2026-12-19).

    python tools/dev/ss_app_key.py APP_DIR        # APP_DIR = the build's folder that holds cartshelf/
    python tools/dev/ss_app_key.py --check APP_DIR

Reads the owner's own copy (make_port.owner_ss_id: Documents\\Claude Test\\secrets\\screenscraper-dev.txt, else the Scrape
Helper's screenscraper-dev.json; the owner fills it in by hand), and writes APP_DIR/cartshelf/ss_app.key. Prints only
"written" / "missing": never the ID or the password. Refuses to write into the git checkout itself (the key file must
never be committed; push_check also refuses *.key). --check: says whether APP_DIR's build carries an ID.
"""
import argparse
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("app_dir", type=Path)
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    from cartshelf import ss_app
    target = a.app_dir / "cartshelf" / ss_app.KEY_FILE.name
    if a.check:
        ok = target.is_file() and all(ss_app.unpack(target.read_text(encoding="ascii")))
        print("ScreenScraper ID: in this build" if ok else "ScreenScraper ID: none in this build")
        return 0 if ok else 1
    if target.resolve().parent == (REPO / "cartshelf").resolve():
        print("refused: that is the git checkout (the key file never goes in git); give the build's folder")
        return 2
    if not target.parent.is_dir():
        print(f"refused: no cartshelf/ folder in {a.app_dir}")
        return 2
    sys.path.insert(0, str(REPO / "tools"))
    from make_port import owner_ss_id
    did, dpw = owner_ss_id()
    if not (did and dpw):
        print("missing: no developer ID in Documents/Claude Test/secrets/screenscraper-dev.txt (the owner adds it by hand)")
        return 1
    target.write_text(ss_app.pack(did, dpw), encoding="ascii")
    print(f"written: {target}")
    return 0


if __name__ == "__main__":
    from _usage import logged
    sys.exit(logged("ss_app_key", main))
