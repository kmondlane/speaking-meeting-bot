"""The facilitator's video tile: which card is on it, and what people say to it.

On Google Meet and Microsoft Teams the bot's camera is a page this server hosts
(app/stage_routes.py). It shows the facilitator's picture, and a card over it
when an intervention fires. The same page plays the facilitator's voice,
because MeetingBaas takes a bot's camera and its voice from one place.

Both people see the tile, so a card is built only from the fixed wording below.
Names, percentages, the goal, tension levels and anything someone said are
never read into one, whatever the intervention carries.

This also acts on the spoken requests that stand in for the cards' buttons
(core/voice_commands.py). That part works on every platform, with or without
the cards on the video.
"""

from __future__ import annotations

import asyncio
import hmac
import os
import re
import secrets
import uuid
from dataclasses import dataclass, replace
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import urlsplit

from core import referee
from core import voice_commands as vc
from core.connection import MEETING_DETAILS
from meetingbaas_pipecat.utils.logger import logger

TOKEN_KEY = "stage_token"

WARM = "warm"  # something needs attention
SAGE = "sage"  # a gentle prompt

# Which card gives way to which. A card replaces one that matters as much or less.
_LOW, _ASK, _STATE, _HIGH, _TOP = 10, 40, 50, 60, 100


@dataclass(frozen=True)
class Card:
    """One card. Everything here is shown to both people."""

    kind: str
    title: str
    body: str = ""
    # What to say, as shown, and the requests that count while it is up.
    say: Tuple[str, ...] = ()
    commands: Tuple[str, ...] = ()
    tone: str = SAGE
    icon: str = "speech"
    rank: int = _LOW
    # Seconds on the tile; None stays until it is answered or replaced.
    secs: Optional[float] = 15.0
    # The intervention it stands for, so the live page can close the same one.
    ref: str = ""

    def active(self) -> Tuple[str, ...]:
        """Every request that means something while this card is up."""
        if self.kind == "end_ask":
            return (*self.commands, vc.QUIET)
        if self.kind in ("break", "quiet", "one_ready"):
            return (*self.commands, vc.END)
        if self.kind in ("ending", "leaving"):
            return ()
        return (*self.commands, *vc.ALWAYS)

    def shown(self) -> Dict[str, Any]:
        """What the tile page is sent."""
        curly = str.maketrans("'", "’")
        return {
            "kind": self.kind,
            "title": self.title.translate(curly),
            "body": self.body.translate(curly),
            "say": [phrase.translate(curly) for phrase in self.say],
            "tone": self.tone,
            "icon": self.icon,
        }


_NOTED = {"say": ("Diadi, got it",), "commands": (vc.GOT_IT, vc.SKIP)}
_NOTED_OR_SKIP = {"say": ("Diadi, got it", "Diadi, skip"), "commands": (vc.GOT_IT, vc.SKIP)}
_READY = {"say": ("Diadi, I'm ready",), "commands": (vc.READY,)}

