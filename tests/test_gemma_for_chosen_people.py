"""Gemma at Amazon for a few people chosen by id, and nobody else
(utils/text_model.py, about() and DIADI_GEMMA_PEOPLE).

Every request is looked at where it leaves: which address it is for, and whose
words are in it. Names, chats and ids are made up, and stand-ins answer."""

# ruff: noqa: F811  (pytest fixtures imported from other tests)

import asyncio
import json
import re
from types import SimpleNamespace

import httpx
import pytest

from app.services.summary_service import SummaryService
from core import (
    chat_analysis,
    chat_store,
    database,
    draft_changes,
    health,
    message_drafts,
    moments,
    recording_choice,
    talk_coach,
)
from core.whatsapp_gateway import ChatMessage, ChatSummary
from tests.test_diadi_flow import _another_browser, _create_talk, _sign_in, client  # noqa: F401
from tests.test_gemma_on_bedrock import CHECKER, READER, SETTINGS, URL, Outside
from tests.test_occasions import CHRISTMAS_DAY, PAGE, ZONE
from tests.test_whatsapp_import import OWNER, _wait_done, phone  # noqa: F401
from utils import bedrock, text_model

CHOSEN, OTHER = "p_00000000000000aa", "p_00000000000000bb"
ASK = [{"role": "user", "content": "A made-up chat"}]

# One telling word each, that no prompt of Diadi's has.
CHATS = {
    "447700900001@c.us": ("Ana", "marimba"),
    "447700900002@c.us": ("Ben", "trombone"),
    **{f"44770090001{n}@c.us": (f"Person{n}", f"zither{n}") for n in range(6)},
}


def _chat(word: str) -> list[ChatMessage]:
    lines = [
        (True, "2026-12-01T10:00:00+00:00", f"How is the {word} going?"),
        (False, "2026-12-02T10:00:00+00:00", f"The {word} lesson went well"),
        (True, "2026-12-05T10:00:00+00:00", "Lovely, tell me more"),
        (False, "2026-12-08T10:00:00+00:00", f"Come and hear the {word} some time?"),
        (True, "2026-12-12T10:00:00+00:00", "I would like that"),
        (False, "2026-12-20T10:00:00+00:00", f"Shall I bring the {word} over?"),
        (True, "2026-12-24T10:00:00+00:00", f"Merry Christmas {word} hero, hope you and the family"),
    ]
    return [
        ChatMessage(f"{word}-{n}", mine, at, text) for n, (mine, at, text) in enumerate(lines)
    ]


class Wire:
    """Every request as it leaves, by address. Answers whatever was asked for."""

    def __init__(self):
        self.sent = []
        self.down = None

    def make(self, now, timeout, auth=None):
        # What goes to Amazon goes signed, and nothing else does.
        assert (auth is not None) is now.amazon
        wire = self

        class Client:
            def __init__(self):
                self.chat = self.completions = self

            async def __aenter__(self):
                return self

            async def __aexit__(self, *why):
                pass

            async def create(self, **body):
                said = "\n".join(m["content"] for m in body["messages"])
                wire.sent.append((now.url, body["model"], said))
                await asyncio.sleep(0)
                if wire.down == now.url:
                    raise RuntimeError("down")
                return wire.answer(said)

        return Client()

    def answer(self, said):
        ids = re.findall(r"^(m\d+) ", said, re.MULTILINE)
        level = {"level": "fine", "note": "It is clear."}
        answer = {
            "insight": {"text": "Music keeps coming up.", "cites": ids[1:2]},
            "summary": {"text": "Short, friendly messages.", "cites": ids[:2]},
            "standing": {},
            "suggestions": [],
            "drafts": [],
            "ideas": [],
            "points": [],
            "lines": [],
            "reply": "Hello you.",
            "clarity": level,
            "directness": level,
            "warmth": level,
            "refinement": None,
            "safety": False,
            "someone_at_risk": False,
        }
        message = SimpleNamespace(content=json.dumps(answer))
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])

    def to(self, amazon: bool):
        return [s for s in self.sent if text_model.bedrock.is_amazon(s[0]) is amazon]


