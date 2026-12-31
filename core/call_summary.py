"""The call summary written from the kept transcript, once the call is over.

Only for a call both people agreed this for before it was recorded
(core/recording_choice.py summary_allowed). Its row in call_recordings says
where it stands, in ``summary``:

- 'allowed': both had agreed when Diadi was sent to the call.
- 'due': the call is over and the summary is being written. Until it is, the
  recap has the facts-only summary and says so.
- 'done', or 'off' (facts only, for good).

Nothing is sent when the referee heard a safety concern, when a third person
spoke, when almost nothing was said, or once the transcript is gone. For a call set up with "Don't use our
names", names are taken out first. Nothing here logs what was said or a name.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any, Optional

from loguru import logger

from core import kept_transcripts, recording_choice
from core.database import get_db

MAX_TRIES = 3
RETRY_AFTER = (timedelta(minutes=1), timedelta(minutes=5))
# Longer than a model call can take: a claim left by a restart runs out.
CLAIM = timedelta(minutes=10)
# How long to wait for the transcript before leaving the call at its facts.
TRANSCRIPT_WAIT = timedelta(hours=1)
LOOK_AGAIN = timedelta(seconds=30)

# Words in a name that are ordinary words too.
_NOT_NAMES = {"the", "other", "person", "your", "partner", "speaker", "someone"}
# Names that are everyday words too: only taken out where written with a capital.
_ORDINARY = frozenset(
    "amber an angel april art august autumn baker banks best bill black bond brook "
    "brown buck bud bush carol chance chase chip cliff cook dale dawn day dean do don "
    "dot drew faith field fields frank gay glen good grace green guy harmony he heath "
    "hill holly honey hope hunter iris ivy jack joy june justice king lance lane lee "
    "little long love mark may max melody mercy miles mike nick norm olive page pat "
    "patience pearl penny price ray red rich river rivers rob rose ruby rusty sandy "
    "skip sky so stone sue summer sunny to van wade west white will wood young".split()
)


async def note_safety(talk_id: str) -> None:
    """The referee heard a safety concern: this call's words are never sent."""
    db = get_db()
    await db.execute(
        "UPDATE call_recordings SET safety = 1 WHERE talk_id = ?", (talk_id,)
    )
    await db.commit()


async def mark_due(talk: Any) -> bool:
    """The call is over. True when a summary from its transcript is now due, so
    nobody is told the summary is ready until that is settled."""
    from app.services.summary_service import summary_service

    if (
        not summary_service.ready()
        or talk.intervention_counts.get("safety")
        or not recording_choice.summary_allowed(talk)
    ):
        return False
    now = kept_transcripts._now().isoformat()
    db = get_db()
    cursor = await db.execute(
        "UPDATE call_recordings SET summary = 'due', summary_since = ?, summary_at = ? "
        "WHERE talk_id = ? AND made_by = ? AND summary = 'allowed' AND safety = 0 "
        "AND (transcript IS NOT NULL OR asked_at IS NULL)",
        (now, now, talk.id, kept_transcripts.deployment()),
    )
    await db.commit()
    return cursor.rowcount > 0


async def writing(talk_id: str) -> bool:
    """Whether this call's summary is still being written here."""
    cursor = await get_db().execute(
        "SELECT 1 FROM call_recordings "
        "WHERE talk_id = ? AND summary = 'due' AND made_by = ?",
        (talk_id, kept_transcripts.deployment()),
    )
    return await cursor.fetchone() is not None


def _without_names(
    talk: Any, lines: list[dict[str, str]]
) -> tuple[list[dict[str, str]], str]:
    """The lines and the goal with Person A and Person B for the two people's
    names, as the meeting or the call has them."""
    from core.talk_store import display_names, match_meeting_names, unaccented

    labels = display_names(talk)
    speakers = list(dict.fromkeys(line["speaker"] for line in lines))

    def words(name: str) -> set[str]:
        plain = unaccented(name).lower()
        return {w for w in re.findall(r"\w+", plain) if len(w) > 1} - _NOT_NAMES

    theirs = set().union(*(words(p.name) for p in talk.participants))
    # With no name to go by, who is who would be a guess.
    matched = (
        match_meeting_names(talk.participants, speakers)
        if any(words(s) & theirs for s in speakers)
        else {}
    )
    shown = {s: labels.get(matched.get(s), "Someone") for s in speakers}

    swap: dict[str, str] = {}
    names = [(s, shown[s].replace("Someone", "someone")) for s in speakers]
    names += [(talk.partner_name, labels[p.id]) for p in talk.participants if p.role == "invitee"]
    names += [(p.name, labels[p.id]) for p in talk.participants]
    for name, label in names:
        for part in [" ".join(unaccented(name).lower().split()), *words(name)]:
            if words(part):
                swap[part] = label

    if swap:
        found = "|".join(re.escape(n) for n in sorted(swap, key=len, reverse=True))
        pattern = re.compile(rf"(?<!\w)(?:{found})(?!\w)", re.IGNORECASE)

    def clean(text: str) -> str:
        if not swap:
            return text
        # Matched without accents, replaced in the text as it was: ``at`` says
        # where each unaccented character came from.
        chars = [(c, i) for i, char in enumerate(text) for c in unaccented(char)]
        at = [i for _, i in chars] + [len(text)]
        out, last = [], 0
        for m in pattern.finditer("".join(c for c, _ in chars)):
            part = " ".join(m[0].lower().split())
            if part in _ORDINARY and not m[0][0].isupper():
                continue
            out += [text[last : at[m.start()]], swap[part]]
            last = at[m.end()]
        return "".join(out) + text[last:]

    return (
        [{"speaker": shown[line["speaker"]], "text": clean(line["text"])} for line in lines],
        clean(talk.goal),
    )


