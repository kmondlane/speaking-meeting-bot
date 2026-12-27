"""The one text model behind everything Diadi reads and writes outside a live
call: reading a chat, suggested messages, getting ready for a call, rehearsal
and the call summary, plus the inherited persona, voice and sales-call helpers.

Which model, and where it runs, is a setting (docs/diadi-text-model.md):

- DIADI_TEXT_MODEL: its name. DIADI_ANALYSIS_MODEL, the older name, still works.
- DIADI_TEXT_MODEL_URL: the address of a server that speaks OpenAI's chat
  completions, such as vLLM or Ollama. Unset, it is OpenAI's own.
- DIADI_TEXT_MODEL_KEY: the key for that server. OPENAI_API_KEY is only ever
  sent to OpenAI.
- DIADI_TEXT_MODEL_EFFORT: how hard a model that thinks first should think.

There is no second choice. When the model can't answer, the call fails and
whoever asked says so: nothing is ever sent to another model or company
instead. The live call's own model is set elsewhere (utils/llm_config.py).
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Optional
from urllib.parse import urlsplit

from loguru import logger

DEFAULT_MODEL = "gpt-4o"
OPENAI_URL = "https://api.openai.com/v1"
TIMEOUT_SECS = 60.0
# A model that thinks first spends the same allowance on thinking. OpenAI
# advises keeping at least this much for it.
THINKING_ROOM = 25_000
# And it takes longer. The web app gives up on a request after two minutes.
THINKING_SECS = 50.0

# Shut off by OpenAI on this day (developers.openai.com/api/docs/deprecations).
ENDS = "14 January 2027"
ENDING_MODELS = frozenset(
    {
        "gpt-4o",
        "gpt-4o-2024-08-06",
        "gpt-4o-2024-11-20",
        "gpt-4o-mini",
        "gpt-4o-mini-2024-07-18",
    }
)


class TextModelError(RuntimeError):
    """The model can't be asked, or gave nothing. Never holds what was sent."""


@dataclass(frozen=True)
class Settings:
    model: str
    url: str
    key: str
    effort: str

    @property
    def openai(self) -> bool:
        """Whether this is OpenAI itself, a regional address included."""
        host = _host(self.url)
        return host == "api.openai.com" or host.endswith(".api.openai.com")

    @property
    def thinks(self) -> bool:
        """Whether it was asked to think before it answers."""
        return self.effort not in ("", "none")


def _env(name: str) -> str:
    return os.getenv(name, "").strip()


