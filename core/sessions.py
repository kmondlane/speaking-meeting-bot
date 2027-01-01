"""Browser sessions: who is asking, for how long, and on which devices.

Signed in, the cookie holds a random secret and the database only its SHA-256,
so a copy of the database (a backup, staging) can't open anyone's account.
Calls, people and notes made before signing in are kept under the row's own id,
and for a browser that never signed in the cookie is that id. The id of a
session without a hash is therefore as secret as a cookie: never log or answer
with it.

A signed-in session ends on the server, whatever the browser still holds:

- IDLE_LIMIT after it was last used, so a lost or forgotten device closes by
  itself;
- SIGN_IN_LIMIT after the emailed link, however much it is used;
- at once when it is signed out, here or from another device.

A browser that never signed in has no other way back to what it made, so its
session has none of these limits. Reasons for the numbers, and what was left
out: docs/diadi-sign-in.md.
"""

import hashlib
import re
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Iterable, Optional

from core import db_backup
from meetingbaas_pipecat.utils.logger import logger

IDLE_LIMIT = timedelta(days=30)
SIGN_IN_LIMIT = timedelta(days=180)
# How long a browser that never signed in keeps its cookie.
ANONYMOUS_COOKIE = timedelta(days=365)
# Deleting the account or changing its email needs a sign-in this new.
RECENT = timedelta(minutes=30)
# A page has requests on their way while it signs in or out. For this long the
# old cookie is answered as nobody's, without a new cookie that would land on
# top of the one just given.
HANDOVER = timedelta(minutes=2)
# How long a browser may still show a cookie from before these were hashed,
# after it was sent its new one.
MOVING = timedelta(minutes=10)

# Why a session ended. The last three weren't this browser's own doing, so its
# page is told (SIGNED_OUT_HEADER in app/middleware.py).
REPLACED = "replaced"
SIGNED_OUT = "signed_out"
REVOKED = "revoked"
EXPIRED = "expired"
DELETED = "deleted"
NOT_BY_THIS_BROWSER = frozenset({REVOKED, EXPIRED, DELETED})

_COLUMNS = (
    "id, created_at, last_seen_at, account_id, token_hash, ended_at, ended_why, browser, system"
)

# Whether a row of user_sessions has made anything that isn't an account's.
_OWN = (
    "EXISTS(SELECT 1 FROM talks WHERE owner_session_id = user_sessions.id "
    "AND json_extract(data, '$.owner_account_id') IS NULL) "
    "OR EXISTS(SELECT 1 FROM partners WHERE owner_session_id = user_sessions.id "
    "AND owner_account_id IS NULL) "
    "OR EXISTS(SELECT 1 FROM private_notes WHERE author = 'session:' || user_sessions.id) "
    "OR EXISTS(SELECT 1 FROM talk_files WHERE author = 'session:' || user_sessions.id)"
)

# Sign-ins from before cookies were hashed that were just given a new cookie:
# id -> (the new cookie, until when the old one still works).
_moving: dict[str, tuple[str, datetime]] = {}

# Live call pages open on each signed-in session, closed when it ends.
_followers: dict[str, set] = {}


@dataclass(frozen=True)
class Found:
    """What a cookie stands for. No session and no `ended`: it is unknown."""

    session: Optional[dict] = None
    ended: Optional[str] = None
    # Ended moments ago by this browser signing in or out.
    just_now: bool = False


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _when(value: Optional[str]) -> Optional[datetime]:
    try:
        at = datetime.fromisoformat(value or "")
    except ValueError:
        return None
    return at if at.tzinfo else at.replace(tzinfo=timezone.utc)


def _since(value: Optional[str], now: datetime) -> timedelta:
    """How long ago; for ever when there is no readable time."""
    at = _when(value)
    return now - at if at else timedelta.max


def over_limit(session: dict, now: datetime) -> bool:
    """Whether a signed-in session is past a limit."""
    return bool(session["account_id"]) and (
        _since(session["last_seen_at"], now) >= IDLE_LIMIT
        or _since(session["created_at"], now) >= SIGN_IN_LIMIT
    )


