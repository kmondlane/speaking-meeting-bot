"""scripts/diadi_writing_eval.py with stand-ins for both models: it stops at its
limit, and nothing a person judges from says which model wrote what."""

import argparse
import asyncio
import json
import re
from types import SimpleNamespace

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
        for name in (*side, "DIADI_TEXT_MODEL_URL", "DIADI_TEXT_MODEL_KEY"):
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
    assert out["pick.md"].count(": A reply\n") == 2 * sum(len(w["asks"]) for w in writing.WRITERS.values())


def test_it_stops_before_its_limit(says, tmp_path):
    _run(tmp_path)
    whole = len(says.asked)
    says.asked.clear()
    _run(tmp_path, limit=0.08)
    assert 0 < len(says.asked) < whole


def test_the_estimate_is_far_below_the_limit():
    dollars, calls = writing.estimate(3)
    assert calls == 108 and 0.1 < dollars < 1
