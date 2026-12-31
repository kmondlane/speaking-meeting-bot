"""Goals Diadi proposes for someone you have no goal with, and what you did
with each: accepted (as it was, or in your own words) or dismissed. Goals you
wrote yourself are kept in the same place (add_own).

A proposal only ever comes from what really happened between you and that
person. There are two sources, and no model is asked here:

- the latest talk you finished together, when its summary notes no
  agreement: the same goal, to pick up again;
- the kept read of the WhatsApp chat you brought in (core/chat_analysis.py):
  the goals it suggests, each citing real messages that are still kept.

With neither, there is no proposal. There is also none, from either source,
with someone whose chat shows that a person may be at risk: Diadi doesn't
nudge anyone into a call there.

A goal is private to one person until it is brought into a call, the live
facilitated event (Kris, 2026-12-18). So a proposal, and a goal kept from one,
belongs to the person it was made for and never to the pair; the other person
sees the goal only as the goal of a call planned about it.

A proposal's id comes from what it rests on (the talk, or the cited
messages), so one that was dismissed stays dismissed when a later read words
it differently. A dismissed proposal keeps that id and none of its words. An
accepted goal is the person's own, kept as text like a talk's goal.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timezone
from typing import Any, Iterable, Optional

from core import chat_analysis, chat_media, chat_store, database, to_you

MAX_GOAL_CHARS = 200
QUOTE_CHARS = 240
# Proposals made from a chat start with this; from a talk, with "t".
CHAT = "c"
TALK = "t"
# A goal the person wrote themselves, from no proposal.
OWN = "o"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _id(source: str, rests_on: Iterable[str]) -> str:
    digest = hashlib.sha256("\n".join(sorted(rests_on)).encode()).hexdigest()
    return source + digest[:12]


def chat_goal_id(point: dict[str, Any]) -> str:
    """The proposal a cited goal from a chat's read stands for."""
    return _id(CHAT, point["cites"])


# ---------------------------------------------------------------------------
# Where proposals come from
# ---------------------------------------------------------------------------


def from_talk(talk: Any, summary: Any) -> Optional[dict[str, Any]]:
    """The goal of a finished talk that noted no agreement, to pick up again.
    A facts-only summary says nothing about agreements, nor does one written
    without hearing the call, so nothing is proposed from either."""
    goal = (talk.goal or "").strip()
    if not goal or summary is None or summary.fallback or summary.unheard:
        return None
    if summary.key_agreements:
        return None
    # Something they wrote down, or a list emptied of what was wrong.
    if summary.agreements_unsure or any(f.kind == "agreement" for f in talk.follow_ups):
        return None
    return {
        "id": _id(TALK, [talk.id]),
        "source": "talk",
        "goal": goal[:MAX_GOAL_CHARS],
        "why": "You had a call about this, and no agreement was noted.",
        "talk_id": talk.id,
        "talk_at": talk.scheduled_at or talk.created_at,
        "quotes": [],
    }


async def at_risk(partner_id: str) -> bool:
    """Whether the kept read of this chat shows someone may be at risk."""
    return bool((await chat_analysis.kept_result(partner_id) or {}).get("safety"))


async def from_chat(partner_id: str) -> list[dict[str, Any]]:
    """The goals in the kept read of a chat, each with the messages it
    comes from. Only for the person who brought the chat in."""
    result = await chat_analysis.kept_result(partner_id)
    if not result or result["safety"]:
        return []
    ideas: dict[str, dict[str, Any]] = {}
    for point in [result.get("proposed_goal"), *(result.get("next_steps") or [])]:
        if point and point.get("goal"):
            # Two goals resting on the same messages are one proposal.
            ideas.setdefault(chat_goal_id(point), point)
    quotes = await _quotes(partner_id, {c for p in ideas.values() for c in p["cites"]})
    return [
        {
            "id": proposal_id,
            "source": "chat",
            "goal": point["goal"][:MAX_GOAL_CHARS],
            "why": point["why"],
            "talk_id": None,
            "talk_at": None,
            "quotes": [quotes[c] for c in point["cites"]],
        }
        for proposal_id, point in ideas.items()
        # A message that can't be opened can't be shown as the source.
        if all(c in quotes for c in point["cites"])
    ]


async def _quotes(partner_id: str, ids: set[str]) -> dict[str, dict[str, Any]]:
    """The cited messages, shortened. Opens only those."""
    fernet = chat_store._fernet()
    if fernet is None or not ids:
        return {}
    marks = ",".join("?" for _ in ids)
    cursor = await database.get_db().execute(
        "SELECT message_id, from_me, sent_at, body, media FROM chat_messages "
        f"WHERE partner_id = ? AND message_id IN ({marks})",
        (partner_id, *ids),
    )
    out = {}
    for message_id, from_me, sent_at, body, media in await cursor.fetchall():
        try:
            text = fernet.decrypt(bytes(body)).decode()
        except Exception:
            continue  # kept with another key
        media = media or chat_media.kind_of_text(text)
        out[message_id] = {
            "from_me": bool(from_me),
            "sent_at": sent_at,
            # Only the owner sees these; no prompt is made of them.
            "text": chat_media.shown({"text": chat_media.plain(text, media), "media": media})[
                :QUOTE_CHARS
            ],
        }
    return out