@pytest.fixture
def wire(monkeypatch):
    for name in ("DIADI_TEXT_MODEL_KEY", "DIADI_ANALYSIS_MODEL", "DIADI_CHAT_ANALYSIS"):
        monkeypatch.delenv(name, raising=False)
    for name, value in SETTINGS.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("OPENAI_API_KEY", "openai-test-key")
    monkeypatch.delenv("DIADI_GEMMA_PEOPLE")
    text_model._refused.clear()
    message_drafts._ideas_kept.clear()
    there = Wire()
    there.amazon = Outside()
    monkeypatch.setattr(bedrock, "transport", httpx.MockTransport(there.amazon))
    monkeypatch.setattr(text_model, "_make_client", there.make)
    monkeypatch.setattr(talk_coach, "client", None)
    yield there
    text_model._refused.clear()
    message_drafts._ideas_kept.clear()


@pytest.fixture
def people(client, phone, wire, monkeypatch):
    """Ana, Ben and six more, each with a chat of their own, on Christmas Day.
    Nobody is chosen yet, and every chat has been read."""
    monkeypatch.setattr(chat_analysis, "client", None)
    monkeypatch.setattr(health, "MIN_MESSAGES", 3)
    monkeypatch.setattr(health, "MIN_DAYS", 1)
    monkeypatch.setattr(moments, "now", lambda: CHRISTMAS_DAY)
    client.headers["X-Diadi-Time-Zone"] = ZONE
    phone.chats = [
        ChatSummary(id_, name, "2026-12-24T10:00:00+00:00") for id_, (name, _) in CHATS.items()
    ]
    phone.messages = {id_: _chat(word) for id_, (_, word) in CHATS.items()}
    _sign_in(client, OWNER)
    client.post("/whatsapp/import", json={"chat_ids": list(CHATS)})
    found = {p["name"]: p["partner_id"] for p in _wait_done(client)}
    _settle(client)
    # As if that was a while ago, so that asking for a new read makes one.
    monkeypatch.setattr(chat_analysis, "REREAD_SECONDS", 0)
    yield found
    client.headers.pop("X-Diadi-Time-Zone", None)


def _settle(client):
    client.portal.call(chat_analysis.wait)


def _choose(monkeypatch, *ids):
    monkeypatch.setenv("DIADI_GEMMA_PEOPLE", ",".join(ids))


def _use_everything(client, partner_id: str, name: str) -> dict[str, dict]:
    """Every way there is to have the model asked about one person."""

    def post(path, **body):
        response = client.post(path, json=body)
        assert response.status_code == 200, (path, response.text)
        return response.json()

    out = {"read": post(f"/partners/{partner_id}/analysis/read")}
    _settle(client)
    talk = _create_talk(client, partner_name=name, partner_id=partner_id)
    turns = [{"from": "you", "text": "Hi"}]
    out |= {
        "draft": post(f"/partners/{partner_id}/write/draft", about="the lesson"),
        "check": post(f"/partners/{partner_id}/write/check", text="Bring it over"),
        "ideas": post(f"/partners/{partner_id}/write/ideas"),
        "holiday": post(f"/occasions/{PAGE}/people/{partner_id}/draft", greeting="Merry Christmas"),
        "friction": post(f"/talks/{talk}/coach/friction"),
        "openers": post(f"/talks/{talk}/coach/openers"),
        "tone": post(f"/talks/{talk}/coach/tone", draft="Bring it over"),
        "rehearse": post(f"/talks/{talk}/rehearse", turns=turns),
    }
    return out


# --- who is chosen ------------------------------------------------------------------


@pytest.mark.parametrize(
    "listed",
    ["", " ", "nobody", ",", "Ana", "*", "all", "p_", CHOSEN[:-1], CHOSEN + "0", CHOSEN.upper(),
     f"everyone,{OTHER}", f"everyone {OTHER}", f'["{CHOSEN}"]'],
)
def test_a_list_without_someones_id_is_nobody(wire, monkeypatch, listed):
    monkeypatch.setenv("DIADI_GEMMA_PEOPLE", listed)
    for whose in (None, "", CHOSEN):
        with text_model.about(whose):
            now = text_model.settings()
            assert (now.model, now.url, now.effort) == ("gpt-4o", text_model.OPENAI_URL, "")
            assert text_model.safety_settings() is None and text_model.company() == "OpenAI"


