"""The cards on the facilitator's video and what saying their words does.

Nothing here joins a call: MeetingBaas and the bot's socket are stand-ins.
"""
# ruff: noqa: F811  (pytest fixtures imported from other tests)

import asyncio
import json
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.diadi_models import (
    FacilitatorConfig,
    Participant,
    Platform,
    Talk,
    TalkStatus,
)
from app.services.talk_service import talk_service
from core import referee, stage, talk_store
from core import voice_commands as vc
from core.connection import MEETING_DETAILS
from core.intervention_engine import InterventionEngine
from tests.test_diadi_flow import client  # noqa: F401  (the fixture)

TALK, CLIENT = "talk-stage", "client-stage"
MEET = "https://meet.google.com/abc-defg-hij"


@pytest.fixture
def call(monkeypatch):
    """A running call between Ana, who made it, and Ben."""
    def person(id, name, role):
        return Participant(id=id, name=name, role=role, consented=True)

    talk = Talk(
        id=TALK,
        title="Money",
        relationship_context="couple",
        partner_name="Ben Cole",
        invite_token="invite",
        goal="The secret savings account",
        platform=Platform.MEET,
        duration_minutes=30,
        status=TalkStatus.IN_PROGRESS,
        participants=[person("a", "Ana Silva", "creator"), person("b", "Ben Cole", "invitee")],
        facilitator=FacilitatorConfig(),
        created_at="2026-12-22T10:00:00Z",
        client_id=CLIENT,
    )
    talk_store.TALK_STORE[TALK] = talk
    monkeypatch.setattr(talk_store, "_persist_talk_async", lambda talk: None)
    sent = []

    async def notify(client_id, message):
        sent.append(message)

    monkeypatch.setattr(talk_service, "_notify_pipecat", notify)
    page = AsyncMock()
    stage._PAGES[CLIENT] = {page}

    def shown():
        cards = [c.args[0] for c in page.send_json.await_args_list if c.args[0]["type"] == "card"]
        return cards[-1]["card"] if cards else None

    def spoken():
        return [m["text"] for m in sent if m["action"] == "speak"]

    def offered():
        return [m["settings"]["commands"] for m in sent if m["action"] == "update_settings"][-1]

    yield SimpleNamespace(
        talk=talk, page=page, sent=sent, shown=shown, spoken=spoken, offered=offered
    )
    stage._TILES.pop(TALK, None)
    stage._PAGES.pop(CLIENT, None)
    for store in (
        talk_store.TALK_STORE, talk_store.TALK_PAUSED_BY, talk_store.TALK_RESUME_ASKS,
        talk_store.TALK_MEETING_NAMES, talk_store.TALK_ON_GOAL,
    ):
        store.pop(TALK, None)
    task = talk_store.TALK_END_TASKS.pop(TALK, None)
    if task:
        task.cancel()


async def fire(type, id="i1", **metadata):
    await talk_store.broadcast_talk_event(
        TALK,
        "intervention",
        {"id": id, "type": type, "message": "Ana, let Ben speak", "metadata": metadata},
    )


async def ask(command, speaker="Ana Silva"):
    await stage.handle_command(TALK, command, speaker)


# -- Cards --------------------------------------------------------------------


@pytest.mark.parametrize(
    "type, metadata, kind",
    [
        ("opening", {"opening": "second"}, "opening"),
        ("opening", {"opening": "done"}, "opening_done"),
        ("icebreaker", {}, "icebreaker"),
        ("balance", {}, "balance"),
        ("silence", {}, "silence"),
        ("goal_drift", {"session_goal": "The secret savings account"}, "goal_drift"),
        ("time_warning", {"time_remaining_seconds": 299}, "time"),
        ("escalation", {}, "escalation"),
        ("conduct", {"step": referee.CALL_OUT, "kind": "insult"}, "call_out"),
        ("conduct", {"step": referee.CALL_OUT, "kind": "threat"}, "call_out_threat"),
        ("conduct", {"step": referee.GROUND_RULES}, "ground_rules"),
        ("conduct", {"step": referee.REFRAME}, "reframe"),
        ("conduct", {"step": referee.BREAK}, "break_step"),
        ("conduct", {"step": referee.END}, "leaving"),
        ("safety", {}, "safety"),
    ],
)
@pytest.mark.asyncio
async def test_each_intervention_has_its_card(call, type, metadata, kind):
    await fire(type, **metadata)
    assert call.shown()["kind"] == kind


