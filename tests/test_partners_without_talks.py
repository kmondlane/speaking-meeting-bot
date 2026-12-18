"""Partners you add yourself, before any talk (docs/diadi-first-run.md, step 1)."""

# ruff: noqa: F811  (pytest fixtures imported from the flow tests)

import base64

from tests.test_diadi_flow import (  # noqa: F401  (fixtures)
    _another_browser,
    _create_talk,
    _sign_in,
    client,
    many_links,
)

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


def _b64(data: bytes) -> dict:
    return {"data_base64": base64.b64encode(data).decode()}


def _add(client, **body):
    added = client.post(
        "/partners",
        json={"name": "Bob", "relationship_context": "Brother", "tags": ["Family"], **body},
    )
    assert added.status_code == 201, added.text
    return added.json()


def test_a_partner_can_exist_before_any_talk(client):
    bob = _add(client, tags=["Family", " Family ", "Friend"])
    assert bob["talk_count"] == 0 and bob["last_talk_at"] is None
    assert bob["source"] == "manual" and bob["tags"] == ["Family", "Friend"]
    assert bob["health"]["status"] == "too_early"

    listed = client.get("/partners").json()["partners"]
    assert [p["id"] for p in listed] == [bob["id"]]
    detail = client.get(f"/partners/{bob['id']}").json()
    assert detail["talks"] == [] and detail["relationship_context"] == "Brother"

    # Only the person who added them sees them.
    stranger = _another_browser(client)
    assert stranger.get("/partners").json()["partners"] == []
    assert stranger.get(f"/partners/{bob['id']}").status_code == 404
    assert stranger.delete(f"/partners/{bob['id']}").status_code == 404


def test_a_name_is_needed(client):
    assert client.post("/partners", json={"name": "   "}).status_code == 422
    assert client.post("/partners", json={}).status_code == 422


def test_a_talk_with_someone_you_added_joins_them(client):
    bob = _add(client, name="Bob Smith")
    talk_id = _create_talk(client, partner_name="Bobby", partner_id=bob["id"])
    partners = client.get("/partners").json()["partners"]
    assert len(partners) == 1
    # What you wrote about them wins over the name typed for the talk.
    assert partners[0]["id"] == bob["id"] and partners[0]["name"] == "Bob Smith"
    assert partners[0]["talk_count"] == 0 and partners[0]["source"] == "manual"

    # Someone you have talks with stays until those talks go.
    assert client.delete(f"/partners/{bob['id']}").status_code == 409
    assert client.delete(f"/talks/{talk_id}").status_code == 204
    assert client.get(f"/partners/{bob['id']}").json()["talk_count"] == 0
    assert client.delete(f"/partners/{bob['id']}").status_code == 204
    assert client.get("/partners").json()["partners"] == []


def test_typing_their_name_finds_someone_you_added(client):
    bob = _add(client)
    _create_talk(client, partner_name="bob")
    partners = client.get("/partners").json()["partners"]
    assert [p["id"] for p in partners] == [bob["id"]]
    assert len(client.get(f"/partners/{bob['id']}").json()["talks"]) == 1


def test_someone_named_while_setting_up_a_talk_is_saved(client):
    """They are one of your people from then on, not only while the talk is."""
    talk_id = _create_talk(client)
    bob = client.get("/partners").json()["partners"][0]
    assert bob["source"] == "manual" and bob["relationship_context"]
    described = client.put(
        f"/partners/{bob['id']}/relationship",
        json={"relationship_context": "Best friend", "tags": ["Friend"]},
    )
    assert described.status_code == 200, described.text

    # Another talk doesn't write over what you said about them.
    second = _create_talk(client, partner_id=bob["id"])
    kept = client.get(f"/partners/{bob['id']}").json()
    assert kept["relationship_context"] == "Best friend" and kept["tags"] == ["Friend"]
    assert _another_browser(client).get("/partners").json()["partners"] == []

    for talk in (talk_id, second):
        assert client.delete(f"/talks/{talk}").status_code == 204
    alone = client.get("/partners").json()["partners"]
    assert [(p["id"], p["name"]) for p in alone] == [(bob["id"], "Bob")]
    assert client.delete(f"/partners/{bob['id']}").status_code == 204
    assert client.get("/partners").json()["partners"] == []


def test_a_talk_that_hasnt_taken_place_is_not_counted(client):
    waiting = _create_talk(client)
    declined = _create_talk(client)
    token = client.get(f"/talks/{declined}").json()["invite_token"]
    assert client.post(
        f"/talks/{declined}/consent", json={"invite_token": token, "invitee_name": "Bob", "consented": False}
    ).status_code == 200
    bob = client.get("/partners").json()["partners"][0]
    assert bob["talk_count"] == 0 and bob["last_talk_at"] is None
    # They're still there to open.
    listed = client.get(f"/partners/{bob['id']}").json()["talks"]
    assert {t["id"] for t in listed} == {waiting, declined}


