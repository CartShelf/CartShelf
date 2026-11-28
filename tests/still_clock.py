"""For tests that compare pictures: the clock on the screen stands still (a suite fell over a minute that ended between two pictures, 2026-11-23).
`from tests.still_clock import setUpModule, tearDownModule` in a test module is all; scripts of their own process set ui.Renderer.clock_text."""
from unittest import mock

_patch = mock.patch("cartshelf.ui.Renderer.clock_text", lambda self: "12:00")


def setUpModule():
    _patch.start()


def tearDownModule():
    _patch.stop()