@pytest.mark.asyncio
async def test_time_left_is_whole_minutes(call):
    await fire("time_warning", time_remaining_seconds=299.4)
    assert call.shown()["body"] == "5 minutes left."
    await fire("time_warning", time_remaining_seconds=60)
    assert call.shown()["body"] == "1 minute left."


@pytest.mark.asyncio
async def test_nothing_private_reaches_the_tile(call):
    """Both people see it, so no names, numbers, goal or words from the call."""
    fixed = {json.dumps(card.shown()) for card in stage.all_cards()}
    engine = InterventionEngine(TALK, talk_start=datetime.utcnow())
    engine.set_participant_names({"a": "Ana Silva", "b": "Ben Cole"})
    for _ in referee.STEPS:
        engine.last_conduct_at = None
        await talk_store.broadcast_talk_event(
            TALK, "intervention", engine.on_conduct("insult", "a").to_dict()
        )
    for event, data in (
        ("balance_update", {"participantA": {"name": "Ana Silva", "percentage": 81}}),
        ("tone_update", {"level": 0.93, "label": "tense"}),
        ("time_remaining", {"minutes": 3}),
        ("goal_drift", {"originalGoal": "The secret savings account"}),
    ):
        await talk_store.broadcast_talk_event(TALK, event, data)
    cards = [c.args[0]["card"] for c in call.page.send_json.await_args_list]
    assert cards
    for card in cards:
        assert json.dumps(card) in fixed


@pytest.mark.asyncio
async def test_a_gentle_prompt_does_not_cover_a_call_out(call):
    await fire("conduct", step=referee.CALL_OUT)
    await fire("balance", id="i2")
    assert call.shown()["kind"] == "call_out"
    await fire("safety", id="i3")
    await fire("conduct", id="i4", step=referee.GROUND_RULES)
    assert call.shown()["kind"] == "safety"


@pytest.mark.asyncio
async def test_a_card_comes_down_by_itself(call, monkeypatch):
    import asyncio
    from dataclasses import replace

    monkeypatch.setitem(stage.CARDS, "balance", replace(stage.CARDS["balance"], secs=0.02))
    await fire("balance")
    assert set(call.offered()) == {vc.GOT_IT, vc.SKIP, *vc.ALWAYS}
    await asyncio.sleep(0.1)
    assert call.shown() is None
    assert set(call.offered()) == set(vc.ALWAYS)


@pytest.mark.asyncio
async def test_the_live_pages_button_takes_the_card_down(call):
    await fire("balance", id="i7")
    await stage.acknowledge(TALK, "another")
    assert call.shown()["kind"] == "balance"
    await stage.acknowledge(TALK, "i7")
    assert call.shown() is None


@pytest.mark.asyncio
async def test_a_broken_tile_never_stops_the_call(call):
    with patch.object(stage, "on_talk_event", AsyncMock(side_effect=RuntimeError)):
        await fire("balance")


# -- Requests -----------------------------------------------------------------


@pytest.mark.parametrize(
    "type, command, kind",
    [
        ("balance", vc.GOT_IT, "done_got_it"),
        ("balance", vc.SKIP, "done_skip"),
        ("escalation", vc.OKAY, "done_okay"),
        ("goal_drift", vc.REFOCUS, "done_refocus"),
        ("icebreaker", vc.START, "done_start"),
        ("silence", vc.CONTINUE, "done_continue"),
        ("safety", vc.GOT_IT, "done_got_it"),
    ],
)
@pytest.mark.asyncio
async def test_an_answer_is_confirmed_aloud_and_on_the_card(call, type, command, kind):
    live = SimpleNamespace(send_json=AsyncMock())
    talk_store.TALK_EVENTS[TALK] = [live]
    try:
        await fire(type, id="i9")
        await ask(command)
    finally:
        talk_store.TALK_EVENTS.pop(TALK)
    assert call.shown()["kind"] == kind
    assert len(call.spoken()) == 1
    # And the same card closes on the live page.
    last = live.send_json.await_args_list[-1].args[0]
    assert (last["type"], last["data"]) == ("intervention_closed", {"interventionId": "i9"})


@pytest.mark.asyncio
async def test_a_request_with_no_card_for_it_is_ignored(call):
    await ask(vc.GOT_IT)
    await ask(vc.READY)
    await ask("nonsense")
    assert call.sent == []


