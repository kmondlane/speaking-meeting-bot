"""Staying signed in, and being signed out (core/sessions.py)."""

# ruff: noqa: F811  (pytest fixtures imported from the flow tests)

import asyncio
import sqlite3
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import pytest

from core import sessions

COOKIE = "diadi_session"
CHROME = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/143.0.0.0 Safari/537.36"
)
IPHONE = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 19_1 like Mac OS X) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/19.1 Mobile/15E148 Safari/604.1"
)

from tests.test_diadi_flow import (  # noqa: E402,F401  (fixtures and helpers)
    _another_browser,
    _create_talk,
    _sign_in,
    client,
    many_links,
)


def _run(client, sql, *values):
    from core.database import get_db

    async def run():
        cursor = await get_db().execute(sql, values)
        rows = [tuple(row) for row in await cursor.fetchall()]
        await get_db().commit()
        return rows

    return client.portal.call(run)


def _row(client, browser):
    return client.portal.call(sessions.find, browser.cookies.get(COOKIE)).session


def _ago(**by) -> str:
    return (datetime.now(timezone.utc) - timedelta(**by)).isoformat()


def _with_cookie(client, cookie):
    """Another browser showing a cookie it copied, or kept from before."""
    browser = _another_browser(client)
    browser.cookies.set(COOKIE, cookie, domain="testserver.local", path="/")
    return browser


def _me(browser) -> dict:
    return browser.get("/auth/me").json()


def _token(asked) -> str:
    return parse_qs(urlparse(asked.json()["dev_link"]).query)["token"][0]


# --- what the cookie is ------------------------------------------------------


def test_the_cookie_is_a_secret_the_database_never_holds(client, many_links):
    client.get("/auth/me")
    before = client.cookies.get(COOKIE)
    asked = client.post("/auth/sign-in", json={"email": "ana@example.com"})
    signed_in = client.post("/auth/verify", json={"token": _token(asked)})
    cookie = client.cookies.get(COOKIE)
    assert cookie != before and len(cookie) >= 43

    given = signed_in.headers["set-cookie"].lower()
    assert "httponly" in given and "samesite=lax" in given and "path=/" in given
    assert f"max-age={int(sessions.SIGN_IN_LIMIT.total_seconds())}" in given

    from core import database

    everything = "\n".join(sqlite3.connect(database.DB_PATH).iterdump())
    assert _row(client, client)["id"] in everything
    assert cookie not in everything
    # And what it does hold opens nothing: nor does the cookie from before.
    row = _row(client, client)
    for kept in (row["id"], row["token_hash"], f"{row['id']}.x", f"{row['id']}.", before):
        assert _me(_with_cookie(client, kept))["signed_in"] is False


def test_a_cookie_from_before_signing_in_never_carries_the_account(client, many_links):
    client.get("/auth/me")
    before = client.cookies.get(COOKIE)
    _sign_in(client, "ana@example.com")
    assert _me(_with_cookie(client, before))["signed_in"] is False
    assert _me(client)["signed_in"] is True


def test_signing_out_ends_the_session_on_the_server(client, many_links):
    _sign_in(client, "ana@example.com")
    call = _create_talk(client)
    copied = client.cookies.get(COOKIE)
    client.post("/auth/sign-out")
    thief = _with_cookie(client, copied)
    assert _me(thief)["signed_in"] is False
    assert thief.get(f"/talks/{call}").status_code == 403


def test_a_request_still_on_its_way_does_not_undo_signing_in(client, many_links):
    client.get("/auth/me")
    before = client.cookies.get(COOKIE)
    _sign_in(client, "ana@example.com")
    late = _with_cookie(client, before).get("/auth/me")
    assert "set-cookie" not in late.headers
    assert "x-diadi-signed-out" not in late.headers
    # Much later, a browser that never got its new cookie starts over.
    _run(client, "UPDATE user_sessions SET ended_at = ?", _ago(hours=1))
    assert COOKIE in _with_cookie(client, before).get("/auth/me").headers["set-cookie"]


# --- how long it lasts -------------------------------------------------------