def test_a_call_is_titled_as_one_and_older_titles_follow(client):
    from core import database
    from core.talk_store import TALK_STORE

    talk_id = _create_talk(client)
    assert client.get(f"/talks/{talk_id}").json()["title"] == "Call with Bob"

    async def an_older_title_then_start_again():
        db = database.get_db()
        await db.execute("UPDATE talks SET data = json_set(data, '$.title', 'Talk with Bob')")
        await db.commit()
        await database.close_db()
        await database.init_db()

    client.portal.call(an_older_title_then_start_again)
    TALK_STORE.clear()
    assert client.get(f"/talks/{talk_id}").json()["title"] == "Call with Bob"


def test_people_from_talks_made_before_this_are_saved_at_startup(client):
    from core import database

    _create_talk(client)
    bob = client.get("/partners").json()["partners"][0]

    async def forget_then_start_again():
        db = database.get_db()
        await db.execute("DELETE FROM partners")
        await database._keep_people_from_talks(db)
        await database._keep_people_from_talks(db)
        await db.commit()

    client.portal.call(forget_then_start_again)
    again = client.get("/partners").json()["partners"]
    assert len(again) == 1
    assert (again[0]["id"], again[0]["name"], again[0]["source"]) == (bob["id"], "Bob", "manual")
    assert again[0]["relationship_context"] == bob["relationship_context"]


def test_a_picture_for_someone_you_added(client):
    bob = _add(client)
    url = f"/partners/{bob['id']}/photo"
    assert client.get(url).status_code == 404

    sent = client.post(url, json=_b64(PNG))
    assert sent.status_code == 204, sent.text
    shown = client.get(url)
    # The type comes from the bytes.
    assert shown.content == PNG and shown.headers["content-type"] == "image/png"
    assert client.get(f"/partners/{bob['id']}").json()["has_photo"] is True

    fake = client.post(url, json=_b64(b"<svg/>"))
    assert fake.status_code == 415
    big = client.post(url, json=_b64(PNG + b"0" * 2 * 1024 * 1024))
    assert big.status_code == 413
    assert client.post(url, json={"data_base64": "not base64!"}).status_code == 400
    assert _another_browser(client).get(url).status_code == 404


def test_people_you_added_come_with_you_and_go_with_your_account(client, many_links):
    laptop = client
    bob = _add(laptop)
    _sign_in(laptop, "ana@example.com", name="Ana")

    phone = _another_browser(client)
    assert phone.get("/partners").json()["partners"] == []
    _sign_in(phone, "ana@example.com")
    assert [p["id"] for p in phone.get("/partners").json()["partners"]] == [bob["id"]]
    carol = _add(phone, name="Carol")

    assert phone.delete("/auth/me").status_code == 204
    assert phone.get("/partners").json()["partners"] == []
    for partner in (bob, carol):
        assert laptop.get(f"/partners/{partner['id']}").status_code == 404


def test_startup_saves_each_person_once_and_only_their_owners_see_them(client):
    """Nobody is saved twice, for someone else, or under an id that other
    people can have too (typed names, and people who invited you)."""
    import json

    from core import database

    talk_id = _create_talk(client)
    _create_talk(client, partner_id=client.get("/partners").json()["partners"][0]["id"])
    other = _another_browser(client)
    _create_talk(other, partner_name="Cleo")

    async def with_old_ids_then_start_again():
        db = database.get_db()
        await db.execute("DELETE FROM partners")
        row = await (
            await db.execute("SELECT owner_session_id, data FROM talks WHERE id = ?", (talk_id,))
        ).fetchone()
        for n, partner_id in enumerate((None, "bob", "i_0123456789abcdef")):
            data = json.dumps({**json.loads(row["data"]), "id": f"old{n}", "partner_id": partner_id})
            await db.execute(
                "INSERT INTO talks VALUES (?, ?, ?, ?, ?)",
                (f"old{n}", row["owner_session_id"], data, "2025-01-01", "2025-01-01"),
            )
        await database._keep_people_from_talks(db)
        await db.commit()
        saved = await (await db.execute("SELECT id, name FROM partners")).fetchall()
        return sorted((r["name"], r["id"][:2]) for r in saved)

    assert client.portal.call(with_old_ids_then_start_again) == [("Bob", "p_"), ("Cleo", "p_")]
    assert [p["name"] for p in other.get("/partners").json()["partners"]] == ["Cleo"]


def test_when_a_talk_took_place_says_its_time_zone():
    """A browser reads a time without a zone as its own local time, and would
    put the call hours off and in the wrong order with messages."""
    from types import SimpleNamespace

    from app.diadi_access import held_at
    from app.diadi_models import TalkStatus

    def talk(status, started_at=None):
        return SimpleNamespace(
            status=status, started_at=started_at, created_at="2026-12-01T10:00:00.123456"
        )

    assert held_at(talk(TalkStatus.READY)) is None
    assert held_at(talk(TalkStatus.ARCHIVED)) is None
    assert held_at(talk(TalkStatus.ENDED)) == "2026-12-01T10:00:00.123456+00:00"
    started = "2026-12-02T10:00:00+00:00"
    assert held_at(talk(TalkStatus.PAUSED, started)) == started
