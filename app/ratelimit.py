"""Small in-memory limits so a public demo can't run up the API bill."""

import os
import time
from collections import defaultdict, deque

PER_IP_PER_HOUR = int(os.getenv("RATE_LIMIT_PER_HOUR", "20"))
GLOBAL_PER_DAY = int(os.getenv("GLOBAL_LIMIT_PER_DAY", "300"))

_hits: dict[str, deque] = defaultdict(deque)
_day = {"start": time.time(), "count": 0}


def allow(ip: str, now: float | None = None) -> tuple[bool, str]:
    now = now or time.time()
    if now - _day["start"] > 86_400:
        _day.update(start=now, count=0)
    if _day["count"] >= GLOBAL_PER_DAY:
        return False, "The demo reached its daily question limit. Please come back tomorrow."
    q = _hits[ip]
    while q and now - q[0] > 3600:
        q.popleft()
    if len(q) >= PER_IP_PER_HOUR:
        return False, "You've asked a lot of questions this hour. Please try again later."
    q.append(now)
    _day["count"] += 1
    return True, ""


def reset() -> None:
    _hits.clear()
    _day.update(start=time.time(), count=0)