CARDS: Dict[str, Card] = {
    card.kind: card
    for card in (
        Card("opening", "Getting started", "What do you each want from this call?",
             icon="speech", secs=20, **_NOTED_OR_SKIP),
        Card("opening_catch_up", "Getting started", "What's been on your mind lately?",
             icon="speech", secs=20, **_NOTED_OR_SKIP),
        Card("opening_decide", "Getting started", "What are you deciding, and what matters to you?",
             icon="speech", secs=20, **_NOTED_OR_SKIP),
        Card("opening_done", "Over to you both", "You'll each get your say.",
             icon="speech", secs=10, **_NOTED_OR_SKIP),
        Card("icebreaker", "Who'll go first?", "Say what matters most to you today.",
             ("Diadi, I'll start", "Diadi, skip"), (vc.START, vc.SKIP),
             icon="speech", secs=20),
        Card("balance", "Making room", "Let's hear from you both.",
             icon="balance", secs=15, **_NOTED_OR_SKIP),
        Card("time", "Time check", "A few minutes left.",
             icon="clock", secs=15, **_NOTED_OR_SKIP),
        Card("silence", "A quiet moment", "Take your time.",
             ("Diadi, continue", "Diadi, skip"), (vc.CONTINUE, vc.SKIP),
             icon="quiet", secs=15),
        Card("goal_drift", "Back to the goal?", "You've moved on to something else.",
             ("Diadi, refocus", "Diadi, skip"), (vc.REFOCUS, vc.SKIP),
             icon="target", secs=20),
        Card("escalation", "Rising tension", "Would a short break help?",
             ("Diadi, take a break", "Diadi, we're okay"), (vc.OKAY,),
             tone=WARM, icon="warning", rank=_ASK, secs=45),
        Card("call_out", "Let's pause there", "Say it again, without the label.",
             tone=WARM, icon="hand", rank=_HIGH, secs=30, **_NOTED),
        Card("call_out_threat", "Let's pause there", "Say what you need instead.",
             tone=WARM, icon="hand", rank=_HIGH, secs=30, **_NOTED),
        Card("ground_rules", "Ground rules", "One at a time. Speak for yourself. No put-downs.",
             tone=WARM, icon="rules", rank=_HIGH, secs=40, **_NOTED),
        Card("reframe", "Try it another way", "Say it again, starting with “I”.",
             tone=WARM, icon="again", rank=_HIGH, secs=40, **_NOTED),
        Card("break_step", "Time for a break",
             f"Ask for one, and I'll wait {referee.BREAK_WAIT_WORDS}.",
             ("Diadi, take a break", "Diadi, we're ready"), (vc.READY, vc.GOT_IT),
             tone=WARM, icon="pause", rank=_HIGH, secs=None),
        Card("ending", "Ending the call", "Take care, both of you.",
             tone=WARM, icon="leave", rank=_TOP, secs=None),
        # The last step for hostile remarks: Diadi goes, the call is theirs.
        Card("leaving", "Diadi is leaving", "The call is still yours.",
             tone=WARM, icon="leave", rank=_TOP, secs=None),
        # Both people see it: no helpline, only the emergency number.
        Card("safety", "Safety first",
             "In immediate danger? Call your local emergency number. It's okay to end this call.",
             tone=WARM, icon="shield", rank=_TOP, secs=None, **_NOTED),
        Card("break", "On a break",
             f"I'll wait {referee.BREAK_WAIT_WORDS}. Carry on once you've both said it.",
             icon="pause", rank=_STATE, secs=None, **_READY),
        Card("quiet", "Facilitator paused", "It comes back when you both ask.",
             icon="pause", rank=_STATE, secs=None, **_READY),
        Card("one_ready", "One of you is ready", "Waiting for the other one of you.",
             icon="pause", rank=_STATE, secs=None, **_READY),
        Card("end_ask", "End the call?", "",
             ("Diadi, yes, end it", "Diadi, keep going"), (vc.END_YES, vc.END_NO),
             tone=WARM, icon="leave", rank=_HIGH, secs=30),
        # Brief answers to a request, shown while the voice says the same.
        Card("done_got_it", "Thank you", icon="check", secs=3),
        Card("done_skip", "Skipped", icon="check", secs=3),
        Card("done_okay", "Good to hear", "Carry on.", icon="check", secs=4),
        Card("done_refocus", "Back to your goal", icon="check", secs=4),
        Card("done_start", "Go ahead", icon="check", secs=4),
        Card("done_continue", "Take your time", icon="check", secs=4),
        Card("done_ready", "Welcome back", icon="check", secs=5),
        Card("done_stay", "Carrying on", icon="check", secs=4),
    )
}


def all_cards() -> List[Card]:
    """Every card, for the rendered images and the tests."""
    return list(CARDS.values())


_STEP_CARDS = {
    referee.CALL_OUT: "call_out",
    referee.GROUND_RULES: "ground_rules",
    referee.REFRAME: "reframe",
    referee.BREAK: "break_step",
    referee.END: "leaving",
}


# The card for the opening question, where the kind of call asks its own.
_OPENING_CARDS = {
    referee.CATCH_UP: "opening_catch_up",
    referee.DECIDE: "opening_decide",
}