def _age(client, browser, **when):
    for column, at in when.items():
        _run(
            client,
            f"UPDATE user_sessions SET {column} = ? WHERE id = ?",
            at,
            _row(client, browser)["id"],
        )


def test_a_session_renews_while_it_is_used(client, many_links):
    _sign_in(client, "ana@example.com")
    for _ in range(3):
        _age(client, client, last_seen_at=_ago(days=29))
        assert _me(client)["signed_in"] is True
        # Used, so the 30 days start again.
        assert _row(client, client)["last_seen_at"] > _ago(minutes=1)


@pytest.mark.parametrize(
    "when",
    [
        {"last_seen_at": lambda: _ago(days=30, minutes=1)},
        # However much it is used.
        {"created_at": lambda: _ago(days=180, minutes=1)},
        {"last_seen_at": lambda: "not a time"},
    ],
)
def test_a_session_past_a_limit_is_over_on_the_server(client, many_links, when):
    _sign_in(client, "ana@example.com")
    call = _create_talk(client)
    cookie = client.cookies.get(COOKIE)
    _age(client, client, **{column: at() for column, at in when.items()})

    answer = client.get(f"/talks/{call}")
    assert answer.status_code == 403
    assert answer.headers["x-diadi-signed-out"] == "1"
    assert _me(_with_cookie(client, cookie))["signed_in"] is False
    # Said once: after that it is just a browser that isn't signed in.
    assert "x-diadi-signed-out" not in client.get("/auth/me").headers

    # Nothing is lost by it.
    _sign_in(client, "ana@example.com")
    assert client.get(f"/talks/{call}").status_code == 200


def test_a_browser_that_never_signed_in_keeps_what_it_made(client):
    call = _create_talk(client)
    _age(client, client, created_at=_ago(days=300), last_seen_at=_ago(days=200))
    assert client.get(f"/talks/{call}").status_code == 200


# --- sessions from before cookies were hashed ---------------------------------


def _from_before(client, session_id="0b1f7c1e-aaaa-4bbb-8ccc-0123456789ab", account=None):
    """A row as the version before wrote it, whose id is the browser's cookie."""
    now = _ago(days=2)
    _run(
        client,
        "INSERT INTO user_sessions (id, created_at, last_seen_at) VALUES (?, ?, ?)",
        session_id, now, now,
    )
    _run(client, "UPDATE user_sessions SET account_id = ? WHERE id = ?", account, session_id)
    return session_id


def test_nobody_is_signed_out_by_the_change(client, many_links):
    _sign_in(client, "ana@example.com")
    account = _row(client, client)["account_id"]
    old = _from_before(client, account=account)

    laptop = _with_cookie(client, old)
    laptop.headers["user-agent"] = CHROME
    first = laptop.get("/auth/me")
    assert first.json()["signed_in"] is True
    new = first.headers["set-cookie"].split(";")[0].removeprefix(f"{COOKIE}=")
    assert new != old
    # The rest of its 180 days, not all of them again.
    lasts = int(first.headers["set-cookie"].lower().split("max-age=")[1].split(";")[0])
    assert 177 * 86400 < lasts <= 178 * 86400

    # Requests that left with the old cookie get the same new one.
    late = _with_cookie(client, old).get("/auth/me")
    assert late.json()["signed_in"] is True and new in late.headers["set-cookie"]

    settled = _with_cookie(client, new)
    assert _me(settled)["signed_in"] is True
    assert "set-cookie" not in settled.get("/auth/me").headers
    shown = settled.get("/auth/devices").json()["devices"]
    assert [d["system"] for d in shown if d["this_device"]] == ["Windows"]

    # Soon after, the old cookie opens nothing: it stands in the database.
    token, _until = sessions._moving[old]
    sessions._moving[old] = (token, datetime.now(timezone.utc) - timedelta(seconds=1))
    assert _me(_with_cookie(client, old))["signed_in"] is False
    assert _me(settled)["signed_in"] is True


