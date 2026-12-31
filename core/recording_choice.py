"""What is recorded and kept for a call, chosen when it is set up (Kris,
2026-12-23), and every sentence that states it.

A call without a choice (Talk.recording is None) was set up before there was
one: nothing here applies to it, and Diadi says and does what it always did.

The wording lives here so that what people tick, what Diadi says in the
meeting and what it does come from one place. Change the meaning of a
sentence and bump WORDING: everyone who had agreed is asked again.
"""

from __future__ import annotations

from typing import Any, Optional

from utils import text_model

# The call summary written from the kept transcript (core/call_summary.py). On,
# it adds the sentence that says so and moves the wording version, so both
# people are asked again.
SUMMARY_FROM_TRANSCRIPT = True
WORDING = 1
WORDING_WITH_SUMMARY = 2

_SUMMARY_STAYS = (
    " The summary stays after the transcript is deleted, until the person who set "
    "up this call deletes the call."
)
SUMMARY_SENTENCE = (
    "After the call, the transcript is sent to OpenAI to write the call summary "
    "you both see." + _SUMMARY_STAYS
)
# One wording for each company whose model may write the summary, so that a yes
# to one is never a yes to another: moving, and moving back, asks both again.
# A server without a wording of its own gets no transcript (summary_service.py).
_SUMMARY_WORDINGS = {
    "OpenAI": (WORDING_WITH_SUMMARY, SUMMARY_SENTENCE),
    "Amazon": (
        3,
        "After the call, the transcript is sent to Amazon, where AI models read "
        "it and write the call summary you both see." + _SUMMARY_STAYS,
    ),
}


def _summary_wording() -> tuple[int, str]:
    """The number and the sentence for the company in use now."""
    return _SUMMARY_WORDINGS.get(
        text_model.company() or "", (WORDING_WITH_SUMMARY, SUMMARY_SENTENCE)
    )


def wording() -> int:
    return _summary_wording()[0] if SUMMARY_FROM_TRANSCRIPT else WORDING


def key(choice: Any) -> str:
    """What one person agreed to: the choice and the wording they read."""
    return f"{choice.keep}:{choice.days or 'until-deleted'}:{wording()}"


def agreed(choice: Optional[Any], person: Any) -> bool:
    """Whether this person has agreed to what this call records now."""
    if not person.recording_agreed_at:
        return False
    return choice is None or person.recording_agreed_to == key(choice)


def covers_summary(choice: Optional[Any], person: Any) -> bool:
    """Whether what this person agreed to, for this choice, had the sentence
    about the summary, naming the company that would get the transcript now."""
    if not SUMMARY_FROM_TRANSCRIPT or not choice or not person.recording_agreed_at:
        return False
    start = f"{choice.keep}:{choice.days or 'until-deleted'}:"
    agreed_to = person.recording_agreed_to or ""
    return agreed_to == f"{start}{wording()}"


def summary_allowed(talk: Any) -> bool:
    """Whether both people agreed that this call's transcript is sent to write
    its summary."""
    return {"creator", "invitee"} <= {p.role for p in talk.participants} and all(
        covers_summary(talk.recording, p) for p in talk.participants
    )


def recording_mode(choice: Any) -> str:
    """MeetingBaas's recording_mode. A transcript needs the sound."""
    return "speaker_view" if choice.keep == "picture" else "audio_only"


def bot_name(choice: Any) -> str:
    """The facilitator's name in the meeting. "Diadi" still calls on it."""
    return "Diadi (transcribing)" if choice.keep == "transcript" else "Diadi (recording)"


_NOTICES = {
    "transcript": (
        "This call is being transcribed. Its sound is recorded for that, and "
        "deleted afterwards."
    ),
    "sound": "The sound of this call is being recorded and transcribed.",
    "picture": "The picture and sound of this call are being recorded and transcribed.",
}


def notice(choice: Any) -> str:
    """Said in the meeting and posted in its chat."""
    return (
        f"{_NOTICES[choice.keep]} "
        "If you don't agree to that, please leave the call now."
    )


_LINK_LINES = {
    "transcript": "Diadi, an AI, will be on this call, and the call is transcribed.",
    "sound": (
        "Diadi, an AI, will be on this call, and its sound is recorded and transcribed."
    ),
    "picture": (
        "Diadi, an AI, will be on this call, and its picture and sound are recorded "
        "and transcribed."
    ),
}


def link_line(choice: Any) -> str:
    """The line copied with the meeting link."""
    return _LINK_LINES[choice.keep]


_TITLES = {
    "transcript": "This call is transcribed, and only the transcript is kept",
    "sound": "The sound of this call is recorded and transcribed",
    "picture": "The picture and sound of this call are recorded and transcribed",
}


def title(choice: Any) -> str:
    return _TITLES[choice.keep]


def facts(choice: Any) -> list[str]:
    """What someone reads before ticking the box. Say only what is so."""
    how_long = (
        f"for {choice.days} days"
        if choice.days
        else "until the person who set up this call deletes it"
    )
    records = "the picture and sound" if choice.keep == "picture" else "the sound"
    lines = [
        "MeetingBaas, the service that brings Diadi into your meeting, records "
        f"{records} and has its transcription provider write out what is said. "
        "Diadi copies the transcript to its own server, encrypted."
    ]
    if choice.keep == "transcript":
        lines.append(
            "Then Diadi asks MeetingBaas to delete the sound and its transcript, "
            "normally soon after the call. If there's no transcript to copy, it asks "
            "after about a day, and if copying keeps failing, after 7 days."
        )
        lines.append(
            f"Diadi keeps its copy of the transcript {how_long}"
            + (", then deletes it." if choice.days else ".")
        )
    else:
        then = (
            ". Then Diadi deletes its copy and asks MeetingBaas to delete the rest."
            if choice.days
            else "."
        )
        lines.append(
            f"The recording and transcript are kept {how_long}{then} MeetingBaas may "
            "delete its own sooner, on a schedule that isn't confirmed for Diadi's "
            "account."
        )
    lines.append(
        "While the call runs, the sound goes to Deepgram, which turns speech into "
        "text, so Diadi can listen. OpenAI gets text, and Cartesia gets the words "
        "Diadi says. How long they keep what they get isn't confirmed."
    )
    can_open = (
        "."
        if choice.keep == "transcript"
        else ", and the recording. Diadi has no way for you to play the recording."
    )
    lines.append(
        "You can both read the transcript on the call's page afterwards. The people "
        f"who run Diadi can open it{can_open}"
    )
    lines.append(
        "The person who set up this call can delete it sooner: Diadi then deletes "
        "its copy and asks MeetingBaas to delete what it holds."
    )
    if SUMMARY_FROM_TRANSCRIPT:
        lines.append(_summary_wording()[1])
    return lines