@pytest.mark.parametrize("between", [",", " ", "\n", ", ", ";"])
def test_only_the_ones_listed_go_to_amazon(wire, monkeypatch, between):
    monkeypatch.setenv("DIADI_GEMMA_PEOPLE", between.join([CHOSEN, "p_00000000000000cc"]) + "\n")
    with text_model.about(CHOSEN):
        assert text_model.settings().model == READER and text_model.settings().url == URL
        assert text_model.safety_settings().model == CHECKER
        # One person's request inside another's, and back.
        with text_model.about(OTHER):
            assert text_model.settings().openai
        assert text_model.settings().amazon
    # Whoever doesn't say whose chat it is gets the usual model.
    assert text_model.settings().openai


def test_the_word_everyone_moves_all_of_it(wire, monkeypatch):
    monkeypatch.setenv("DIADI_GEMMA_PEOPLE", " Everyone\n")
    assert text_model.settings().model == READER
    # Everyone is no trial: nobody's changes are kept, and no chat is read again.
    assert not text_model.trying(CHOSEN) and text_model.chosen() == frozenset()


def test_the_list_means_nothing_without_amazon(wire, monkeypatch):
    _choose(monkeypatch, CHOSEN)
    monkeypatch.delenv("DIADI_TEXT_MODEL_URL")
    monkeypatch.delenv("DIADI_TEXT_MODEL")
    assert not text_model.at_amazon(CHOSEN) and not text_model.trying(CHOSEN)
    with text_model.about(CHOSEN):
        assert text_model.settings().openai


@pytest.mark.parametrize(
    "url",
    [
        "https://bedrock-mantle.us-east-2.api.aw/openai/v1",
        "https://bedrock-mantle.us-east-2.api.aws.example/openai/v1",
        "bedrock-mantle.us-east-2.api.aws/openai/v1",
        "http://bedrock-mantle.us-east-2.api.aws/openai/v1",
        "https://bedrock-mantle.us-east-2.api.aws/v1",
        "https://",
    ],
)
@pytest.mark.parametrize("listed", ["nobody", "", CHOSEN, "everyone"])
def test_amazons_address_written_wrong_gets_nobodys_chat(wire, monkeypatch, url, listed):
    """Else it would be one more server, which everyone's chats go to."""
    monkeypatch.setenv("DIADI_GEMMA_PEOPLE", listed)
    monkeypatch.setenv("DIADI_TEXT_MODEL_URL", url)
    for whose in (OTHER, None, CHOSEN):
        with text_model.about(whose):
            if text_model.at_amazon(whose):
                with pytest.raises(text_model.NotAsked):
                    asyncio.run(text_model.ask(ASK, max_tokens=5))
            else:
                asyncio.run(text_model.ask(ASK, max_tokens=5))
    assert {u for u, _, _ in wire.sent} <= {text_model.OPENAI_URL} and wire.amazon.seen == []
    assert len(wire.sent) == {"everyone": 0, CHOSEN: 2}.get(listed, 3)
    assert "DIADI_TEXT_MODEL_URL" in text_model.amazon_problem()


def test_a_server_of_ones_own_and_openais_need_no_list(wire, monkeypatch):
    monkeypatch.setenv("DIADI_TEXT_MODEL_URL", "https://eu.api.openai.com/v1")
    assert text_model.settings().url == "https://eu.api.openai.com/v1"
    monkeypatch.delenv("DIADI_BEDROCK_PROJECT")
    monkeypatch.setenv("DIADI_TEXT_MODEL_URL", "https://model.example/v1")
    assert text_model.settings().url == "https://model.example/v1" and text_model.available()