def test_a_new_cookie_outlives_a_copy_from_before_it_was_given(client, many_links):
    """A deploy starts the server again from a copy up to a minute old."""
    _sign_in(client, "ana@example.com")
    account = _row(client, client)["account_id"]
    old = _from_before(client, account=account)
    first = _with_cookie(client, old)
    first.headers["user-agent"] = IPHONE
    assert _me(first)["signed_in"] is True
    new = first.cookies.get(COOKIE)
    assert new != old

    def back_to_the_copy():
        _run(
            client,
            "UPDATE user_sessions SET token_hash = NULL, browser = NULL, system = NULL WHERE id = ?",
            old,
        )
        sessions._moving.clear()

    # More than once: the deploy starts it three times.
    for _ in range(2):
        back_to_the_copy()
        again = _with_cookie(client, new)
        again.headers["user-agent"] = IPHONE
        answer = again.get("/auth/me")
        assert answer.json()["signed_in"] is True
        assert "set-cookie" not in answer.headers
        row = _run(client, "SELECT token_hash, system FROM user_sessions WHERE id = ?", old)
        assert row == [(sessions._hash(new), "iPhone")]
        # From here on the id opens nothing again, alone or with a guess.
        for guess in (old, f"{old}.", f"{old}.{'A' * 43}"):
            assert _me(_with_cookie(client, guess))["signed_in"] is False
    # And signing it out holds.
    client.post("/auth/devices/sign-out-others")
    assert _me(_with_cookie(client, new))["signed_in"] is False


def test_requests_side_by_side_after_a_restart_all_stay_signed_in(client, many_links):
    """An open page asks several things at once. One of them writes the hash
    again while another is between its two looks."""
    _sign_in(client, "ana@example.com")
    old = _from_before(client, account=_row(client, client)["account_id"])
    first = _with_cookie(client, old)
    _me(first)
    new = first.cookies.get(COOKIE)

    async def one(after):
        for _ in range(after):
            await asyncio.sleep(0)
        found = await sessions.find(new)
        if found.session:
            await sessions.move(found.session, new)
        return bool(found.session)

    async def page():
        return await asyncio.gather(*(one(n) for n in range(12)))

    async def written_between():
        """The same, with the other request's turn in the worst place."""
        look, turns = sessions._one, []

        async def slow(where, value):
            row = await look(where, value)
            if where == "token_hash" and not turns:
                turns.append(1)
                await sessions._keep_hash(old, new, None)
            return row

        sessions._one = slow
        try:
            return bool((await sessions.find(new)).session) and bool(turns)
        finally:
            sessions._one = look

    for ask in (page, written_between):
        _run(client, "UPDATE user_sessions SET token_hash = NULL WHERE id = ?", old)
        sessions._moving.clear()
        answers = client.portal.call(ask)
        assert answers is True or all(answers)


def test_a_browser_with_no_account_keeps_the_cookie_it_has(client):
    """It has no other way to its calls, so the version before must know it."""
    old = _from_before(client)
    browser = _with_cookie(client, old)
    call = _create_talk(browser)
    assert _run(client, "SELECT owner_session_id FROM talks WHERE id = ?", call) == [(old,)]
    assert "set-cookie" not in browser.get(f"/talks/{call}").headers
    assert browser.cookies.get(COOKIE) == old

    new = _another_browser(client)
    call = _create_talk(new)
    assert _run(client, "SELECT owner_session_id FROM talks WHERE id = ?", call) == [
        (new.cookies.get(COOKIE),)
    ]


def test_an_id_never_opens_an_account(client, many_links):
    """Signing in starts a session with a secret, whatever cookie came before."""
    old = _from_before(client)
    browser = _with_cookie(client, old)
    call = _create_talk(browser)
    _sign_in(browser, "ana@example.com")
    assert browser.get(f"/talks/{call}").status_code == 200
    thief = _with_cookie(client, old)
    assert _me(thief)["signed_in"] is False
    assert thief.get(f"/talks/{call}").status_code == 403
    assert _run(
        client, "SELECT COUNT(*) FROM user_sessions WHERE account_id IS NOT NULL AND token_hash IS NULL"
    ) == [(0,)]


