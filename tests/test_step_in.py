"""Diadi on a call earns the right to speak.

Each person picks when Diadi may step in without being asked, and it uses only
what both picked: quiet by default, short lines, safety always on. Calls set
up before the choice keep working as they did. The names are made up.
"""

from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

import core.recording_notice as notice
from app.diadi_models import RecordingChoice
from app.services.talk_service import GREETING, opening_message
from core import recording_choice, referee, step_in
from core.intervention_engine import (
    InterventionEngine,
    InterventionModality,
    InterventionType,
)

ZOOM = "https://zoom.us/j/123456789"
TALK = {
    "goal": "Where we spend the holidays",
    "relationship_context": "Siblings",
    "partner_name": "Ben",
    "creator_name": "Ana",
    "platform": "zoom",
    "meeting_url": ZOOM,
}
CHOSEN = recording_choice.key(RecordingChoice())
# The shorter recording line in the design, not yet checked against the legal
# read: used here only to show the rest of the opening is the design's.
DESIGN_NOTICE = "This call is being transcribed, so say now if that's a problem."


def words(text: str) -> int:
    return len(text.split())


def people(creator=None, invitee=None, *, invited=True, asked=None):
    """A talk's two people with their answers (None: not answered). ``asked``
    says whether the call was set up with the question; by default, whenever
    someone answered."""
    found = [SimpleNamespace(role="creator", step_in=creator)]
    if invited:
        found.append(SimpleNamespace(role="invitee", step_in=invitee))
    if asked is None:
        asked = creator is not None or invitee is not None
    return SimpleNamespace(participants=found, asks_step_in=asked)


# --- what both picked ---


def test_only_what_both_picked_counts():
    talk = people(["insults", "time", "silence"], ["insults", "silence", "lead"])
    assert step_in.agreed(talk) == {"insults", "silence"}


def test_someone_who_has_not_answered_has_agreed_to_nothing():
    talk = people(["insults", "time", "silence", "lead"], None)
    assert step_in.agreed(talk) == set()
    assert not step_in.both_answered(talk)
    # Before anyone accepts, one person alone turns on nothing.
    alone = people(["silence", "balance", "insults"], invited=False)
    assert step_in.agreed(alone) == set()
    # Nor does a call set up with the question that nobody has answered yet.
    assert step_in.agreed(people(None, None, asked=True)) == set()


def test_with_an_answer_missing_the_opening_claims_no_agreement():
    said = opening_message(
        "Hello.", "lead", ["Ben", "Ana"], step_in=set(), both_answered=False
    )
    assert "You've both" not in said
    assert "I'll stay quiet unless you call on me." in said
    assert said.endswith("Ben, do you want to start?")
    # Engine: nothing agreed, so not even a call-out; safety still speaks.
    made = engine(set())
    assert made.on_conduct(referee.INSULT, "a") is None
    assert made.on_conduct(referee.SAFETY, "a") is not None


def test_a_call_set_up_before_the_choice_has_none():
    assert step_in.agreed(people(None, None)) is None
    assert not step_in.chosen(people(None, None))


def test_unknown_choices_are_dropped_and_the_order_is_fixed():
    assert step_in.clean(["lead", "nonsense", "INSULTS", "lead"]) == ["insults", "lead"]
    assert step_in.clean(None) is None
    assert step_in.clean([]) == []


def test_quiet_unless_called_on_is_a_choice():
    assert step_in.agreed(people([], ["insults"])) == set()


def test_nothing_in_common_is_never_called_an_agreement():
    """One ticked insults, the other the time: neither asked it to be quiet, and
    the opening doesn't give away that their answers differ."""
    for answers in ((["insults"], ["time"]), ([], []), ([], ["insults"])):
        said = step_in.agreement_sentence(step_in.agreed(people(*answers)), True)
        assert said == "I'll stay quiet unless you call on me."


# --- the opening ---


def test_the_disagreement_opening_is_the_designs_45_words():
    said = opening_message(
        DESIGN_NOTICE, "lead", ["Ana", "Ben"], kind="disagreement", step_in={"insults"}
    )
    assert said == (
        "Hi, I'm Diadi, an AI. You've both said I can step in if it gets insulting. "
        "Otherwise I'll stay quiet. Say my name if you want me. This call is being "
        "transcribed, so say now if that's a problem. Ana, do you want to start?"
    )
    assert words(said) == 45


def test_the_opening_with_the_recording_notice_in_use_is_short():
    notice_now = recording_choice.notice(RecordingChoice())
    said = opening_message(
        notice_now, "lead", ["Ana", "Ben"], step_in=set(step_in.DEFAULTS)
    )
    assert said.startswith(GREETING)
    assert notice_now in said
    assert "ground rules" not in said and "Take your time" not in said
    # About 106 words before; the notice alone is 23 of these.
    assert words(said) <= 70