@pytest.mark.asyncio
async def test_either_person_can_take_a_break_and_both_bring_it_back(call):
    await fire("escalation")
    await ask(vc.BREAK, "Ben Cole")
    assert call.talk.status == TalkStatus.PAUSED
    assert talk_store.TALK_PAUSED_BY[TALK] == "invitee"
    assert call.shown()["kind"] == "break"
    assert set(call.offered()) == {vc.READY, vc.END}
    assert "break" in call.spoken()[-1]

    await ask(vc.READY, "Ben Cole")
    assert call.talk.status == TalkStatus.PAUSED
    assert call.shown()["kind"] == "one_ready"
    assert "Ana" in call.spoken()[-1]
    # The same person again is still one person.
    await ask(vc.READY, "Ben Cole")
    assert call.talk.status == TalkStatus.PAUSED

    await ask(vc.READY, "Ana Silva")
    assert call.talk.status == TalkStatus.IN_PROGRESS
    assert call.shown()["kind"] == "done_ready"


@pytest.mark.asyncio
async def test_after_a_pause_under_a_safety_card_all_can_be_asked_for_again(call):
    await fire("safety")
    before = set(call.offered())
    assert vc.BREAK in before
    await ask(vc.BREAK, "Ben Cole")
    assert vc.READY in call.offered() and vc.BREAK not in call.offered()
    await ask(vc.READY, "Ben Cole")
    await ask(vc.READY, "Ana Silva")
    assert call.talk.status == TalkStatus.IN_PROGRESS
    # The safety card stays up, and the bot hears "take a break" once more.
    assert call.shown()["kind"] == "safety"
    assert set(call.offered()) == before


@pytest.mark.asyncio
async def test_the_cards_break_button_pauses_like_asking_aloud(call):
    await fire("escalation")
    await stage.take_break(TALK, "invitee")
    assert call.talk.status == TalkStatus.PAUSED
    assert talk_store.TALK_PAUSED_BY[TALK] == "invitee"
    assert call.shown()["kind"] == "break"
    assert "break" in call.spoken()[-1]
    assert {"action": "pause"} in call.sent
    # A second press finds the call already paused and changes nothing.
    said = len(call.spoken())
    with pytest.raises(ValueError):
        await stage.take_break(TALK, "creator")
    assert talk_store.TALK_PAUSED_BY[TALK] == "invitee"
    assert len(call.spoken()) == said


@pytest.mark.asyncio
@pytest.mark.parametrize("request_", [vc.BREAK, vc.QUIET])
async def test_long_pauses_stay_quiet_after_a_spoken_break(call, monkeypatch, request_):
    """Speaking into a pause waits until both people have asked it back."""
    now = datetime.utcnow()
    engine = InterventionEngine(TALK, now, 60, {"silence_detection": True})
    engine.bot_has_greeted = engine.someone_has_spoken = True
    monkeypatch.setitem(talk_store.TALK_INTERVENTION_ENGINES, TALK, engine)
    heard = now - timedelta(minutes=5)
    assert engine.pause_tick(1.0, False, False, heard)

    if request_ == vc.BREAK:
        await fire("escalation")
    await ask(request_, "Ben Cole")
    assert call.talk.status == TalkStatus.PAUSED
    assert not engine.pause_tick(1.0, False, False, heard)
    await ask(vc.READY, "Ben Cole")
    assert not engine.pause_tick(1.0, False, False, heard)

    await ask(vc.READY, "Ana Silva")
    # Back again, and the break itself doesn't count as a pause.
    assert not engine.is_paused
    assert not engine.pause_tick(1.0, False, False, heard)


@pytest.mark.asyncio
async def test_bringing_it_back_needs_to_know_who_asked(call):
    await ask(vc.QUIET)
    assert call.shown()["kind"] == "quiet"
    await ask(vc.READY, None)
    assert call.talk.status == TalkStatus.PAUSED
    assert TALK not in talk_store.TALK_RESUME_ASKS
    assert "couldn't tell" in call.spoken()[-1]


@pytest.mark.asyncio
async def test_ready_after_the_break_step_nobody_took(call):
    await fire("conduct", step=referee.BREAK)
    await ask(vc.READY)
    assert call.talk.status == TalkStatus.IN_PROGRESS
    assert call.shown()["kind"] == "done_ready"


