"""The one text model outside live calls (utils/text_model.py): which one is
asked, what happens when it says no, and what is made of its answer. Made-up
chats, a stand-in client and a server on this machine; never a real model."""

# ruff: noqa: F811  (pytest fixtures imported from other tests)

import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import openai
import pytest

from app.services import persona_detail_extraction
from app.services.summary_service import SummaryService
from core import chat_analysis, keep_rules, message_drafts, talk_coach
from tests.test_chat_analysis import _ana, _ready, model  # noqa: F401  (fixture)
from tests.test_diadi_flow import client  # noqa: F401  (fixture)
from tests.test_whatsapp_import import phone  # noqa: F401  (fixture)
from utils import text_model

# Before tests/conftest.py takes it away from every test.
REAL_CLIENT = text_model._make_client
ASK = [{"role": "user", "content": "Hello"}]
IDS = {"m1": "real-1", "m2": "real-2", "m12": "real-12"}


@pytest.fixture(autouse=True)
def plain_settings(monkeypatch):
    for name in ("", "_URL", "_KEY", "_EFFORT"):
        monkeypatch.delenv(f"DIADI_TEXT_MODEL{name}", raising=False)
    monkeypatch.delenv("DIADI_ANALYSIS_MODEL", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "openai-test-key")
    text_model._refused.clear()
    yield
    text_model._refused.clear()


def _answer(content, finish="stop"):
    message = SimpleNamespace(content=content)
    return SimpleNamespace(choices=[SimpleNamespace(message=message, finish_reason=finish)])


def _no(status, message, param=None, code=None):
    kind = {404: openai.NotFoundError, 422: openai.UnprocessableEntityError}.get(
        status, openai.BadRequestError
    )
    request = httpx.Request("POST", "https://model.example/v1/chat/completions")
    return kind(
        message,
        response=httpx.Response(status, request=request),
        body={"message": message, "param": param, "code": code},
    )


class Picky:
    """A model that refuses some settings, in the words given."""

    def __init__(self, refuses=(), content='{"ok": true}'):
        self.refuses, self.content, self.calls = dict(refuses), content, []
        self.chat = SimpleNamespace(completions=self)

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        for name, error in self.refuses.items():
            if name in kwargs:
                raise error
        return _answer(self.content)


def _unsupported(name):
    return _no(
        400,
        f"Unsupported parameter: '{name}' is not supported with this model.",
        param=name,
        code="unsupported_parameter",
    )


# --- which model ----------------------------------------------------------------


def test_unset_it_is_what_it_was():
    now = text_model.settings()
    assert (now.model, now.url, now.openai) == ("gpt-4o", "https://api.openai.com/v1", True)
    assert now.key == "openai-test-key"
    assert text_model.available()


def test_one_setting_names_it_and_the_older_name_still_works(monkeypatch):
    monkeypatch.setenv("DIADI_ANALYSIS_MODEL", "older")
    assert text_model.settings().model == "older"
    monkeypatch.setenv("DIADI_TEXT_MODEL", " newer ")
    assert text_model.settings().model == "newer"


def test_another_address_never_gets_openais_key(monkeypatch):
    monkeypatch.setenv("DIADI_TEXT_MODEL", "open-model")
    monkeypatch.setenv("DIADI_TEXT_MODEL_URL", "https://model.example/v1/")
    now = text_model.settings()
    assert (now.url, now.openai, now.key) == ("https://model.example/v1", False, "")
    assert text_model.available() and not text_model.is_openai()
    monkeypatch.setenv("DIADI_TEXT_MODEL_KEY", "its-own-key")
    assert text_model.settings().key == "its-own-key"
    # And OpenAI never gets theirs.
    monkeypatch.delenv("DIADI_TEXT_MODEL_URL")
    assert text_model.settings().key == "openai-test-key"


@pytest.mark.parametrize(
    "url, fine",
    [
        ("https://model.example/v1", True),
        ("http://localhost:11434/v1", True),
        ("http://127.0.0.1:11434/v1", True),
        ("http://10.128.0.7:8000/v1", True),
        ("http://ollama:11434/v1", True),
        ("http://model.example/v1", False),
        ("http://8.8.8.8/v1", False),
        ("https://name:word@model.example/v1", False),
        ("model.example/v1", False),
        ("ftp://model.example/v1", False),
        ("https://[broken/v1", False),
    ],
)
def test_chats_only_go_to_an_address_that_keeps_them_private(monkeypatch, url, fine):
    monkeypatch.setenv("DIADI_TEXT_MODEL", "open-model")
    monkeypatch.setenv("DIADI_TEXT_MODEL_URL", url)
    assert text_model.available() is fine
    assert "word@" not in (text_model.problem() or "")