def test_it_opens_with_a_question_only_if_both_let_it_lead():
    leads = opening_message(
        DESIGN_NOTICE, "background", ["Ana", "Ben"], step_in={"lead"}
    )
    assert leads.endswith("Ana, what do you most want from this call?")
    assert "stay quiet" not in leads
    quiet = opening_message(DESIGN_NOTICE, "lead", ["Ana", "Ben"], step_in=set())
    assert quiet.endswith("Ana, do you want to start?")
    nameless = opening_message(DESIGN_NOTICE, "lead", [], step_in=set())
    assert nameless.endswith("Who'd like to start?")


def test_the_agreement_lists_what_both_picked_in_one_sentence():
    said = step_in.agreement_sentence({"time", "insults", "silence"})
    assert said == (
        "You've both said I can step in if it gets insulting, when five minutes are "
        "left and after a long silence. Otherwise I'll stay quiet."
    )


def test_an_older_call_opens_short_too_and_as_it_was_set_up():
    lead = opening_message(DESIGN_NOTICE, "lead", ["Ana", "Ben"])
    assert lead.startswith(GREETING) and "ground rules" not in lead
    assert lead.endswith("Ana, what do you most want from this call?")
    background = opening_message(DESIGN_NOTICE, "background", ["Ana", "Ben"])
    assert "I'll stay quiet unless you need me." in background
    assert "?" not in background.replace("that's a problem.", "")


# --- short lines ---


def test_every_line_it_says_is_short():
    lines = [
        referee.line_for(step, kind, "Ana", "Ben")
        for step in referee.STEPS
        for kind in referee.HOSTILE
    ]
    lines += list(referee.opening_lines("Ana", "Ben").values())
    from core.intervention_engine import InterventionTemplates as T

    lines += [
        T.BALANCE_VOICE.format(name="Ben"),
        T.BALANCE_VOICE_GENTLE.format(name="Ben"),
        T.TIME_5_MIN_TOPIC,
        T.GOAL_DRIFT_VOICE,
        T.ESCALATION_PAUSE,
    ]
    for line in lines:
        assert words(line) <= 26, line


def test_the_call_out_is_the_designs():
    said = referee.line_for(referee.CALL_OUT, referee.INSULT, "Ana", "Ben")
    assert (
        said == "Ana, hang on. That was about Ben, not the problem. What's the problem?"
    )


def test_the_last_step_says_diadi_leaves_and_the_call_goes_on():
    said = referee.line_for(referee.END, referee.INSULT, "Ana", "Ben")
    assert said == "I'm not helping any more, so I'm leaving. The call is still yours."


def test_no_line_says_a_helpline():
    for text in (referee.SAFETY_LINE, referee.SAFETY_LINE_SHORT, referee.SAFETY_NOTE):
        assert "helpline" not in text.lower() and "hotline" not in text.lower()
        assert not any(ch.isdigit() for ch in text)


# --- the engine uses only what both picked ---


def engine(picked=step_in.DEFAULTS, **config):
    made = InterventionEngine(
        "talk-1",
        datetime.utcnow() - timedelta(minutes=10),
        30,
        {"step_in": set(picked), "silence_detection": True, **config},
    )
    made.set_participant_names({"a": "Ana", "b": "Ben"})
    made.bot_has_greeted = True
    return made


SEVERE = {
    "quiet_speaker": "b",
    "participantA": {"name": "Ana", "percentage": 85},
    "participantB": {"name": "Ben", "percentage": 15},
}


def test_by_default_it_stays_quiet_through_a_lopsided_tense_drifting_call():
    made = engine()
    assert not made.leads and made.opening_state == "done"
    for _ in range(3):
        found = made.evaluate(
            "severe_imbalance", SEVERE, timedelta(seconds=40), 0.95, False, "x"
        )
        assert found is None
        made.last_intervention = None
    # Tension isn't a choice: nothing, not even a card.
    made.tension_start = datetime.utcnow() - timedelta(minutes=1)
    assert made.evaluate("balanced", None, None, 0.95) is None


def test_a_long_silence_gets_a_line_only_if_both_picked_it():
    quiet_at = datetime.utcnow() - timedelta(minutes=2)
    made = engine(step_in.DEFAULTS)
    made.someone_has_spoken = True
    assert not made.pause_tick(1, False, False, quiet_at)
    both = engine({*step_in.DEFAULTS, "silence"}, silence_detection=False)
    both.someone_has_spoken = True
    assert both.pause_tick(1, False, False, quiet_at)


def test_five_minutes_left_is_one_spoken_line_by_default():
    made = engine()
    made.talk_start = datetime.utcnow() - timedelta(minutes=25)
    found = made.evaluate("balanced", None, None, 0.0, True, "x")
    assert found.type == InterventionType.TIME_WARNING
    assert found.modality == InterventionModality.VOICE
    assert found.message == "Five minutes left. What do you want settled before you go?"
    unticked = engine({"insults"})
    unticked.talk_start = made.talk_start
    assert unticked.evaluate("balanced", None, None, 0.0, True, "x") is None


