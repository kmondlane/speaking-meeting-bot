"""What Diadi wrote and what the person made of it, side by side, for the few
people chosen to try another model with (utils/text_model.py, trying()).

Whether messages sound like the person who sends them is best seen in what they
change before sending. So for someone chosen by name, and nobody else, the
message as Diadi put it in the box and as it left the box, by Copy or by Open in
WhatsApp, are kept together, encrypted with the chat key, until the person
deletes them or the chat or the partner goes. A message with no word of Diadi's
in it is their own and isn't kept, nor is one that never left the box, nor one
with a word whose messages they don't want kept (chat_store.words_left_out()).
What they change in WhatsApp itself isn't seen here.

Only the person sees these. No model does, and they are in no prompt.
"""

from __future__ import annotations

import json
import re
import uuid
from typing import Any, Optional

from core import chat_store, database, moments
from utils import text_model

HOWS = ("copied", "opened")
# The oldest go first.
MAX_KEPT = 100


_WORD = re.compile(r"[^\W\d_]{3,}(?:['\u2019]\w+)?")
# In any message, so they don't show that one came from the other.
_ANYWHERE = frozenset(
    "the and you your for are was that this with have has had not but can will would "
    "could should about just from what when how did get got all any out our they them "
    "there it's i'm don't".split()
)


def _words(text: str) -> set[str]:
    return set(_WORD.findall(text.casefold())) - _ANYWHERE


def kept_for(partner_id: str) -> bool:
    """Whether changes are kept for this person at all."""
    return text_model.trying(partner_id) and chat_store.ready()


async def keep(
    partner_id: str, wrote: str, used: str, how: str, read_by: Optional[str] = None
) -> bool:
    """Keep one pair. The same message copied and then opened is one, as it was
    last. `read_by`: for a message suggested by a read of the chat, the model that
    made that read, which can be the usual one until the chat is read again.
    False when nothing is kept for this person."""
    fernet = chat_store._fernet()
    if how not in HOWS or fernet is None or not kept_for(partner_id):
        return False
    with text_model.about(partner_id):
        model = text_model.settings().model
    if read_by == text_model.DEFAULT_MODEL:
        model = read_by
    # All of Diadi's words replaced at once: another message, theirs alone.
    if used.strip() != wrote.strip() and not _words(wrote) & _words(used):
        return False
    words = await chat_store.words_left_out(await chat_store._owner_account(partner_id))
    if any(chat_store._left_out(text, words) for text in (wrote, used)):
        return False
    before = await listed(partner_id)
    db = database.get_db()
    if before and before[0]["wrote"] == wrote:
        await db.execute("DELETE FROM draft_changes WHERE id = ?", (before[0]["id"],))
    body = json.dumps({"wrote": wrote, "used": used, "how": how, "model": model})
    await db.execute(
        "INSERT INTO draft_changes (id, partner_id, body, at) VALUES (?, ?, ?, ?)",
        (uuid.uuid4().hex, partner_id, fernet.encrypt(body.encode()), moments.now().isoformat()),
    )
    await db.execute(
        "DELETE FROM draft_changes WHERE partner_id = ? AND id NOT IN "
        "(SELECT id FROM draft_changes WHERE partner_id = ? ORDER BY at DESC, rowid DESC LIMIT ?)",
        (partner_id, partner_id, MAX_KEPT),
    )
    await db.commit()
    return True


async def listed(partner_id: str) -> list[dict[str, Any]]:
    """The pairs kept for someone, the latest first: also once they are no
    longer chosen, so that what is kept can still be seen and deleted."""
    fernet = chat_store._fernet()
    if fernet is None:
        return []
    cursor = await database.get_db().execute(
        "SELECT id, body, at FROM draft_changes WHERE partner_id = ? ORDER BY at DESC, rowid DESC",
        (partner_id,),
    )
    out = []
    for id_, body, at in await cursor.fetchall():
        try:
            out.append({"id": id_, "at": at, **json.loads(fernet.decrypt(bytes(body)).decode())})
        except Exception:  # made with another key: it can't be shown
            continue
    return out


async def leave_out(partner_id: str, words: list[str]) -> None:
    """Delete the pairs with any of these words in them, as the messages with
    them are."""
    db = database.get_db()
    for pair in await listed(partner_id):
        if any(chat_store._left_out(pair[side], words) for side in ("wrote", "used")):
            await db.execute("DELETE FROM draft_changes WHERE id = ?", (pair["id"],))
    await db.commit()


async def forget(partner_id: str) -> None:
    """Delete every pair kept for someone."""
    db = database.get_db()
    await db.execute("DELETE FROM draft_changes WHERE partner_id = ?", (partner_id,))
    await db.commit()