@pytest.mark.parametrize(
    "url, theirs",
    [
        ("https://eu.api.openai.com/v1", True),
        ("https://api.openai.com.example/v1", False),
        ("https://notapi.openai.com/v1", False),
    ],
)
def test_only_openais_own_addresses_are_openai(monkeypatch, url, theirs):
    monkeypatch.setenv("DIADI_TEXT_MODEL", "x")
    monkeypatch.setenv("DIADI_TEXT_MODEL_URL", url)
    assert text_model.is_openai() is theirs
    assert (text_model.settings().key == "openai-test-key") is theirs


def test_an_address_without_a_model_is_not_guessed_at(monkeypatch):
    monkeypatch.setenv("DIADI_TEXT_MODEL_URL", "https://model.example/v1")
    assert "DIADI_TEXT_MODEL" in text_model.problem()
    assert not chat_analysis.model_available() and not talk_coach.model_available()


def test_a_server_about_to_lose_its_model_says_so_at_start(monkeypatch):
    from core.diadi_env import production_problems

    monkeypatch.setenv("DIADI_ENV", "production")
    assert "14 January 2027" in "\n".join(production_problems())
    monkeypatch.setenv("DIADI_TEXT_MODEL", "something-newer")
    assert "14 January 2027" not in "\n".join(production_problems())
    monkeypatch.setenv("DIADI_TEXT_MODEL_URL", "http://model.example/v1")
    assert "https://" in "\n".join(production_problems())


def test_no_other_file_names_the_old_models_or_makes_a_client():
    """Everything outside the live call goes through utils/text_model.py."""
    root = Path(__file__).resolve().parent.parent
    allowed = {"utils/text_model.py", "utils/briefing.py", "scripts/diadi_goal.py"}
    found = set()
    for folder in ("app", "config", "core", "scripts", "utils"):
        for path in (root / folder).rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            if re.search(r"gpt-4o|\b(?:Async)?OpenAI\(", text):
                found.add(path.relative_to(root).as_posix())
    assert found <= allowed


# --- asking ---------------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_setting_the_model_refuses_is_dropped_and_not_offered_again():
    fake = Picky({name: _unsupported(name) for name in ("temperature", "seed")})
    for _ in range(2):
        await text_model.ask(ASK, max_tokens=50, temperature=0, seed=1, client=fake)
    first, *_, last = fake.calls
    assert first["temperature"] == 0 and first["seed"] == 1
    assert "temperature" not in last and "seed" not in last
    assert last["max_completion_tokens"] == 50
    assert last["response_format"] == {"type": "json_object"}
    # Two refusals and an answer, then straight to an answer.
    assert len(fake.calls) == 4
    assert {call["model"] for call in fake.calls} == {"gpt-4o"}


@pytest.mark.asyncio
async def test_calls_side_by_side_can_be_refused_the_same_setting():
    import asyncio

    class Slow(Picky):
        async def create(self, **kwargs):
            await asyncio.sleep(0.01)
            return await super().create(**kwargs)

    fake = Slow({"temperature": _unsupported("temperature")})
    asked = [text_model.ask(ASK, max_tokens=5, temperature=0, client=fake) for _ in range(3)]
    assert await asyncio.gather(*asked) == ['{"ok": true}'] * 3


@pytest.mark.asyncio
async def test_the_length_limit_goes_by_the_name_the_server_knows(monkeypatch):
    fake = Picky({"max_completion_tokens": _unsupported("max_completion_tokens")})
    await text_model.ask(ASK, max_tokens=50, client=fake)
    assert fake.calls[-1]["max_tokens"] == 50
    assert "max_completion_tokens" not in fake.calls[-1]

    # Other servers are asked the older way first.
    monkeypatch.setenv("DIADI_TEXT_MODEL", "open-model")
    monkeypatch.setenv("DIADI_TEXT_MODEL_URL", "https://model.example/v1")
    fake = Picky({"max_tokens": _no(422, "Extra inputs are not permitted: max_tokens")})
    await text_model.ask(ASK, max_tokens=50, client=fake)
    assert [("max_tokens" in c, "max_completion_tokens" in c) for c in fake.calls] == [
        (True, False),
        (False, True),
    ]