def _started_before_signing_in_ended(client, browser):
    """Sign in with a call made first, then leave its session open, as the
    version before did. Returns the cookie from then, and the call."""
    call = _create_talk(browser)
    cookie = browser.cookies.get(COOKIE)
    _sign_in(browser, "ana@example.com")
    _run(client, "UPDATE user_sessions SET ended_at = NULL, ended_why = NULL WHERE id = ?", cookie)
    return cookie, call


def test_a_session_that_gave_its_calls_to_an_account_ends_at_the_next_start(client, many_links):
    from core.database import get_db

    cookie, call = _started_before_signing_in_ended(client, client)
    guest = _another_browser(client)
    theirs = _create_talk(guest)
    # This one never got the answer to its sign-in, and went on as it was.
    before, _ = _started_before_signing_in_ended(client, _another_browser(client))
    goes_on = _with_cookie(client, before)
    later = _create_talk(goes_on)
    assert _with_cookie(client, cookie).get(f"/talks/{call}").status_code == 200

    async def start_again():
        await sessions.end_left_behind(get_db())
        await get_db().commit()

    client.portal.call(start_again)
    assert _with_cookie(client, cookie).get(f"/talks/{call}").status_code == 403
    # The account keeps the call, and a browser without one keeps its own.
    assert client.get(f"/talks/{call}").status_code == 200
    assert guest.get(f"/talks/{theirs}").status_code == 200
    assert goes_on.get(f"/talks/{later}").status_code == 200


def test_signing_out_without_an_account_keeps_the_way_to_its_calls(client):
    call = _create_talk(client)
    answer = client.post("/auth/sign-out")
    assert answer.status_code == 200 and "set-cookie" not in answer.headers
    assert client.get(f"/talks/{call}").status_code == 200


# --- other sites ---------------------------------------------------------------


@pytest.mark.parametrize(
    "method, path",
    [
        ("POST", "/auth/sign-out"),
        ("POST", "/auth/verify"),
        ("POST", "/auth/devices/sign-out-others"),
        ("POST", "/talks"),
        ("DELETE", "/auth/me"),
    ],
)
def test_a_page_of_another_site_changes_nothing(client, many_links, method, path):
    _sign_in(client, "ana@example.com")
    elsewhere = {"sec-fetch-site": "cross-site", "sec-fetch-mode": "navigate"}
    # As a browser sends it: without the cookie. And with it, for good measure.
    for browser in (_another_browser(client), client):
        refused = browser.request(method, path, headers=elsewhere)
        assert refused.status_code == 403
        assert "set-cookie" not in refused.headers
    assert _me(client)["signed_in"] is True


def test_links_from_other_sites_and_diadis_own_pages_still_work(client, many_links):
    _sign_in(client, "ana@example.com")
    assert client.get("/auth/me", headers={"sec-fetch-site": "cross-site"}).json()["signed_in"]
    for own in ("same-origin", "same-site", "none"):
        renamed = client.patch("/auth/me", json={"name": "Ana"}, headers={"sec-fetch-site": own})
        assert renamed.status_code == 200


@pytest.mark.parametrize("origin", ["https://elsewhere.example", "null"])
def test_an_older_browser_is_known_by_its_origin(client, monkeypatch, origin):
    """It sends no Sec-Fetch-Site, and leaves the cookie out (SameSite)."""
    monkeypatch.setenv("DIADI_APP_URL", "https://diadi.example.com")
    for method, path in (("POST", "/auth/sign-out"), ("POST", "/talks"), ("DELETE", "/auth/me")):
        refused = _another_browser(client).request(method, path, headers={"origin": origin})
        assert refused.status_code == 403
        assert "set-cookie" not in refused.headers
    # With its cookie it is no call from elsewhere, whatever passed it on.
    client.get("/auth/me")
    assert client.post("/auth/sign-out", headers={"origin": origin}).status_code == 200