def cookie_age(session: dict, now: Optional[datetime] = None) -> timedelta:
    """How long the browser should keep this session's cookie. The server
    decides for itself; the cookie only has to last as long."""
    if not session["account_id"]:
        return ANONYMOUS_COOKIE
    return max(SIGN_IN_LIMIT - _since(session["created_at"], now or _now()), timedelta(0))


async def prepare(db) -> None:
    """Columns this module needs. Only added, never rewritten: the version
    before this one still runs on the same file, though it doesn't know the
    new cookies (docs/diadi-sign-in.md, "Sessions from before")."""
    cursor = await db.execute("PRAGMA table_info(user_sessions)")
    columns = {row[1] for row in await cursor.fetchall()}
    for column in (
        "token_hash", "ended_at", "ended_why", "ended_account_id", "browser", "system",
    ):
        if column not in columns:
            await db.execute(f"ALTER TABLE user_sessions ADD COLUMN {column} TEXT")
    await db.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_user_sessions_token ON user_sessions(token_hash)"
    )
    await db.execute(
        "CREATE INDEX IF NOT EXISTS idx_user_sessions_account ON user_sessions(account_id)"
    )


async def end_left_behind(db) -> None:
    """Run at every start, once every table is as this version knows it.

    A browser that signed in moved on to a new session, and its calls and
    people to the account. The session it came from opens them no longer,
    unless it has something of its own too: a browser that never got the
    answer to its sign-in goes on there, and has no other way to that."""
    await db.execute("CREATE INDEX IF NOT EXISTS idx_talk_files_author ON talk_files(author)")
    await db.execute(
        "UPDATE user_sessions SET ended_at = ?, ended_why = ? "
        f"WHERE account_id IS NULL AND ended_at IS NULL AND NOT ({_OWN}) AND id IN ("
        "SELECT owner_session_id FROM talks "
        "WHERE json_extract(data, '$.owner_account_id') IS NOT NULL "
        "UNION SELECT owner_session_id FROM partners WHERE owner_account_id IS NOT NULL "
        "UNION SELECT owner_session_id FROM partner_goals WHERE owner_account_id IS NOT NULL)",
        (_now().isoformat(), REPLACED),
    )


async def _one(where: str, value: str) -> Optional[dict]:
    from core.database import get_db

    cursor = await get_db().execute(
        f"SELECT {_COLUMNS} FROM user_sessions WHERE {where} = ?", (value,)
    )
    row = await cursor.fetchone()
    return dict(row) if row else None


async def by_id(session_id: Optional[str]) -> Optional[dict]:
    return await _one("id", session_id) if session_id else None


async def start(
    account_id: Optional[str] = None, user_agent: Optional[str] = None
) -> tuple[str, str]:
    """A new session: its id, and its cookie. Without an account that is the id
    itself: such a browser has no other way back to its calls, so its cookie
    must also open them in the version before this one (docs/diadi-sign-in.md,
    "Sessions from before")."""
    from core.database import get_db

    session_id = str(uuid.uuid4())
    token = secrets.token_urlsafe(32) if account_id else session_id
    kept = _hash(token) if account_id else None
    browser, system = device_of(user_agent) if account_id else (None, None)
    now = _now().isoformat()
    db = get_db()
    await db.execute(
        "INSERT INTO user_sessions "
        "(id, created_at, last_seen_at, account_id, token_hash, browser, system) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (session_id, now, now, account_id, kept, browser, system),
    )
    await db.commit()
    return session_id, token


