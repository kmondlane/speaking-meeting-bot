"""The Goals hub: every talk's goal and what came of it (app/goals_routes.py)."""

# ruff: noqa: F811  (pytest fixtures imported from other tests)

from unittest.mock import MagicMock, patch

from tests.test_diadi_flow import (  # noqa: F401  (fixtures)
    MEETING_URL,
    _another_browser,
    _create_talk,
    client,
)


def _summarise(talk_id):
    from app.diadi_models import TalkBalanceMetrics, TalkSummary
    from core.talk_store import TALK_SUMMARIES

    TALK_SUMMARIES[talk_id] = TalkSummary(
        talk_id=talk_id,
        duration_minutes=30,
        consensus_summary="They agreed on a date.",
        action_items=["Bob drafts the launch post"],
        from_transcript=True,
        balance=TalkBalanceMetrics(
            participant_a={"id": "a", "name": "Alice", "percentage": 50},
            participant_b={"id": "b", "name": "Bob", "percentage": 50},
            status="balanced",
        ),
        intervention_count=0,
        key_agreements=[{"title": "Launch on March 3", "description": "Both sign off"}],
    )


@patch("scripts.meetingbaas_api.leave_meeting_bot", return_value=True)
@patch("core.process.terminate_process_gracefully", return_value=True)
@patch("app.routes.start_pipecat_process")
@patch("app.routes.create_meeting_bot", return_value="mock-bot-id")
def test_goals_come_from_talks_with_their_follow_ups_counted(
    _create_bot, start_process, _terminate, _leave_bot, client
):
    start_process.return_value = MagicMock()
    assert client.get("/goals").json() == {"goals": [], "proposals": []}

    ended = _create_talk(client)
    token = client.get(f"/talks/{ended}").json()["invite_token"]
    client.post(f"/talks/{ended}/start", json={"meeting_url": MEETING_URL})
    client.post(f"/talks/{ended}/end")
    _summarise(ended)
    upcoming = _create_talk(client)

    goals = {g["id"]: g for g in client.get("/goals").json()["goals"]}
    assert goals[upcoming]["stage"] == "setting_up"
    done = goals[ended]
    assert done["stage"] == "follow_up"
    assert done["partner_name"] == "Bob"
    assert [s["title"] for s in done["steps"]] == ["Launch on March 3", "Bob drafts the launch post"]
    assert done["steps_done"] == 0
    assert done["invite_token"] is None  # Alice started it

    # Ticking both off makes the goal done, for both people.
    for step in ("a1", "t1"):
        client.post(f"/talks/{ended}/follow-ups/{step}", json={"status": "done"})
    done = next(g for g in client.get("/goals").json()["goals"] if g["id"] == ended)
    assert (done["stage"], done["steps_done"]) == ("done", 2)

    # A talk asked for and not set up yet is a goal too.
    asked = client.post(
        f"/talks/{ended}/talk-requests",
        json={"invite_token": token, "goal": "Plan the March launch", "times": []},
    )
    assert asked.status_code == 201, asked.text
    request = next(g for g in client.get("/goals").json()["goals"] if g["stage"] == "asked")
    assert request["goal"] == "Plan the March launch"
    assert request["asked_by_you"] is False

    # Nobody else sees them.
    assert _another_browser(client).get("/goals").json() == {"goals": [], "proposals": []}
