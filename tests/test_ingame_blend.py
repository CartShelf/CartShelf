"""cartshelf/ingame/blend.py: the themed menu's see-through pieces, mixed with bytes only (the watcher has no pygame)."""
import random
import unittest

from cartshelf.ingame import blend


def slow(under: bytes, rgba: bytes) -> bytes:
    """The same mix, one byte at a time: the reference."""
    out = bytearray(len(under))
    for i in range(0, len(under), 4):
        k = blend.level(rgba[i + 3])
        for ch in range(4):
            c = rgba[i + ch] if ch < 3 else 0
            out[i + ch] = under[i + ch] * (blend.LEVELS - k) // blend.LEVELS + c * k // blend.LEVELS
    return bytes(out)


class Mix(unittest.TestCase):
    def setUp(self):
        self.rng = random.Random(7)

    def rgba(self, n, alphas=None):
        alphas = alphas or [0, 0, 255, 255, 1, 40, 128, 200, 254]
        out = bytearray()
        for _ in range(n):
            out += bytes(self.rng.randrange(256) for _ in range(3)) + bytes([self.rng.choice(alphas)])
        return bytes(out)

    def test_matches_the_slow_reference_byte_for_byte(self):
        for n in (1, 7, 382 * 20):
            under = bytes(self.rng.randrange(256) for _ in range(n * 4))
            rgba = self.rgba(n)
            pre, lv = blend.split(rgba)
            self.assertEqual(blend.mix(under, pre, blend.wide(lv)), slow(under, rgba))

    def test_never_carries_into_the_next_byte(self):
        under = b"\xff" * 4000
        rgba = self.rgba(1000, alphas=list(range(256)))
        pre, lv = blend.split(rgba)
        self.assertEqual(blend.mix(under, pre, blend.wide(lv)), slow(under, rgba))

    def test_one_step_everywhere(self):
        under = bytes(self.rng.randrange(256) for _ in range(400))
        for a in (0, 128, 255):
            rgba = self.rgba(100, alphas=[a])
            pre, lv = blend.split(rgba)
            self.assertEqual(blend.mix(under, pre, blend.wide(lv)), slow(under, rgba))
        pre, lv = blend.split(self.rgba(100, alphas=[0]))
        self.assertEqual(blend.mix(under, pre, blend.wide(lv))[0::4], under[0::4])          # clear: what was there

    def test_close_to_a_true_alpha_blend(self):
        for a in range(256):
            for c, b in ((255, 0), (0, 255), (200, 30)):
                pre, lv = blend.split(bytes([c, c, c, a]))
                got = blend.mix(bytes([b, b, b, 0]), pre, blend.wide(lv))[0]
                self.assertLessEqual(abs(got - (b + (c - b) * a / 255)), 255 / (2 * blend.LEVELS) + 1, (a, c, b))

    def test_paste_into_a_page(self):
        w, h, stride = 40, 3, 200
        page = bytearray(self.rng.randrange(256) for _ in range(stride * 6))
        before = bytes(page)
        rgba = bytearray(self.rgba(w * h))
        for j in range(h):
            for px in range(10, 34):
                rgba[(j * w + px) * 4 + 3] = 0
        rgba = bytes(rgba)
        data = blend.encode(rgba, w, h)
        runs, _, _ = blend.runs_of(data)
        self.assertEqual(len(runs) // 3, 2 * h)
        self.assertLess(len(data), len(rgba))
        blend.paste(page, stride, 2, 1, data)
        for j in range(6):
            line = page[j * stride:(j + 1) * stride]
            if 1 <= j < 1 + h:
                under = before[j * stride + 8:j * stride + 8 + w * 4]
                self.assertEqual(line[8:8 + w * 4], slow(under, rgba[(j - 1) * w * 4:j * w * 4]))
                self.assertEqual(line[:8], before[j * stride:j * stride + 8])
                self.assertEqual(line[8 + w * 4:], before[j * stride + 8 + w * 4:(j + 1) * stride])
            else:
                self.assertEqual(line, before[j * stride:(j + 1) * stride])

    def test_clear_pieces_cost_nothing(self):
        data = blend.encode(bytes(4 * 50 * 20), 50, 20)
        self.assertEqual(blend.runs_of(data)[0].tolist(), [])
        page = bytearray(range(256)) * 10
        before = bytes(page)
        blend.paste(page, 100, 0, 0, data)
        self.assertEqual(bytes(page), before)
        self.assertTrue(blend.is_see(data))
        self.assertFalse(blend.is_see(bytes([0x53, 0x45, 0x45, 0xFF])))    # an opaque piece's 4th byte is its alpha, 255


if __name__ == "__main__":
    unittest.main()