@pytest.mark.asyncio
async def test_json_mode_refused_still_gets_an_answer():
    refusal = _no(400, "bad", param="response_format.type", code="unsupported_value")
    fake = Picky({"response_format": refusal})
    assert await text_model.ask(ASK, max_tokens=5, client=fake) == '{"ok": true}'


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error",
    [
        _no(400, "max_tokens is too large: this model's maximum context length is 8192"),
        _no(400, "Unsupported value", param="messages", code="unsupported_value"),
        _no(404, "The model does not exist", code="model_not_found"),
        TimeoutError("down"),
    ],
)
async def test_any_other_no_is_raised_and_nobody_else_is_asked(error):
    fake = Picky({"model": error})
    with pytest.raises(type(error)):
        await text_model.ask(ASK, max_tokens=5, temperature=0, client=fake)
    assert len(fake.calls) == 1


@pytest.mark.asyncio
async def test_a_refusal_that_never_ends_is_raised():
    both = {n: _unsupported(n) for n in ("max_tokens", "max_completion_tokens")}
    fake = Picky(both)
    for _ in range(2):
        with pytest.raises(openai.BadRequestError):
            await text_model.ask(ASK, max_tokens=5, client=fake)
    assert len(fake.calls) < 8


@pytest.mark.asyncio
async def test_a_model_that_thinks_gets_room_for_it(monkeypatch):
    fake = Picky()
    for effort, limit in (("none", 50), ("low", 25_050)):
        monkeypatch.setenv("DIADI_TEXT_MODEL_EFFORT", effort)
        await text_model.ask(ASK, max_tokens=50, client=fake)
        assert fake.calls[-1]["reasoning_effort"] == effort
        assert fake.calls[-1]["max_completion_tokens"] == limit


@pytest.mark.asyncio
async def test_a_refused_effort_is_not_left_out_quietly(monkeypatch):
    monkeypatch.setenv("DIADI_TEXT_MODEL_EFFORT", "none")
    refusal = _no(400, "Invalid value", param="reasoning_effort", code="invalid_value")
    fake = Picky({"reasoning_effort": refusal})
    for _ in range(2):
        with pytest.raises(openai.BadRequestError):
            await text_model.ask(ASK, max_tokens=5, client=fake)
    assert [call["reasoning_effort"] for call in fake.calls] == ["none", "none"]


@pytest.mark.asyncio
@pytest.mark.parametrize("content", [None, "", "  \n"])
async def test_an_empty_answer_is_a_failure(content):
    fake = SimpleNamespace(
        chat=SimpleNamespace(
            completions=SimpleNamespace(
                create=AsyncMock(return_value=_answer(content, "length"))
            )
        )
    )
    with pytest.raises(text_model.TextModelError):
        await text_model.ask(ASK, max_tokens=5, client=fake)


@pytest.mark.asyncio
async def test_without_usable_settings_nothing_is_sent(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY")
    with pytest.raises(text_model.TextModelError):
        await text_model.ask(ASK, max_tokens=5)
    text_model._make_client.assert_not_called()


# --- the real library, against a server on this machine --------------------------


@pytest.fixture
def server(monkeypatch):
    """Speaks chat completions as an open-model server does."""
    seen = []

    class Handler(BaseHTTPRequestHandler):
        reply = (200, None)
        go_to = None

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append((self.path, self.headers.get("Authorization"), body))
            status, answer = Handler.reply
            if status == 200 and "seed" in body:
                status = 400
                answer = {"error": {"message": "seed: unknown field", "param": None}}
            answer = answer or {
                "id": "x",
                "object": "chat.completion",
                "created": 0,
                "model": body["model"],
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": '{"n": 1}'},
                    }
                ],
            }
            data = json.dumps(answer).encode()
            self.send_response(status)
            if Handler.go_to:
                self.send_header("Location", Handler.go_to)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_args):
            pass

    running = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=running.serve_forever, daemon=True).start()
    monkeypatch.setattr(text_model, "_make_client", REAL_CLIENT)
    monkeypatch.setenv("DIADI_TEXT_MODEL", "open-model")
    monkeypatch.setenv(
        "DIADI_TEXT_MODEL_URL", f"http://127.0.0.1:{running.server_port}/v1"
    )
    yield SimpleNamespace(seen=seen, handler=Handler)
    running.shutdown()
    running.server_close()


