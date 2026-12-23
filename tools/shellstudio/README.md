# Shell Studio

Headless helpers for the Claude sessions that draw RetroShelf's cart shells. Text output first, so
a session rarely needs to look at a picture (owner, 2026-11-22: helper programs for Claude, not a UI).

Specs live in `assets/shells/<media>.json` (all sizes in mm; `render.py`'s docstring lists every
field). From `retroshelf/`:

    python tools/shellstudio render  gb out.png [--label PIC]   # shell -> PNG, prints size + label rect
    python tools/shellstudio export  gb --check                 # numbers vs assets/carts/gb.png now
    python tools/shellstudio export  gb [--dest DIR]            # writes <media>.png + carts.json entry, prints sha256
    python tools/shellstudio measure PHOTO --width-mm 57 [--media gbc --draft draft.json]
    python tools/shellstudio compare A B [--json]               # A/B = spec name, .json or picture
    python tools/shellstudio shelf   gb shelf.png [--label PIC] # RetroShelf-size picture for the owner
    python tools/shellstudio sheet   out.png gb gbc photo.png   # side by side
    python tools/shellstudio overlay gb PHOTO out.png           # photo faded over the shell (guide)

Workflow for a new console: `measure` the owner's photo -> draft spec -> adjust -> `compare` the
render against the photo (IoU, outline differences as rects, label error, colour delta) -> when the
numbers are right, one `shelf` picture for the owner -> `export`.

- `export` replaces only its own key in carts.json and keeps the file's format (1-space indent, CRLF,
  no final newline), so every other entry stays byte-identical; it refuses a file in any other format.
- Reference photos are only ever measured or shown in guide pictures; `render` / `export` take no
  picture, so a photo can never end up in assets/carts. No logo drawing exists (wording: see below).
- Words on carts (owner, 2026-12-22): only where the real cart has them (moulded, or printed on a band outside the
  label), the real words, checked on photos, in `assets/shells/<media>.logo.json`. Cart specs carry no `"wording"`; no
  logo file = blank plastic. Delete a logo file and re-export to pull a name.
- Wording on console icons (owner, 2026-11-22): every build shows "RetroShelf" only; the real console / brand names were
  removed from all builds (no option). A spec's `"wording"` is drawn in our own type only (pixelfont.py or
  pygame's plain default font), never a logo's artwork, shape or typeface; any line holding a brand word
  (render.BRANDS) is refused, and tests check every spec. `--no-wording` (env `RETROSHELF_NO_WORDING=1`) leaves it out.
- Console icons: `python tools/shellstudio consoles` -> assets/consoles_drawn/<system id>.png (one set for every build).
- `measure` is a heuristic (corners round / cut / step, side steps, grip lines, label area, edges,
  colours); check its draft with `compare`.

Tests: `python -m unittest tests.test_shellstudio`.