@pytest.mark.asyncio
async def test_ending_asks_first(call, monkeypatch):
    ended = AsyncMock()
    monkeypatch.setattr(talk_service, "end_talk", ended)
    monkeypatch.setattr(talk_store, "END_AFTER_CLOSING_SECS", 0)
    await ask(vc.END_YES)
    await ask(vc.END)
    assert call.shown()["kind"] == "end_ask"
    ended.assert_not_called()
    await ask(vc.END_NO, "Ben Cole")
    assert call.shown()["kind"] == "done_stay"
    await ask(vc.END_YES)
    ended.assert_not_called()

    await ask(vc.END)
    await ask(vc.END_YES, "Ben Cole")
    assert call.shown()["kind"] == "ending"
    # It goes when those words are over, said or talked over.
    await asyncio.sleep(0.05)
    ended.assert_not_called()
    line_id = talk_store.TALK_CLOSING[TALK].line_id
    said = [m for m in call.sent if m["action"] == "speak"][-1]
    assert said["closing"] is True and said["line_id"] == line_id
    await talk_store.record_line_outcome(TALK, line_id, False)
    await asyncio.sleep(0.05)
    ended.assert_called_once()
    # Nothing else can be asked for on the way out.
    assert call.offered() == []


@pytest.mark.asyncio
async def test_leaving_never_says_the_call_is_ending(call):
    """The last step for hostile remarks: Diadi goes, the call is still theirs."""
    await fire("conduct", step=referee.END)
    assert call.shown()["body"] == "The call is still yours."
    assert call.offered() == []
    await talk_store.broadcast_talk_event(TALK, "session_state", {"status": "ending"})
    assert call.shown()["kind"] == "leaving"


@pytest.mark.asyncio
async def test_the_call_can_be_ended_during_a_break(call):
    await ask(vc.BREAK)
    await ask(vc.END)
    assert call.shown()["kind"] == "end_ask"
    await ask(vc.END_NO)
    assert call.talk.status == TalkStatus.PAUSED
    assert vc.READY in call.offered()


@pytest.mark.asyncio
async def test_someone_outside_the_two_is_ignored(call):
    talk_store.TALK_MEETING_NAMES[TALK] = {"Ana Silva": "a", "Ben Cole": "b", "Cy": None}
    await ask(vc.BREAK, "Cy")
    assert call.talk.status == TalkStatus.IN_PROGRESS


@pytest.mark.asyncio
async def test_answers_are_spoken_during_a_pause(call):
    await ask(vc.BREAK)
    speak = [m for m in call.sent if m["action"] == "speak"][-1]
    assert speak["while_paused"] and speak["wait"]


def test_what_it_says_never_sets_itself_off():
    """If the bot hears its own voice, that must not count as a request."""
    everything = set(vc._PATTERNS)
    matcher = vc.CommandMatcher(["neutral mediator"])
    for _, line in stage._ANSWERS.values():
        assert matcher.match(line, everything) is None


# -- The page as the camera ---------------------------------------------------


@pytest.fixture
def cards_on(monkeypatch):
    monkeypatch.setenv("DIADI_VIDEO_CARDS", "on")


BASE = "https://api.example.com"


@pytest.mark.parametrize(
    "meeting", [MEET, "https://teams.microsoft.com/l/meetup-join/x", "https://teams.live.com/meet/1"]
)
def test_meet_and_teams_get_the_page(cards_on, meeting):
    persona = {"diadi_talk_id": TALK}
    url = stage.camera_page_url(persona, meeting, BASE)
    assert url == f"{BASE}/stage?token={persona['stage_token']}"
    assert len(persona["stage_token"]) >= 32


@pytest.mark.parametrize(
    "persona, meeting, base",
    [
        ({"diadi_talk_id": TALK}, "https://us02web.zoom.us/j/123", BASE),
        ({"diadi_talk_id": TALK}, "https://meet.google.com.evil.test/x", BASE),
        ({"diadi_talk_id": TALK}, MEET, "http://localhost:7014"),
        ({}, MEET, BASE),
    ],
)
def test_everything_else_keeps_the_still_picture(cards_on, persona, meeting, base):
    assert stage.camera_page_url(persona, meeting, base) is None
    assert "stage_token" not in persona


def test_off_unless_switched_on(monkeypatch):
    monkeypatch.delenv("DIADI_VIDEO_CARDS", raising=False)
    assert stage.camera_page_url({"diadi_talk_id": TALK}, MEET, BASE) is None