@pytest.mark.parametrize(
    "headers",
    [
        {},  # not a browser's page
        {"origin": "https://diadi.example.com"},
        {"origin": "http://testserver"},
        # Another name of the web app, as its /api passes it on.
        {"origin": "https://second.example", "x-forwarded-host": "second.example"},
    ],
)
def test_diadis_own_pages_work_in_an_older_browser(client, monkeypatch, headers):
    monkeypatch.setenv("DIADI_APP_URL", "https://diadi.example.com")
    browser = _another_browser(client)
    assert browser.post("/auth/sign-out", headers={"host": "testserver", **headers}).status_code == 200


def test_an_older_database_is_only_added_to_and_the_version_before_still_runs(
    tmp_path, monkeypatch
):
    from core import database

    path = tmp_path / "older.db"
    old = sqlite3.connect(path)
    old.executescript(
        """
        CREATE TABLE user_sessions (id TEXT PRIMARY KEY, created_at TEXT NOT NULL,
            last_seen_at TEXT NOT NULL, metadata TEXT, account_id TEXT);
        CREATE TABLE accounts (id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE, name TEXT,
            created_at TEXT NOT NULL);
        CREATE TABLE talks (id TEXT PRIMARY KEY,
            owner_session_id TEXT NOT NULL REFERENCES user_sessions(id), data TEXT NOT NULL,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
        INSERT INTO accounts VALUES ('a_ana', 'ana@example.com', 'Ana', '2026-12-01T00:00:00+00:00');
        INSERT INTO user_sessions VALUES
            ('s-ana', '2026-12-01T00:00:00+00:00', '2026-12-30T00:00:00+00:00', NULL, 'a_ana'),
            ('s-guest', '2026-12-02T00:00:00+00:00', '2026-12-03T00:00:00+00:00', 'm', NULL);
        INSERT INTO talks VALUES ('t1', 's-guest', '{"title": "Call with Bo"}', 'x', 'y');
        """
    )
    before = {
        table: old.execute(f"SELECT * FROM {table} ORDER BY id").fetchall()
        for table in ("user_sessions", "accounts", "talks")
    }
    old.close()
    monkeypatch.setattr(database, "DB_PATH", str(path))
    now = datetime(2026, 12, 31, tzinfo=timezone.utc)

    async def upgrade_and_use():
        for _ in range(2):  # a second start changes nothing
            await database.init_db()
            await database.close_db()
        kept = sqlite3.connect(path)
        for table, rows in before.items():
            columns = ", ".join(
                c[1] for c in kept.execute(f"PRAGMA table_info({table})").fetchall()
            ).split(", ")[: len(rows[0])]
            now_rows = kept.execute(
                f"SELECT {', '.join(columns)} FROM {table} ORDER BY id"
            ).fetchall()
            assert now_rows == rows, table
        kept.close()

        await database.init_db()
        try:
            found = await sessions.find("s-ana", now)
            assert found.session["account_id"] == "a_ana"
            _id, token = await sessions.start("a_ana", CHROME)
            guest, guest_token = await sessions.start()
            assert (await sessions.find(guest_token)).session["id"] == guest
            gone, gone_token = await sessions.start("a_ana", IPHONE)
            await sessions.end([gone], sessions.REVOKED)
            return token, gone, gone_token, guest_token
        finally:
            await database.close_db()

    token, gone, gone_token, guest_token = asyncio.run(upgrade_and_use())

    # The version before this one, on the same file: its own statements.
    back = sqlite3.connect(path)
    back.execute("PRAGMA foreign_keys=ON")
    look = "SELECT id, created_at, last_seen_at, account_id FROM user_sessions WHERE id = ?"
    assert back.execute(look, ("s-ana",)).fetchone()[3] == "a_ana"
    # It doesn't know the new cookies: those people sign in again there.
    assert back.execute(look, (token,)).fetchone() is None
    # Someone without an account goes on, whichever version they started in.
    for cookie in ("s-guest", guest_token):
        assert back.execute(look, (cookie,)).fetchone()[0] == cookie
    # Nobody who was signed out gets back in.
    assert back.execute(look, (gone,)).fetchone()[3] is None
    assert back.execute(look, (gone_token,)).fetchone() is None
    back.execute(
        "INSERT INTO user_sessions (id, created_at, last_seen_at) VALUES ('s-new', 'a', 'b')"
    )
    back.execute("UPDATE user_sessions SET account_id = 'a_ana' WHERE id = 's-new'")
    back.execute("INSERT INTO talks VALUES ('t2', 's-new', '{}', 'x', 'y')")
    assert back.execute("SELECT owner_session_id FROM talks WHERE id = 't1'").fetchone() == (
        "s-guest",
    )
    back.commit()
    assert back.execute("PRAGMA foreign_key_check").fetchall() == []
    back.close()


