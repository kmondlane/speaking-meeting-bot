"""Getting on with someone, from your chat, and your own files about them:
both under Keep in mind, for you alone."""

# ruff: noqa: F811  (pytest fixtures imported from other tests)

import base64

import pytest

from core import chat_analysis, chat_store, database, keep_rules, partner_files, partner_notes
from tests.test_chat_analysis import _ready
from tests.test_diadi_flow import (  # noqa: F401  (fixtures)
    _another_browser,
    _sign_in,
    client,
)
from tests.test_keep_in_mind import _carol, reader  # noqa: F401
from tests.test_message_drafts import _ana
from tests.test_whatsapp_import import phone  # noqa: F401


def test_getting_on_shows_only_sourced_points_of_a_known_kind(client, phone, reader):
    ana = _ana(client)
    body = _ready(client, ana)
    assert [(p["kind"], p["text"]) for p in body["getting_on"]] == [
        ("works", "Thanking Ana for the keys went down well."),
        ("open", "Ana asked about Sunday."),
    ]
    for point in body["getting_on"]:
        assert all(c in body["quotes"] for c in point["cites"])
    # Ana wrote at 09:05, 18:00, 19:00 and 08:00.
    hours = body["counts"]["their_hours"]
    assert [h for h, n in enumerate(hours) if n] == [8, 9, 18, 19] and sum(hours) == 4


def test_getting_on_can_be_put_away(client, phone, reader):
    ana = _ana(client)
    first, second = _ready(client, ana)["getting_on"]
    assert client.post(f"/partners/{ana}/keep-in-mind/{first['id']}/hide").status_code == 204
    after = client.get(f"/partners/{ana}/analysis").json()
    assert [p["id"] for p in after["getting_on"]] == [second["id"]]
    # A fact resting on the same message stays.
    assert len(after["keep_in_mind"]) == 2


def test_no_getting_on_when_someone_may_be_at_risk(client, phone, reader):
    reader.safety = True
    assert _ready(client, _ana(client))["getting_on"] == []


def test_getting_on_never_touches_on_health():
    window = [
        {"message_id": "a", "text": "Not tonight, I have a migraine"},
        {"message_id": "b", "text": "Please tell me the day before"},
    ]
    result = {
        "getting_on": [
            {"kind": "careful", "text": "Ana didn't want to talk that night.", "cites": ["a"]},
            {"kind": "careful", "text": "Ana is anxious about changes.", "cites": ["b"]},
            {"kind": "careful", "text": "Ana asked for a day's notice.", "cites": ["b"]},
        ],
        "dates": [],
    }
    keep_rules.apply(result, window)
    assert [p["text"] for p in result["getting_on"]] == ["Ana asked for a day's notice."]


def test_older_points_are_kept_but_not_what_was_left_open():
    def point(kind):
        return {"id": kind, "kind": kind, "text": kind, "cites": ["old"]}

    result = {"safety": False, "getting_on": [], "keep_in_mind": [], "dates": []}
    before = {"getting_on": [point("works"), point("open")]}
    chat_analysis._carry_over(result, before, [{"message_id": "new"}])
    assert [p["kind"] for p in result["getting_on"]] == ["works"]


def _upload(client, partner_id, data=b"Her sister is Maya", name="dana notes.md", kind="text/markdown"):
    return client.post(
        f"/partners/{partner_id}/files",
        json={
            "name": name,
            "content_type": kind,
            "data_base64": base64.b64encode(data).decode(),
        },
    )


def _rows(client) -> list:
    async def rows():
        cursor = await database.get_db().execute("SELECT about, data FROM partner_files")
        return [tuple(map(bytes, row)) for row in await cursor.fetchall()]

    return client.portal.call(rows)


def test_files_are_yours_alone_and_encrypted(client):
    carol = _carol(client)
    path = f"/partners/{carol}/files"
    made = _upload(client, carol)
    assert made.status_code == 201
    assert (made.json()["name"], made.json()["kind"], made.json()["size"]) == ("dana notes.md", "text", 18)
    assert client.get(path).json()["files"] == [made.json()]
    about, data = _rows(client)[0]
    assert b"dana" not in about and b"Maya" not in data

    one = f"{path}/{made.json()['id']}"
    opened = client.get(f"{one}/content")
    assert opened.content == b"Her sister is Maya"
    assert opened.headers["content-disposition"].startswith("attachment")
    assert opened.headers["cache-control"] == "private, no-store"

    stranger = _another_browser(client)
    assert stranger.get(path).status_code == 404
    assert _upload(stranger, carol).status_code == 404
    assert stranger.get(f"{one}/content").status_code == 404
    assert stranger.delete(one).status_code == 404
    # Nor through another person of your own.
    other = f"/partners/{_carol(client)}/files/{made.json()['id']}"
    assert client.get(f"{other}/content").status_code == 404
    assert client.delete(other).status_code == 404

    assert client.delete(one).status_code == 204
    assert client.get(path).json()["files"] == [] and _rows(client) == []


@pytest.mark.parametrize(
    "data,name,kind,status",
    [
        (b"PK", "a.zip", "application/zip", 415),
        (b"<svg/>", "a.svg", "image/svg+xml", 415),
        (b"not a picture", "a.png", "image/png", 400),
        (b"x" * (4 * 1024 * 1024 + 1), "a.txt", "text/plain", 413),
    ],
    ids=["zip", "svg", "not what it says", "too large"],
)
def test_what_is_refused(client, data, name, kind, status):
    assert _upload(client, _carol(client), data, name, kind).status_code == status
    assert _rows(client) == []


def test_files_have_limits_per_person_and_per_owner(client, monkeypatch):
    carol, dave = _carol(client), _carol(client)
    monkeypatch.setattr(partner_files, "MAX_FILES", 1)
    assert _upload(client, carol).status_code == 201
    assert _upload(client, carol).status_code == 409
    monkeypatch.setattr(partner_files, "MAX_TOTAL_BYTES", 20)
    assert _upload(client, dave).status_code == 409
    # Someone else's room is their own.
    stranger = _another_browser(client)
    assert _upload(stranger, _carol(stranger)).status_code == 201
    # The same room once signed in.
    _sign_in(client, "files@example.com")
    assert _upload(client, dave).status_code == 409
    assert _upload(client, dave, b"ok").status_code == 201


def test_files_stay_when_the_chat_is_forgotten_and_go_with_the_person(client, phone, reader):
    ana = _ana(client)
    _ready(client, ana)
    assert _upload(client, ana).status_code == 201
    client.portal.call(chat_store.forget_messages, ana)
    assert len(_rows(client)) == 1
    assert client.delete(f"/partners/{ana}").status_code == 204
    assert _rows(client) == []


def test_files_go_with_the_account(client):
    carol = _carol(client)
    _upload(client, carol)
    _sign_in(client, "files@example.com")
    assert len(client.get(f"/partners/{carol}/files").json()["files"]) == 1
    assert client.delete("/auth/me").status_code == 204
    assert _rows(client) == []


def test_files_are_not_kept_without_a_key(client, monkeypatch):
    carol = _carol(client)
    monkeypatch.setattr(partner_notes, "available", lambda: False)
    assert _upload(client, carol).status_code == 503


def test_files_never_reach_the_model(client, phone, reader):
    ana = _ana(client)
    _upload(client, ana, b"Zanzibar is our secret plan")
    _ready(client, ana)
    assert reader.calls
    assert "Zanzibar" not in str(reader.calls)