async def _later(bot_id: str, wait: timedelta) -> None:
    db = get_db()
    await db.execute(
        "UPDATE call_recordings SET summary_at = ? WHERE bot_id = ?",
        ((kept_transcripts._now() + wait).isoformat(), bot_id),
    )
    await db.commit()


async def _finish(bot_id: str, state: str, talk: Optional[Any]) -> None:
    """Settle it, and tell the pair's WhatsApp chat once that the summary is
    ready: the one from the transcript, or else the facts."""
    db = get_db()
    cursor = await db.execute(
        "UPDATE call_recordings SET summary = ? WHERE bot_id = ? AND summary = 'due'",
        (state, bot_id),
    )
    await db.commit()
    if cursor.rowcount and talk:
        from app.services import whatsapp_service

        await whatsapp_service.safely(whatsapp_service.on_summary_ready(talk))


async def _advance(row: Any) -> None:
    from app.services.summary_service import enough, summary_service
    from core.database import persist_talk_summary
    from core.talk_store import (
        TALK_SUMMARIES,
        display_names,
        get_summary_async,
        get_talk_async,
    )

    bot_id = row["bot_id"]
    talk = await get_talk_async(row["talk_id"]) if row["talk_id"] else None
    if talk is None:
        return await _finish(bot_id, "off", None)
    now = kept_transcripts._now()
    waited = now - datetime.fromisoformat(row["summary_since"])
    facts = await get_summary_async(talk.id)
    if facts is None:
        if waited < TRANSCRIPT_WAIT:
            return await _later(bot_id, LOOK_AGAIN)
        return await _finish(bot_id, "off", None)
    if (
        row["safety"]
        or talk.intervention_counts.get("safety")
        or not recording_choice.summary_allowed(talk)
    ):
        return await _finish(bot_id, "off", talk)
    expired = bool(row["expires_at"]) and row["expires_at"] <= now.isoformat()
    lines = None if expired else kept_transcripts.open_transcript(row["transcript"])
    if lines is None:
        coming = not expired and row["transcript"] is None and row["asked_at"] is None
        if coming and waited < TRANSCRIPT_WAIT:
            return await _later(bot_id, LOOK_AGAIN)
        return await _finish(bot_id, "off", talk)
    # Diadi's own words are not something either of them said or agreed.
    lines = [line for line in lines if not line["speaker"].startswith("Diadi")]
    # A third voice belongs to someone who never agreed to this.
    if len({line["speaker"] for line in lines}) > 2 or not enough(lines):
        return await _finish(bot_id, "off", talk)

    # Claimed before the model is asked, so one call is written once.
    db = get_db()
    cursor = await db.execute(
        "UPDATE call_recordings SET summary_tries = summary_tries + 1, summary_at = ? "
        "WHERE bot_id = ? AND summary = 'due' AND summary_at <= ?",
        ((now + CLAIM).isoformat(), bot_id, now.isoformat()),
    )
    await db.commit()
    if not cursor.rowcount:
        return
    tries = row["summary_tries"] + 1
    if tries > MAX_TRIES:
        return await _finish(bot_id, "off", talk)

    goal = talk.goal
    if talk.facilitator.anonymous_mode:
        lines, goal = _without_names(talk, lines)
    names = display_names(talk)
    written = await summary_service.generate_summary(
        talk_id=talk.id,
        goal=goal,
        duration_minutes=facts.duration_minutes,
        participants=[
            {"id": p.id, "name": names[p.id], "role": p.role} for p in talk.participants
        ],
        transcript=lines,
    )
    if written is None:
        return await _finish(bot_id, "off", talk)
    if written.fallback:
        if tries >= MAX_TRIES:
            return await _finish(bot_id, "off", talk)
        return await _later(bot_id, RETRY_AFTER[tries - 1])

    # The call may have been deleted, or a safety concern noted, meanwhile.
    cursor = await db.execute(
        "SELECT 1 FROM call_recordings WHERE bot_id = ? AND summary = 'due' "
        "AND safety = 0 AND talk_id IS NOT NULL",
        (bot_id,),
    )
    if not await cursor.fetchone() or not await get_talk_async(talk.id):
        return await _finish(bot_id, "off", None)
    summary = facts.model_copy(
        update={
            "consensus_summary": written.consensus_summary,
            "key_agreements": written.key_agreements,
            "action_items": written.action_items,
            "fallback": False,
            "from_transcript": True,
            "agreements_unsure": written.agreements_unsure,
        }
    )
    await persist_talk_summary(talk.id, summary.model_dump_json())
    TALK_SUMMARIES[talk.id] = summary
    await _finish(bot_id, "done", talk)


async def try_due() -> None:
    """Write the summaries that are due for calls this deployment made."""
    cursor = await get_db().execute(
        "SELECT * FROM call_recordings "
        "WHERE summary = 'due' AND made_by = ? AND summary_at <= ?",
        (kept_transcripts.deployment(), kept_transcripts._now().isoformat()),
    )
    for row in await cursor.fetchall():
        try:
            await _advance(row)
        except Exception as e:
            logger.warning(f"Bot {row['bot_id']}: summary step failed: {type(e).__name__}")
