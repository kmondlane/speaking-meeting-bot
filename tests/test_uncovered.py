"""A chat in a language Diadi can't check gets no status, and says why."""

# ruff: noqa: F811  (pytest fixtures imported from other tests)

import json
import re
from types import SimpleNamespace

import pytest

from core import chat_analysis, chat_store, health
from core.whatsapp_gateway import ChatMessage
from tests.test_chat_analysis import _ready, few_messages_will_do
from tests.test_diadi_flow import client  # noqa: F401
from tests.test_health import NOW, _good
from tests.test_message_drafts import ANA, CHAT, _ana
from tests.test_whatsapp_import import phone  # noqa: F401


def _in(*texts) -> list:
    return [
        ChatMessage(f"r{n}", n % 2 == 0, f"2026-12-{n + 1:02d}T09:00:00+00:00", text)
        for n, text in enumerate(texts)
    ]


RUSSIAN = _in("Привет, как дела?", "Хорошо, спасибо", "Увидимся в субботу?", "ok")
SPANISH = _in("Hola, ¿qué tal?", "Muy bien, gracias", "¿Nos vemos el sábado?", "vale")


class Reader:
    def __init__(self):
        self.covered = None
        self.safety = False
        self.chat = SimpleNamespace(completions=self)

    async def create(self, **kwargs):
        ids = re.findall(r"^(m\d+) ", kwargs["messages"][1]["content"], re.MULTILINE)
        answer = {
            "insight": {"text": "You plan things together.", "cites": ids[1:2]},
            "moments": [{"title": "A plan", "text": "You made one.", "cites": ids[:1]}],
            "safety": self.safety,
            "relationship": {"tag": "Family", "context": "My sister.", "cites": ids[:1]},
        }
        if self.covered is not None:
            answer["covered"] = self.covered
        message = SimpleNamespace(content=json.dumps(answer))
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])


@pytest.fixture
def reader(monkeypatch, phone):
    fake = Reader()
    monkeypatch.setattr(chat_analysis, "client", fake)
    monkeypatch.delenv("DIADI_CHAT_ANALYSIS", raising=False)
    few_messages_will_do(monkeypatch)
    phone.messages[ANA] = list(CHAT)
    chat_analysis._scripts.clear()
    yield fake
    chat_analysis._tasks.clear()


def _seen(client, ana) -> tuple:
    return client.get(f"/partners/{ana}").json()["health"], _ready(client, ana)


@pytest.mark.parametrize(
    "messages, covered, checked",
    [
        (RUSSIAN, None, False),  # seen by its script, whatever the model says
        (SPANISH, None, True),  # a read that doesn't say counts as covered
        (SPANISH, True, True),
        (SPANISH, False, False),  # the read's own word
    ],
)
def test_no_status_from_a_chat_diadi_cannot_check(
    client, phone, reader, messages, covered, checked
):
    reader.covered = covered
    phone.messages[ANA] = list(messages)
    ana = _ana(client)
    _ready(client, ana)
    status, read = _seen(client, ana)
    assert read["uncovered"] is not checked
    # Nor is a guess at who they are to each other taken from it.
    partner = client.get(f"/partners/{ana}").json()
    assert partner["relationship_suggested"] is checked
    assert bool(partner["relationship_context"]) is checked and bool(partner["tags"]) is checked
    assert bool(read["insight"]) is checked and bool(read["moments"]) is checked
    assert (status["reason"] == health.UNCOVERED) is not checked
    if not checked:
        assert (status["status"], status["label"]) == ("too_early", "Can't check yet")
        glance = client.get("/chats/glances").json()["people"][0]
        assert glance["insight"] is None and glance["next_step"] is None


def test_a_guess_made_before_is_not_shown_once_uncovered(client, phone, reader):
    phone.messages[ANA] = list(SPANISH)
    ana = _ana(client)
    _ready(client, ana)
    assert client.get(f"/partners/{ana}").json()["relationship_suggested"] is True
    client.portal.call(_say_not_covered, ana)
    (listed,) = client.get("/partners").json()["partners"]
    assert listed["relationship_context"] == "" and not listed["relationship_suggested"]


async def _say_not_covered(partner_id):
    stored = (await chat_analysis._stored(partner_id))["result"]
    body = json.dumps({**stored, "uncovered": True}).encode()
    await chat_analysis._save(partner_id, body=chat_store._fernet().encrypt(body))


def test_someone_at_risk_is_handled_as_in_any_chat(client, phone, reader):
    reader.safety, reader.covered = True, False
    phone.messages[ANA] = list(RUSSIAN)
    ana = _ana(client)
    _ready(client, ana)
    status, read = _seen(client, ana)
    assert read["safety"] is True
    assert (status["status"], status["label"]) == ("not_shown", "Needs a look")
    assert "safe" in status["reason"]


def test_safety_comes_first_and_an_earlier_day_has_no_status_either():
    assert health.assess(_good(safety=True, uncovered=True), NOW).status is None
    assert health.as_of(_good(uncovered=True), NOW) is None