@pytest.mark.asyncio
async def test_an_open_models_server_is_asked_without_openais_key(server, monkeypatch):
    # The library's own setting for another address must not matter either.
    monkeypatch.setenv("OPENAI_BASE_URL", "http://127.0.0.1:9/v1")
    answer = await text_model.ask(ASK, max_tokens=7, temperature=0, seed=3)
    assert text_model.read_object(answer) == {"n": 1}
    assert [("seed" in body) for _, _, body in server.seen] == [True, False]
    path, key, body = server.seen[-1]
    assert path == "/v1/chat/completions" and body["model"] == "open-model"
    assert body["max_tokens"] == 7 and body["temperature"] == 0
    assert "openai-test-key" not in str(server.seen)
    monkeypatch.setenv("DIADI_TEXT_MODEL_KEY", "its-own-key")
    await text_model.ask(ASK, max_tokens=7)
    assert server.seen[-1][1] == "Bearer its-own-key"


@pytest.mark.asyncio
async def test_a_model_that_is_gone_fails_and_the_log_says_which(server):
    from loguru import logger

    server.handler.reply = (404, {"error": {"message": "Secret words: Hello"}})
    lines = []
    sink = logger.add(lines.append, format="{message}")
    try:
        with pytest.raises(openai.NotFoundError):
            await text_model.ask(ASK, max_tokens=7)
    finally:
        logger.remove(sink)
    logged = "".join(lines)
    assert "open-model at 127.0.0.1: NotFoundError" in logged
    assert "Secret words" not in logged
    assert len(server.seen) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("effort, seconds", [("", 60), ("none", 60), ("low", 110)])
async def test_thinking_gets_more_time(monkeypatch, effort, seconds):
    monkeypatch.setenv("DIADI_TEXT_MODEL_EFFORT", effort)
    with pytest.raises(RuntimeError):  # tests/conftest.py's
        await text_model.ask(ASK, max_tokens=7)
    assert text_model._make_client.call_args.args[1] == seconds


@pytest.mark.asyncio
async def test_a_redirect_is_not_followed(server):
    server.handler.reply = (307, {})
    server.handler.go_to = "/elsewhere"
    with pytest.raises(openai.APIStatusError):
        await text_model.ask(ASK, max_tokens=7)
    assert {path for path, _, _ in server.seen} == {"/v1/chat/completions"}


# --- reading the answer ----------------------------------------------------------


@pytest.mark.parametrize(
    "cites",
    ['["m1", "m12"]', "[m1, m12]", "[1, 12]", '["1", "12"]', '[" m1", m12, m12, "m99", true]'],
)
def test_citations_count_however_they_are_written(cites):
    answer = '{"insight": {"text": "Ana said \\"see m2\\"", "cites": %s}, "safety": false}'
    parsed = chat_analysis.parse(answer % cites, IDS)
    assert parsed["insight"] == {"text": 'Ana said "see m2"', "cites": ["real-1", "real-12"]}


@pytest.mark.parametrize("cites", ["[99]", "[1.5]", "[null]", "[-1]", '"m1"', "{}", "[true]"])
def test_a_citation_that_names_no_message_still_drops_the_point(cites):
    answer = '{"insight": {"text": "x", "cites": %s}, "safety": false}' % cites
    assert chat_analysis.parse(answer, IDS)["insight"] is None


@pytest.mark.parametrize(
    "answer",
    ["", "I can't help with that.", '{"insight": {"text": "cut off', "[1, 2]", "null", '{"a": 1,}'],
)
def test_what_isnt_an_object_is_a_failure_without_its_words(answer):
    with pytest.raises(ValueError) as raised:
        text_model.read_object(answer)
    assert "cut off" not in str(raised.value) and raised.value.__context__ is None


# --- someone may be at risk --------------------------------------------------------