def card_for(intervention: Dict[str, Any]) -> Optional[Card]:
    """The card for an intervention, or None if it has none.

    Only the type, the step and the whole minutes left are read. The message,
    the names and the numbers it also carries are for the live page.
    """
    kind = str(intervention.get("type") or "")
    about = intervention.get("metadata") or {}
    if kind == "conduct":
        name = _STEP_CARDS.get(str(about.get("step") or ""), "call_out")
        if name == "call_out" and about.get("kind") == referee.THREAT:
            name = "call_out_threat"
    elif kind == "opening":
        asked = _OPENING_CARDS.get(str(about.get("call") or ""), "opening")
        name = "opening_done" if about.get("opening") == "done" else asked
    elif kind == "time_warning":
        name = "time"
    else:
        name = kind
    card = CARDS.get(name)
    if card is None or name not in _FROM_INTERVENTIONS:
        return None
    if name == "time":
        seconds = about.get("time_remaining_seconds")
        if isinstance(seconds, (int, float)) and seconds > 0:
            minutes = max(round(seconds / 60), 1)
            left = "1 minute left." if minutes == 1 else f"{minutes} minutes left."
            card = replace(card, body=left)
    return replace(card, ref=str(intervention.get("id") or ""))


_FROM_INTERVENTIONS = {
    "opening", "opening_done", *_OPENING_CARDS.values(), "icebreaker", "balance", "time", "silence",
    "goal_drift", "escalation", "safety", "call_out_threat", *_STEP_CARDS.values(),
}


class _Tile:
    """One call's tile: the card on it and the pages showing it."""

    def __init__(self) -> None:
        self.card: Optional[Card] = None
        # Shown under any other card for as long as the facilitator is paused.
        self.paused: Optional[Card] = None
        self.on_break = False
        self.timer: Optional["asyncio.Task[None]"] = None

    def visible(self) -> Optional[Card]:
        return self.card or self.paused


_TILES: Dict[str, _Tile] = {}
# Pages open for a bot, by client id. There is one in a call; a page that is
# reloading may overlap with the one it replaces.
_PAGES: Dict[str, Set[Any]] = {}
# Bots that spoke with no page open, so each stretch is logged once.
_UNHEARD: Set[str] = set()


# -- The page as the bot's camera ---------------------------------------------


def video_cards_enabled() -> bool:
    """Off unless DIADI_VIDEO_CARDS is on: it also moves the bot's voice onto
    the page, so it should be heard in a real call before it is relied on."""
    return os.getenv("DIADI_VIDEO_CARDS", "").strip().lower() in {"1", "true", "yes", "on"}


def _host_is(host: str, *names: str) -> bool:
    return any(host == name or host.endswith(f".{name}") for name in names)


def camera_page_url(
    persona: Dict[str, Any], meeting_url: str, public_base_url: str
) -> Optional[str]:
    """The page to use as this bot's camera, or None for a still picture.

    MeetingBaas shows a page on Google Meet and Microsoft Teams only, and only
    from a public https address. Gives the bot a token for the page and keeps
    it with the bot's details.
    """
    if not persona.get("diadi_talk_id") or not video_cards_enabled():
        return None
    host = (urlsplit(meeting_url).hostname or "").lower()
    if not _host_is(host, "meet.google.com", "teams.microsoft.com", "teams.live.com"):
        return None
    base = urlsplit(public_base_url)
    if base.scheme != "https" or (base.hostname or "") in ("", "localhost", "127.0.0.1"):
        logger.warning("[STAGE] No cards on the video: BASE_URL isn't a public https address")
        return None
    persona[TOKEN_KEY] = secrets.token_urlsafe(32)
    return f"{public_base_url.rstrip('/')}/stage?token={persona[TOKEN_KEY]}"


def use_still_picture(persona: Dict[str, Any]) -> None:
    """MeetingBaas refused the page: the bot joins as it did before."""
    persona.pop(TOKEN_KEY, None)


def _persona(client_id: str) -> Dict[str, Any]:
    details = MEETING_DETAILS.get(client_id) or ()
    return details[5] if len(details) > 5 and isinstance(details[5], dict) else {}


def client_for_token(token: str) -> Optional[str]:
    """The bot a page belongs to. Tokens stop working when the call ends."""
    if not token:
        return None
    for client_id in list(MEETING_DETAILS):
        expected = _persona(client_id).get(TOKEN_KEY)
        if expected and hmac.compare_digest(str(expected).encode(), token.encode()):
            return client_id
    return None


def plays_voice(client_id: str) -> bool:
    """Whether this bot is heard through its page, not MeetingBaas's stream."""
    return bool(_persona(client_id).get(TOKEN_KEY))