# ---------------------------------------------------------------------------
# What the person did with them
# ---------------------------------------------------------------------------

_MINE = (
    "((? IS NOT NULL AND owner_session_id = ?) OR (? IS NOT NULL AND owner_account_id = ?))"
)


def _owner(session_id: Optional[str], account_id: Optional[str]) -> tuple:
    return (session_id, session_id, account_id, account_id)


# Since then a proposal is said to them before they see it (core/to_you.py), so
# "the reader" in a goal kept later is their own word.
_SAID_SINCE = "2027-01-15"


def _said(row: dict[str, Any]) -> dict[str, Any]:
    """A kept goal, said to them where Diadi proposed it. Their own words are theirs."""
    theirs = str(row["proposal_id"]).startswith(OWN) or str(row["created_at"]) >= _SAID_SINCE
    return row if theirs or not row["goal"] else {**row, "goal": to_you.said(row["goal"])}


async def marks_for(
    session_id: Optional[str], account_id: Optional[str]
) -> list[dict[str, Any]]:
    """Every proposal this person accepted or dismissed, oldest first.
    status: saved (kept, no talk yet), talk (a talk was set up with it) or
    dismissed."""
    cursor = await database.get_db().execute(
        "SELECT id, partner_id, proposal_id, status, goal, created_at "
        f"FROM partner_goals WHERE {_MINE} ORDER BY created_at",
        _owner(session_id, account_id),
    )
    return [_said(dict(row)) for row in await cursor.fetchall()]


async def dismissed(
    session_id: Optional[str], account_id: Optional[str], partner_id: str
) -> set[str]:
    """The proposals with one partner this person dismissed."""
    return {
        m["proposal_id"]
        for m in await marks_for(session_id, account_id)
        if m["partner_id"] == partner_id and m["status"] == "dismissed"
    }


async def mark(
    session_id: Optional[str],
    account_id: Optional[str],
    partner_id: str,
    proposal_id: str,
    status: str,
    goal: str = "",
) -> None:
    """Record what the person did with a proposal, once per proposal."""
    db = database.get_db()
    now = _now()
    cursor = await db.execute(
        "UPDATE partner_goals SET status = ?, goal = ?, updated_at = ? "
        f"WHERE partner_id = ? AND proposal_id = ? AND {_MINE}",
        (status, goal, now, partner_id, proposal_id, *_owner(session_id, account_id)),
    )
    if cursor.rowcount == 0:
        # The id is the same for two requests that arrive together, so a
        # double tap can't keep the goal twice.
        owner = account_id or session_id or ""
        row_id = hashlib.sha256(f"{owner}\n{partner_id}\n{proposal_id}".encode()).hexdigest()[:24]
        await db.execute(
            "INSERT INTO partner_goals (id, owner_session_id, owner_account_id, partner_id, "
            "proposal_id, status, goal, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET status = excluded.status, goal = excluded.goal, "
            "updated_at = excluded.updated_at",
            (row_id, session_id, account_id, partner_id, proposal_id, status, goal, now, now),
        )
    await db.commit()


async def add_own(
    session_id: Optional[str], account_id: Optional[str], partner_id: str, goal: str
) -> None:
    """Keep a goal the person wrote themselves, for them alone."""
    # A random id, so nothing of the words is left once the goal is let go.
    await mark(session_id, account_id, partner_id, OWN + uuid.uuid4().hex[:12], "saved", goal)


async def let_go(
    session_id: Optional[str], account_id: Optional[str], goal_id: str, status: str
) -> bool:
    """A kept goal is kept no longer: removed ('dismissed'), or now a talk's
    goal ('talk'). Its words are deleted here either way. False when the
    person has no such goal."""
    db = database.get_db()
    cursor = await db.execute(
        "UPDATE partner_goals SET status = ?, goal = '', updated_at = ? "
        f"WHERE id = ? AND status = 'saved' AND {_MINE}",
        (status, _now(), goal_id, *_owner(session_id, account_id)),
    )
    await db.commit()
    return cursor.rowcount > 0


async def forget(
    session_id: Optional[str], account_id: Optional[str], partner_id: str
) -> None:
    """Delete everything this person kept or dismissed with someone."""
    db = database.get_db()
    await db.execute(
        f"DELETE FROM partner_goals WHERE partner_id = ? AND {_MINE}",
        (partner_id, *_owner(session_id, account_id)),
    )
    await db.commit()
