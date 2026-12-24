"""urlopen that asks again.

One 503 from OBS turned a watcher run red and mailed a failure (2026-12-24). A
server that is briefly away is no finding: a read is repeated, and only a
lasting failure reaches the caller.
"""

import time
import urllib.error
import urllib.request

TRANSIENT = (408, 429, 500, 502, 503, 504)
PAUSES = (5, 20, 60)  # seconds


def urlopen(request, timeout=60):
    """urllib.request.urlopen for a read, repeated while the error may pass.

    Only an http(s) GET or HEAD is repeated: a write sent twice may act twice.
    """
    req = request if isinstance(request, urllib.request.Request) else urllib.request.Request(request)
    repeatable = req.type in ("http", "https") and req.get_method() in ("GET", "HEAD")
    for pause in PAUSES if repeatable else ():
        try:
            return urllib.request.urlopen(request, timeout=timeout)
        except urllib.error.HTTPError as e:
            if e.code not in TRANSIENT:
                raise
        except OSError:  # no answer at all: refused, reset, timed out
            pass
        time.sleep(pause)
    return urllib.request.urlopen(request, timeout=timeout)
