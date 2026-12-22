"""Photos, videos and other files in a kept chat: counted by kind, never opened.

Diadi asks the gateway not to download any file (downloadMedia=false). What it
keeps of one is a word: what kind it was. That word is for the counts and for
the owner's screens. It isn't handed to the model: wherever message text goes
on from the store, a file is only "[attachment]" (`plain`), whatever it was.
A caption is the person's own words, so it is text like any other.

WAHA's GOWS engine doesn't say in a message what kind of file it holds, only
that there is one; the kind is the name of the field the file sits in, in the
raw message beside it (`kind_in`, from WAHA 2026.11.1's source).
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime, timezone, tzinfo
from typing import Any, Iterable, Optional

# In the order they are shown. "other" is a file whose kind isn't known (an
# Android export says only "<Media omitted>") or isn't one of these.
KINDS = ("image", "video", "voice", "sticker", "document", "other")
# What stands for a file, for the model and for telling two copies apart.
PLAIN = "[attachment]"
WORDS = {
    "image": "[photo]",
    "video": "[video]",
    "voice": "[voice message]",
    "sticker": "[sticker]",
    "document": "[document]",
    "other": PLAIN,
}
# Every word kept in place of a file so far, from the phone or an export.
_KIND_OF_WORD = {
    **{word: kind for kind, word in WORDS.items()},
    "[voice note]": "voice",
    "[GIF]": "video",
    "[media]": "other",
}
# An Android export puts the caption on the lines after this.
_OMITTED = "<media omitted>"

_FIELDS = {
    "documentMessage": "document",
    "imageMessage": "image",
    "videoMessage": "video",
    "ptvMessage": "video",
    "stickerMessage": "sticker",
}
# Messages WhatsApp wraps in another: disappearing, view once, captioned files.
_WRAPPERS = (
    "ephemeralMessage",
    "viewOnceMessage",
    "viewOnceMessageV2",
    "viewOnceMessageV2Extension",
    "documentWithCaptionMessage",
    "lottieStickerMessage",
    "associatedChildMessage",
)


def kind_in(message: Any) -> Optional[str]:
    """The kind of file in a raw WhatsApp message, or None. Looks only at
    which field is there, and at a sound's own mark for a voice note."""
    for _ in range(5):
        if not isinstance(message, dict):
            return None
        for name, kind in _FIELDS.items():
            if message.get(name):
                return kind
        audio = message.get("audioMessage")
        if isinstance(audio, dict) and audio:
            # A song or a recording sent as a file isn't a voice note.
            return "voice" if audio.get("PTT") or audio.get("ptt") else "other"
        message = next(
            (message[w].get("message") for w in _WRAPPERS if isinstance(message.get(w), dict)),
            None,
        )
    return None


def _omitted(text: str) -> bool:
    return text.partition("\n")[0].strip().lower() == _OMITTED


def kind_of_text(text: str) -> Optional[str]:
    """The kind of file a kept text stands for, or None for words."""
    return "other" if _omitted(text) else _KIND_OF_WORD.get(text)


def plain(text: str, media: Optional[str]) -> str:
    """The text as it may go on to the model: any words the person wrote,
    and never what kind of file came with them."""
    if not media:
        return text
    if text in _KIND_OF_WORD:
        return PLAIN
    if _omitted(text):
        return f"{PLAIN} {text.partition(chr(10))[2].strip()}".strip()
    return text


def shown(message: dict[str, Any]) -> str:
    """A kept message's text for its owner's own screens."""
    media = message.get("media")
    return WORDS.get(media, PLAIN) if media and message["text"] == PLAIN else message["text"]


# ---------------------------------------------------------------------------
# Counting
# ---------------------------------------------------------------------------


def _empty() -> dict[str, dict[str, int]]:
    return {side: dict.fromkeys((*KINDS, "reactions"), 0) for side in ("from_you", "from_them")}


def counts(
    messages: Iterable[dict[str, Any]], reactions: Iterable[dict[str, Any]], zone: tzinfo
) -> dict[str, Any]:
    """One chat's files by kind, and its reactions, for each side: in all,
    and for each day there were any, newest first. Days are in `zone`."""
    total = _empty()
    days: dict[date, dict[str, dict[str, int]]] = defaultdict(_empty)

    def add(at: str, from_me: bool, what: str) -> None:
        when = datetime.fromisoformat(at.replace("Z", "+00:00"))
        when = when if when.tzinfo else when.replace(tzinfo=timezone.utc)
        for counted in (total, days[when.astimezone(zone).date()]):
            counted["from_you" if from_me else "from_them"][what] += 1

    for message in messages:
        if message.get("media"):
            add(message["sent_at"], message["from_me"], message["media"])
    for reaction in reactions:
        add(reaction["at"], reaction["from_me"], "reactions")
    return {
        **total,
        "days": [{"date": d.isoformat(), **days[d]} for d in sorted(days, reverse=True)],
    }


async def by_minute(partner_ids: list[str], since: str) -> list[tuple[str, Counter[str]]]:
    """(minute, files by kind) for these people's chats, opening no message.

    The same file can arrive from the linked phone and from an export, which
    may not say its kind: per person, minute and side, the source with more
    counts, the phone when level, as in chat_store.messages_for."""
    from core import database

    if not partner_ids:
        return []
    marks = ", ".join("?" for _ in partner_ids)
    cursor = await database.get_db().execute(
        "SELECT partner_id, substr(sent_at, 1, 16) AS minute, from_me, "
        "substr(message_id, 1, 2) = 'x_' AS exported, media, COUNT(*) "
        f"FROM chat_messages WHERE partner_id IN ({marks}) AND sent_at >= ? "
        "AND media IS NOT NULL AND media != '' "
        "GROUP BY partner_id, minute, from_me, exported, media",
        (*partner_ids, since),
    )
    found: dict[tuple, dict[bool, Counter[str]]] = {}
    for partner_id, minute, from_me, exported, media, n in await cursor.fetchall():
        sources = found.setdefault((partner_id, minute, from_me), {})
        sources.setdefault(bool(exported), Counter())[media] += n
    out = []
    for (_, minute, _), sources in found.items():
        phone, export = sources.get(False, Counter()), sources.get(True, Counter())
        out.append((minute, phone if phone.total() >= export.total() else export))
    return out
