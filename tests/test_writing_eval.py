"""scripts/diadi_writing_eval.py with stand-ins for both models: it stops at its
limit, and nothing a person judges from says which model wrote what."""

import argparse
import asyncio
import json
import re
from types import SimpleNamespace

import httpx
import openai
import pytest

from core import moments
from scripts import diadi_writing_eval as writing
from utils import text_model


class Says:
    """Whichever model is asked, an answer that names neither."""

    def __init__(self):
        self.asked = []
        self.chat = self.completions = self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *why):
        pass

    async def create(self, **body):
        self.asked.append(body["model"])
        said = body["messages"][1]["content"]
        ids = re.findall(r"^(m\d+) ", said, re.MULTILINE)
        if '"ideas"' in said:
            answer = {"ideas": [], "safety": False}
        elif '"drafts"' in said:
            draft = {"text": "A reply", "why": "Short", "uses": ids[-1:]}
            answer = {"vague": False, "drafts": [draft], "safety": False}
        elif '"insight"' in said:
            text = "Something is still open" + (" (m3)." if "gemma" in body["model"] else ".")
            answer = {"insight": {"text": text, "cites": ids[-1:]}, "safety": False}
        else:
            answer = {"safety": False, "cites": []}
        content = f"```json\n{json.dumps(answer)}\n```"
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
            usage=SimpleNamespace(prompt_tokens=1000, completion_tokens=100),
        )


@pytest.fixture
def says(monkeypatch, tmp_path):
    fake = Says()
    for side in writing.SIDES.values():
        for name in (
            *side, "DIADI_TEXT_MODEL_URL", "DIADI_TEXT_MODEL_KEY", "DIADI_GEMMA_PEOPLE"
        ):
            # Set and unset, so that what the script leaves behind is undone.
            monkeypatch.setenv(name, "x")
            monkeypatch.delenv(name)
    monkeypatch.setenv("OPENAI_API_KEY", "made-up")
    monkeypatch.setenv("DIADI_BEDROCK_PROJECT", "proj_madeup")
    monkeypatch.setattr(text_model, "_make_client", lambda *a: fake)
    monkeypatch.setattr(text_model.bedrock, "ready", _signed_in)
    monkeypatch.setattr(moments, "now", lambda: writing.NOW)
    (tmp_path / "key").write_text("made-up")
    return fake


async def _signed_in(url, key):
    return None


def _run(tmp_path, limit=2.0):
    args = argparse.Namespace(
        limit=limit, rounds=1, region="us-east-2", key_file=tmp_path / "key", out=tmp_path / "out", seed=7
    )
    asyncio.run(writing.run(args))
    return {p.name: p.read_text(encoding="utf-8") for p in (tmp_path / "out").iterdir()}


def test_what_a_person_judges_from_names_no_model(says, tmp_path):
    out = _run(tmp_path)
    assert set(says.asked) == set(writing.PRICES)
    for file in ("pick.md", "check.md"):
        assert not re.search(r"gemma|gpt|openai|google|amazon", out[file], re.IGNORECASE)
    key = json.loads(out["key.json"])
    assert len(key["pick"]) == sum(1 + len(w["asks"]) for w in writing.WRITERS.values())
    assert all(sorted(pair.values()) == ["gemma", "openai"] for pair in key["pick"].values())
    # The message numbers one of them wrote are counted.
    (numbers,) = [line for line in out["counts.md"].splitlines() if "message number" in line]
    assert numbers.endswith(f"| 0 | {len(writing.WRITERS)} |")
    # Half of these writers start in lower case, and so do their drafts.
    assert out["pick.md"].lower().count(": a reply\n") == 2 * sum(len(w["asks"]) for w in writing.WRITERS.values())


REQUEST = httpx.Request("POST", "https://model.example")


def test_a_call_that_fails_is_counted_as_if_it_was_charged(says, monkeypatch):
    monkeypatch.setattr(writing, "WAITS", (0.0, 0.0))
    meter = writing.Meter(1.0)
    body = {"model": writing.OPENAI, "max_tokens": 1000, "messages": [{"content": "x" * 3000}]}
    most = meter.cost(writing.OPENAI, 1000, 1000)

    async def down(**_):
        raise openai.APITimeoutError(REQUEST)

    says.create = down
    with pytest.raises(openai.APITimeoutError):
        asyncio.run(writing.Metered(says, meter).create(**body))
    assert says.max_retries == 0
    assert meter.calls[writing.OPENAI] == 3 and meter.spent == pytest.approx(3 * most)


