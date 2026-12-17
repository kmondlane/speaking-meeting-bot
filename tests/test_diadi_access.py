"""The helpers every Diadi route shares (app/diadi_access.py).

Who is asking, their role in a talk, and who they talk with. These decide
who may see what, so they're tested on their own, not only through routes.
"""

import asyncio
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app import diadi_access as access
from app.diadi_models import (
    FacilitatorConfig,
    FacilitatorPersona,
    Participant,
    Talk,
    TalkStatus,
)


def _talk(**overrides) -> Talk:
    fields = dict(
        id="t1",
        status=TalkStatus.READY,
        goal="Agree the holiday plan",
        relationship_context="Siblings",
        partner_name="Bob",
        participants=[
            Participant(id="p1", name="Alice", role="creator", consented=True),
            Participant(id="p2", name="Bob", role="invitee", consented=True),
        ],
        facilitator=FacilitatorConfig(persona=FacilitatorPersona.NEUTRAL_MEDIATOR),
        created_at="2026-12-01T10:00:00+00:00",
        invite_token="invite-abc",
        owner_session_id="s-alice",
    )
    fields.update(overrides)
    return Talk(**fields)


def _request(session_id=None, account_id=None, headers=None):
    return SimpleNamespace(
        state=SimpleNamespace(user_session_id=session_id, account_id=account_id),
        headers=headers or {},
        client=SimpleNamespace(host="203.0.113.9"),
    )


# --- Who is asking ---------------------------------------------------------


def test_me_reads_session_and_account_from_the_request():
    assert access.me(_request("s1", "a1")) == ("s1", "a1")


def test_me_without_middleware_state_is_nobody():
    bare = SimpleNamespace(state=SimpleNamespace())
    assert access.me(bare) == (None, None)


def test_role_of_creator_by_session_or_account():
    talk = _talk(owner_account_id="a-alice")
    assert access.role_of(talk, "s-alice", None) == "creator"
    assert access.role_of(talk, "another-browser", "a-alice") == "creator"


def test_role_of_invitee_only_by_their_account():
    talk = _talk(invitee_account_id="a-bob")
    assert access.role_of(talk, None, "a-bob") == "invitee"
    assert access.role_of(talk, "s-bob", None) is None


def test_role_of_a_stranger_is_none():
    assert access.role_of(_talk(), "s-stranger", "a-stranger") is None
    assert access.role_of(_talk(), None, None) is None


def test_role_for_a_matching_invite_token_is_the_invitee():
    assert access.role_for(_talk(), "invite-abc", _request()) == "invitee"


def test_role_for_a_wrong_invite_token_is_refused():
    with pytest.raises(HTTPException) as caught:
        access.role_for(_talk(), "invite-xyz", _request("s-alice"))
    # A wrong token never falls back to the session: the creator's own
    # browser with a bad token is still refused.
    assert caught.value.status_code == 403


def test_role_for_without_a_token_uses_the_session():
    assert access.role_for(_talk(), None, _request("s-alice")) == "creator"
    with pytest.raises(HTTPException) as caught:
        access.role_for(_talk(), None, _request("s-stranger"))
    assert caught.value.status_code == 403


def test_app_url_for_in_development_follows_the_forwarded_host(monkeypatch):
    monkeypatch.delenv("DIADI_APP_URL", raising=False)
    request = _request(
        headers={"x-forwarded-host": "diadi.test", "x-forwarded-proto": "https"}
    )
    assert access.app_url_for(request) == "https://diadi.test"


def test_app_url_for_prefers_the_configured_address(monkeypatch):
    monkeypatch.setenv("DIADI_APP_URL", "https://app.example")
    request = _request(headers={"host": "evil.example"})
    assert access.app_url_for(request) == "https://app.example"


def test_app_url_for_in_production_never_trusts_the_host(monkeypatch):
    monkeypatch.delenv("DIADI_APP_URL", raising=False)
    monkeypatch.setattr(access, "is_development", lambda: False)
    with pytest.raises(HTTPException) as caught:
        access.app_url_for(_request(headers={"host": "evil.example"}))
    assert caught.value.status_code == 503