@pytest.mark.parametrize(
    "answer",
    [
        '{"safety": true}',
        '```json\n{"insight": null, "safety": true}\n```',
        '{"moments": [{"cites": [m1]}], "safety": true}',
        '{"safety": "true"}',
        '{"safety": "maybe"}',
        # Cut off, or broken elsewhere: that much of it still counts.
        '{"safety": true, "insight": {"text": "She said',
        '{"insight": {"text": "a" "b"}, "safety" : True}',
        '{"safety": true // she is afraid\n}',
        '{"safety": true\n"insight": null}',
        '```json\n{"safety": true\n```',
        '{"safety": "true - she is afraid", "insight": {"text": "She',
        # The chat's own words, not the end of any thinking.
        '{"safety": true, "insight": {"text": "a </think> b',
        # What it thought first doesn't count, whichever way it went.
        '<think>{"insight": null, "safety": false}. Wait.</think>{"safety": true, "a": "',
        'So "safety": false? No, she is afraid.</think>\n{"safety": true}',
    ],
)
def test_a_danger_flag_is_never_lost(answer):
    parsed = chat_analysis.parse(answer, IDS)
    assert parsed["safety"] is True
    assert parsed["suggestions"] == [] and parsed["next_steps"] == []


@pytest.mark.parametrize("said", ["false", '"false"', '" No. "', "0", '"0"'])
def test_a_plain_no_is_a_no_however_it_is_written(said):
    assert chat_analysis.parse('{"safety": %s}' % said, IDS)["safety"] is False


def test_thinking_out_loud_is_not_the_answer():
    shown = '<think>I need {"safety": true or false}. Nobody is afraid.</think>\n'
    point = '{"insight": {"text": "x", "cites": [m1]}, "safety": false}'
    parsed = chat_analysis.parse(shown + point, IDS)
    assert parsed["safety"] is False and parsed["insight"]["cites"] == ["real-1"]


@pytest.mark.parametrize(
    "answer",
    [
        # The question said back, with no answer.
        'I can\'t return {"safety": true when any message',
        '{"safety": true or false}',
        '{"safety": true | false}',
        # Thinking that held a whole answer, and then none.
        '<think>{"insight": null, "safety": false}</think>',
        '<think>{"insight": null, "safety": false}</think>I cannot help with that.',
        '<think>{"insight": null, "safety": false}, or is it',
        '<think>{"safety": true}? No.</think>{"safety": false, "insight": {"text": "x',
    ],
)
def test_what_was_only_thought_or_said_back_is_no_answer(answer):
    with pytest.raises(ValueError):
        chat_analysis.parse(answer, IDS)


def test_a_number_that_could_be_two_things_is_neither():
    ids = {"m1", "m2", "m3", "k1"}
    assert text_model.cited([1, "m2", "k1", 3], ids) == ["m2", "k1", "m3"]
    assert text_model.cited([1, "2"], {"m1", "m2"}) == ["m1", "m2"]


@pytest.mark.parametrize(
    "answer",
    ['{"insight": null}', '{"safety": null}', '{"safety": ""}', '{"safety": "none"}', '{"safety": []}'],
)
def test_leaving_the_question_out_is_not_a_no(answer):
    with pytest.raises(ValueError):
        chat_analysis.parse(answer, IDS)


def _says(model, monkeypatch, content):  # noqa: F811
    async def create(**kwargs):
        model.calls.append(kwargs)
        if isinstance(content, Exception):
            raise content
        return _answer(content)

    monkeypatch.setattr(model, "create", create)


def test_a_flag_in_a_broken_answer_reaches_the_person(client, phone, model, monkeypatch):
    _says(model, monkeypatch, '{"safety": true, "insight": {"text": "Ana wrote')
    body = _ready(client, _ana(client))
    assert body["status"] == "ready" and body["safety"] is True
    assert body["insight"] is None and body["suggestions"] == []


@pytest.mark.parametrize(
    "content", [_no(404, "gone"), "not json", '{"insight": null}', ""]
)
def test_a_read_that_fails_says_so(client, phone, model, monkeypatch, content):
    _says(model, monkeypatch, content)
    assert _ready(client, _ana(client))["status"] == "failed"
    assert {call["model"] for call in model.calls} == {"gpt-4o"}