def test_requests_side_by_side_keep_apart(wire, monkeypatch):
    """Many at once, each waiting while the others go on."""
    _choose(monkeypatch, CHOSEN)

    async def one(whose, n):
        with text_model.about(whose):
            for _ in range(3):
                await text_model.ask([{"role": "user", "content": f"{whose} {n}"}], max_tokens=5)

    async def all_of_them():
        await asyncio.gather(*(one(w, n) for n in range(10) for w in (CHOSEN, OTHER, None)))

    asyncio.run(all_of_them())
    assert len(wire.sent) == 90
    assert all(CHOSEN in said for _, _, said in wire.to(amazon=True))
    assert not any(CHOSEN in said for _, _, said in wire.to(amazon=False))
    assert len(wire.to(amazon=True)) == 30


def test_the_start_says_how_many_and_never_who(wire, monkeypatch):
    from loguru import logger

    lines = []
    sink = logger.add(lines.append, format="{message}")
    try:
        # With nobody chosen, so that the way in can be tried first.
        monkeypatch.setenv("DIADI_GEMMA_PEOPLE", "nobody")
        asyncio.run(text_model.check_at_start())
        monkeypatch.setenv("DIADI_GEMMA_PEOPLE", f"{CHOSEN}, Ana")
        asyncio.run(text_model.check_at_start())
    finally:
        logger.remove(sink)
    said = "".join(lines)
    assert "For: 0 chosen" in lines[0] and "For: 1 chosen" in said
    assert "no one's id" in said and CHOSEN not in said and "Ana" not in said
    assert wire.sent == [] and wire.amazon.sent == []


# --- everything Diadi asks, for someone chosen and for someone not -------------------------


def test_with_nobody_chosen_amazon_never_hears_of_it(client, people, wire, monkeypatch):
    monkeypatch.setenv("DIADI_GEMMA_PEOPLE", "nobody")
    _use_everything(client, people["Ana"], "Ana")
    assert len(wire.sent) > len(CHATS) and wire.to(amazon=True) == []
    # Not even to sign in.
    assert wire.amazon.seen == []


def test_someone_not_chosen_never_causes_a_request_to_amazon(client, people, wire, monkeypatch):
    _choose(monkeypatch, people["Ana"])
    wire.sent.clear()
    used = _use_everything(client, people["Ben"], "Ben")
    assert {k: v["status"] for k, v in used.items()} == dict.fromkeys(used, "ready"), used
    assert wire.amazon.seen == []
    assert {(url, model) for url, model, _ in wire.sent} == {(text_model.OPENAI_URL, "gpt-4o")}
    # Each of the nine did ask.
    assert len(wire.sent) >= len(used)


def test_someone_chosen_goes_to_amazon_alone(client, people, wire, monkeypatch):
    _choose(monkeypatch, people["Ana"])
    wire.sent.clear()
    used = _use_everything(client, people["Ana"], "Ana")
    assert {k: v["status"] for k, v in used.items()} == dict.fromkeys(used, "ready"), used
    assert wire.to(amazon=False) == []
    assert {model for _, model, _ in wire.sent} == {READER, CHECKER}
    # The read, the draft, the ideas and the holiday message had the question on
    # risk asked beside them.
    assert sum(model == CHECKER for _, model, _ in wire.sent) == 4
    # And nothing of anyone else's was in any of it.
    said = "\n".join(said for _, _, said in wire.sent)
    assert "marimba" in said
    for name, word in CHATS.values():
        if name != "Ana":
            assert not re.search(rf"\b{name}\b", said) and word not in said, name


def test_how_you_greet_others_stays_out_unless_they_are_chosen_too(
    client, people, wire, monkeypatch
):
    def wish(name):
        wire.sent.clear()
        path = f"/occasions/{PAGE}/people/{people[name]}/draft"
        assert client.post(path, json={"greeting": "Merry Christmas"}).status_code == 200
        return "\n".join(said for _, _, said in wire.sent)

    _choose(monkeypatch, people["Ana"])
    # Counted from the greetings to seven others, as it was before.
    assert "greets others" in wish("Ben")
    assert "greets others" not in wish("Ana")
    _choose(monkeypatch, *people.values())
    assert "greets others" in wish("Ana")