# --- your devices ------------------------------------------------------------


def _device(client, email, user_agent):
    browser = _another_browser(client)
    browser.headers["user-agent"] = user_agent
    _sign_in(browser, email)
    return browser


def test_you_see_your_devices_and_can_sign_one_out(client, many_links):
    laptop = _device(client, "ana@example.com", CHROME)
    phone = _device(client, "ana@example.com", IPHONE)
    other = _device(client, "bo@example.com", IPHONE)

    shown = laptop.get("/auth/devices").json()["devices"]
    assert [(d["browser"], d["system"], d["this_device"]) for d in shown] == [
        ("Chrome", "Windows", True),
        ("Safari", "iPhone", False),
    ]
    # Nothing on the page is, or leads to, a cookie.
    ids = {_row(client, b)["id"] for b in (laptop, phone)}
    assert not ids & {d["id"] for d in shown}

    # Not your own through here, and never anyone else's.
    assert laptop.delete(f"/auth/devices/{shown[0]['id']}").status_code == 400
    theirs = other.get("/auth/devices").json()["devices"][0]["id"]
    assert laptop.delete(f"/auth/devices/{theirs}").status_code == 200
    assert _me(other)["signed_in"] is True

    left = laptop.delete(f"/auth/devices/{shown[1]['id']}").json()["devices"]
    assert [d["this_device"] for d in left] == [True]
    told = phone.get("/auth/me")
    assert told.json()["signed_in"] is False
    assert told.headers["x-diadi-signed-out"] == "1"
    assert _me(laptop)["signed_in"] is True


def test_sign_out_everywhere_else(client, many_links):
    here = _device(client, "ana@example.com", CHROME)
    others = [_device(client, "ana@example.com", IPHONE) for _ in range(3)]
    left = here.post("/auth/devices/sign-out-others").json()["devices"]
    assert len(left) == 1 and left[0]["this_device"]
    assert [_me(b)["signed_in"] for b in others] == [False] * 3
    assert _me(here)["signed_in"] is True


def test_everywhere_else_includes_a_device_past_a_limit(client, many_links):
    """It opens nothing here, but the version before knows no limits."""
    laptop = _device(client, "ana@example.com", CHROME)
    phone = _device(client, "ana@example.com", IPHONE)
    gone = _row(client, phone)["id"]
    _age(client, phone, last_seen_at=_ago(days=31))
    laptop.post("/auth/devices/sign-out-others")
    assert _run(client, "SELECT account_id, ended_why FROM user_sessions WHERE id = ?", gone) == [
        (None, sessions.REVOKED)
    ]


def test_signing_out_asks_for_a_copy_of_the_database_right_away(client, many_links, monkeypatch):
    """Or a restart from an older copy would let the device back in."""
    asked = []
    monkeypatch.setattr(sessions.db_backup, "soon", lambda: asked.append(1))
    laptop = _device(client, "ana@example.com", CHROME)
    _device(client, "ana@example.com", IPHONE)
    asked.clear()
    for _ in range(2):  # the second time there is nobody left to sign out
        laptop.post("/auth/devices/sign-out-others")
        assert len(asked) == 1
    laptop.post("/auth/sign-out")
    assert len(asked) == 2