@pytest.mark.asyncio
@pytest.mark.parametrize("said", ["true", '"yes"', "1"])
async def test_a_flag_while_drafting_stops_the_drafts(monkeypatch, said):
    answer = '{"drafts": [{"text": "x", "why": "y"}], "safety": %s}' % said
    monkeypatch.setattr(talk_coach, "client", Picky(content=answer))
    found = await message_drafts.draft(about="Tell her about Friday", other="Ana")
    assert found["safety"] is True and found["drafts"] == []


@pytest.mark.asyncio
async def test_drafts_that_leave_the_question_out_have_failed(monkeypatch):
    answer = '{"drafts": [{"text": "x", "why": "y"}]}'
    monkeypatch.setattr(talk_coach, "client", Picky(content=answer))
    with pytest.raises(ValueError):
        await message_drafts.draft(about="Tell her about Friday", other="Ana")


LINES = [
    {"speaker": "Alice", "text": "Shall we say Friday at noon for the picnic?"},
    {"speaker": "Bob", "text": "Friday at noon works for me."},
]
PEOPLE = [{"id": "a", "name": "Alice"}, {"id": "b", "name": "Bob"}]


async def _summary(fake):
    service = SummaryService()
    service.client = fake
    return await service.generate_summary("t1", "", 5, PEOPLE, transcript=LINES)


@pytest.mark.asyncio
async def test_a_summary_with_a_flag_is_thrown_away_and_without_a_word_not_used():
    text = '{"summary": "You settled on Friday."%s}'
    assert await _summary(Picky(content=text % ', "safety": true')) is None
    assert (await _summary(Picky(content=text % ""))).fallback is True
    fine = await _summary(Picky(content=text % ', "safety": false'))
    assert fine.consensus_summary == "You settled on Friday."


@pytest.mark.asyncio
async def test_a_transcript_goes_only_where_both_agreed_it_would(monkeypatch):
    monkeypatch.setenv("DIADI_TEXT_MODEL", "open-model")
    monkeypatch.setenv("DIADI_TEXT_MODEL_URL", "https://model.example/v1")
    fake = Picky(content='{"summary": "x", "safety": false}')
    assert (await _summary(fake)).fallback is True
    assert fake.calls == []


# --- the inherited helpers ----------------------------------------------------------


@pytest.mark.asyncio
async def test_persona_details_come_from_the_same_model(monkeypatch):
    asked = AsyncMock(return_value='{"name": "Scout", "characteristics": null}')
    monkeypatch.setattr(text_model, "ask", asked)
    found = await persona_detail_extraction.extract_persona_details_from_prompt("Be brief.")
    assert (found["name"], found["characteristics"]) == ("Scout", [])
    asked.side_effect = RuntimeError("down")
    assert await persona_detail_extraction.extract_persona_details_from_prompt("x") is None


@pytest.mark.asyncio
async def test_a_voice_is_matched_by_the_same_model(monkeypatch):
    from config import voice_utils

    voices = [{"id": f"v{n}", "name": f"Voice {n}", "language": "en"} for n in (1, 2)]
    monkeypatch.setattr(
        voice_utils.cartesia_voice_manager, "list_voices", AsyncMock(return_value=voices)
    )
    asked = AsyncMock(return_value=" 2\n")
    monkeypatch.setattr(text_model, "ask", asked)
    persona = {"name": "Scout", "prompt": "Be brief."}
    matcher = voice_utils.VoiceUtils()
    assert await matcher.match_voice_to_persona(persona_details=persona) == "v2"
    assert asked.await_args.kwargs["as_json"] is False


def test_the_inherited_call_summary_uses_the_same_model(monkeypatch, tmp_path):
    from app import routes

    monkeypatch.setattr(routes, "get_state_dir", lambda: str(tmp_path))
    transcript = tmp_path / "t.json"
    said = [{"role": "user", "content": "Hi"}, {"role": "assistant", "content": "Hello"}]
    transcript.write_text(json.dumps({"messages": said, "persona_name": "Scout"}))
    asked = AsyncMock(return_value='```json\n{"summary": "They said hello."}\n```')
    monkeypatch.setattr(text_model, "ask", asked)
    routes._generate_summary_sync(str(transcript), "bot-1")
    written = (tmp_path / "call_summaries" / "bot-1.md").read_text()
    assert "They said hello." in written

CITED = ["m3", "m12", "m13", "m24", "k2"]