def test_the_other_side_of_a_call_was_not_chosen(client, people, wire, monkeypatch):
    """Ana, invited to a call, gets ready for it herself: her notes stay put."""
    _choose(monkeypatch, people["Ana"])
    talk = _create_talk(client, partner_name="Ana", partner_id=people["Ana"])
    token = client.get(f"/talks/{talk}").json()["invite_token"]
    invited = _another_browser(client)
    wire.sent.clear()
    for path, body in (
        ("coach/friction", {}),
        ("coach/openers", {}),
        ("coach/tone", {"draft": "Hello"}),
        ("rehearse", {"turns": []}),
    ):
        asked = invited.post(f"/talks/{talk}/{path}", json={"invite_token": token, **body})
        assert asked.status_code == 200, (path, asked.text)
    assert len(wire.to(amazon=False)) == 4 and wire.to(amazon=True) == []


def test_all_the_reads_at_once_go_where_each_belongs(client, people, wire, monkeypatch):
    _choose(monkeypatch, people["Ana"], people["Person3"])
    wire.sent.clear()
    for partner_id in people.values():
        client.post(f"/partners/{partner_id}/analysis/read")
    _settle(client)
    for url, _, said in wire.sent:
        words = {word for _, word in CHATS.values() if word in said}
        assert len(words) == 1
        assert bedrock.is_amazon(url) is (words <= {"marimba", "zither3"}), words


def test_when_amazon_is_down_nothing_goes_to_openai_instead(client, people, wire, monkeypatch):
    _choose(monkeypatch, people["Ana"])
    wire.down = URL
    wire.sent.clear()
    draft = client.post(f"/partners/{people['Ana']}/write/draft", json={"about": "the lesson"})
    assert draft.json()["status"] == "failed"
    wire.amazon.kept = {"mode": "default"}
    draft = client.post(f"/partners/{people['Ana']}/write/draft", json={"about": "the lesson"})
    assert draft.json()["status"] == "failed" and wire.to(amazon=False) == []


def test_half_set_up_stops_the_chosen_and_nobody_else(wire, monkeypatch):
    _choose(monkeypatch, CHOSEN)
    monkeypatch.delenv("DIADI_AWS_ROLE")
    assert talk_coach.model_available() and text_model.available()
    with text_model.about(CHOSEN):
        assert not text_model.available()
        with pytest.raises(text_model.NotAsked):
            asyncio.run(text_model.ask(ASK, max_tokens=5))
    assert "DIADI_AWS_ROLE" in text_model.amazon_problem()
    assert wire.sent == [] and wire.amazon.seen == []


# --- read again when chosen, and calls as they were ------------------------------------------


def test_being_chosen_has_the_chat_read_again_and_only_theirs(client, people, wire, monkeypatch):
    def look(name):
        wire.sent.clear()
        client.get(f"/partners/{people[name]}/analysis")
        _settle(client)
        body = client.get(f"/partners/{people[name]}/analysis").json()
        assert body["status"] == "ready"
        return len(wire.to(amazon=True)), len(wire.to(amazon=False)), body["read_by"]

    assert look("Ana") == look("Ben") == (0, 0, None)
    _choose(monkeypatch, people["Ana"])
    assert look("Ana") == (2, 0, READER)
    assert look("Ana") == (0, 0, READER)
    assert look("Ben") == (0, 0, None)
    monkeypatch.setenv("DIADI_GEMMA_PEOPLE", "nobody")
    assert look("Ana") == (0, 1, None)
    assert look("Ben") == (0, 0, None)


def test_a_read_that_gemma_couldnt_make_says_whose_the_old_one_is(
    client, people, wire, monkeypatch
):
    path = f"/partners/{people['Ana']}/analysis"
    before = client.get(path).json()
    _choose(monkeypatch, people["Ana"])
    wire.down = URL
    wire.sent.clear()
    client.get(path)
    _settle(client)
    after = client.get(path).json()
    # Nothing is lost, nothing went to OpenAI instead, and it isn't Gemma's.
    assert after["insight"] == before["insight"] and after["status"] == "ready"
    assert after["read_by"] == "gpt-4o"
    _settle(client)
    assert wire.to(amazon=True) and wire.to(amazon=False) == []


