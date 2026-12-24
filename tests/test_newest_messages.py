"""Only the newest messages of a chat are opened where only they are used, and
what comes back is what reading the whole chat gives."""

from unittest.mock import patch

import pytest
import pytest_asyncio
from cryptography.fernet import Fernet

from core import chat_analysis, chat_store, database, health

PARTNER = "p1"
pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture(autouse=True)
async def chat_db(tmp_path, monkeypatch):
    monkeypatch.setenv("DIADI_CHAT_KEY", Fernet.generate_key().decode())
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "newest.db"))
    await database.init_db()
    chat_analysis._scripts.clear()
    health._once.clear()
    yield
    await database.close_db()


async def _keep(message_id, sent_at, text, from_me=False, fernet=None):
    await database.get_db().execute(
        "INSERT INTO chat_messages "
        "(partner_id, message_id, from_me, sent_at, body, media) "
        "VALUES (?, ?, ?, ?, ?, NULL)",
        (
            PARTNER,
            message_id,
            int(from_me),
            sent_at,
            (fernet or chat_store._fernet()).encrypt(text.encode()),
        ),
    )


def _at(minute, second=0):
    return f"2026-12-01T{minute // 60:02d}:{minute % 60:02d}:{second:02d}+00:00"


async def _a_mixed_chat():
    """Phone and export copies of the same messages, words said twice in a
    minute, files, ties, and rows kept with another key."""
    other = Fernet(Fernet.generate_key())
    for n in range(60):
        text = "[photo]" if n % 11 == 0 else f"message {n % 7}"
        await _keep(f"m{n}", _at(n, 30), text, n % 2 == 0)
        if n % 3 == 0:
            await _keep(f"x_{n}", _at(n), text, n % 2 == 0)
        if n % 5 == 0:
            await _keep(f"again{n}", _at(n, 30), text, n % 2 == 0)
        if n % 13 == 0:
            await _keep(f"lost{n}", _at(n, 40), "unread", fernet=other)


async def test_the_newest_are_the_end_of_the_whole_chat():
    await _a_mixed_chat()
    whole = await chat_store.messages_for(PARTNER)
    assert 60 < len(whole) < 90
    for limit in range(1, len(whole) + 3):
        assert await chat_store.newest_messages(PARTNER, limit) == whole[-limit:]
    assert await chat_store.newest_messages("nobody", 5) == []


async def test_message_times_are_those_of_the_whole_chat():
    await _a_mixed_chat()
    whole = await chat_store.messages_for(PARTNER)
    assert await health.message_times(PARTNER) == [
        {key: m[key] for key in ("message_id", "from_me", "sent_at")} for m in whole
    ]


@pytest.mark.parametrize(
    "old, new, unreadable",
    [("Привет", "hello", False), ("hello", "Привет", True)],
)
async def test_the_script_check_opens_only_what_it_reads(
    monkeypatch, old, new, unreadable
):
    monkeypatch.setattr(chat_analysis, "MAX_MESSAGES", 10)
    for n in range(100):
        await _keep(f"m{n}", _at(n), old if n < 90 else new)
    opened = []
    decrypt = Fernet.decrypt

    def counted(self, token, ttl=None):
        opened.append(token)
        return decrypt(self, token, ttl)

    with patch.object(Fernet, "decrypt", counted):
        assert await chat_analysis._unreadable_script(PARTNER) is unreadable
    assert len(opened) == 10