def test_five_minutes_left_is_true_after_a_break():
    """The call's timer leaves a pause out, and so does this."""
    made = engine()
    made.talk_start = datetime.utcnow() - timedelta(minutes=25)
    made.pause()
    made.paused_at -= timedelta(minutes=20)  # paused five minutes in
    assert made.get_time_remaining() > timedelta(minutes=24)
    made.resume()
    assert made.evaluate("balanced", None, None, 0.0, True, "x") is None
    made.talk_start -= timedelta(minutes=20)
    found = made.evaluate("balanced", None, None, 0.0, True, "x")
    assert found.message.startswith("Five minutes left")


def test_five_minutes_left_is_aloud_whatever_else_was_said():
    made = engine({"time", "balance"})
    made.talk_start = datetime.utcnow() - timedelta(minutes=25)
    made.prompts_spoken = [datetime.utcnow()] * step_in.MOST_PROMPTS
    made.last_voice_prompt = datetime.utcnow()
    found = made.evaluate("balanced", None, None, 0.0, True, "x")
    assert found.modality == InterventionModality.VOICE


def test_what_both_picked_counts_whatever_the_setup_switches_say():
    """The opening says it may step in for this, so it does."""
    made = engine({"balance"}, dialogue_equity=False)
    found = made.evaluate("severe_imbalance", SEVERE)
    assert found.modality == InterventionModality.VOICE
    assert engine(dialogue_equity=True).evaluate("severe_imbalance", SEVERE) is None


def test_an_insult_is_called_out_only_if_both_picked_that():
    assert engine().on_conduct(referee.INSULT, "a").type == InterventionType.CONDUCT
    assert engine(set()).on_conduct(referee.INSULT, "a") is None


def test_safety_is_always_on():
    found = engine(set()).on_conduct(referee.SAFETY, "a")
    assert found.type == InterventionType.SAFETY
    assert found.modality == InterventionModality.VOICE


def test_at_most_two_short_prompts_in_thirty_minutes():
    made = engine({"insults", "balance", "drift", "time"})
    spoken = []
    for _ in range(4):
        made.last_intervention = None
        made.last_intervention_by_type.clear()
        made.last_voice_prompt = None
        found = made.evaluate("severe_imbalance", SEVERE, None, 0.0, True, "x")
        spoken.append(found.modality)
    assert spoken.count(InterventionModality.VOICE) == 2
    assert spoken[2:] == [InterventionModality.VISUAL] * 2
    # A hostile remark isn't one of them.
    assert made.on_conduct(referee.INSULT, "a").modality == InterventionModality.VOICE


def test_it_leads_only_if_both_picked_that():
    assert engine({"lead"}).leads
    assert not engine({"insults"}).leads


def test_an_older_call_works_as_it_was_set_up():
    made = InterventionEngine(
        "t", datetime.utcnow() - timedelta(minutes=10), 30, {"activity": "lead"}
    )
    assert made.step_in is None and made.leads
    found = made.evaluate("severe_imbalance", SEVERE)
    assert found.modality == InterventionModality.VOICE


# --- the voice ---


def test_a_diadi_call_speaks_at_cartesias_normal_speed():
    # The bot's module can't share a process with the API's (test_tts_config.py).
    from tests.test_tts_config import run_snippet

    speeds = (
        "print(m.resolve_tts_speed({'diadi_talk_id': 't-1'}), m.resolve_tts_speed({}))"
    )
    assert run_snippet(speeds) == "1.0 1.2"
    # A speed set for other bots doesn't speed Diadi up; its own setting does.
    assert run_snippet(speeds, CARTESIA_TTS_SPEED="1.3") == "1.0 1.3"
    assert run_snippet(speeds, DIADI_TTS_SPEED="0.9") == "0.9 1.2"


def test_a_diadi_call_is_never_told_to_speak_fast_or_hide_that_it_is_an_ai():
    from utils.system_prompt import build_system_prompt

    persona = {
        "prompt": "Be calm.",
        "additional_content": "# notes.md\nBoth like walks.",
        "diadi_talk_id": "t-1",
        "diadi_guide": referee.guide_for(referee.DISAGREEMENT),
    }
    prompt = build_system_prompt(persona, "neutral_mediator")
    assert "Both like walks." in prompt
    assert "SPEAK FAST" not in prompt and "TOO POLITE" not in prompt
    assert "do not say you are an AI" not in prompt
    assert "say so plainly if asked" in prompt
    other = build_system_prompt({**persona, "diadi_talk_id": None}, "x")
    assert "SPEAK FAST" in other and "do not say you are an AI" in other


# --- both people choose, through the API ---


@pytest_asyncio.fixture(autouse=True)
async def diadi_db(tmp_path, monkeypatch):
    from core import database

    monkeypatch.setenv("OPENAI_API_KEY", "test-openai-key")
    monkeypatch.setenv("MEETING_BAAS_API_KEY", "test-api-key")
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "diadi-test.db"))
    await database.init_db()
    yield
    from core.connection import MEETING_DETAILS
    from core.process import PIPECAT_PROCESSES
    from core.talk_store import TALK_STORE, stop_talk_timer

    for talk_id in list(TALK_STORE):
        stop_talk_timer(talk_id)
        notice.forget(talk_id)
    TALK_STORE.clear()
    MEETING_DETAILS.clear()
    PIPECAT_PROCESSES.clear()
    await database.close_db()