async def find(cookie: Optional[str], now: Optional[datetime] = None) -> Found:
    """The session a cookie opens, ending it first if it is past a limit."""
    if not cookie:
        return Found()
    now = now or _now()
    session = await _one("token_hash", _hash(cookie))
    if not session:
        # Never signed in, or signed in before cookies were hashed: there the
        # cookie is the id. An id with a hash beside it opens nothing, but for
        # the browser that is being given its new cookie right now. That new
        # cookie starts with the id, so that it still opens its session when
        # the server has to go back to a copy from before the change (move).
        # Its hash may also have been written between these two looks, by a
        # request beside this one.
        session = await _one("id", cookie.partition(".")[0])
        if session and session["token_hash"] not in (None, _hash(cookie)):
            _token, until = _moving.get(cookie, ("", now))
            if until <= now:
                return Found()
    if not session:
        return Found()
    if session["ended_at"]:
        why = session["ended_why"]
        recent = _since(session["ended_at"], now) < HANDOVER
        return Found(ended=why, just_now=recent and why not in NOT_BY_THIS_BROWSER)
    if over_limit(session, now):
        await end([session["id"]], EXPIRED)
        return Found(ended=EXPIRED)
    return Found(session=session)


async def move(session: dict, cookie: str, user_agent: Optional[str] = None) -> Optional[str]:
    """The new cookie for a sign-in from before they were hashed, or None when
    it needs none. Nobody is signed out: the session stays, and every request
    that left with the old cookie gets the same new one.

    A deploy starts the server a few times in a row, each time from a copy that
    can be a minute old, so the hash written here may be gone again when the
    new cookie comes back. It is then written once more. Until it is there the
    id alone opens the session anyway, so this lets nobody else in."""
    if not session["account_id"]:
        return None
    old, now = session["id"], _now()
    if cookie != old:
        if not session["token_hash"]:
            await _keep_hash(old, cookie, user_agent)
        return None
    for gone in [i for i, (_token, until) in _moving.items() if until <= now]:
        del _moving[gone]
    if old in _moving:
        return _moving[old][0]
    if session["token_hash"]:
        return None
    token = f"{old}.{secrets.token_urlsafe(32)}"
    # Before anything is awaited, so requests side by side agree on it.
    _moving[old] = (token, now + MOVING)
    try:
        await _keep_hash(old, token, user_agent)
    except Exception:
        _moving.pop(old, None)
        raise
    return token


async def _keep_hash(session_id: str, cookie: str, user_agent: Optional[str]) -> None:
    from core.database import get_db

    db = get_db()
    await db.execute(
        "UPDATE user_sessions SET token_hash = ?, browser = ?, system = ? "
        "WHERE id = ? AND token_hash IS NULL",
        (_hash(cookie), *device_of(user_agent), session_id),
    )
    await db.commit()


async def touch(session_id: str) -> None:
    """Note that a session was used just now."""
    from core.database import get_db

    db = get_db()
    await db.execute(
        "UPDATE user_sessions SET last_seen_at = ? WHERE id = ?",
        (_now().isoformat(), session_id),
    )
    await db.commit()


async def end(session_ids: Iterable[Optional[str]], why: str) -> int:
    """End sessions on the server; returns how many were still open. The row
    stays, because calls refer to it, but its cookie opens nothing any more.
    The account comes off it too, so the version before this one, which
    doesn't know ended_at, wouldn't let it in either."""
    from core.database import get_db

    db, now, ended = get_db(), _now().isoformat(), 0
    for session_id in {i for i in session_ids if i}:
        cursor = await db.execute(
            "UPDATE user_sessions SET ended_at = ?, ended_why = ?, "
            "ended_account_id = account_id, account_id = NULL "
            "WHERE id = ? AND ended_at IS NULL",
            (now, why, session_id),
        )
        ended += cursor.rowcount
        if why in (REVOKED, DELETED):
            # Nor may a device sent away still move the account to an address
            # it asked for.
            await db.execute(
                "DELETE FROM sign_in_tokens WHERE requested_by_session = ? "
                "AND account_id IS NOT NULL AND used_at IS NULL",
                (session_id,),
            )
    await db.commit()
    if ended and why != EXPIRED:
        # Or a restart from an older copy would open it again.
        db_backup.soon()
    for session_id in {i for i in session_ids if i}:
        await _close_followers(session_id)
    return ended