@pytest.fixture
def bot():
    """Details of a bot whose camera is a page."""
    persona = {
        "diadi_talk_id": TALK, "stage_token": "t" * 43, "image": "https://img.test/owl.png",
        "prompt": "private instructions",
    }
    MEETING_DETAILS[CLIENT] = (MEET, "Neutral Mediator", "bot", False, "24khz", persona, [])
    yield persona
    MEETING_DETAILS.pop(CLIENT, None)


@pytest.fixture
def web():
    from app.main import create_app

    return TestClient(create_app())


def test_the_page_needs_its_token(bot, web):
    assert web.get("/stage").status_code == 404
    assert web.get("/stage?token=wrong").status_code == 404
    page = web.get(f"/stage?token={bot['stage_token']}")
    assert page.status_code == 200
    assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
    assert "{{" not in page.text
    assert "private instructions" not in page.text
    # Once the call is over the address is dead.
    MEETING_DETAILS.pop(CLIENT)
    assert web.get(f"/stage?token={bot['stage_token']}").status_code == 404


def test_the_feed_gives_the_picture_then_the_card(bot, web):
    with web.websocket_connect("/stage/feed") as feed:
        feed.send_json({"token": bot["stage_token"]})
        assert feed.receive_json() == {
            "type": "hello", "rate": 24000, "picture": "https://img.test/owl.png",
        }
        assert feed.receive_json() == {"type": "card", "card": None}


@pytest.mark.parametrize("first", ['{"token": "wrong"}', "{}", "[]", "not json"])
def test_the_feed_refuses_anyone_else(bot, web, first):
    from starlette.websockets import WebSocketDisconnect

    with web.websocket_connect("/stage/feed") as feed:
        feed.send_text(first)
        with pytest.raises(WebSocketDisconnect) as closed:
            feed.receive_json()
    assert closed.value.code == 4004


def test_a_persona_without_a_real_picture(bot):
    bot["image"] = "TBD (generated at runtime)"
    assert stage.page_details(CLIENT)["picture"] == ""


@pytest.mark.asyncio
async def test_the_voice_goes_to_the_page_not_the_meeting_socket(bot, call):
    from core.converter import converter
    from core.router import MessageRouter

    client = SimpleNamespace(send_bytes=AsyncMock())
    router = MessageRouter(MagicMock(get_client=lambda _: client), converter)
    await router.send_from_pipecat(converter.raw_to_protobuf(b"\x01\x02"), CLIENT)
    call.page.send_bytes.assert_awaited_once_with(b"\x01\x02")
    client.send_bytes.assert_not_awaited()

    # Without a page it is streamed to MeetingBaas, as before.
    stage.use_still_picture(bot)
    await router.send_from_pipecat(converter.raw_to_protobuf(b"\x01\x02"), CLIENT)
    client.send_bytes.assert_awaited_once_with(b"\x01\x02")


def _payload(**extra):
    from scripts import meetingbaas_api

    reply = MagicMock(status_code=201)
    reply.json.return_value = {"data": {"bot_id": "bot"}}
    with patch.object(meetingbaas_api.requests, "post", return_value=reply) as post:
        meetingbaas_api.create_meeting_bot(
            meeting_url=MEET, websocket_url="wss://api.example.com", bot_id=CLIENT,
            bot_name="Diadi", api_key="k", bot_image="https://img.test/owl.png", **extra,
        )
    return post.call_args.kwargs["json"]


def test_what_meetingbaas_is_asked_for():
    page = f"{BASE}/stage?token=x"
    asked = _payload(camera_page_url=page)
    assert asked["output_media"] == {"camera": {"kind": "webpage", "config": {"url": page}}}
    # MeetingBaas refuses these together with a page.
    assert "bot_image" not in asked
    assert "input_url" not in asked["streaming_config"]
    assert asked["streaming_config"]["output_url"].endswith(f"/ws/{CLIENT}")

    before = _payload()
    assert "output_media" not in before
    assert before["bot_image"] and before["streaming_config"]["input_url"]


def test_the_pages_address_is_not_logged():
    from scripts.meetingbaas_api import _redact_secrets

    config = {"output_media": {"camera": {"config": {"url": "secret-token"}}}}
    assert "secret-token" not in str(_redact_secrets(config))
    assert "secret-token" in str(config)


# -- The bot's side -----------------------------------------------------------