@pytest.fixture
def app():
    with patch("config.validation.run_startup_validation"):
        from app.main import create_app

        return create_app()


@pytest.fixture
def create_bot():
    with (
        patch("app.routes._poll_bot_admission", new=AsyncMock()),
        patch("app.routes.start_pipecat_process", return_value=MagicMock()),
        patch("app.routes.create_meeting_bot", return_value="bot-1") as made,
    ):
        yield made


def _browser(app) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _accept(browser, talk, **answer):
    return await browser.post(
        f"/talks/{talk['id']}/consent",
        json={
            "invite_token": talk["invite_token"],
            "invitee_name": "Ben",
            "consented": True,
            "recording_agreed": True,
            "agreed_to": CHOSEN,
            **answer,
        },
    )


def _said() -> str:
    from core.connection import MEETING_DETAILS

    return list(MEETING_DETAILS.values())[-1][5]["entry_message"]


@pytest.mark.asyncio
async def test_each_answers_for_themselves_and_sees_only_what_both_picked(app):
    async with _browser(app) as ana, _browser(app) as ben:
        made = await ana.post(
            "/talks", json={**TALK, "step_in": ["insults", "time", "silence"]}
        )
        talk = made.json()
        mine = (await ana.get(f"/talks/{talk['id']}")).json()["step_in_view"]
        assert mine == {
            "mine": ["insults", "time", "silence"],
            "agreed": [],
            "both_answered": False,
        }
        accepted = await _accept(ben, talk, step_in=["silence", "lead"])
        assert accepted.status_code == 200
        # Neither answer goes to the other person, here or anywhere.
        assert all(p["step_in"] is None for p in accepted.json()["participants"])
        theirs = (await ben.get(f"/talks/invite/{talk['invite_token']}")).json()
        assert theirs["step_in_view"] == {
            "mine": ["silence", "lead"],
            # Not yet: tick everything and it would be the other's answer.
            "agreed": [],
            "both_answered": True,
        }
        assert all(p["step_in"] is None for p in theirs["participants"])
        shown = (await ana.get(f"/talks/{talk['id']}")).json()
        assert shown["step_in_view"]["agreed"] == []


@pytest.mark.asyncio
async def test_each_can_change_their_answer_until_the_call_starts(app, create_bot):
    async with _browser(app) as ana, _browser(app) as ben:
        talk = (await ana.post("/talks", json=TALK)).json()
        # Not in the call yet.
        early = await ben.put(
            f"/talks/{talk['id']}/step-in",
            json={"choices": ["lead"], "invite_token": talk["invite_token"]},
        )
        assert early.status_code == 400
        await _accept(ben, talk, step_in=["insults", "time", "lead"])
        changed = await ben.put(
            f"/talks/{talk['id']}/step-in",
            json={"choices": ["insults", "lead"], "invite_token": talk["invite_token"]},
        )
        assert changed.status_code == 200
        assert changed.json()["step_in_view"]["mine"] == ["insults", "lead"]
        wrong = await ben.put(
            f"/talks/{talk['id']}/step-in",
            json={"choices": [], "invite_token": "not-the-token"},
        )
        assert wrong.status_code == 403
        ana_now = await ana.put(
            f"/talks/{talk['id']}/step-in", json={"choices": ["insults", "lead"]}
        )
        assert ana_now.json()["step_in_view"]["agreed"] == []
        await ana.post(
            f"/talks/{talk['id']}/recording-agreement",
            json={"agreed": True, "agreed_to": CHOSEN},
        )
        started = await ana.post(
            f"/talks/{talk['id']}/start", json={"meeting_url": ZOOM}
        )
        assert started.status_code == 200, started.text
        # Nothing can be changed any more, so what both picked is no secret.
        now = (await ana.get(f"/talks/{talk['id']}")).json()
        assert now["step_in_view"]["agreed"] == ["insults", "lead"]
        late = await ana.put(f"/talks/{talk['id']}/step-in", json={"choices": []})
        assert late.status_code == 400
    said = _said()
    assert said.startswith(GREETING)
    assert "You've both said I can step in if it gets insulting." in said
    assert said.endswith("Ben, what do you most want from this call?")
    assert "ground rules" not in said


