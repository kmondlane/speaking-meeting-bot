"""Small in-memory rate limits for Diadi's routes.

Diadi runs as a single instance (its live talks are held in memory), so a
per-process sliding window is enough to stop one browser or one address from
launching bots or sending email in bulk.
"""

import os
import time
from collections import defaultdict, deque
from threading import Lock
from typing import Deque, Dict, Iterable, Optional, Tuple

from fastapi import HTTPException, status

_WINDOWS: Dict[Tuple[str, str], Deque[float]] = defaultdict(deque)
_LOCK = Lock()
# Forget idle keys once there are this many, so the table can't grow forever.
_PRUNE_AT = 20_000
_LONGEST_WINDOW = 24 * 3600


def _prune(now: float) -> None:
    for key in [k for k, calls in _WINDOWS.items() if not calls or now - calls[-1] > _LONGEST_WINDOW]:
        del _WINDOWS[key]


def _limit(name: str, default: int) -> int:
    try:
        return int(os.getenv(f"DIADI_LIMIT_{name.upper()}", str(default)))
    except ValueError:
        return default


def hit(bucket: str, key: Optional[str], limit: int, window_seconds: int) -> bool:
    """Count one call; False when this key is over its limit for the window."""
    if not key or limit <= 0:
        return True
    now = time.monotonic()
    with _LOCK:
        if len(_WINDOWS) >= _PRUNE_AT:
            _prune(now)
        calls = _WINDOWS[(bucket, key)]
        while calls and now - calls[0] > window_seconds:
            calls.popleft()
        if len(calls) >= limit:
            return False
        calls.append(now)
        return True


def enforce(
    bucket: str,
    keys: Iterable[Tuple[str, Optional[str]]],
    *,
    default_per_hour: int,
    message: str,
    window_seconds: int = 3600,
) -> None:
    """Raise 429 when any of the keys (for example the session and the address)
    has used up this bucket. The limit can be changed with
    DIADI_LIMIT_<BUCKET> (calls per window)."""
    limit = _limit(bucket, default_per_hour)
    for kind, key in keys:
        # An address is shared by a household or office: allow it three times
        # what one browser gets.
        allowed = limit * 3 if kind == "ip" else limit
        if not hit(f"{bucket}:{kind}", key, allowed, window_seconds):
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=message,
                headers={"Retry-After": str(window_seconds // 6)},
            )


def under_total(bucket: str, default_per_hour: int) -> bool:
    """Count one use by the whole server, whoever asks; False when this hour's
    are used up. Changed with DIADI_LIMIT_<BUCKET>, like the others."""
    return hit(bucket, "all", _limit(bucket, default_per_hour), 3600)


def reset() -> None:
    """Forget every count (tests)."""
    with _LOCK:
        _WINDOWS.clear()