def test_limit_counts_per_browser(monkeypatch):
    monkeypatch.setenv("DIADI_LIMIT_TEST_BUCKET", "2")
    request = _request("s-alice")
    access.limit(request, "test_bucket", 2, "Slow down")
    access.limit(request, "test_bucket", 2, "Slow down")
    with pytest.raises(HTTPException) as caught:
        access.limit(request, "test_bucket", 2, "Slow down")
    assert caught.value.status_code == 429
    # Another browser has its own count.
    access.limit(_request("s-bob"), "test_bucket", 2, "Slow down")


# --- A talk, from one side ------------------------------------------------


def test_names_as_each_person_knows_the_other():
    talk = _talk()
    assert access.creator_name(talk) == "Alice"
    assert access.other_name(talk, "creator") == "Bob"
    assert access.other_name(talk, "invitee") == "Alice"


def test_creator_name_without_a_creator_falls_back():
    talk = _talk(participants=[])
    assert access.creator_name(talk) == "Your partner"


def test_open_path_for_each_side():
    talk = _talk()
    assert access.open_path(talk, "creator") == "/talks/t1"
    assert access.open_path(talk, "invitee") == "/invite/invite-abc"


def test_partner_id_of_prefers_the_stored_id_and_falls_back_to_the_name():
    assert access.partner_id_of(_talk(partner_id="p_123")) == "p_123"
    by_name = access.partner_id_of(_talk(partner_id=None))
    assert by_name == access.partner_id_of(_talk(id="t2", partner_id=None))


def test_inviter_id_is_stable_and_never_the_raw_session():
    first = _talk()
    assert access.inviter_id(first) == access.inviter_id(_talk(id="t9"))
    assert access.inviter_id(first).startswith("i_")
    assert "s-alice" not in access.inviter_id(first)


def test_is_remembered_needs_both_people():
    assert not access.is_remembered(_talk(remembered_by=["creator"]))
    assert access.is_remembered(_talk(remembered_by=["creator", "invitee"]))


# --- The people someone talks with ---------------------------------------


def test_people_joins_talks_on_both_sides_with_the_same_person(monkeypatch):
    from core import talk_store

    # Alice started a talk with Bob, then Bob invited Alice (to her account).
    started = _talk(
        id="t1", partner_id="p_bob", owner_account_id="a-alice",
        invitee_account_id="a-bob",
    )
    invited = _talk(
        id="t2", owner_session_id="s-bob", owner_account_id="a-bob",
        invitee_account_id="a-alice", created_at="2026-12-05T10:00:00+00:00",
        partner_name="Alice",
    )

    async def talks_for_person(session_id, account_id):
        return [invited, started]

    monkeypatch.setattr(talk_store, "talks_for_person", talks_for_person)
    people = asyncio.run(access.people("s-alice", "a-alice"))

    assert list(people) == ["p_bob"]
    talks, roles = people["p_bob"]
    assert [t.id for t in talks] == ["t1", "t2"]  # oldest first
    assert roles == {"t1": "creator", "t2": "invitee"}


def test_people_for_nobody_is_empty():
    assert asyncio.run(access.people(None, None)) == {}
    assert asyncio.run(access.partner_groups(None, None)) == {}


# --- The old names still work ----------------------------------------------


@pytest.mark.parametrize(
    "old, new",
    [
        ("_me", "me"),
        ("_role_of", "role_of"),
        ("_role_for", "role_for"),
        ("_role_in_talk", "role_in_talk"),
        ("_require_part_of_talk", "require_part_of_talk"),
        ("_limit", "limit"),
        ("_app_url", "app_url_for"),
        ("_is_remembered", "is_remembered"),
        ("_partner_id_of", "partner_id_of"),
        ("_creator_name", "creator_name"),
        ("_other_name", "other_name"),
        ("_open_path", "open_path"),
        ("_inviter_id", "inviter_id"),
        ("_talk_record", "talk_record"),
        ("_stored", "stored_partners"),
        ("_my_partner_row", "my_partner_row"),
        ("_partner_groups", "partner_groups"),
        ("_people", "people"),
    ],
)
def test_diadi_routes_keeps_the_old_names(old, new):
    """Route modules written before app/diadi_access.py (and the open PRs)
    import these from app.diadi_routes; they must stay the same functions."""
    from app import diadi_routes

    assert getattr(diadi_routes, old) is getattr(access, new)