@pytest.mark.asyncio
async def test_a_new_call_is_quiet_by_default_even_in_a_disagreement(app, create_bot):
    async with _browser(app) as ana, _browser(app) as ben:
        talk = (
            await ana.post(
                "/talks",
                json={
                    **TALK,
                    "facilitator": {"kind": "disagreement", "activity": "lead"},
                    # What the setup screen sends when nothing is changed.
                    "step_in": list(step_in.DEFAULTS),
                },
            )
        ).json()
        await _accept(ben, talk, step_in=list(step_in.DEFAULTS))
        await ana.post(
            f"/talks/{talk['id']}/recording-agreement",
            json={"agreed": True, "agreed_to": CHOSEN},
        )
        assert (
            await ana.post(f"/talks/{talk['id']}/start", json={"meeting_url": ZOOM})
        ).status_code == 200
    from core.talk_store import TALK_INTERVENTION_ENGINES

    made = TALK_INTERVENTION_ENGINES[talk["id"]]
    assert made.step_in == set(step_in.DEFAULTS)
    assert not made.leads and not made.allows(step_in.SILENCE)
    said = _said()
    assert said.endswith("Ben, do you want to start?")
    assert words(said) <= 70
    # The bot gets the notice, to say again if the greeting is talked over.
    from core.connection import MEETING_DETAILS

    persona = list(MEETING_DETAILS.values())[-1][5]
    assert persona["diadi_notice"] == recording_choice.notice(RecordingChoice())
    assert persona["diadi_notice"] in said


# --- talking over Diadi stops it, whatever it is saying ---


# How the server sends a safety line, and the notice for someone who just joined.
SAFETY = {"wait": True, "keep": True, "urgent": True}
JOINED = {"wait": True, "keep": True}


class _Gate:
    """A FacilitationGate with its outputs caught, and short waits."""

    def __init__(self, notice_text=""):
        from scripts.diadi_pipeline import FacilitationGate, FacilitationState

        self.gate = FacilitationGate(
            FacilitationState(), SimpleNamespace(emit=AsyncMock()), notice=notice_text
        )
        self.gate.YIELD_AFTER_SECS = 0.05
        self.gate.GAP_SECS = 0.05
        self.gate.SHORT_GAP_SECS = 0.05
        self.gate.GREETING_HEARD_SECS = 0
        self.gate.JOINED_AGO_SECS = 0
        # The voice here is done in no time (tests/test_call_timings.py has the
        # real lengths).
        self.gate._stopped_too_soon = lambda: False
        self.gate.everyone_is_here()
        self.gate.push_frame = AsyncMock()
        self.gate.broadcast_interruption = AsyncMock()

    async def frame(self, frame):
        from pipecat.processors.frame_processor import FrameDirection

        await self.gate.process_frame(frame, FrameDirection.DOWNSTREAM)

    async def talk(self, seconds):
        import asyncio

        from pipecat.frames.frames import (
            VADUserStartedSpeakingFrame,
            VADUserStoppedSpeakingFrame,
        )

        await self.frame(VADUserStartedSpeakingFrame())
        await asyncio.sleep(seconds)
        await self.frame(VADUserStoppedSpeakingFrame())
        await asyncio.sleep(0.15)

    async def voice(self, speaking):
        from pipecat.frames.frames import (
            BotStartedSpeakingFrame,
            BotStoppedSpeakingFrame,
        )

        await self.frame(
            BotStartedSpeakingFrame() if speaking else BotStoppedSpeakingFrame()
        )

    async def called_on(self):
        """Someone says "Diadi": pipecat interrupts. True if that reached the
        voice, which then stops."""
        from pipecat.frames.frames import InterruptionFrame

        before = self._passed(InterruptionFrame)
        await self.frame(InterruptionFrame())
        return len(self._passed(InterruptionFrame)) > len(before)

    async def answer(self, text):
        from pipecat.frames.frames import (
            LLMFullResponseEndFrame,
            LLMFullResponseStartFrame,
            LLMTextFrame,
        )

        for frame in (
            LLMFullResponseStartFrame(),
            LLMTextFrame(text),
            LLMFullResponseEndFrame(),
        ):
            await self.frame(frame)

    def answers(self):
        from pipecat.frames.frames import LLMTextFrame

        return [frame.text for frame in self._passed(LLMTextFrame)]

    def _passed(self, kind):
        return [
            call.args[0]
            for call in self.gate.push_frame.await_args_list
            if isinstance(call.args[0], kind)
        ]

    @property
    def stops(self):
        return self.gate.broadcast_interruption.await_count

    def spoken(self):
        from pipecat.frames.frames import TTSSpeakFrame

        return [
            call.args[0].text
            for call in self.gate.push_frame.await_args_list
            if isinstance(call.args[0], TTSSpeakFrame)
        ]


@pytest.mark.asyncio
async def test_a_line_from_the_server_stops_for_a_speaker_not_a_cough():
    caught = _Gate()
    await caught.gate.say("Five minutes left. What do you want settled before you go?")
    await caught.talk(0.01)
    assert caught.stops == 0
    await caught.talk(0.2)
    assert caught.stops == 1


@pytest.mark.asyncio
async def test_an_answer_when_called_on_stops_too():
    from pipecat.frames.frames import (
        BotStartedSpeakingFrame,
        LLMFullResponseStartFrame,
        LLMTextFrame,
    )

    caught = _Gate()
    await caught.frame(LLMFullResponseStartFrame())
    await caught.frame(LLMTextFrame("You could each say what you need."))
    await caught.frame(BotStartedSpeakingFrame())
    await caught.talk(0.2)
    assert caught.stops == 1


