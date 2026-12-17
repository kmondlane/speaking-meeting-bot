"""A session's last_seen_at is refreshed at most every few minutes, not on
every request (app/middleware.py, TOUCH_INTERVAL)."""

# ruff: noqa: F811  (pytest fixtures imported from the flow tests)

from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from app import middleware
from app.middleware import COOKIE_NAME, TOUCH_INTERVAL, needs_touch
from tests.test_diadi_flow import client  # noqa: F401  (fixture)

NOW = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)


def test_a_session_seen_just_now_is_left_alone():
    assert not needs_touch(NOW.isoformat(), NOW)
    assert not needs_touch((NOW - TOUCH_INTERVAL + timedelta(seconds=1)).isoformat(), NOW)


def test_a_session_seen_a_while_ago_is_refreshed():
    assert needs_touch((NOW - TOUCH_INTERVAL).isoformat(), NOW)
    assert needs_touch((NOW - timedelta(days=3)).isoformat(), NOW)


def test_a_missing_or_unreadable_time_is_refreshed():
    assert needs_touch(None, NOW)
    assert needs_touch("", NOW)
    assert needs_touch("not a time", NOW)


def test_a_time_without_a_zone_is_read_as_utc():
    naive = (NOW - timedelta(minutes=1)).replace(tzinfo=None).isoformat()
    assert not needs_touch(naive, NOW)


def _last_seen(client, session_id):
    from core import database

    row = client.portal.call(database.get_user_session, session_id)
    return row["last_seen_at"]


def _age(client, session_id, by: timedelta):
    from core import database

    async def set_last_seen():
        db = database.get_db()
        when = (datetime.now(timezone.utc) - by).isoformat()
        await db.execute(
            "UPDATE user_sessions SET last_seen_at = ? WHERE id = ?", (when, session_id)
        )
        await db.commit()
        return when

    return client.portal.call(set_last_seen)


def test_polling_does_not_write_on_every_request(client):
    first = client.get("/talks")
    assert first.status_code == 200
    session_id = client.cookies.get(COOKIE_NAME)
    assert session_id

    real_touch = middleware.touch_user_session
    with patch.object(middleware, "touch_user_session", wraps=real_touch) as touch:
        for _ in range(5):
            assert client.get("/talks").status_code == 200
        assert touch.call_count == 0

        # Once last_seen_at is older than the interval, the next request
        # refreshes it, and the one after that doesn't again.
        stale = _age(client, session_id, TOUCH_INTERVAL + timedelta(minutes=1))
        assert client.get("/talks").status_code == 200
        assert client.get("/talks").status_code == 200
        assert touch.call_count == 1

    assert _last_seen(client, session_id) > stale


def test_the_same_session_keeps_working_across_requests(client):
    """Skipping the write never costs the browser its session."""
    client.get("/talks")
    session_id = client.cookies.get(COOKIE_NAME)
    for _ in range(3):
        response = client.get("/talks")
        assert response.status_code == 200
        # No new cookie: the session from the first visit is still the one.
        assert COOKIE_NAME not in response.headers.get("set-cookie", "")
    assert client.cookies.get(COOKIE_NAME) == session_id