async def play(client_id: str, audio: bytes) -> None:
    """Send the facilitator's voice (16-bit mono PCM) to its page."""
    if not _PAGES.get(client_id):
        if client_id not in _UNHEARD:
            _UNHEARD.add(client_id)
            logger.warning(f"[STAGE] No camera page open for {client_id}: it can't be heard")
        return
    _UNHEARD.discard(client_id)
    for page in list(_PAGES.get(client_id, ())):
        try:
            await page.send_bytes(audio)
        except Exception:
            _PAGES[client_id].discard(page)


def page_details(client_id: str) -> Dict[str, Any]:
    """What a page needs once: the picture and how the voice is encoded."""
    details = MEETING_DETAILS.get(client_id) or ()
    rate = re.sub(r"\D", "", str(details[4])) if len(details) > 4 else ""
    image = str(_persona(client_id).get("image") or "")
    return {
        "type": "hello",
        "rate": int(rate or 16) * 1000,
        # Two personas have a note here instead of an address.
        "picture": image if image.startswith("https://") else "",
    }


async def open_page(client_id: str, page: Any) -> None:
    """A page connected: tell it what to show now."""
    _PAGES.setdefault(client_id, set()).add(page)
    await page.send_json(page_details(client_id))
    talk_id = str(_persona(client_id).get("diadi_talk_id") or "")
    tile = _TILES.get(talk_id)
    card = tile.visible() if tile else None
    await page.send_json({"type": "card", "card": card.shown() if card else None})


def close_page(client_id: str, page: Any) -> None:
    pages = _PAGES.get(client_id)
    if pages is not None:
        pages.discard(page)
        if not pages:
            _PAGES.pop(client_id, None)


# -- Which card is up ---------------------------------------------------------


async def _refresh(talk_id: str) -> None:
    """Send the card to the page, and what can be said now to the bot."""
    from app.services.talk_service import talk_service
    from core.talk_store import get_talk

    tile = _TILES.get(talk_id)
    talk = get_talk(talk_id)
    if tile is None or talk is None or not talk.client_id:
        return
    card = tile.visible()
    message = {"type": "card", "card": card.shown() if card else None}
    for page in list(_PAGES.get(talk.client_id, ())):
        try:
            await page.send_json(message)
        except Exception:
            _PAGES[talk.client_id].discard(page)
    active = set(card.active() if card else vc.ALWAYS)
    if tile.paused and card is not tile.paused:
        # Under another card, the facilitator is still paused.
        active = (active | {vc.READY}) - {vc.BREAK, vc.QUIET}
    await talk_service._notify_pipecat(
        talk.client_id,
        {"action": "update_settings", "settings": {"commands": sorted(active)}},
    )


async def _show(talk_id: str, card: Card, answer: bool = False) -> None:
    """Put a card up, unless one that matters more is there.

    ``answer`` is for a card that responds to someone: it always shows.
    """
    tile = _TILES.setdefault(talk_id, _Tile())
    if tile.card and not answer and tile.card.rank > card.rank:
        return
    _stop_timer(tile)
    tile.card = card
    if card.secs is not None:
        tile.timer = asyncio.create_task(_take_down(talk_id, card))
    await _refresh(talk_id)


async def _take_down(talk_id: str, card: Card) -> None:
    await asyncio.sleep(card.secs or 0)
    tile = _TILES.get(talk_id)
    if tile and tile.card is card:
        tile.card = None
        tile.timer = None
        await _refresh(talk_id)


def _stop_timer(tile: _Tile) -> None:
    if tile.timer is not None:
        tile.timer.cancel()
        tile.timer = None


def forget(talk_id: str) -> None:
    """The call is over: drop its card."""
    tile = _TILES.pop(talk_id, None)
    if tile:
        _stop_timer(tile)


async def _close_pages(talk_id: str) -> None:
    from core.talk_store import get_talk

    talk = get_talk(talk_id)
    for page in _PAGES.pop(talk.client_id, set()) if talk and talk.client_id else ():
        try:
            await page.close(code=1000)
        except Exception:
            pass  # It went with the bot.