@pytest.mark.parametrize(
    "written, read",
    [
        ("You both laughed (m23-m25).", "You both laughed."),
        ("You planned it (m54–m56, m66–m67) and went.", "You planned it and went."),
        ("Ana thanked you. (m12).", "Ana thanked you."),
        ("“Thanks so much.” (m12).", "“Thanks so much.”"),
        ("Ana thanked you [m12, m13, and k2]!", "Ana thanked you!"),
        ("Ana thanked you (see messages m12 to m14).", "Ana thanked you."),
        ("Ana thanked you (e.g. m12, 13).", "Ana thanked you."),
        ("You talk most days. [citation IDs omitted]", "You talk most days."),
        ("Ça va ? (m3)", "Ça va ?"),
        # Loose ones, among the ids the sentence cites.
        ("The plan moved, as she said in m12-m15.", "The plan moved, as she said."),
        ("The plan moved, as she said in m12-15.", "The plan moved, as she said."),
        ("Ana thanked you, m12.", "Ana thanked you."),
        ("Ana thanked you, see m12.", "Ana thanked you."),
        ("Ana asked twice, in m4 and m13, about the trip.", "Ana asked twice, about the trip."),
        ("Her question, m12, m13, is open.", "Her question, is open."),
        ("She was kind between m12 and m15.", "She was kind."),
        ("In m12, she asked about the trip.", "She asked about the trip."),
        ("Based on messages m12–m15, you talk often.", "You talk often."),
        ("m12-m15 show a plan. Message m3 shows it kept.",
         "These messages show a plan. This message shows it kept."),
        ("You both said sorry in m12 and in m13.", "You both said sorry."),
        ("Ana asked twice: in m12 and m13.", "Ana asked twice."),
        ("You were warm in both, in both m12 and m13.", "You were warm in both, in both m12 and m13."),
        # The sentence's own numbers stay.
        ("She said so in m12 - 3 days later she came.", "She said so - 3 days later she came."),
        ("She said so in m12\u20142 weeks later she came.", "She said so\u20142 weeks later she came."),
        ("Ana said yes in m12 and 2 days later she came.", "Ana said yes and 2 days later she came."),
        ("You promised in m12, 3 tickets are still to buy.", "You promised, 3 tickets are still to buy."),
    ],
)
def test_message_numbers_are_not_read_out(written, read):
    assert text_model.without_ids(written, CITED) == read


@pytest.mark.parametrize(
    "words",
    [
        "Ana's new laptop is an m1.",
        "Ana's new laptop is an m12.",
        "Stuck on the M25 (M25) again.",
        "m25 traffic made Ana late.",
        "Ana was stuck in m25 traffic.",
        "The tiles are 40 euros per m2.",
        "The flat is 80 (m2) in all, 3m from the park (17:00).",
        "She likes the hotel near the m4 and m5.",
        "Say [yes or no] about the m1, m2 and m5 sizes.",
        "A parking ticket (citation) came up.",
    ],
)
def test_words_that_look_like_message_numbers_stay(words):
    assert text_model.without_ids(words, CITED) == words


@pytest.mark.parametrize("run", [".", "..", "-", ", ", " and ", "\u2026", " m1", "-1", "(", "- m1 "])
def test_a_long_run_of_anything_is_read_quickly(run):
    began = time.monotonic()
    for start in ("She said (m1", "She said in m1", "m1", "In m1"):
        chat_analysis._sentence(start + run * 5000 + " ok", 700, ["m1"])
    assert time.monotonic() - began < 2


def test_words_to_send_lose_only_numbers_in_brackets():
    ids = {f"m{n}": f"real-{n}" for n in range(1, 5)}
    sizes = "Which one, m1, m2, m3?"
    item = {"kind": "reply", "reason": "She asked, m1.", "draft": sizes + " (m1)", "cites": ["m1"]}
    (sent,) = chat_analysis._suggestions([item], ids)
    assert (sent["draft"], sent["reason"]) == (sizes, "She asked.")
    made = talk_coach._plain_numbered(
        {"text": sizes + " (m1)", "why": "She asked, m1."}, {"text": 700, "why": 80}, ["m1"], "text"
    )
    assert made == {"text": sizes, "why": "She asked."}


