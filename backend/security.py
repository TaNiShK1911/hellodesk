"""Rate limiting and response hardening. In-memory and per-process: enough for one demo server, not a distributed limiter.

Client identity is the socket peer address. X-Forwarded-For is ignored unless TRUST_PROXY=1, because otherwise any
client could pick its own identity and dodge the limits.
"""
import time
from collections import defaultdict, deque

from backend.config import get_settings


class SlidingWindow:
    """Allow at most `limit` events per `window` seconds for each key."""

    def __init__(self) -> None:
        self.events: dict[str, deque[float]] = defaultdict(deque)

    def hit(self, key: str, limit: int, window: float) -> float | None:
        """Records an event. Returns None if allowed, else the seconds until the caller may retry."""
        now = time.monotonic()
        q = self.events[key]
        while q and now - q[0] > window:
            q.popleft()
        if len(q) >= limit:
            return max(0.1, window - (now - q[0]))
        q.append(now)
        if len(self.events) > 5000:  # bound memory: drop idle keys
            for k in [k for k, v in self.events.items() if not v or now - v[-1] > window]:
                del self.events[k]
        return None


rest_reads, rest_writes, ws_connects, ws_messages, retrains = (SlidingWindow() for _ in range(5))
ws_open: dict[str, int] = defaultdict(int)  # concurrent WebSocket calls per client


def client_ip(scope_client, headers) -> str:
    if get_settings().trust_proxy:
        forwarded = headers.get("x-forwarded-for", "")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return scope_client.host if scope_client else "unknown"


SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",  # API responses contain transcripts and phone numbers: never cache them
}