async def on_talk_event(talk_id: str, event_type: str, data: Dict[str, Any]) -> None:
    """Follow the events the live page gets (core/talk_store.py).

    Everything but an intervention and the call's own state is ignored:
    balance, tone and time left are for the live page alone.
    """
    if event_type == "intervention":
        card = card_for(data)
        if card:
            await _show(talk_id, card)
        return
    if event_type != "session_state":
        return

    status = data.get("status")
    if status in ("ending", "ended"):
        shown = _TILES.get(talk_id)
        if not (shown and shown.card and shown.card.kind == "leaving"):
            await _show(talk_id, CARDS["ending"], answer=True)
        if status == "ended":
            forget(talk_id)
            await _close_pages(talk_id)
        return
    tile = _TILES.setdefault(talk_id, _Tile())
    if status == "paused":
        if data.get("resumeRequestedBy"):
            tile.paused = CARDS["one_ready"]
        else:
            tile.paused = CARDS["break" if tile.on_break else "quiet"]
        # A prompt from before the pause is out of date; a safety card isn't.
        if tile.card and tile.card.rank < _TOP:
            _stop_timer(tile)
            tile.card = None
        await _refresh(talk_id)
    elif tile.paused:
        tile.paused, tile.on_break = None, False
        await _show(talk_id, CARDS["done_ready"])
        if tile.card is not CARDS["done_ready"]:
            # A safety card stays up. What can be said to Diadi is still new.
            await _refresh(talk_id)


async def acknowledge(talk_id: str, intervention_id: str) -> None:
    """Someone closed an intervention on the live page: take its card down."""
    tile = _TILES.get(talk_id)
    if tile and tile.card and intervention_id and tile.card.ref == intervention_id:
        _stop_timer(tile)
        tile.card = None
        await _refresh(talk_id)


# -- What people say to it ----------------------------------------------------

_ANSWERS = {
    vc.GOT_IT: ("done_got_it", "Thank you."),
    vc.SKIP: ("done_skip", "Okay, I'll leave that one."),
    vc.OKAY: ("done_okay", "Good to hear. Carry on."),
    vc.REFOCUS: (
        "done_refocus",
        "Okay. Let's come back to what you both wanted from this call. "
        "Where would you like to pick it up?",
    ),
    vc.START: ("done_start", "Go ahead."),
    vc.CONTINUE: ("done_continue", "Take your time."),
    vc.END_NO: ("done_stay", "Okay, we'll carry on."),
}


def _who(talk: Any, speaker: Optional[str]) -> Tuple[Optional[Any], bool]:
    """The person who spoke, and whether it was someone outside the two."""
    from core.talk_store import TALK_MEETING_NAMES, match_meeting_names

    if not speaker:
        return None, False
    known = TALK_MEETING_NAMES.get(talk.id, {})
    if speaker in known and known[speaker] is None:
        return None, True
    person = known.get(speaker)
    if person is None and len(talk.participants) == 2:
        person = match_meeting_names(talk.participants, [speaker]).get(speaker)
    return next((p for p in talk.participants if p.id == person), None), False


async def _say(talk: Any, text: str, line_id: str = "") -> None:
    from app.services.talk_service import talk_service

    await talk_service._notify_pipecat(
        talk.client_id,
        # It answers a request, so it is said during a pause too.
        {
            "action": "speak",
            "text": text,
            "wait": True,
            "while_paused": True,
            # Its last words, if it is waiting to hear that they were said.
            **({"line_id": line_id, "closing": True} if line_id else {}),
        },
    )


