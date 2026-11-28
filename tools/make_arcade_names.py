"""Writes cartshelf/arcade_table.py (arcade short code -> title) from Wikidata, which is CC0.

    python tools/make_arcade_names.py            (a developer tool: CartShelf itself never downloads this)

Only Wikidata's "MAME ROM name" property (P2451) and its English labels. Never MAME's, FBNeo's, libretro's or ES-DE's
lists (notes: arcade-title-plan-2026-11-22.md has the licence check). The query and the date are kept in the table.
"""
import datetime
import json
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "cartshelf" / "arcade_table.py"
ENDPOINT = "https://query.wikidata.org/sparql"
QUERY = ("SELECT ?code ?title WHERE { ?item wdt:P2451 ?code . ?item rdfs:label ?title . "
         "FILTER(LANG(?title) = 'en') }")
CODE = re.compile(r"[a-z0-9_]{1,32}\Z")


def rows(data: dict) -> dict:
    """{code: title}: valid codes only; a code with two different titles is left out (unsure)."""
    found: dict = {}
    for row in data["results"]["bindings"]:
        code = row["code"]["value"].strip().lower()
        title = " ".join(row["title"]["value"].split())
        if CODE.match(code) and title and title.isprintable():
            found.setdefault(code, set()).add(title)
    return {c: next(iter(t)) for c, t in sorted(found.items()) if len(t) == 1}


def module(table: dict, date: str) -> str:
    lines = ['"""Arcade short code -> title, made by tools/make_arcade_names.py: don\'t edit by hand (arcade_names.OWN is',
             "for that). Source: Wikidata (https://www.wikidata.org), structured data under CC0 1.0.", "",
             f"Read {date} from {ENDPOINT} with:", f"    {QUERY}", '"""', "", "TABLE = {"]
    lines += [f"    {json.dumps(c)}: {json.dumps(t, ensure_ascii=False)}," for c, t in table.items()]
    return "\n".join(lines + ["}", ""])


def main() -> int:
    url = ENDPOINT + "?" + urllib.parse.urlencode({"query": QUERY, "format": "json"})
    req = urllib.request.Request(url, headers={"User-Agent": "arcade-title-table/1.0",
                                               "Accept": "application/sparql-results+json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        table = rows(json.load(r))
    if len(table) < 500:
        print(f"only {len(table)} titles: not written")
        return 1
    OUT.write_bytes(module(table, datetime.date.today().isoformat()).encode("utf-8"))
    print(f"{len(table)} titles -> {OUT.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