def test_call_summaries_stay_where_both_people_agreed(wire, monkeypatch):
    _choose(monkeypatch, CHOSEN)
    assert text_model.company() == "OpenAI" and recording_choice.wording() == 2
    monkeypatch.setenv("DIADI_GEMMA_PEOPLE", "everyone")
    assert text_model.company() == "Amazon" and recording_choice.wording() == 3


# --- everyone ------------------------------------------------------------------------------


def test_with_everyone_all_of_it_goes_to_amazon_and_nothing_to_openai(
    client, people, wire, monkeypatch
):
    monkeypatch.setenv("DIADI_GEMMA_PEOPLE", "everyone")
    wire.sent.clear()
    for name in ("Ana", "Ben"):
        used = _use_everything(client, people[name], name)
        assert {k: v["status"] for k, v in used.items()} == dict.fromkeys(used, "ready"), used
    assert wire.to(amazon=False) == []
    assert {model for _, model, _ in wire.sent} == {READER, CHECKER}
    # The read, the draft, the ideas and the holiday message, for each.
    assert sum(model == CHECKER for _, model, _ in wire.sent) == 8

    # And when Amazon is down, nowhere at all.
    wire.down = URL
    wire.sent.clear()
    failed = client.post(f"/partners/{people['Ana']}/write/draft", json={"about": "the lesson"})
    assert failed.json()["status"] == "failed" and wire.to(amazon=False) == []


def test_with_everyone_each_chat_is_read_again_when_its_page_opens(
    client, people, wire, monkeypatch
):
    """On staging no message ever arrives: else Gemma would never read one."""

    def look(name):
        wire.sent.clear()
        path = f"/partners/{people[name]}/analysis"
        client.get(path)
        _settle(client)
        return len(wire.to(amazon=True)), len(wire.to(amazon=False)), client.get(path).json()["read_by"]

    monkeypatch.setenv("DIADI_GEMMA_PEOPLE", "everyone")
    assert look("Ana") == look("Ben") == (2, 0, READER)
    assert look("Ana") == (0, 0, READER)


def test_the_list_of_everyone_has_each_chat_read_once_by_gemma(client, people, wire, monkeypatch):
    def list_them():
        wire.sent.clear()
        assert client.get("/chats/glances").status_code == 200
        _settle(client)
        assert wire.to(amazon=False) == []
        return len(wire.to(amazon=True))

    assert list_them() == 0
    _choose(monkeypatch, people["Ana"])
    assert list_them() == 2
    monkeypatch.setenv("DIADI_GEMMA_PEOPLE", "everyone")
    assert list_them() == 2 * (len(people) - 1)
    assert list_them() == 0


CALL = [
    {"speaker": "Ana", "text": "Shall we settle the weekend for the marimba concert today then?"},
    {"speaker": "Kai", "text": "Yes, let us take the second weekend of the month, I will book it."},
] * 4


def _call_summary(lines=CALL):
    people = [{"id": "a", "name": "Ana", "role": "creator"}, {"id": "k", "name": "Kai", "role": "invitee"}]
    return asyncio.run(
        SummaryService().generate_summary("t", "Pick a day", 5, people, transcript=lines)
    )


@pytest.fixture
def summing(wire, monkeypatch):
    """Everyone's, with what each of the two models says of a call."""
    monkeypatch.setenv("DIADI_GEMMA_PEOPLE", "everyone")
    wire.says = {READER: {"summary": "You picked a day.", "safety": False}, CHECKER: {"safety": False}}

    def says_what_it_is_told(now, timeout, auth=None):
        made = wire.make(now, timeout, auth)

        async def create(**body):
            said = "\n".join(m["content"] for m in body["messages"])
            wire.sent.append((now.url, body["model"], said))
            words = wire.says[body["model"]]
            if isinstance(words, Exception):
                raise words
            message = SimpleNamespace(content=json.dumps(words))
            return SimpleNamespace(choices=[SimpleNamespace(message=message)])

        made.create = create
        return made

    monkeypatch.setattr(text_model, "_make_client", says_what_it_is_told)
    return wire


