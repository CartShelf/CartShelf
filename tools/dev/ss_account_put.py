"""Put the owner's own screenscraper.fr MEMBER sign-in into an accounts.json for a test SP (owner, 2026-12-19).

    python tools/dev/ss_account_put.py ACCOUNTS_JSON

Reads "ssuser = ..." and "sspassword = ..." from the owner's private file (Documents/Claude Test/secrets/
screenscraper-dev.txt, or $CARTSHELF_SS_DEV_FILE), the lines the owner added himself, and writes them as ss_user /
ss_password into ACCOUNTS_JSON (a copy pulled from the SP; other keys such as RetroAchievements kept). Prints only
"written" / "missing": never the user name or the password, and nothing is logged. Claude never types or reads them.
"""
import json
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def secrets_file() -> Path:
    return Path(os.environ.get("CARTSHELF_SS_DEV_FILE") or
                Path.home() / "Documents" / "Claude Test" / "secrets" / "screenscraper-dev.txt")


def member(text: str) -> tuple:
    found = {}
    for line in text.lstrip("\ufeff").splitlines():
        key, sep, value = line.replace(":", "=", 1).partition("=")
        name = key.strip().lower().replace(" ", "").replace("_", "").replace("-", "")
        if sep and name in ("ssuser", "ssid", "memberuser", "member"):
            found.setdefault("u", value.strip())
        elif sep and name in ("sspassword", "memberpassword"):
            found.setdefault("p", value.strip())
    return found.get("u", ""), found.get("p", "")


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1 or argv[0].startswith("-"):
        print(__doc__.strip().splitlines()[2].strip())
        return 2
    target = Path(argv[0])
    f = secrets_file()
    try:
        user, pw = member(f.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        user, pw = "", ""
    if not (user and pw):
        print("missing: no ssuser / sspassword lines in the secrets file (the owner adds them by hand)")
        return 1
    try:
        data = json.loads(target.read_text(encoding="utf-8")) if target.is_file() else {}
    except ValueError:
        print("refused: that accounts.json can't be read")
        return 2
    data.update({"ss_user": user, "ss_password": pw})
    target.write_text(json.dumps(data, indent=1), encoding="utf-8")
    print(f"written: {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