@pytest.mark.asyncio
async def test_once_it_has_finished_talking_stops_nothing():
    from pipecat.frames.frames import BotStartedSpeakingFrame, BotStoppedSpeakingFrame

    caught = _Gate()
    await caught.gate.say("Ana, hang on.")
    await caught.frame(BotStartedSpeakingFrame())
    await caught.frame(BotStoppedSpeakingFrame())
    await caught.talk(0.2)
    assert caught.stops == 0


@pytest.mark.asyncio
async def test_safety_and_the_recording_notice_are_said_to_the_end():
    caught = _Gate()
    await caught.gate.say(referee.SAFETY_LINE_SHORT, keep=True)
    await caught.talk(0.2)
    assert caught.stops == 0


async def _until(check, seconds=1.0):
    """Wait until ``check()`` holds, or the time is up."""
    import asyncio

    for _ in range(int(seconds / 0.02)):
        if check():
            return True
        await asyncio.sleep(0.02)
    return check()


@pytest.mark.asyncio
async def test_the_greeting_waits_for_a_gap_before_it_starts():
    from pipecat.frames.frames import (
        VADUserStartedSpeakingFrame,
        VADUserStoppedSpeakingFrame,
    )

    caught = _Gate()
    caught.gate.GAP_SECS = 0.3
    await caught.frame(VADUserStartedSpeakingFrame())
    await caught.gate.greet("Hi, I'm Diadi, an AI.")
    # Someone is talking: it waits, however long, and nothing newer replaces it.
    await caught.gate.say("Five minutes left.", wait=True)
    import asyncio

    await asyncio.sleep(0.4)
    assert caught.spoken() == []
    await caught.frame(VADUserStoppedSpeakingFrame())
    await asyncio.sleep(0.15)
    assert caught.spoken() == []  # a breath isn't a gap
    assert await _until(lambda: caught.spoken()[:1] == ["Hi, I'm Diadi, an AI."])
    await caught.gate.cleanup()


@pytest.mark.asyncio
async def test_a_greeting_talked_over_is_said_again_in_full_then_its_notice_kept():
    from pipecat.frames.frames import BotStartedSpeakingFrame, BotStoppedSpeakingFrame

    told = recording_choice.notice(RecordingChoice())
    caught = _Gate(told)
    greeting = opening_message(told, "lead", ["Ben", "Ana"], step_in={"insults"})
    await caught.gate.greet(greeting)
    assert await _until(lambda: caught.spoken() == [greeting])
    await caught.frame(BotStartedSpeakingFrame())
    await caught.talk(0.2)
    assert caught.stops == 1
    await caught.frame(BotStoppedSpeakingFrame())
    # All of it again, not only the notice: who it is, what was agreed, how to
    # call on it.
    assert await _until(lambda: caught.spoken() == [greeting, greeting])
    await caught.frame(BotStartedSpeakingFrame())
    await caught.talk(0.2)
    assert caught.stops == 2
    await caught.frame(BotStoppedSpeakingFrame())
    # Whoever missed the greeting twice still hears that it's an AI.
    assert await _until(
        lambda: caught.spoken()[-1] == f"{referee.INTRODUCTION} {told}"
    )
    # That one is said to the end.
    await caught.frame(BotStartedSpeakingFrame())
    await caught.talk(0.2)
    assert caught.stops == 2
    await caught.gate.cleanup()


@pytest.mark.asyncio
async def test_a_line_waits_for_a_real_gap_and_goes_out_of_date():
    import asyncio

    from pipecat.frames.frames import (
        VADUserStartedSpeakingFrame,
        VADUserStoppedSpeakingFrame,
    )

    caught = _Gate()
    caught.gate.GAP_SECS = 0.3
    await caught.frame(VADUserStartedSpeakingFrame())
    await caught.gate.say("Five minutes left.", wait=True)
    await caught.frame(VADUserStoppedSpeakingFrame())
    await asyncio.sleep(0.15)
    assert caught.spoken() == []
    assert await _until(lambda: caught.spoken() == ["Five minutes left."])
    # One that waits too long is dropped, not said late.
    caught.gate.STALE_SECS = 0.2
    await caught.frame(VADUserStartedSpeakingFrame())
    await caught.gate.say("Back to what you came to talk about?", wait=True)
    await asyncio.sleep(0.4)
    await caught.frame(VADUserStoppedSpeakingFrame())
    await asyncio.sleep(0.6)
    assert caught.spoken() == ["Five minutes left."]
    await caught.gate.cleanup()


@pytest.mark.asyncio
async def test_a_waiting_line_doesnt_go_out_while_diadi_is_speaking():
    from pipecat.frames.frames import BotStartedSpeakingFrame, BotStoppedSpeakingFrame

    caught = _Gate()
    await caught.gate.say("Ana, hang on.")
    await caught.frame(BotStartedSpeakingFrame())
    await caught.gate.say("Five minutes left.", wait=True)
    import asyncio

    await asyncio.sleep(0.3)
    assert caught.spoken() == ["Ana, hang on."]
    await caught.frame(BotStoppedSpeakingFrame())
    assert await _until(lambda: caught.spoken()[-1] == "Five minutes left.")
    await caught.gate.cleanup()


