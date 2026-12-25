"""The call summary says only what is known.

With no transcript there is no model call and nothing agreed; with one, the
model writes it. Either person can write down what they agreed.
"""

import json
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.services.summary_service import SummaryService
from app.services.talk_service import _minutes_run
from core.talk_store import (
    end_talk_after_call_ended,
    get_balance_snapshot,
    get_talk_async,
    record_meeting_speakers,
    record_speaker_durations,
)
from tests.test_diadi_flow import MEETING_URL, _create_talk, client  # noqa: F401

PEOPLE = [{"id": "a", "name": "Alice"}, {"id": "b", "name": "Bob"}]
METRICS = {
    "participant_a": {"id": "a", "name": "Alice", "percentage": 70},
    "participant_b": {"id": "b", "name": "Bob", "percentage": 30},
    "status": "mild_imbalance",
}


def _service(reply=None, error=None):
    service = SummaryService()
    create = AsyncMock(side_effect=error)
    if reply is not None:
        create.return_value = SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=reply))]
        )
    service.client = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=create))
    )
    return service, create


@pytest.mark.asyncio
async def test_with_no_transcript_no_model_is_asked_and_nothing_is_invented():
    service, create = _service(reply="{}")
    summary = await service.generate_summary(
        "t1",
        "Agree a date",
        12,
        PEOPLE,
        intervention_history=[{"type": "balance"}],
    )
    create.assert_not_awaited()
    assert summary.consensus_summary == (
        "A call between Alice and Bob that lasted 12 minutes. "
        "The goal set for it: Agree a date."
    )
    assert (summary.key_agreements, summary.action_items) == ([], [])
    assert summary.balance is None
    assert summary.intervention_count == 1
    assert summary.fallback is True


@pytest.mark.asyncio
async def test_an_unknown_length_is_left_out_and_measured_balance_is_kept():
    service, _create = _service()
    summary = await service.generate_summary("t1", "", None, PEOPLE, METRICS)
    assert summary.consensus_summary == "A call set up for Alice and Bob."
    assert summary.duration_minutes is None
    assert summary.balance.status == "mild_imbalance"


@pytest.mark.asyncio
async def test_a_transcript_is_summarised_by_the_model():
    quote = "shall we say Friday"
    reply = json.dumps(
        {
            "summary": "You settled on Friday.",
            "actions": [{"text": "Bob books the room", "quote": quote}],
            "agreements": [
                {"title": "Friday", "description": "At noon", "quote": quote}
            ],
            "safety": False,
        }
    )
    service, create = _service(reply=reply)
    summary = await service.generate_summary(
        "t1",
        "Agree a date",
        12,
        PEOPLE,
        transcript=[{"speaker": "Alice", "text": "So shall we say Friday?"}],
    )
    create.assert_awaited_once()
    asked = create.await_args.kwargs["messages"][1]["content"]
    assert "Alice: So shall we say Friday?" in asked
    assert "Talk Balance" not in asked  # nothing measured it
    assert summary.consensus_summary == "You settled on Friday."
    assert summary.action_items == ["Bob books the room"]
    assert summary.key_agreements == [{"title": "Friday", "description": "At noon"}]
    assert summary.balance is None
    assert summary.fallback is False


@pytest.mark.asyncio
async def test_when_the_model_fails_only_the_facts_are_left():
    service, _create = _service(error=RuntimeError("down"))
    summary = await service.generate_summary(
        "t1",
        "Agree a date",
        1,
        PEOPLE,
        transcript=[{"speaker": "Alice", "text": "Friday?"}],
    )
    assert summary.consensus_summary.startswith(
        "A call between Alice and Bob that lasted 1 minute."
    )
    assert "facilitator" not in summary.consensus_summary
    assert (summary.key_agreements, summary.action_items) == ([], [])
    assert summary.balance is None
    assert summary.fallback is True


def test_how_long_a_call_ran_is_only_said_when_known():
    def heard(**ago):
        return datetime.utcnow() - timedelta(**ago)

    assert _minutes_run(heard(minutes=17)) == 17
    assert _minutes_run(heard(days=2)) is None  # left open
    assert _minutes_run(None) is None