# =============================================================================
# Your devices
# =============================================================================


def device_id(session_id: str) -> str:
    """What the page calls a device. Not the id itself: for a sign-in that
    hasn't been back since cookies were hashed, the id still is its cookie."""
    return hashlib.sha256(f"device:{session_id}".encode()).hexdigest()[:20]


async def on_account(account_id: str) -> list[dict]:
    """Where an account is signed in, the latest used first."""
    from core.database import get_db

    now = _now()
    cursor = await get_db().execute(
        f"SELECT {_COLUMNS} FROM user_sessions "
        "WHERE account_id = ? AND ended_at IS NULL ORDER BY last_seen_at DESC",
        (account_id,),
    )
    rows = [dict(row) for row in await cursor.fetchall()]
    return [row for row in rows if not over_limit(row, now)]


async def end_others(account_id: str, keep: Iterable[Optional[str]]) -> int:
    """Sign an account out everywhere but the sessions kept, those past a limit
    that haven't been back since included."""
    from core.database import get_db

    kept = set(keep)
    cursor = await get_db().execute(
        "SELECT id FROM user_sessions WHERE account_id = ? AND ended_at IS NULL", (account_id,)
    )
    return await end(
        [row["id"] for row in await cursor.fetchall() if row["id"] not in kept], REVOKED
    )


async def is_recent(session_id: Optional[str]) -> bool:
    """Whether this browser signed in with an emailed link just now."""
    session = await by_id(session_id)
    return bool(
        session
        and session["account_id"]
        and not session["ended_at"]
        and _since(session["created_at"], _now()) < RECENT
    )


async def has_its_own(session_id: Optional[str]) -> bool:
    """Whether a browser that isn't signed in has made anything: calls,
    people, or private preparation as someone invited."""
    if not session_id:
        return False
    from core.database import get_db

    cursor = await get_db().execute(
        f"SELECT {_OWN} FROM user_sessions WHERE id = ?", (session_id,)
    )
    row = await cursor.fetchone()
    return bool(row and row[0])


# The first that matches names it: most browsers also say they are Chrome or
# Safari, and Android also says Linux.
_BROWSERS = (
    (r"Edg(e|A|iOS)?/", "Edge"),
    (r"OPR/|Opera", "Opera"),
    (r"SamsungBrowser/", "Samsung Internet"),
    (r"Firefox/|FxiOS/", "Firefox"),
    (r"Chrome/|CriOS/", "Chrome"),
    (r"Version/.*Safari/", "Safari"),
)
_SYSTEMS = (
    (r"iPhone|iPod", "iPhone"),
    (r"iPad", "iPad"),
    (r"Android", "Android"),
    (r"Windows", "Windows"),
    (r"CrOS", "ChromeOS"),
    (r"Macintosh|Mac OS X", "Mac"),
    (r"Linux|X11", "Linux"),
)


def device_of(user_agent: Optional[str]) -> tuple[Optional[str], Optional[str]]:
    """The browser and system a User-Agent names. Only these two words are
    kept: no version, model or address."""

    def first(names) -> Optional[str]:
        return next((name for sign, name in names if re.search(sign, user_agent or "")), None)

    return first(_BROWSERS), first(_SYSTEMS)


# =============================================================================
# Live pages
# =============================================================================


def follow(session_id: Optional[str], websocket) -> None:
    if session_id:
        _followers.setdefault(session_id, set()).add(websocket)


def unfollow(session_id: Optional[str], websocket) -> None:
    left = _followers.get(session_id or "")
    if left is not None:
        left.discard(websocket)
        if not left:
            del _followers[session_id]


async def _close_followers(session_id: str) -> None:
    """A device that was signed out stops hearing a call it had open. One that
    only signed in again connects by itself with its new cookie."""
    for websocket in list(_followers.get(session_id, ())):
        try:
            await websocket.close(code=4003, reason="Signed out")
        except Exception as exc:
            logger.debug(f"[DIADI] A live page was already closed: {type(exc).__name__}")