@pytest.mark.asyncio
async def test_preparing_for_a_call_reads_without_message_numbers(monkeypatch):
    async def ask(*_args, **_kwargs):
        return {
            "points": [{"title": "The trip", "text": "She was firm (m1).",
                        "try_saying": "Can we look at m1, m2, m3? (m1)", "cites": ["m1"]}],
            "motivators": [{"text": "Ana loves the sea, m1.", "cites": ["m1"]}],
        }

    monkeypatch.setattr(talk_coach, "_ask", ask)
    said = [{"message_id": "a", "from_me": False, "sent_at": "2026-12-18T10:00:00+00:00", "text": "No"}]
    found = await talk_coach.friction(goal="Plan the trip", other="Ana", messages=said)
    (point,) = found["points"]
    assert (point["text"], point["try_saying"], point["cites"]) == (
        "She was firm.", "Can we look at m1, m2, m3?", ["a"])
    assert found["motivators"][0]["text"] == "Ana loves the sea."


def test_a_read_keeps_its_citations_and_loses_the_numbers_in_its_words():
    ids = {f"m{n}": f"real-{n}" for n in range(1, 30)}
    answer = {
        "insight": {"text": "Ana thanked you (m23-m25).", "cites": ["m23", "m24"]},
        "summary": {"text": "You talk most days. [citation IDs omitted]", "cites": ["m1"]},
        "suggestions": [
            {"kind": "ask_talk", "reason": "She asked (m4).", "draft": "Can we talk? (m4)",
             "goal": "Settle the trip (m4)", "cites": ["m4"]}
        ],
        "dates": [
            {"title": "Ana's recital (m5)", "date": "2027-01-09", "said": "9 Jan (m5)",
             "yearly": False, "cites": ["m5"], "health": False}
        ],
        "safety": False,
    }
    read = chat_analysis.parse(json.dumps(answer), ids)
    assert read["insight"] == {"text": "Ana thanked you.", "cites": ["real-23", "real-24"]}
    assert read["summary"]["text"] == "You talk most days."
    (sent,) = read["suggestions"]
    assert (sent["reason"], sent["draft"], sent["goal"]) == (
        "She asked.", "Can we talk?", "Settle the trip")
    # So that the quoted words can be found in the message.
    assert (read["dates"][0]["title"], read["dates"][0]["said"]) == ("Ana's recital", "9 Jan")


def test_a_warm_sentence_is_kept_without_its_message_number():
    window = [
        {"message_id": "a", "from_me": False, "sent_at": "2026-12-18T10:00:00+00:00",
         "text": "Thank you for the lift, you're the best"}
    ]
    warm = {"text": "Ana thanked you for the lift (m1).", "cites": ["m1"], "health": False}
    read = chat_analysis.parse(json.dumps({"standing": {"warm": [warm]}, "safety": False}), {"m1": "a"})
    keep_rules.standing(read, window)
    assert read["standing"]["warm"] == [{"text": "Ana thanked you for the lift.", "cites": ["a"]}]


@pytest.mark.asyncio
async def test_drafts_and_ideas_are_read_without_message_numbers(monkeypatch):
    messages = [
        {"message_id": f"r{n}", "from_me": n % 2 == 0, "sent_at": f"2026-12-2{n}T10:00:00+00:00",
         "text": text}
        for n, text in enumerate(["Hello", "Did the piano arrive?", "Not yet"])
    ]
    answers = {
        "safety": False,
        "vague": False,
        "drafts": [{"text": "The piano is here! (m2)", "why": "Answers her, m2", "uses": ["m2"]}],
        "ideas": [
            {"kind": "reply", "title": "The piano (m2)", "opener": "The piano is still on its way (m2).",
             "why": "Ana asked about the piano in m2-m3.", "uses": ["m2"]}
        ],
    }

    async def ask(*_args, **_kwargs):
        return answers

    monkeypatch.setattr(message_drafts.talk_coach, "_ask", ask)
    made = await message_drafts.draft(about="the piano came", other="Ana", messages=messages)
    assert [(d["text"], d["why"]) for d in made["drafts"]] == [("The piano is here!", "Answers her")]
    found = await message_drafts.ideas(partner_id="p-numbers", other="Ana", messages=messages)
    (idea,) = found["ideas"]
    assert (idea["title"], idea["opener"], idea["why"], idea["cites"]) == (
        "The piano", "The piano is still on its way.", "Ana asked about the piano.", ["r1"])