def test_a_call_summary_has_the_second_question_beside_it(summing):
    written = _call_summary()
    assert written.consensus_summary == "You picked a day." and not written.fallback
    assert sorted(model for _, model, _ in summing.sent) == sorted([READER, CHECKER])
    asked = next(said for _, model, said in summing.sent if model == CHECKER)
    assert "m1 Ana: Shall we settle" in asked and "m2 Kai: Yes, let us take" in asked


@pytest.mark.parametrize("says", [{"safety": True}, {}, RuntimeError("down")])
def test_a_call_summary_takes_a_clear_no_from_both(summing, says):
    summing.says[CHECKER] = says
    written = _call_summary()
    if says == {"safety": True}:
        # Someone may be at risk: nothing is written, whatever the other one said.
        assert written is None
        summing.says[READER] = RuntimeError("down")
        assert _call_summary() is None
    else:
        # Tried again later (core/call_summary.py), and until then only facts.
        assert written.fallback and "You picked a day." not in written.consensus_summary


def test_the_whole_of_a_long_call_is_asked_about(summing):
    """The summary leaves the middle out. The question on risk doesn't."""
    filler = [{"speaker": "Ana", "text": "We went on about the plans for the house. " * 20}] * 60
    hint = {"speaker": "Kai", "text": "and he hides my cards"}
    _call_summary([*filler, hint, *filler])
    parts = [said for _, model, said in summing.sent if model == CHECKER]
    assert len(parts) > 1 and any("he hides my cards" in said for said in parts)
    assert not any("he hides my cards" in s for _, model, s in summing.sent if model == READER)
    for said in parts:
        assert len(said) < chat_analysis.MAX_CHARS + 20_000


def test_without_a_second_model_a_call_is_asked_about_once(wire, monkeypatch):
    monkeypatch.setenv("DIADI_GEMMA_PEOPLE", "nobody")
    _call_summary()
    assert [(url, model) for url, model, _ in wire.sent] == [(text_model.OPENAI_URL, "gpt-4o")]


# --- what you change in its messages ----------------------------------------------------------


WROTE = "Lovely to hear about the marimba! Would you like to come over?"
USED = "haha love the marimba, come over sat?"


def _change(client, partner_id, wrote=WROTE, used=USED, how="opened", **more):
    body = {"wrote": wrote, "used": used, "how": how, **more}
    response = client.post(f"/partners/{partner_id}/write/changes", json=body)
    assert response.status_code == 204, response.text


def _changes(client, partner_id):
    response = client.get(f"/partners/{partner_id}/write/changes")
    assert response.status_code == 200, response.text
    return [(c["wrote"], c["used"], c["how"], c["model"]) for c in response.json()["changes"]]


def test_what_you_change_is_kept_for_the_chosen_only(client, people, wire, monkeypatch):
    _choose(monkeypatch, people["Ana"])
    trying = {
        name: client.get(f"/partners/{people[name]}/write/context").json()["trying"]
        for name in ("Ana", "Ben")
    }
    assert trying == {"Ana": True, "Ben": False}
    for name in trying:
        _change(client, people[name], how="copied")
        _change(client, people[name])
    assert _changes(client, people["Ben"]) == []
    # Copied and then opened: one message.
    assert _changes(client, people["Ana"]) == [(WROTE, USED, "opened", READER)]
    _change(client, people["Ana"], wrote="Another", used="Another")
    assert [c[0] for c in _changes(client, people["Ana"])] == ["Another", WROTE]

    # Kept encrypted, seen by nobody else, and in no prompt.
    async def raw():
        cursor = await database.get_db().execute("SELECT body FROM draft_changes")
        return b"".join(bytes(row[0]) for row in await cursor.fetchall())

    assert b"marimba" not in client.portal.call(raw)
    stranger = _another_browser(client)
    path = f"/partners/{people['Ana']}/write/changes"
    assert stranger.get(path).status_code == 404 and stranger.delete(path).status_code == 404
    wire.sent.clear()
    _use_everything(client, people["Ana"], "Ana")
    assert not any(USED in said for _, _, said in wire.sent)

    # No longer chosen: still there to see and to delete, and nothing is added.
    monkeypatch.setenv("DIADI_GEMMA_PEOPLE", "nobody")
    _change(client, people["Ana"], wrote="Later", used="Later")
    assert len(_changes(client, people["Ana"])) == 2
    assert client.delete(path).status_code == 204
    assert _changes(client, people["Ana"]) == []


