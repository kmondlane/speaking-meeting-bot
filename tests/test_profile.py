"""Your profile and settings, from real counts (app/profile_routes.py)."""

# ruff: noqa: F811  (pytest fixtures imported from other tests)

from unittest.mock import MagicMock, patch

from tests.test_diadi_flow import (  # noqa: F401  (fixtures)
    MEETING_URL,
    _another_browser,
    _create_talk,
    _sign_in,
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
def test_the_profile_counts_what_happened(_bot, start_process, _terminate, _leave, client):
    start_process.return_value = MagicMock()
    empty = client.get("/me/profile").json()
    assert empty["counts"] == {
        "talks_held": 0,
        "minutes_talked": 0,
        "people": 0,
        "agreements": 0,
        "follow_ups_done": 0,
        "coming_up": 0,
    }
    assert empty["signed_in"] is False and empty["name"] is None

    ended = _create_talk(client, creator_name="Alice")
    client.post(f"/talks/{ended}/start", json={"meeting_url": MEETING_URL})
    client.post(f"/talks/{ended}/end")
    _summarise(ended)
    client.get("/me/profile")  # follow-ups are made from the summary
    client.post(f"/talks/{ended}/follow-ups/a1", json={"status": "done"})
    upcoming = _create_talk(client, partner_name="Carol", creator_name="Alice")

    profile = client.get("/me/profile").json()
    assert profile["counts"] == {
        "talks_held": 1,
        "minutes_talked": 30,
        "people": 2,
        "agreements": 2,
        "follow_ups_done": 1,
        "coming_up": 1,
    }
    assert profile["name"] == "Alice"  # what she called herself, before signing in
    assert [t["talk_id"] for t in profile["active"]] == [upcoming]
    assert profile["active"][0]["other_name"] == "Carol"
    assert [t["talk_id"] for t in profile["recent"]] == [ended]
    assert profile["recent"][0]["invite_token"] is None

    # Someone else sees only their own (empty) profile.
    assert _another_browser(client).get("/me/profile").json()["counts"]["talks_held"] == 0


def test_the_default_facilitator_is_kept_per_person(client):
    assert client.get("/me/preferences").json() == {"facilitator": None}
    saved = client.put("/me/preferences", json={"facilitator": "deep_empath"})
    assert saved.status_code == 200 and saved.json() == {"facilitator": "deep_empath"}
    assert client.get("/me/preferences").json() == {"facilitator": "deep_empath"}
    assert client.put("/me/preferences", json={"facilitator": "hype_man"}).status_code == 422
    assert _another_browser(client).get("/me/preferences").json() == {"facilitator": None}


def test_signing_in_shows_the_account(client):
    _sign_in(client, "alice@example.com")
    profile = client.get("/me/profile").json()
    assert profile["signed_in"] is True and profile["email"] == "alice@example.com"
    assert profile["member_since"]
