"""The shells of a shuffled shelf, made at the deal behind a short "Shuffling..." note (owner's pick A, 2026-12-02).

A shape Shuffle with dealt colours gives almost every cart a shape + colour of its own (SP smoke run 2026-12-02: 29 distinct shells for
47 Ports games, 60 ms of tinting each on the SP, 1.75 s in all, made while the shelf scrolled). Here they are made right after the deal:
the selected cart is built first (its new shape with its art in that frame), the note shows at once, fully open, each new shape's blank cart is scaled on the main thread (a picture being resized on a thread can't be drawn
meanwhile), then the tints run on a background job (App.background) and are kept on disk (shell_store). When it's done the usual
"N games shuffled" note follows. The shelf stays usable meanwhile; a cart drawn before its shell is ready makes it as before.
Nothing here while a game runs (ArtCache.paused), and nothing when another background job is busy (the carts make their shells then).
"""
from __future__ import annotations

import logging

log = logging.getLogger(__name__)

NOTE = "Shuffling..."


def wanted(app, games) -> dict:
    """{shells.SHELLS key: (rgb, finish)} still to make for these games' carts at their usual size."""
    from . import art as artmod
    from .shells import SHELLS, resolve, to_hex
    cache = app.renderer.art
    want = {}
    for g in games:
        media = g.system.media
        if cache.theme is None or resolve(cache.theme, g)[0] in ("original", "label") or not artmod.template(media):
            continue                     # the picture's own colours, or a colour taken from the label (needs the label)
        shell = cache._shell(g, None)
        if shell is None:
            continue
        key = (media, int(artmod.base_h(media)), to_hex(shell[0]), shell[1])
        if key not in SHELLS.items:
            want[key] = shell
    return want


def prepare(app, games, done_note: str, seconds: float = 2.2) -> int:
    """Make the dealt shells now. Returns how many are being made (0: none needed, or no room for it: the note at once)."""
    from . import art as artmod
    cache = app.renderer.art
    want = {} if cache.paused else wanted(app, games)
    if hasattr(cache, "build_now"):      # the selected cart: its new shape with its art from the first frame, never a stand-in
        cache.build_now(getattr(app, "game", None))
    if not want or getattr(app, "_bg", None) is not None:
        app.notify(done_note, seconds)
        return 0
    app.notify(NOTE, 30, whole=True)     # fully open at once: this frame stays up while the blanks are scaled
    if not getattr(app, "_headless", False):
        try:                             # the note shows before the blanks are scaled (a moment on the SP)
            app.render()
            app.present()
        except Exception as exc:  # noqa: BLE001 - only the note's first frame
            log.debug("shuffle note not drawn first: %s", exc)
    from . import shapes
    for g in games[:1]:                  # the shelf's own default cart, made once: it stands in while shuffled carts are built
        home = shapes.base_of(g.system)
        if hasattr(cache, "placeholder_base"):
            cache.placeholder_base(home.media, home.short)
    blanks = {}
    for media, h, _, _ in want:
        if (media, h) not in blanks:
            blanks[(media, h)] = artmod.blank_cart(media, h)

    def work():
        made = 0
        for (media, h, _, _), (rgb, finish) in want.items():
            if cache.paused or getattr(getattr(cache, "_stop", None), "is_set", lambda: False)():
                break                    # a game started (it comes first), or CartShelf is closing
            artmod.tinted_cart(media, h, rgb, finish, blank=blanks[(media, h)])
            made += 1
        return made

    def done(made):
        log.info("shuffle: %d shells made at the deal", made or 0)
        app.notify(done_note, seconds)
    if getattr(app, "_headless", False):  # tests, previews, the self-test: no screen to keep moving, nothing left running after
        done(work())
        return len(want)
    if not app.background(NOTE, work, done):
        app.notify(done_note, seconds)
        return 0
    return len(want)