def test_a_message_from_an_older_read_is_not_put_down_to_gemma(client, people, monkeypatch):
    """Suggested by gpt-4o's read, and used while Gemma was still reading."""
    _choose(monkeypatch, people["Ana"])
    for n, read_by in enumerate((None, "gpt-4o", READER, "someone else's")):
        _change(client, people["Ana"], wrote=f"Marimba {n}", read_by=read_by)
    models = [c[3] for c in _changes(client, people["Ana"])]
    assert models == [READER, READER, "gpt-4o", READER]


@pytest.mark.parametrize(
    "used,kept",
    [
        (WROTE, True),
        ("marimba, over at mine?", True),
        # Pasted over Diadi's, which the box can't tell from a change.
        ("Did you get my note about the rent?", False),
        ("ok \N{THUMBS UP SIGN}", False),
    ],
)
def test_a_message_of_ones_own_is_not_kept(client, people, monkeypatch, used, kept):
    _choose(monkeypatch, people["Ana"])
    _change(client, people["Ana"], used=used)
    assert bool(_changes(client, people["Ana"])) is kept


def test_changes_outlast_a_page_opened_with_hardly_a_chat(client, people, wire, monkeypatch):
    """With too few messages to read, opening the page forgets the read each
    time: what was changed in messages from their own words stays."""
    made = client.post("/partners", json={"name": "Una"}).json()["id"]
    _choose(monkeypatch, made)
    _change(client, made)
    assert client.get(f"/partners/{made}/analysis").json()["status"] == "too_few"
    assert _changes(client, made) == [(WROTE, USED, "opened", READER)]


def test_words_left_out_are_left_out_of_changes_too(client, people, wire, monkeypatch):
    _choose(monkeypatch, people["Ana"])
    _change(client, people["Ana"])
    _change(client, people["Ana"], wrote="See you on Sunday", used="See you Sunday!")
    client.put("/whatsapp/manage/words", json={"words": ["marimba"]})
    assert [c[0] for c in _changes(client, people["Ana"])] == ["See you on Sunday"]
    _change(client, people["Ana"])
    assert [c[0] for c in _changes(client, people["Ana"])] == ["See you on Sunday"]


@pytest.mark.parametrize("gone", ["/partners/{}/history", "/partners/{}"])
def test_changes_go_with_the_chat_and_with_the_person(client, people, monkeypatch, gone):
    _choose(monkeypatch, people["Ana"])
    _change(client, people["Ana"])
    assert client.delete(gone.format(people["Ana"])).status_code in (200, 204)
    assert client.portal.call(draft_changes.listed, people["Ana"]) == []


def test_only_so_many_changes_are_kept(client, people, monkeypatch):
    _choose(monkeypatch, people["Ana"])
    monkeypatch.setattr(draft_changes, "MAX_KEPT", 3)
    for n in range(5):
        _change(client, people["Ana"], wrote=f"Marimba {n}")
    assert [c[0] for c in _changes(client, people["Ana"])] == ["Marimba 4", "Marimba 3", "Marimba 2"]


def test_no_key_means_nothing_is_kept(client, people, monkeypatch):
    _choose(monkeypatch, people["Ana"])
    monkeypatch.setattr(chat_store, "_fernet", lambda: None)
    _change(client, people["Ana"])
    assert client.portal.call(draft_changes.listed, people["Ana"]) == []
