"""net_open.py: a site's dead addresses (IPv6 on some hotspots) don't hold up its pictures. No network used."""
import socket
import unittest
from unittest import mock

from cartshelf import net_open

SIX, FOUR = socket.AF_INET6, socket.AF_INET


def found(*where):
    return [(SIX if ":" in w else FOUR, socket.SOCK_STREAM, 6, "", (w, 443)) for w in where]


class Net:
    """getaddrinfo and socket stand-ins: `dead` addresses time out after the limit they were given."""

    def __init__(self, addresses, dead):
        self.addresses, self.dead, self.tries = addresses, dead, []

    def socket(self, *_a):
        net, sock = self, mock.Mock()
        sock.settimeout.side_effect = lambda s: setattr(sock, "limit", s)

        def connect(where):
            net.tries.append((where[0], sock.limit))
            if where[0] in net.dead:
                raise TimeoutError("timed out")
        sock.connect.side_effect = connect
        return sock

    def open(self, timeout=25):
        with mock.patch.object(net_open.socket, "getaddrinfo", return_value=found(*self.addresses)), \
                mock.patch.object(net_open.socket, "socket", self.socket):
            return net_open.connect(("pictures.example", 443), timeout)


class NetOpenTest(unittest.TestCase):
    def setUp(self):
        net_open._good = None
        self.addCleanup(setattr, net_open, "_good", None)

    def test_dead_ipv6_costs_one_short_wait_then_ipv4_goes_first(self):
        net = Net(["2001:db8::1", "2001:db8::2", "192.0.2.1", "192.0.2.2"], {"2001:db8::1", "2001:db8::2"})
        self.assertEqual(net.open().limit, 25)          # (the answer still has the caller's whole limit)
        self.assertEqual(net.tries, [("2001:db8::1", net_open.FIRST_S), ("192.0.2.1", net_open.FIRST_S)])
        net.tries.clear()
        net.open()
        self.assertEqual([w for w, _s in net.tries], ["192.0.2.1"])

    def test_the_last_address_has_the_whole_limit(self):
        net = Net(["192.0.2.1"], set())
        net.open()
        self.assertEqual(net.tries, [("192.0.2.1", 25)])

    def test_nothing_answers(self):
        net = Net(["2001:db8::1", "192.0.2.1"], {"2001:db8::1", "192.0.2.1"})
        with self.assertRaises(OSError):
            net.open()
        self.assertEqual([s for _w, s in net.tries], [net_open.FIRST_S, 25])


class WhyTest(unittest.TestCase):
    """What a failed download says: plain words, never Python's own."""

    def test_words(self):
        import errno
        import http.client
        import socket
        import ssl
        import urllib.error
        lost = urllib.error.URLError
        for exc, words in ((lost(socket.gaierror(-3, "Temporary failure in name resolution")), net_open.NO_INTERNET),
                           (lost(OSError(errno.ENETUNREACH, "Network is unreachable")), net_open.NO_INTERNET),
                           (lost(TimeoutError("timed out")), net_open.DROPPED),
                           (urllib.error.HTTPError("https://a.example", 503, "busy", None, None),
                            "The site answered with an error (503). Try again later"),
                           (lost(ssl.SSLError(1, "bad handshake")), net_open.DROPPED),
                           (ConnectionResetError(errno.ECONNRESET, "reset"), net_open.DROPPED),
                           (http.client.IncompleteRead(b""), net_open.DROPPED),
                           (OSError(errno.ENOSPC, "No space left on device", "/a/b"), net_open.CARD_FULL),
                           (OSError(errno.EIO, "Input/output error", "/a/b"), net_open.CARD),
                           (OSError("not enough space (3 MB free)"), "not enough space (3 MB free)"),
                           (KeyError("x"), "it didn't work")):
            self.assertEqual(net_open.why(exc), words, repr(exc))


if __name__ == "__main__":
    unittest.main()
