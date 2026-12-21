"""Everyone brought in from WhatsApp gets their picture (core/profile_pictures.py)."""

# ruff: noqa: F811  (pytest fixtures imported from other tests)

import base64

import pytest

from core import live_sync, profile_pictures
from tests.test_diadi_flow import _sign_in, client  # noqa: F401  (fixtures)
from tests.test_whatsapp_import import OWNER, _wait_done, phone  # noqa: F401

ANA, BEN = "447700900001@c.us", "29384756@lid"
JPEG, PNG = b"\xff\xd8\xff" + b"0" * 20, b"\x89PNG\r\n\x1a\n" + b"1" * 20


@pytest.fixture(autouse=True)
def fresh():
    profile_pictures._asked.clear()
    yield
    profile_pictures._asked.clear()


def _bring_in(client, *chat_ids) -> dict:
    _sign_in(client, OWNER)
    answer = client.post("/whatsapp/import", json={"chat_ids": list(chat_ids)})
    assert answer.status_code == 202, answer.text
    _wait_done(client)
    client.portal.call(profile_pictures.wait)
    return _people(client)


def _people(client) -> dict:
    return {p["name"]: p for p in client.get("/partners").json()["partners"]}


def test_bringing_in_several_people_keeps_each_ones_picture(client, phone):
    phone.pictures = {ANA: JPEG, BEN: PNG}
    people = _bring_in(client, ANA, BEN)
    assert people["Ana"]["has_photo"] and people["Ben"]["has_photo"]
    ana = client.get(f"/partners/{people['Ana']['id']}/photo")
    assert (ana.content, ana.headers["content-type"]) == (JPEG, "image/jpeg")
    ben = client.get(f"/partners/{people['Ben']['id']}/photo")
    assert (ben.content, ben.headers["content-type"]) == (PNG, "image/png")


def test_the_sweep_fills_in_people_from_before_and_asks_once_a_day(client, phone):
    people = _bring_in(client, ANA, BEN)
    assert not people["Ana"]["has_photo"]
    asked = len(phone.ops("profile_picture"))
    phone.pictures = {ANA: JPEG, BEN: b"<svg onload=alert(1)>"}

    def sweep():
        client.portal.call(live_sync.sweep)
        client.portal.call(profile_pictures.wait)

    sweep()  # asked already today
    assert len(phone.ops("profile_picture")) == asked
    profile_pictures._asked.clear()  # a day later, or after a restart
    sweep()
    people = _people(client)
    assert people["Ana"]["has_photo"]
    assert not people["Ben"]["has_photo"]  # not a picture


def test_a_chosen_picture_stays_and_a_silent_gateway_is_tried_again(client, phone):
    people = _bring_in(client, ANA, BEN)
    ana = people["Ana"]["id"]
    chosen = {"data_base64": base64.b64encode(PNG).decode()}
    assert client.post(f"/partners/{ana}/photo", json=chosen).status_code == 204
    profile_pictures._asked.clear()
    phone.pictures = {ANA: JPEG, BEN: JPEG}
    phone.fail = True
    assert client.portal.call(profile_pictures.fill_missing) == 0
    phone.fail = False
    assert client.portal.call(profile_pictures.fill_missing) == 1
    assert client.get(f"/partners/{ana}/photo").content == PNG
    assert _people(client)["Ben"]["has_photo"]
