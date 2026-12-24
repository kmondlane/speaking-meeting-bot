"""Older summaries written without hearing the call: said so, and not counted."""

# ruff: noqa: F811  (pytest fixtures imported from other tests)

import pytest

from app.diadi_models import TalkSummary
from app.services.summary_service import SummaryService
from core.relationship_health import CheckInScores, TalkRecord, assess
from tests.test_diadi_flow import client  # noqa: F401  (fixtures)
from tests.test_goal_proposals import _goals, ended_talk, phone  # noqa: F401


# As stored before summaries said where they came from: no "fallback" or
# "from_transcript" key at all.
MODEL_WRITTEN = {
    "duration_minutes": 30,
    "consensus_summary": "You both agreed to launch in March.",
    "action_items": ["Bob drafts the launch post", "Ana books the room"],
    "intervention_count": 0,
    "key_agreements": [{"title": "Launch on March 3", "description": "Both sign off"}],
    "balance": {
        "participant_a": {"id": "a", "name": "Alice", "percentage": 50},
        "participant_b": {"id": "b", "name": "Bob", "percentage": 50},
        "status": "balanced",
    },
}
STAND_IN = {
    "duration_minutes": 30,
    "consensus_summary": "A 30-minute facilitated conversation took place between "
    "Alice and Bob regarding: the launch. The AI facilitator helped maintain "
    "balanced dialogue throughout the session.",
    "action_items": ["Review this session's key discussion points"],
    "intervention_count": 0,
    "fallback": True,
}


def _store(talk_id, data):
    from core.talk_store import TALK_SUMMARIES

    TALK_SUMMARIES[talk_id] = TalkSummary(talk_id=talk_id, **data)


@pytest.mark.parametrize("data", [MODEL_WRITTEN, STAND_IN, {**STAND_IN, "fallback": False}])
def test_the_older_ones_are_recognised(data):
    assert TalkSummary(talk_id="t", **data).unheard is True


@pytest.mark.parametrize("duration", [None, 0, 30])
def test_facts_only_and_transcript_summaries_never_are(duration):
    facts = SummaryService()._create_fallback_summary(
        "t", "A 30-minute facilitated conversation took place ", duration, [], None, None
    )
    assert facts.unheard is False
    heard = facts.model_copy(update={"fallback": False, "from_transcript": True})
    assert heard.unheard is False
    # Stored and read back, as the database does it.
    assert TalkSummary.model_validate_json(heard.model_dump_json()).unheard is False


def test_nothing_is_counted_or_seeded_from_one(client, ended_talk):
    talk_id = ended_talk(client)
    _store(talk_id, MODEL_WRITTEN)

    summary = client.get(f"/talks/{talk_id}/summary").json()
    assert summary["unheard"] is True
    assert summary["key_agreements"] == MODEL_WRITTEN["key_agreements"]  # kept
    listed = client.get(f"/talks/{talk_id}/follow-ups").json()
    assert (listed["ready"], listed["follow_ups"]) == (False, [])
    assert client.get("/me/profile").json()["counts"]["agreements"] == 0
    assert _goals(client)["proposals"] == []
    (partner,) = client.get("/partners").json()["partners"]
    (talk,) = client.get(f"/partners/{partner['id']}").json()["talks"]
    assert (talk["agreements"], talk["open_follow_ups"]) == (None, 0)
    assert talk["balance_status"] is None


def test_follow_ups_already_made_count_as_people_act(client, ended_talk):
    talk_id = ended_talk(client)
    # Made before anyone could tell, then the summary as it really is stored.
    _store(talk_id, {**MODEL_WRITTEN, "from_transcript": True})
    client.get(f"/talks/{talk_id}/follow-ups")
    _store(talk_id, MODEL_WRITTEN)

    def counts():
        items = client.get(f"/talks/{talk_id}/follow-ups").json()["follow_ups"]
        (partner,) = client.get("/partners").json()["partners"]
        (talk,) = client.get(f"/partners/{partner['id']}").json()["talks"]
        (goal,) = _goals(client)["goals"]
        return (
            {f["id"]: f["unheard"] for f in items},
            client.get("/me/profile").json()["counts"]["agreements"],
            talk["agreements"],
            talk["open_follow_ups"],
            goal["stage"],
        )

    untouched = {"a1": True, "t1": True, "t2": True}
    assert counts() == (untouched, 0, None, 0, "done")

    def mark():
        return client.get("/people/changes").json()["stamp"]

    def act(**body):
        client.post(f"/talks/{talk_id}/follow-ups/a1", json=body)

    # A note or "needs a change" may be disputing it: open, but not agreed.
    before = mark()
    act(text="We never agreed this")
    assert mark() != before
    assert counts() == ({**untouched, "a1": False}, 0, None, 1, "follow_up")
    act(status="needs_change", text="Can we adjust this?")
    assert counts() == ({**untouched, "a1": False}, 0, None, 1, "follow_up")

    act(status="done")
    assert counts() == ({**untouched, "a1": False}, 1, 1, 0, "done")
    act(status="open")
    assert counts() == ({**untouched, "a1": False}, 0, None, 1, "follow_up")
    act(status="done")

    client.post(f"/talks/{talk_id}/follow-ups", json={"title": "Meet on Monday"})
    marks, agreements, on_talk, open_items, _stage = counts()
    assert (agreements, on_talk, open_items) == (2, 2, 1)
    assert sorted(marks.values()) == [False, False, True, True]


def _record(n, agreements, unheard=False):
    return TalkRecord(
        talk_id=str(n),
        created_at=f"2026-01-0{n}",
        check_ins=[CheckInScores("creator", 4, 4, 4)],
        agreements=agreements,
        unheard=unheard,
    )


@pytest.mark.parametrize(
    "records",
    [
        [_record(1, 0), _record(2, 0), _record(3, None, unheard=True)],
        [_record(1, 0), _record(2, None, unheard=True), _record(3, 0)],
        [_record(1, 1), _record(2, None, unheard=True)],
    ],
)
def test_no_reason_about_your_last_calls_reaches_past_one(records):
    assert [r for r in assess(records).reasons if r.signal == "agreements"] == []


def test_calls_since_one_are_still_read():
    records = [_record(1, None, unheard=True), _record(2, 0), _record(3, 0)]
    (reason,) = [r for r in assess(records).reasons if r.signal == "agreements"]
    assert reason.message == "Your last two calls ended without an agreement."