@pytest.mark.asyncio
async def test_a_safety_line_behind_another_line_stops_it_and_is_said_to_the_end():
    from pipecat.frames.frames import BotStartedSpeakingFrame, BotStoppedSpeakingFrame

    caught = _Gate()
    await caught.gate.say("Ana, hang on. That was about Ben, not the problem.")
    await caught.frame(BotStartedSpeakingFrame())
    await caught.gate.say(referee.SAFETY_LINE_SHORT, **SAFETY)
    # The line being said stops for it, and the safety line goes out.
    assert await _until(lambda: caught.spoken()[-1] == referee.SAFETY_LINE_SHORT)
    assert caught.stops == 1
    # The first line's "stopped" arrives late: the safety line keeps going.
    await caught.frame(BotStoppedSpeakingFrame())
    await caught.frame(BotStartedSpeakingFrame())
    await caught.talk(0.2)
    assert caught.stops == 1
    await caught.gate.cleanup()


@pytest.mark.asyncio
async def test_a_safety_line_takes_the_first_short_gap_in_fast_talk():
    from pipecat.frames.frames import (
        VADUserStartedSpeakingFrame,
        VADUserStoppedSpeakingFrame,
    )

    async def fast_talk(caught, turns=4):
        """Turns with 0.3 s between them, never a real gap."""
        import asyncio

        for _ in range(turns):
            await caught.frame(VADUserStartedSpeakingFrame())
            await asyncio.sleep(0.1)
            await caught.frame(VADUserStoppedSpeakingFrame())
            await asyncio.sleep(0.3)

    for line, spoken in (
        (("Five minutes left.", {"wait": True}), []),
        ((referee.SAFETY_LINE_SHORT, SAFETY), [referee.SAFETY_LINE_SHORT]),
    ):
        caught = _Gate()
        caught.gate.GAP_SECS = 1.5
        caught.gate.SHORT_GAP_SECS = 0.1
        await caught.frame(VADUserStartedSpeakingFrame())
        await caught.gate.say(line[0], **line[1])
        assert caught.spoken() == []  # never mid-sentence
        await fast_talk(caught)
        assert caught.spoken() == spoken
        await caught.gate.cleanup()


@pytest.mark.asyncio
async def test_saying_diadi_over_a_safety_line_doesnt_cut_it_off():
    caught = _Gate()
    caught.gate.KEEP_BREATH_SECS = 0.05
    await caught.gate.say(referee.SAFETY_LINE_SHORT, **SAFETY)
    assert await _until(lambda: caught.spoken() == [referee.SAFETY_LINE_SHORT])
    await caught.voice(True)
    assert not await caught.called_on()
    # The answer waits for the end, and only the latest is still wanted.
    await caught.answer("An answer to something older.")
    assert not await caught.called_on()
    await caught.answer("That sounds hard.")
    assert caught.answers() == []
    await caught.voice(False)
    assert await _until(lambda: caught.answers() == ["That sounds hard."])
    # The line is over: "Diadi" cuts the answer, as ever.
    await caught.voice(True)
    assert await caught.called_on()
    assert caught.spoken() == [referee.SAFETY_LINE_SHORT]
    await caught.gate.cleanup()


@pytest.mark.asyncio
async def test_saying_diadi_over_the_greeting_gets_an_answer_then_the_greeting():
    import asyncio

    told = recording_choice.notice(RecordingChoice())
    greeting = opening_message(told, "lead", ["Ben", "Ana"], step_in={"insults"})
    caught = _Gate(told)
    await caught.gate.greet(greeting)
    assert await _until(lambda: caught.spoken() == [greeting])
    await caught.voice(True)
    assert await caught.called_on()
    await caught.voice(False)
    await asyncio.sleep(0.3)
    assert caught.spoken() == [greeting]  # the answer comes first
    await caught.answer("Hi, Ben.")
    await caught.voice(True)
    await caught.voice(False)
    assert await _until(lambda: caught.spoken() == [greeting, greeting])
    await caught.gate.cleanup()