def test_a_new_email_and_a_deleted_account_are_copied_right_away(client, many_links, monkeypatch):
    """With one device too, and only once the change is there to be copied."""
    from core import database

    seen = []

    def soon():
        file = sqlite3.connect(database.DB_PATH)
        seen.append([email for (email,) in file.execute("SELECT email FROM accounts")])
        file.close()

    _sign_in(client, "ana@example.com")
    monkeypatch.setattr(sessions.db_backup, "soon", soon)
    asked = client.post("/auth/email", json={"email": "ana@new.example"})
    client.post("/auth/verify", json={"token": _token(asked)})
    assert seen[-1] == ["ana@new.example"]
    assert client.delete("/auth/me").status_code == 204
    assert seen[-1] == []


def test_devices_are_for_whoever_is_signed_in(client, many_links):
    assert client.get("/auth/devices").status_code == 401
    assert client.post("/auth/devices/sign-out-others").status_code == 401
    assert client.delete("/auth/devices/x").status_code == 401


def test_a_device_past_a_limit_is_not_listed(client, many_links):
    laptop = _device(client, "ana@example.com", CHROME)
    phone = _device(client, "ana@example.com", IPHONE)
    _age(client, phone, last_seen_at=_ago(days=31))
    assert len(laptop.get("/auth/devices").json()["devices"]) == 1


def test_a_device_signed_out_stops_hearing_a_call(client, many_links):
    from starlette.websockets import WebSocketDisconnect

    laptop = _device(client, "ana@example.com", CHROME)
    phone = _device(client, "ana@example.com", IPHONE)
    call = _create_talk(laptop)
    with phone.websocket_connect(f"/talks/{call}/events") as live:
        assert live.receive_json()["type"] == "session_state"
        laptop.post("/auth/devices/sign-out-others")
        with pytest.raises(WebSocketDisconnect) as closed:
            live.receive_json()
        assert closed.value.code == 4003
    with phone.websocket_connect(f"/talks/{call}/events") as again:
        with pytest.raises(WebSocketDisconnect):
            again.receive_json()


@pytest.mark.parametrize(
    "user_agent, expected",
    [
        (CHROME, ("Chrome", "Windows")),
        (IPHONE, ("Safari", "iPhone")),
        (CHROME + " Edg/143.0.0.0", ("Edge", "Windows")),
        (CHROME + " OPR/128.0.0.0", ("Opera", "Windows")),
        ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:146.0) Gecko/20100101 Firefox/146.0",
         ("Firefox", "Mac")),
        ("Mozilla/5.0 (Linux; Android 16; K) AppleWebKit/537.36 (KHTML, like Gecko) "
         "Chrome/143.0.0.0 Mobile Safari/537.36", ("Chrome", "Android")),
        ("Mozilla/5.0 (Linux; Android 16; K) AppleWebKit/537.36 (KHTML, like Gecko) "
         "SamsungBrowser/29.0 Chrome/136.0.0.0 Mobile Safari/537.36",
         ("Samsung Internet", "Android")),
        ("Mozilla/5.0 (iPhone; CPU iPhone OS 19_1 like Mac OS X) AppleWebKit/605.1.15 "
         "(KHTML, like Gecko) CriOS/143.0.0.0 Mobile/15E148 Safari/604.1", ("Chrome", "iPhone")),
        ("curl/8.5.0", (None, None)),
        ("", (None, None)),
        (None, (None, None)),
    ],
)
def test_a_device_is_named_by_its_browser_and_system(user_agent, expected):
    assert sessions.device_of(user_agent) == expected


# --- a new link before what can't be undone ------------------------------------


def test_deleting_or_moving_the_account_needs_a_link_opened_just_now(client, many_links):
    _sign_in(client, "ana@example.com")
    assert _me(client)["recent"] is True
    _age(client, client, created_at=_ago(minutes=31))
    assert _me(client)["recent"] is False
    new_email = {"email": "ana@new.example"}
    assert client.delete("/auth/me").status_code == 403
    assert client.post("/auth/email", json=new_email).status_code == 403
    # The rest goes on as before.
    assert client.patch("/auth/me", json={"name": "Ana"}).status_code == 200

    asked = client.post("/auth/confirm")
    assert asked.status_code == 202
    assert client.delete("/auth/me").status_code == 403  # asking isn't opening it
    opened = client.post("/auth/verify", json={"token": _token(asked)}).json()
    assert opened["email"] == "ana@example.com" and opened["next"] == "/account"
    assert opened["recent"] is True
    # Still one device, not two.
    assert len(client.get("/auth/devices").json()["devices"]) == 1
    assert client.post("/auth/email", json=new_email).status_code == 202
    assert client.delete("/auth/me").status_code == 204