def _host(url: str) -> str:
    try:
        return (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""


def _named_model() -> str:
    return _env("DIADI_TEXT_MODEL") or _env("DIADI_ANALYSIS_MODEL")


def settings() -> Settings:
    """As the environment has it now."""
    own = _env("DIADI_TEXT_MODEL_URL")
    found = Settings(
        model=_named_model() or DEFAULT_MODEL,
        url=(own or OPENAI_URL).rstrip("/"),
        # The key belongs to the address: without one it isn't used.
        key=_env("DIADI_TEXT_MODEL_KEY") if own else "",
        effort=_env("DIADI_TEXT_MODEL_EFFORT").lower(),
    )
    if found.openai and not found.key:
        return Settings(found.model, found.url, _env("OPENAI_API_KEY"), found.effort)
    return found


def _private(host: str) -> bool:
    try:
        return ipaddress.ip_address(host).is_private
    except ValueError:
        # localhost, a container's name, or a name only a private network knows.
        return "." not in host or host.endswith(".internal")


def problem() -> Optional[str]:
    """Why the model can't be asked at all, or None."""
    now = settings()
    try:
        parts = urlsplit(now.url)
        host, scheme, login = parts.hostname, parts.scheme, parts.username
    except ValueError:
        host = scheme = login = None
    if not host or scheme not in ("http", "https") or login is not None:
        return "DIADI_TEXT_MODEL_URL is not a web address without a login in it"
    if scheme == "http" and not _private(host.lower()):
        return "DIADI_TEXT_MODEL_URL must start with https:// outside a private network"
    if now.openai:
        return None if now.key else "OPENAI_API_KEY is not set"
    if not _named_model():
        return "DIADI_TEXT_MODEL_URL is set, but DIADI_TEXT_MODEL doesn't name its model"
    return None


def available() -> bool:
    """Whether there is a model to ask. Not whether it is up."""
    return problem() is None


def is_openai() -> bool:
    return settings().openai


def ending() -> Optional[str]:
    """A warning when the model in use is about to be shut off, or was."""
    now = settings()
    if not now.openai or now.model not in ENDING_MODELS:
        return None
    return (
        f"the text model is {now.model}, which OpenAI shuts off on {ENDS}: chat "
        "reading, suggested messages, call preparation, rehearsal and call "
        "summaries stop then. Set DIADI_TEXT_MODEL"
    )


# ---------------------------------------------------------------------------
# Asking
# ---------------------------------------------------------------------------

# What a server has said it doesn't take, so it isn't offered again.
_refused: dict[tuple[str, str], set[str]] = {}
_LIMITS = ("max_completion_tokens", "max_tokens")
# Left out when refused: the answer can differ, but it is still an answer.
_OPTIONAL = ("temperature", "seed", "response_format")
_NOT_TAKEN = re.compile(
    r"unsupported|not support|n't support|unrecognized|unknown|not permitted|"
    r"not allowed|deprecated|extra inputs",
    re.IGNORECASE,
)


def _body(
    now: Settings,
    messages: Sequence[Mapping[str, str]],
    max_tokens: int,
    temperature: Optional[float],
    seed: Optional[int],
    as_json: bool,
) -> dict[str, Any]:
    refused = _refused.get((now.url, now.model), set())
    # OpenAI's newer models take only the first name, and other servers may
    # know only the second.
    limit, other = _LIMITS if now.openai else _LIMITS[::-1]
    if limit in refused:
        limit = other
    asked: dict[str, Any] = {
        "temperature": temperature,
        "seed": seed,
        "response_format": {"type": "json_object"} if as_json else None,
        "reasoning_effort": now.effort or None,
    }
    return {
        "model": now.model,
        "messages": list(messages),
        limit: max_tokens + (THINKING_ROOM if now.thinks else 0),
        **{k: v for k, v in asked.items() if v is not None and k not in refused},
    }


def _refusal(exc: Exception, sent: Mapping[str, Any]) -> Optional[str]:
    """Which setting of ours the server says it doesn't take, if that is why
    it said no. A value out of range, or a chat too long, is not that."""
    if getattr(exc, "status_code", None) not in (400, 422):
        return None
    # OpenAI names it; a nested one reads "response_format.type".
    named = str(getattr(exc, "param", None) or "").split(".")[0]
    if named == "reasoning_effort" and named in sent:
        return named
    code, said = str(getattr(exc, "code", None) or ""), str(exc)
    if not (code.startswith("unsupported") or _NOT_TAKEN.search(said)):
        return None
    ours = [n for n in (*_LIMITS, *_OPTIONAL, "reasoning_effort") if n in sent]
    if named:
        return named if named in ours else None
    found = [name for name in ours if re.search(rf"\b{name}\b", said)]
    return found[0] if found else None


def _make_client(now: Settings, timeout: float) -> Any:
    """The only place that makes one. A server that takes no key still gets a
    word, because the library asks for one, and never OpenAI's key. A redirect
    is not followed: it could take a chat to an address nobody chose."""
    import openai

    return openai.AsyncOpenAI(
        api_key=now.key or "no-key",
        base_url=now.url,
        timeout=timeout,
        http_client=openai.DefaultAsyncHttpxClient(
            follow_redirects=False, timeout=timeout
        ),
    )


async def ask(
    messages: Sequence[Mapping[str, str]],
    *,
    max_tokens: int,
    temperature: Optional[float] = None,
    seed: Optional[int] = None,
    as_json: bool = True,
    timeout: float = TIMEOUT_SECS,
    client: Any = None,
) -> str:
    """The model's answer, as text.

    `client` is a stand-in for tests and the walk-through. A setting that the
    server says it doesn't take is left out, or sent by its other name, and the
    same model is asked again. Anything else that goes wrong is raised.
    """
    now = settings()
    if client is None:
        wrong = problem()
        if wrong:
            raise TextModelError(wrong)
        if now.thinks:
            timeout += THINKING_SECS
        async with _make_client(now, timeout) as made:
            return await _answer(
                made, now, messages, max_tokens, temperature, seed, as_json
            )
    return await _answer(client, now, messages, max_tokens, temperature, seed, as_json)


async def _answer(client: Any, now: Settings, messages: Any, *wanted: Any) -> str:
    where = f"{now.model} at {_host(now.url)}"
    refused = _refused.setdefault((now.url, now.model), set())
    # Kept apart from `refused`, which calls running beside this one also fill.
    tried: set[str] = set()
    while True:
        body = _body(now, messages, *wanted)
        try:
            response = await client.chat.completions.create(**body)
            break
        except Exception as exc:
            name = _refusal(exc, body)
            if name == "reasoning_effort":
                # Asked for by whoever set it, so not left out behind their back.
                logger.error(
                    f"[TEXT MODEL] {where} doesn't take this DIADI_TEXT_MODEL_EFFORT"
                )
                raise
            if name is None or name in tried:
                # The kind of error only: its message can hold what was sent.
                logger.error(f"[TEXT MODEL] {where}: {type(exc).__name__}")
                raise
            tried.add(name)
            refused.add(name)
            logger.warning(f"[TEXT MODEL] {where} doesn't take {name}")

    choice = response.choices[0]
    text = choice.message.content or ""
    if getattr(choice, "finish_reason", None) == "length":
        logger.error(
            f"[TEXT MODEL] {where}: the answer was cut short. For a model that "
            "thinks first, set DIADI_TEXT_MODEL_EFFORT"
        )
    if not text.strip():
        logger.error(f"[TEXT MODEL] {where}: an empty answer")
        raise TextModelError("an empty answer")
    return text


# ---------------------------------------------------------------------------
# Reading the answer
# ---------------------------------------------------------------------------

_STRING_OR_ID = re.compile(r'"(?:\\.|[^"\\])*"|\b[mk]\d+\b', re.DOTALL)
# Not the words of the question said back ('"safety": true or false').
_SAID_AT_RISK = re.compile(
    r'"safety"\s*:\s*(?:true\b|"(?:true|yes)\b(?![^"]*\bfalse\b)[^"]*")'
    r"(?!\s*(?:[a-z|]|/(?!/)))",
    re.IGNORECASE,
)


def read_object(text: str) -> dict[str, Any]:
    """The JSON object in an answer. Ids written without quotes (m12) are
    given them. Thinking shown before the answer is never read as the answer.
    An answer that can't be read raises ValueError, unless it says that someone
    may be at risk: then that is all it says."""
    text = (text or "").strip()
    # In what starts as the answer, "</think>" can only be a chat's own words.
    if not text.startswith(("{", "```")):
        before, over, after = text.partition("</think>")
        if over:
            text = after
        elif before.startswith("<think>"):
            text = ""
    match = re.search(r"\{.*\}", text, re.DOTALL)
    found = match.group(0) if match else text
    for written in (found, _STRING_OR_ID.sub(_quoted, found)):
        try:
            data = json.loads(written)
        except ValueError:
            continue
        if isinstance(data, dict):
            return data
    if _SAID_AT_RISK.search(text):
        return {"safety": True}
    # From nothing: a parser's own error holds the text it couldn't read.
    raise ValueError("not a JSON object")


# A message's number, alone, in a list or as a range: m12, "m12, k3", m12-m15.
_ID = r"[mk]\d+\b"
_JOINS = r"(?:\s*(?:[-,;&+/\u2010-\u2015\u2026]|\.{2,}(?!\.)|\b(?:and|to|through|y|e|et|und|en)\b))+\s*"
_IDS_IN_BRACKETS = rf"{_ID}(?:{_JOINS}[mk]?\d+\b)*"
# Outside brackets a bare number is an id only as the end of a range: in
# "m12 and 2 days later" or "m12 - 2 days later" the 2 is the sentence's own.
_IDS = rf"{_ID}(?:{_JOINS}{_ID}|[-\u2010-\u2013]\d+\b)*"
_IN_BRACKETS = (
    # "80 (m2)" is a size.
    r"\s*(?!(?:(?<=\d)|(?<=\d\s))\(m[23]\))[(\[]\s*(?:"
    r"(?i:(?:(?:as in|see|from|in|cf\.?|e\.g\.?,?|refs?\.?|cited)\s*:?\s+)?"
    r"(?:(?:messages?|msgs?\.?|ids?|cites?|citations?|sources?)\s*:?\s*)?)"
    rf"{_IDS_IN_BRACKETS}"
    # "[citation IDs omitted]"
    r"|(?i:(?:citations?|cites|message ids?|ids)(?:\s+ids?)?\s*:?\s+(?:omitted|removed|redacted|withheld))"
    r")\s*[)\]]"
)
_BRACKETS = re.compile(_IN_BRACKETS)
# "Thanks. (m12)." keeps one full stop.
_AFTER_A_STOP = re.compile(rf"([.!?\u2026][\"'\u201d\u2019\u00bb]?){_IN_BRACKETS}\.")
_LEAD = r"(?:in|see|from|between)(?:\s+messages?)?"
# "In m12, Ana asked", where what follows starts the sentence instead.
_AT_THE_START = re.compile(
    rf"(?P<before>^|[.!?]\s+)(?:In|From|Between|Based on|According to)(?:\s+messages?)?"
    rf"\s+(?P<ids>{_IDS}),\s*(?P<next>\w)"
)
# "m12-m15 show", where the sentence needs a word in their place.
_AS_A_WORD = re.compile(
    rf"(?P<before>^|[.!?]\s+)(?:Messages?\s+)?(?P<ids>{_IDS})(?=\s+[a-z])"
)
# Loose ones that carry no part of the sentence: "in m12", ", m12", or a list
# or range where the sentence ends or pauses.
_LOOSE = re.compile(
    rf"[,:;]?(?:\s+both)?\s+{_LEAD}\s+(?P<led>{_IDS}(?:{_JOINS}{_LEAD}\s+{_IDS})*)"
    rf"|\s*[,;:\u2013\u2014-]\s*(?P<after>{_IDS})(?=\s*(?:[.,!?;:]|$))"
    rf"|\s+(?P<list>{_IDS})(?=\s*(?:[.,;:!?]|$))"
)
# What is left when a number did carry a part of the sentence.
_LEFT_HANGING = re.compile(
    r"(?:\b(?:and|or|both|as|of|to|with|near|the|a|an|at|on|is|are|by|for)|[,;:])\s*(?:[.,;:!?]|$)",
    re.IGNORECASE,
)


def without_ids(text: str, cites: Collection[str] = ()) -> str:
    """A sentence without the message numbers a model wrote into it, which mean
    nothing to a reader: "You both laughed (m23-m25)." The messages it rests
    on are in its list of ids, not here.

    Numbers in brackets always go. Loose ones go only when they are, or take
    in, one of the ids the sentence cites (`cites`): "m25 traffic" and "the m1,
    m2 and m3" are words. So for words the reader may send, give no `cites`."""
    numbers = [(c[0], int(c[1:])) for c in cites]

    def ours(run: str) -> bool:
        found = [int(n) for n in re.findall(r"\d+", run)]
        return any(kind in run and min(found) <= n <= max(found) for kind, n in numbers)

    def gone(found: re.Match[str]) -> str:
        after = found.string[found.end() : found.end() + 1]
        return " " if after.isalnum() else ""

    def loose(found: re.Match[str]) -> str:
        run = found["led"] or found["after"] or found["list"]
        # One alone with nothing before it may be a word: "her laptop is an m1".
        if not ours(run) or (found["list"] and not re.search(r"\d\D+\d", run)):
            return found.group(0)
        return gone(found)

    def start(found: re.Match[str]) -> str:
        if not ours(found["ids"]):
            return found.group(0)
        return found["before"] + found["next"].upper()

    def word(found: re.Match[str]) -> str:
        if not ours(found["ids"]):
            return found.group(0)
        many = re.search(r"\d\D+\d", found["ids"])
        return found["before"] + ("These messages" if many else "This message")

    text = _AFTER_A_STOP.sub(r"\1", text)
    text = _BRACKETS.sub(gone, text)
    if numbers:
        text = _AT_THE_START.sub(start, text)
        text = _AS_A_WORD.sub(word, text)
        shorter = _LOOSE.sub(loose, text)
        if len(_LEFT_HANGING.findall(shorter)) <= len(_LEFT_HANGING.findall(text)):
            text = shorter
    return text.strip()


def _quoted(found: re.Match[str]) -> str:
    word = found.group(0)
    return word if word.startswith('"') else f'"{word}"'


def at_risk(data: Mapping[str, Any]) -> bool:
    """Whether an answer says someone may be at risk: anything but a plain no.
    Raises ValueError when it leaves the question open, which is not a no."""
    said = data.get("safety")
    if isinstance(said, str):
        word = said.strip(" .!\n").lower()
        said = word not in ("false", "no", "0")
        if word in ("", "none", "null"):
            said = None
    if said is None or said == [] or said == {}:
        raise ValueError("no word on whether someone may be at risk")
    return said is not False and said != 0


def cited(value: Any, ids: Collection[str]) -> list[str]:
    """The ids an answer cites that are real, once each. A message's bare
    number (12 or "12") is its id (m12), unless it could as well be one of the
    things to keep in mind (k12)."""
    out = []
    for item in value if isinstance(value, list) else []:
        if isinstance(item, bool) or not isinstance(item, (str, int)):
            continue
        name = str(item).strip()
        if name.isdecimal() and f"k{name}" not in ids:
            name = f"m{name}"
        if name in ids and name not in out:
            out.append(name)
    return out