@pytest.mark.asyncio
async def test_someone_joining_doesnt_cut_or_restart_the_greeting():
    from pipecat.frames.frames import (
        VADUserStartedSpeakingFrame,
        VADUserStoppedSpeakingFrame,
    )

    told = recording_choice.notice(RecordingChoice())
    joined = f"For anyone who just joined: {told}"
    greeting = opening_message(told, "lead", ["Ben", "Ana"], step_in={"insults"})
    caught = _Gate(told)
    await caught.gate.greet(greeting)
    assert await _until(lambda: caught.spoken() == [greeting])
    await caught.voice(True)
    await caught.gate.say(joined, **JOINED)
    assert not await _until(lambda: caught.stops or caught.spoken()[1:], 0.3)
    # The greeting ended with a question: the notice doesn't land on the answer.
    await caught.voice(False)
    await caught.frame(VADUserStartedSpeakingFrame())
    assert not await _until(lambda: caught.spoken()[1:], 0.3)
    await caught.frame(VADUserStoppedSpeakingFrame())
    assert await _until(lambda: caught.spoken() == [greeting, joined])
    await caught.gate.cleanup()

    # Joining before the greeting starts: it says the notice, so once is enough.
    caught = _Gate(told)
    await caught.frame(VADUserStartedSpeakingFrame())
    await caught.gate.greet(greeting)
    await caught.gate.say(joined, **JOINED)
    await caught.frame(VADUserStoppedSpeakingFrame())
    assert await _until(lambda: caught.spoken() == [greeting])
    await caught.voice(True)
    await caught.voice(False)
    assert not await _until(lambda: caught.spoken()[1:], 0.3)
    await caught.gate.cleanup()


@pytest.mark.asyncio
async def test_nothing_but_the_recording_notice_follows_a_safety_line():
    told = recording_choice.notice(RecordingChoice())
    greeting = opening_message(told, "lead", ["Ben", "Ana"], step_in={"insults"})
    caught = _Gate(told)
    caught.gate.KEEP_BREATH_SECS = 0.05
    await caught.gate.greet(greeting)
    assert await _until(lambda: caught.spoken() == [greeting])
    await caught.voice(True)
    await caught.gate.say("Ana, hang on.", wait=True)
    await caught.gate.say(referee.SAFETY_LINE_SHORT, **SAFETY)
    assert await _until(lambda: caught.spoken()[1:] == [referee.SAFETY_LINE_SHORT])
    # The greeting's "stopped" comes late: nothing goes out behind the line.
    await caught.voice(False)
    await caught.voice(True)
    assert not await _until(lambda: caught.spoken()[2:], 0.3)
    await caught.voice(False)
    assert await _until(lambda: caught.spoken()[2:] == [told])
    await caught.gate.cleanup()


@pytest.mark.asyncio
async def test_a_cut_greeting_isnt_said_while_the_talk_is_paused():
    caught = _Gate("The notice.")
    await caught.gate.greet("Hi, I'm Diadi, an AI. The notice.")
    assert await _until(lambda: len(caught.spoken()) == 1)
    await caught.voice(True)
    caught.gate._state.paused = True
    await caught.talk(0.2)
    await caught.voice(False)
    assert not await _until(lambda: caught.spoken()[1:], 0.4)
    caught.gate._state.paused = False
    assert await _until(lambda: len(caught.spoken()) == 2)
    await caught.gate.cleanup()


@pytest.mark.asyncio
async def test_the_server_marks_safety_and_the_late_notice_to_be_kept():
    from core.talk_store import speak_intervention

    made = engine(set())
    safety = made.on_conduct(referee.SAFETY, "a")
    talk = SimpleNamespace(
        id="t-1",
        client_id="c-1",
        # Off, but both picked when it may step in.
        asks_step_in=True,
        facilitator=SimpleNamespace(interrupt_authority=False),
    )
    with patch(
        "app.services.talk_service.talk_service._notify_pipecat", new=AsyncMock()
    ) as sent:
        await speak_intervention(talk, safety)
        assert sent.await_args.args[1]["keep"] is True
        assert sent.await_args.args[1]["urgent"] is True
        call_out = engine().on_conduct(referee.INSULT, "a")
        await speak_intervention(talk, call_out)
        assert not {"keep", "urgent"} & set(sent.await_args.args[1])
        assert sent.await_args.args[1]["soon"] is True
        made = engine({"balance"})
        await speak_intervention(talk, made.evaluate("severe_imbalance", SEVERE))
        assert sent.await_count == 3
        assert not {"soon", "closing"} & set(sent.await_args.args[1])


@pytest.mark.asyncio
async def test_an_older_call_is_never_turned_into_one_with_a_choice(app):
    from core.talk_store import TALK_STORE

    async with _browser(app) as ana, _browser(app) as ben:
        talk = (await ana.post("/talks", json=TALK)).json()
        # As if set up before the choice: never asked, and nobody answered.
        TALK_STORE[talk["id"]].asks_step_in = False
        for person in TALK_STORE[talk["id"]].participants:
            person.step_in = None
        accepted = await _accept(ben, talk, step_in=["insults", "silence"])
        assert accepted.status_code == 200
        # Ben's answer can't stand in for Ana's missing one.
        assert step_in.agreed(TALK_STORE[talk["id"]]) is None
        theirs = (await ben.get(f"/talks/invite/{talk['invite_token']}")).json()
        assert theirs["step_in_view"] is None
        for browser, extra in (
            (ana, {}),
            (ben, {"invite_token": talk["invite_token"]}),
        ):
            changed = await browser.put(
                f"/talks/{talk['id']}/step-in", json={"choices": ["lead"], **extra}
            )
            assert changed.status_code == 400
        assert step_in.agreed(TALK_STORE[talk["id"]]) is None