async def _heard(lines, settings=None):
    """What a bot with these cards on offer sends, and what goes on to its model."""
    from pipecat.frames.frames import TranscriptionFrame
    from pipecat.processors.frame_processor import FrameDirection
    from scripts.diadi_commands import CommandProcessor

    emitter = SimpleNamespace(emit=AsyncMock())
    processor = CommandProcessor(
        emitter, ["neutral mediator"], active=lambda: settings, speaker_of=lambda: "Ana Silva"
    )
    processor.push_frame = AsyncMock()
    for line in lines:
        await processor.process_frame(
            TranscriptionFrame(line, "", ""), FrameDirection.DOWNSTREAM
        )
    passed = [c.args[0].text for c in processor.push_frame.await_args_list]
    return [c.args for c in emitter.emit.await_args_list], passed


@pytest.mark.asyncio
async def test_the_bot_sends_the_request_never_the_words():
    events, passed = await _heard(
        ["I can't do this any more. Diadi, take a break.", "Diadi, what do you think?"]
    )
    assert events == [("command", {"command": "break", "speaker": "Ana Silva"})]
    # Its model still answers what isn't a request.
    assert passed == ["Diadi, what do you think?"]


@pytest.mark.asyncio
async def test_the_bot_goes_by_what_the_server_offers():
    assert (await _heard(["Diadi, got it."]))[0] == []
    assert (await _heard(["Diadi, got it."], ["got_it"]))[0]
    assert (await _heard(["Diadi, end the call."], []))[0] == []


@pytest.mark.asyncio
async def test_an_answer_can_be_spoken_while_paused():
    from scripts.diadi_pipeline import FacilitationGate, FacilitationState

    gate = FacilitationGate(FacilitationState(paused=True))
    gate.push_frame = AsyncMock()
    await gate.say("Let Ben speak.")
    gate.push_frame.assert_not_awaited()
    await gate.say("Okay, let's take a break.", while_paused=True)
    gate.push_frame.assert_awaited_once()


@pytest.mark.asyncio
async def test_a_spoken_request_reaches_the_server(call):
    from app.diadi_websockets import _handle_pipecat_event_payload

    event = {"type": "command", "session_id": TALK, "data": {"command": "break"}}
    assert await _handle_pipecat_event_payload(json.dumps(event), CLIENT)
    assert call.talk.status == TalkStatus.PAUSED


# -- Starting a call ----------------------------------------------------------


def _start(client, create_bot, **created):
    from tests.test_diadi_flow import _create_talk

    talk_id = _create_talk(client, **created)
    with patch("app.routes.create_meeting_bot", create_bot), patch(
        "app.routes.start_pipecat_process", return_value=MagicMock()
    ):
        return talk_id, client.post(f"/talks/{talk_id}/start", json={"meeting_url": MEET})


def test_a_call_starts_with_the_page_as_the_camera(client, cards_on, monkeypatch):
    monkeypatch.setenv("BASE_URL", BASE)
    create_bot = MagicMock(return_value="bot")
    talk_id, started = _start(client, create_bot)
    assert started.status_code == 200, started.text
    url = create_bot.call_args.kwargs["camera_page_url"]
    assert client.get(url.removeprefix(BASE)).status_code == 200
    # The address is for MeetingBaas; neither person's page is given it.
    assert "token=" not in started.text
    assert "stage" not in client.get(f"/talks/{talk_id}").text


def test_a_refused_page_starts_with_the_still_picture(client, cards_on, monkeypatch):
    from scripts.meetingbaas_api import MeetingBaasError

    monkeypatch.setenv("BASE_URL", BASE)
    create_bot = MagicMock(side_effect=[MeetingBaasError(400, "no pages"), "bot"])
    _, started = _start(client, create_bot)
    assert started.status_code == 200, started.text
    assert create_bot.call_args.kwargs["camera_page_url"] is None
    client_id = create_bot.call_args.kwargs["bot_id"]
    assert not stage.plays_voice(client_id)


def test_another_refusal_is_not_tried_again(client, cards_on, monkeypatch):
    from scripts.meetingbaas_api import MeetingBaasError

    monkeypatch.setenv("BASE_URL", BASE)
    create_bot = MagicMock(side_effect=MeetingBaasError(402, "out of tokens"))
    _, started = _start(client, create_bot)
    assert started.status_code >= 400
    create_bot.assert_called_once()