@pytest.mark.parametrize("both_placed", [False, True])
@patch("scripts.meetingbaas_api.leave_meeting_bot", return_value=True)
@patch("core.process.terminate_process_gracefully", return_value=True)
@patch("app.routes.start_pipecat_process")
@patch("app.routes.create_meeting_bot", return_value="mock-bot-id")
def test_a_call_nobody_was_heard_in_has_no_length_or_balance(
    _create_bot, start_process, _terminate, _leave_bot, client, both_placed  # noqa: F811
):
    start_process.return_value = MagicMock()
    talk_id = _create_talk(client)
    client.post(f"/talks/{talk_id}/start", json={"meeting_url": MEETING_URL})
    if both_placed:
        # Both are in the meeting's speaker list, and neither has spoken.
        names = [p["name"] for p in client.get(f"/talks/{talk_id}").json()["participants"]]
        record_meeting_speakers(talk_id, dict.fromkeys(names, False))
        assert get_balance_snapshot(talk_id)["status"] == "balanced"
    # The bot was never let in, or left: ended as the webhook ends it.
    client.portal.call(end_talk_after_call_ended, talk_id, "failed")

    summary = client.get(f"/talks/{talk_id}/summary").json()
    assert summary["consensus_summary"].startswith("A call set up for ")
    assert "lasted" not in summary["consensus_summary"]
    assert summary["duration_minutes"] is None
    assert summary["balance"] is None
    assert client.portal.call(get_talk_async, talk_id).balance_status is None


@patch("scripts.meetingbaas_api.leave_meeting_bot", return_value=True)
@patch("core.process.terminate_process_gracefully", return_value=True)
@patch("app.routes.start_pipecat_process")
@patch("app.routes.create_meeting_bot", return_value="mock-bot-id")
def test_a_call_is_timed_from_the_first_words(
    _create_bot, start_process, _terminate, _leave_bot, client  # noqa: F811
):
    start_process.return_value = MagicMock()
    talk_id = _create_talk(client)
    client.post(f"/talks/{talk_id}/start", json={"meeting_url": MEETING_URL})
    record_speaker_durations(talk_id, {"0": 120_000, "1": 60_000})
    client.post(f"/talks/{talk_id}/end")

    summary = client.get(f"/talks/{talk_id}/summary").json()
    assert "that lasted 2 minutes." in summary["consensus_summary"]
    assert summary["duration_minutes"] == 2
    assert summary["balance"]["participant_a"]["percentage"] == 66


@patch("scripts.meetingbaas_api.leave_meeting_bot", return_value=True)
@patch("core.process.terminate_process_gracefully", return_value=True)
@patch("app.routes.start_pipecat_process")
@patch("app.routes.create_meeting_bot", return_value="mock-bot-id")
def test_either_person_writes_down_what_they_agreed(
    _create_bot, start_process, _terminate, _leave_bot, client  # noqa: F811
):
    start_process.return_value = MagicMock()
    talk_id = _create_talk(client)
    url = f"/talks/{talk_id}/follow-ups"
    token = client.get(f"/talks/{talk_id}").json()["invite_token"]
    assert client.post(url, json={"title": "Too soon"}).status_code == 409

    client.post(f"/talks/{talk_id}/start", json={"meeting_url": MEETING_URL})
    client.post(f"/talks/{talk_id}/end")

    # Nothing was kept of what was said, so nothing is listed as agreed.
    summary = client.get(f"/talks/{talk_id}/summary").json()
    assert (summary["key_agreements"], summary["action_items"]) == ([], [])
    assert summary["balance"] is None
    assert summary["duration_minutes"] is None
    empty = client.get(url).json()
    assert (empty["ready"], empty["follow_ups"]) == (False, [])

    mine = client.post(url, json={"title": "  Friday at noon "})
    assert mine.status_code == 200, mine.text
    theirs = client.post(url, json={"title": "Bob books", "invite_token": token})
    assert theirs.status_code == 200, theirs.text
    listed = client.get(f"{url}?invite_token={token}").json()["follow_ups"]
    assert [(f["kind"], f["title"], f["added_by"]) for f in listed] == [
        ("agreement", "Friday at noon", "creator"),
        ("agreement", "Bob books", "invitee"),
    ]
    assert client.get(url).json()["follow_ups"] == listed
    done = client.post(f"{url}/{listed[0]['id']}", json={"status": "done"})
    assert done.json()["status"] == "done"

    assert client.post(url, json={"title": "   "}).status_code == 400
    assert client.post(url, json={"title": "x" * 201}).status_code == 422
    assert client.post(
        url, json={"title": "No", "invite_token": "wrong"}
    ).status_code == 403
    assert TestClient(client.app).post(url, json={"title": "No"}).status_code == 403