def test_the_new_link_goes_to_the_accounts_own_address(client, many_links):
    assert client.post("/auth/confirm").status_code == 401
    _sign_in(client, "ana@example.com")
    client.post("/auth/confirm", json={"email": "someone@else.example"})
    sent = _run(client, "SELECT DISTINCT email FROM sign_in_tokens")
    assert sent == [("ana@example.com",)]


def test_changing_the_email_signs_out_the_other_devices(client, many_links):
    laptop = _device(client, "ana@example.com", CHROME)
    phone = _device(client, "ana@example.com", IPHONE)
    stranger = _another_browser(client)
    asked = laptop.post("/auth/email", json={"email": "ana@new.example"})
    # Opened somewhere else: the device that asked stays signed in.
    stranger.post("/auth/verify", json={"token": _token(asked)})
    assert _me(laptop)["email"] == "ana@new.example"
    assert _me(phone)["signed_in"] is False
    assert _me(stranger)["signed_in"] is False


def test_a_device_you_sent_away_can_no_longer_move_the_account(client, many_links):
    laptop = _device(client, "ana@example.com", CHROME)
    phone = _device(client, "ana@example.com", IPHONE)
    asked = phone.post("/auth/email", json={"email": "someone@else.example"})
    laptop.post("/auth/devices/sign-out-others")
    assert phone.post("/auth/verify", json={"token": _token(asked)}).status_code == 400
    assert _me(laptop)["email"] == "ana@example.com"


def test_deleting_the_account_signs_out_every_device(client, many_links):
    laptop = _device(client, "ana@example.com", CHROME)
    phone = _device(client, "ana@example.com", IPHONE)
    assert laptop.delete("/auth/me").status_code == 204
    told = phone.get("/auth/me")
    assert told.json()["signed_in"] is False and told.headers["x-diadi-signed-out"] == "1"
    assert _run(
        client,
        "SELECT COUNT(*) FROM user_sessions "
        "WHERE account_id IS NOT NULL OR ended_account_id IS NOT NULL",
    ) == [(0,)]


# --- links and the page -------------------------------------------------------


def test_looking_at_a_link_does_not_use_it(client, many_links):
    """A mail scanner that opens the link loads the page, and the page only
    looks. Only the browser that asked goes on without a press."""
    asked = client.post("/auth/sign-in", json={"email": "ana@example.com"})
    token = _token(asked)
    for _ in range(3):
        scanner = _another_browser(client)
        looked = scanner.get("/auth/link", params={"token": token}).json()
        assert looked["same_browser"] is False
        assert _me(scanner)["signed_in"] is False
    assert client.get("/auth/link", params={"token": token}).json()["same_browser"] is True
    assert client.post("/auth/verify", json={"token": token}).status_code == 200


def test_the_page_knows_when_a_browser_has_something_of_its_own(client, many_links):
    assert _me(client)["keeps_here"] is False
    call = _create_talk(client)
    assert _me(client)["keeps_here"] is True

    # Someone invited, once they have written private notes.
    invite = client.get(f"/talks/{call}").json()["invite_token"]
    bo = _another_browser(client)
    bo.get(f"/talks/invite/{invite}")
    assert _me(bo)["keeps_here"] is False
    bo.put(f"/talks/{call}/prep", json={"invite_token": invite, "text": "For me"})
    assert _me(bo)["keeps_here"] is True

    # Signed in it moved to the account; signed out, nothing is left here.
    _sign_in(client, "ana@example.com")
    assert client.post("/auth/sign-out").json()["keeps_here"] is False
