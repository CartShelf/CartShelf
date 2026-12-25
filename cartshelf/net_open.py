"""Opening an address of a picture site when some of the site's network addresses don't answer (a phone's hotspot often hands out IPv6
addresses that lead nowhere). Python tries a site's addresses one after another and waits the whole time limit on each dead one, for every
request again. Here every address but the last gets FIRST_S to connect, the two kinds (IPv6, IPv4) take turns, and the kind that worked last
is tried first from then on. The time limit for the answer itself stays the caller's.

why(): what went wrong with a download, in words for the user (never Python's "<urlopen error [Errno -3] ...>")."""
from __future__ import annotations

import errno
import http.client
import socket
import urllib.error
import urllib.request

FIRST_S = 5.0             # seconds to connect to an address while there is another to try
_good = None              # the kind of address that worked last (socket.AF_INET / AF_INET6)
_opener = None


def in_turns(found: list, first=None) -> list:
    """getaddrinfo's answers with the kinds taking turns: `first` begins, else the kind the system named first."""
    kinds = list(dict.fromkeys(f[0] for f in found))
    if first in kinds:
        kinds.sort(key=lambda k: k != first)
    lists = [[f for f in found if f[0] == k] for k in kinds]
    return [lst[n] for n in range(max(map(len, lists), default=0)) for lst in lists if n < len(lst)]


def connect(address, timeout=None, source_address=None, **_more):
    """socket.create_connection, but no dead address takes the whole `timeout` while another is left."""
    global _good
    host, port = address
    todo, last = in_turns(socket.getaddrinfo(host, port, 0, socket.SOCK_STREAM), _good), None
    limit = timeout if isinstance(timeout, (int, float)) else None
    for n, (family, kind, proto, _name, where) in enumerate(todo, 1):
        sock = None
        try:
            sock = socket.socket(family, kind, proto)
            sock.settimeout(limit if n == len(todo) else min(FIRST_S, limit or FIRST_S))
            if source_address:
                sock.bind(source_address)
            sock.connect(where)
            sock.settimeout(limit)
            _good = family
            return sock
        except OSError as exc:
            last = exc
            if sock is not None:
                sock.close()
    raise last or OSError("the site has no address")


NO_INTERNET = "No internet. Connect to Wi-Fi, then try again"
DROPPED = "The connection dropped. Try again"
CARD_FULL = "The SD card is full"
CARD = "The SD card couldn't be read or written"


def why(exc: BaseException, other: str = "it didn't work") -> str:
    """A failed download or install in plain words. An OSError / ValueError CartShelf raised itself (no errno) already has them."""
    if isinstance(exc, urllib.error.HTTPError):       # (a URLError too: the connection was fine, the site said no)
        return f"The site answered with an error ({exc.code}). Try again later"
    if isinstance(exc, urllib.error.URLError) and isinstance(exc.reason, BaseException):
        exc = exc.reason
        if not isinstance(exc, (socket.gaierror, TimeoutError, ConnectionError)) and getattr(exc, "errno", None) not in _NO_ROUTE:
            return DROPPED
    if isinstance(exc, socket.gaierror) or getattr(exc, "errno", None) in _NO_ROUTE:
        return NO_INTERNET
    if isinstance(exc, (urllib.error.URLError, TimeoutError, ConnectionError, http.client.HTTPException)):
        return DROPPED
    if isinstance(exc, OSError) and exc.errno is not None:
        return CARD_FULL if exc.errno == errno.ENOSPC else CARD
    return str(exc) or other if isinstance(exc, (OSError, ValueError)) else other


_NO_ROUTE = (errno.ENETUNREACH, errno.EHOSTUNREACH, errno.ENETDOWN)


class _Connection(http.client.HTTPSConnection):
    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self._create_connection = connect


class _Handler(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_Connection, req, context=self._context)


def urlopen(req, timeout: float):
    """urllib.request.urlopen, connecting as above."""
    global _opener
    if _opener is None:
        _opener = urllib.request.build_opener(_Handler())
    return _opener.open(req, timeout=timeout)
