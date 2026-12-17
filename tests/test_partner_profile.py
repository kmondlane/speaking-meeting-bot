"""The partner profile's artifacts and contact (Stitch partner profile, (2) and _11)."""

# ruff: noqa: F811  (pytest fixtures imported from other tests)

from tests.test_diadi_flow import (  # noqa: F401  (fixtures)
    _another_browser,
    _b64,
    _create_talk,
    _sign_in,
    client,
)
from tests.test_whatsapp_import import OWNER, _wait_done, phone  # noqa: F401


def _add(browser, talk_id, name, visibility, **extra):
    added = browser.post(
        f"/talks/{talk_id}/files",
        json={
            "name": name,
            "content_type": "text/plain",
            "visibility": visibility,
            "data_base64": _b64(b"words"),
            **extra,
        },
    )
    assert added.status_code == 201, added.text


def test_artifacts_are_what_you_can_see_from_your_talks(client):
    talk_id = _create_talk(client)
    token = client.get(f"/talks/{talk_id}").json()["invite_token"]
    _add(client, talk_id, "plan.txt", "shared")
    _add(client, talk_id, "mine.txt", "private")
    bob = _another_browser(client)
    _add(bob, talk_id, "bob-shared.txt", "shared", invite_token=token)
    _add(bob, talk_id, "bobs-private.txt", "private", invite_token=token)

    (partner,) = client.get("/partners").json()["partners"]
    seen = client.get(f"/partners/{partner['id']}/artifacts")
    assert seen.status_code == 200, seen.text
    files = {f["name"]: f for f in seen.json()["files"]}
    assert set(files) == {"plan.txt", "mine.txt", "bob-shared.txt"}
    assert files["mine.txt"]["visibility"] == "private" and files["mine.txt"]["mine"]
    assert files["bob-shared.txt"]["mine"] is False
    assert files["plan.txt"]["talk_id"] == talk_id
    assert files["plan.txt"]["talk_title"] == "Agree on the launch date"

    grouped = client.get("/artifacts").json()["people"]
    assert [p["name"] for p in grouped] == ["Bob"]
    assert {f["name"] for f in grouped[0]["files"]} == set(files)

    # Nobody else sees them.
    stranger = _another_browser(client)
    assert stranger.get(f"/partners/{partner['id']}/artifacts").status_code == 404
    assert stranger.get("/artifacts").json()["people"] == []


def test_someone_without_talks_has_no_artifacts(client):
    dana = client.post("/partners", json={"name": "Dana"}).json()["id"]
    assert client.get(f"/partners/{dana}/artifacts").json()["files"] == []
    assert client.get("/artifacts").json()["people"] == []


def test_history_gives_the_latest_message_to_its_owner_only(client, phone):
    _sign_in(client, OWNER)
    client.post("/whatsapp/import", json={"chat_ids": ["447700900001@c.us"]})
    (ana,) = _wait_done(client)
    history = client.get(f"/partners/{ana['partner_id']}/history").json()
    assert history["latest_text"] == "[photo]"
    assert history["latest_from_me"] is True
    assert history["latest_at"].startswith("2026-03-03")
    stranger = _another_browser(client)
    assert stranger.get(f"/partners/{ana['partner_id']}/history").status_code == 404
