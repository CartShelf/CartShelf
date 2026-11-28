"""On-screen keyboard for typing account details with the D-pad.

A types the key, B deletes, Y switches lower / upper / symbols,
START finishes, SELECT cancels. A real keyboard can type directly.
"""
from __future__ import annotations

LAYERS = (
    ("1234567890", "qwertyuiop", "asdfghjkl'", "zxcvbnm,.-"),
    ("!@#$%^&*()", "QWERTYUIOP", "ASDFGHJKL\"", "ZXCVBNM<>_"),
    ("+=?/\\|~`:;", "[]{}()<>\"'", "!@#$%^&*_-", ",.-_@~"),
)
SPECIAL = ("aA#", "SPACE", "DEL", "OK")
LAYER_NAMES = ("abc", "ABC", "#+=")


class TextEntry:
    def __init__(self, title: str, value: str, on_done, secret: bool = False):
        self.title = title
        self.value = value
        self.on_done = on_done
        self.secret = secret
        self.layer = 0
        self.row = 1
        self.col = 0
        self.closed = False

    @property
    def rows(self) -> list:
        return [list(r) for r in LAYERS[self.layer]] + [list(SPECIAL)]

    def shown(self) -> str:
        return "*" * len(self.value) if self.secret else self.value

    def _clamp(self):
        rows = self.rows
        self.row %= len(rows)
        self.col = min(self.col, len(rows[self.row]) - 1)

    def finish(self, accept: bool):
        self.closed = True
        if accept:
            self.on_done(self.value)

    def press_key(self, key: str):
        if key == "aA#":
            self.layer = (self.layer + 1) % len(LAYERS)
            self._clamp()
        elif key == "SPACE":
            self.value += " "
        elif key == "DEL":
            self.value = self.value[:-1]
        elif key == "OK":
            self.finish(True)
        else:
            self.value += key

    def action(self, a: str):
        rows = self.rows
        if a == "up":
            self.row -= 1
        elif a == "down":
            self.row += 1
        elif a == "left":
            self.col = (self.col - 1) % len(rows[self.row])
        elif a == "right":
            self.col = (self.col + 1) % len(rows[self.row])
        elif a == "a":
            self.press_key(rows[self.row][self.col])
        elif a == "b":
            self.value = self.value[:-1]
        elif a == "y":
            self.press_key("aA#")
        elif a == "x":
            self.value += " "
        elif a == "start":
            self.finish(True)
        elif a == "select":   # (not Menu: Function + volume would throw the typing away)
            self.finish(False)
        self._clamp()

    def type_text(self, text: str):
        self.value += "".join(ch for ch in text if ch.isprintable())
