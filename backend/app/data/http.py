"""Shared HTTP session for scraped sources, with a per-host concurrency gate and retries."""
from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timezone
from urllib.parse import urlparse

import requests

logger = logging.getLogger(__name__)

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
# Finviz blocks bursts; allow two requests at a time and pace them.
_HOST_LIMITS = {"finviz.com": 2}
_gates: dict[str, threading.BoundedSemaphore] = {}
_gates_lock = threading.Lock()
_session = requests.Session()
_session.headers.update({"User-Agent": USER_AGENT})


class FetchError(RuntimeError):
    pass


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _gate(host: str) -> threading.BoundedSemaphore:
    key = next((h for h in _HOST_LIMITS if host.endswith(h)), host)
    with _gates_lock:
        if key not in _gates:
            _gates[key] = threading.BoundedSemaphore(_HOST_LIMITS.get(key, 4))
        return _gates[key]


def get(url: str, *, timeout: float = 15, attempts: int = 3) -> requests.Response:
    """GET with retries (3 attempts, as in the reference) and a per-host concurrency limit."""
    host = urlparse(url).netloc
    last: Exception | None = None
    for attempt in range(attempts):
        try:
            with _gate(host):
                resp = _session.get(url, timeout=timeout)
                if host.endswith("finviz.com"):
                    time.sleep(0.4)
            if resp.status_code == 200 and resp.content:
                return resp
            last = FetchError(f"HTTP {resp.status_code} for {url}")
        except requests.RequestException as exc:
            last = exc
        if attempt < attempts - 1:
            time.sleep(1.5 * (attempt + 1))
    logger.warning("fetch failed after %d attempts: %s (%s)", attempts, url, last)
    raise FetchError(str(last))