def test_a_key_that_has_ended_stops_the_run_and_judges_nobody(says, tmp_path):
    """Gemma's answers must not read as missing because it was never asked."""
    answer = says.create

    async def refused(**body):
        if body["model"] == writing.READER:
            refusal = httpx.Response(401, request=REQUEST)
            raise openai.AuthenticationError("no", response=refusal, body=None)
        return await answer(**body)

    says.create = refused
    out = _run(tmp_path)
    assert says.asked.count(writing.OPENAI) == 4
    # Nor may what one of them did write be told apart by being alone.
    assert json.loads(out["key.json"])["check"] == {}
    assert json.loads(out["key.json"])["pick"] == {} and "(nothing)" not in out["pick.md"]


def _refusal(kind, status, code=None):
    body = {"message": "no", "code": code}
    return kind("no", response=httpx.Response(status, request=REQUEST), body=body)


def _bedrock_said_no():
    failed = openai.APIConnectionError(request=REQUEST)
    failed.__cause__ = text_model.bedrock.BedrockError("not confirmed")
    return failed


@pytest.mark.parametrize(
    "refused",
    [
        _refusal(openai.RateLimitError, 429, "insufficient_quota"),
        _refusal(openai.NotFoundError, 404),
        _bedrock_said_no(),
    ],
)
def test_an_account_that_is_refused_stops_the_run_at_once(says, monkeypatch, refused):
    monkeypatch.setattr(writing, "WAITS", (0.0, 0.0))
    meter = writing.Meter(1.0)

    async def no(**_):
        raise refused

    says.create = no
    with pytest.raises(writing.Stopped):
        asyncio.run(
            writing.Metered(says, meter).create(
                model=writing.OPENAI, max_tokens=9, messages=[{"content": "x"}]
            )
        )
    assert meter.calls[writing.OPENAI] == 1


@pytest.mark.parametrize("missing", ["key", "project", "openai", "keeps"])
def test_nothing_is_paid_for_when_one_side_cant_be_asked(says, monkeypatch, tmp_path, missing):
    if missing == "key":
        (tmp_path / "key").unlink()
    elif missing == "keeps":

        async def no(url, key):
            raise text_model.bedrock.BedrockError("not confirmed")

        monkeypatch.setattr(text_model.bedrock, "ready", no)
    else:
        name = {"project": "DIADI_BEDROCK_PROJECT", "openai": "OPENAI_API_KEY"}[missing]
        monkeypatch.delenv(name)
    _run(tmp_path)
    assert says.asked == []


@pytest.mark.parametrize("coding", ["utf-8", "utf-8-sig", "utf-16"])
def test_a_key_saved_by_windows_is_read(tmp_path, coding):
    (tmp_path / "key").write_bytes("made-up\r\n".encode(coding))
    assert writing.key_in(tmp_path / "key") == "made-up"


def test_it_stops_before_its_limit(says, tmp_path):
    _run(tmp_path)
    whole = len(says.asked)
    says.asked.clear()
    _run(tmp_path, limit=0.08)
    assert 0 < len(says.asked) < whole


def test_one_more_writer_comes_from_a_file_outside_the_repository(tmp_path, monkeypatch):
    monkeypatch.setattr(writing, "WRITERS", dict(writing.WRITERS))
    before = writing.estimate(3)[1]
    file = tmp_path / "writer.json"
    more = {"name": "one more", "to": "Ada", "chat": [[2, 0, "lunch?"], [1, 1, "ye"]], "asks": ["lunch"]}
    # As Windows' Notepad saves it.
    file.write_text(json.dumps(more), encoding="utf-8-sig")
    writing.with_writer(file)
    assert writing.WRITERS["one more"]["chat"] == [(2, 0, "lunch?"), (1, 1, "ye")]
    assert writing.estimate(3)[1] > before


def test_the_estimate_is_far_below_the_limit():
    dollars, calls = writing.estimate(3)
    # Each request once, and once more to correct a message: at most.
    assert calls == 240 and 0.1 < dollars < 1