async def handle_command(talk_id: str, command: str, speaker: Optional[str] = None) -> None:
    """Do what someone in the call asked the facilitator for.

    Only the request and the speaker's name in the meeting arrive, never the
    words. Either person can do any of these alone, as with the live page's
    buttons, except bringing the facilitator back: that takes both.
    """
    from core import talk_store

    talk = talk_store.get_talk(talk_id)
    if talk is None or talk.status.value not in ("in_progress", "paused"):
        return
    tile = _TILES.setdefault(talk_id, _Tile())
    card = tile.visible()
    paused = talk.status.value == "paused"
    active = set(card.active() if card else vc.ALWAYS)
    if paused:
        active = (active | {vc.READY}) - {vc.BREAK, vc.QUIET}
    if command not in active:
        # The card changed while the words were on their way.
        return
    person, outsider = _who(talk, speaker)
    if outsider:
        logger.info(f"Talk {talk_id}: ignored a request from someone outside the two")
        return
    logger.info(f"Talk {talk_id}: asked for by voice: {command}")
    closed = tile.card.ref if tile.card else ""

    if command in (vc.BREAK, vc.QUIET):
        try:
            role = person.role if person else None
            await _pause(talk, role, tile, on_break=command == vc.BREAK)
        except ValueError:
            pass  # Someone pressed Pause at the same moment.
    elif command == vc.READY:
        await _ready(talk, person, paused)
    elif command == vc.END:
        await _show(talk_id, CARDS["end_ask"], answer=True)
        await _say(
            talk,
            "Do you want to end the call now? Say my name, then 'yes, end it' "
            "or 'keep going'.",
        )
    elif command == vc.END_YES:
        await _show(talk_id, CARDS["ending"], answer=True)
        # They asked for it, so it ends once that is said, or if it can't be.
        line_id = f"end-{uuid.uuid4()}"
        talk_store.wait_for_closing_words(talk_id, line_id, unless_unheard=False)
        await _say(
            talk, "Okay, I'm ending the call now. Take care, both of you.", line_id
        )
    else:
        safety = tile.card is not None and tile.card.kind == "safety"
        name, line = _ANSWERS[command]
        if command == vc.REFOCUS:
            talk_store.record_on_goal(talk_id, True)
        await _show(talk_id, CARDS[name], answer=True)
        await _say(talk, "Okay. I'll stay out of the way." if safety else line)

    if closed:
        # Close the same card on the live pages.
        await talk_store.broadcast_talk_event(
            talk_id, "intervention_closed", {"interventionId": closed}
        )


async def take_break(talk_id: str, role: Optional[str] = None) -> Any:
    """A card's "take a break" button: the same as asking for one aloud.

    Raises:
        ValueError: If the call isn't found or isn't in progress.
    """
    from core import talk_store

    talk = talk_store.get_talk(talk_id)
    if talk is None:
        raise ValueError("Call not found")
    tile = _TILES.setdefault(talk_id, _Tile())
    closed = tile.card.ref if tile.card else ""
    await _pause(talk, role, tile, on_break=True)
    if closed:
        # Close the same card on the other person's page.
        await talk_store.broadcast_talk_event(
            talk_id, "intervention_closed", {"interventionId": closed}
        )
    return talk


async def _pause(
    talk: Any, role: Optional[str], tile: _Tile, on_break: bool
) -> None:
    from app.services.talk_service import talk_service

    before, tile.on_break = tile.on_break, on_break
    try:
        await talk_service.pause_facilitation(talk.id, role)
    except ValueError:
        tile.on_break = before
        raise
    await _say(
        talk,
        f"Okay, let's take a break. I'll wait up to {referee.BREAK_WAIT_WORDS}. "
        "When you're ready to go on, each of you say my name and 'I'm ready'."
        if on_break
        else "Okay, I'll stay quiet. If you both want me back, each of you say "
        "my name and 'I'm ready'.",
    )


async def _ready(talk: Any, person: Any, paused: bool) -> None:
    from app.services.talk_service import talk_service
    from core.talk_store import TALK_RESUME_ASKS, display_names

    if not paused:
        # The facilitator asked for a break and nobody paused it.
        await _show(talk.id, CARDS["done_ready"], answer=True)
        await _say(talk, "Welcome back. Let's pick up where you left off.")
        return
    if person is None:
        # Coming back takes both people, so it has to know who this is.
        await _say(
            talk,
            "I couldn't tell which of you that was. Could you each say it on "
            "your own, or press Resume on your Diadi page?",
        )
        return
    try:
        talk = await talk_service.resume_facilitation(talk.id, person.role)
    except ValueError:
        return
    if talk.status.value != "paused":
        await _say(talk, "Welcome back, both of you. Let's pick up where you left off.")
        return
    asked = TALK_RESUME_ASKS.get(talk.id, set())
    names = display_names(talk)
    waiting = [names[p.id].strip() for p in talk.participants if p.role not in asked]
    other = waiting[0] if len(waiting) == 1 else ""
    if other and not talk.facilitator.anonymous_mode:
        other = other.split()[0]
    await _say(
        talk,
        f"Thank you. {other}, say my name and 'I'm ready' whenever you are."
        if other
        else "Thank you. I'll wait for the other one of you.",
    )
