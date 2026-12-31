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
- DIADI_SAFETY_MODEL: a second model at that address, asked one thing beside each
  read of a chat (core/chat_analysis.py), each request for messages to send
  (core/talk_coach.py) and each call summary (app/services/summary_service.py):
  whether someone may be at risk.

At Amazon Bedrock (utils/bedrock.py) nothing is sent until Diadi has signed in
and Amazon has said that it keeps nothing. And only what is about someone in
DIADI_GEMMA_PEOPLE goes there: whoever asks says whose chat it is with about(),
and everything else, or anything that doesn't say, stays with DEFAULT_MODEL at
OpenAI as if none of these were set.

There is no second choice. When the model can't answer, the call fails and
whoever asked says so: nothing is ever sent to another model or company
instead. The live call's own model is set elsewhere (utils/llm_config.py).
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
from collections.abc import Collection, Iterator, Mapping, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, replace
from typing import Any, Optional
from urllib.parse import urlsplit

from loguru import logger

from utils import bedrock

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


class NotAsked(TextModelError):
    """The model can't be asked as things are set, and nothing was sent."""


@dataclass(frozen=True)
class Settings:
    model: str
    url: str
    key: str
    effort: str

    @property
    def openai(self) -> bool:
        """Whether this is OpenAI itself, a regional address included."""
        return _openais(self.url)

    @property
    def amazon(self) -> bool:
        return bedrock.is_amazon(self.url)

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


def _openais(url: str) -> bool:
    host = _host(url)
    return host == "api.openai.com" or host.endswith(".api.openai.com")


def _named_model() -> str:
    return _env("DIADI_TEXT_MODEL") or _env("DIADI_ANALYSIS_MODEL")


# ---------------------------------------------------------------------------
# Whose chats may go to Amazon
# ---------------------------------------------------------------------------

EVERYONE = "everyone"
# A secret can't be empty: this says that nobody is chosen.
NOBODY = "nobody"
# A partner's id as Diadi makes it (app/diadi_routes.py). Anything else in the
# list, such as a name, is nobody.
_PERSON = re.compile(r"p_[0-9a-f]{16}")

# Whose chat the request being made is about. A task started meanwhile begins
# with it too, so whatever reads a chat says whose for itself.
_about: ContextVar[Optional[str]] = ContextVar("diadi_text_model_about", default=None)


@contextmanager
def about(partner_id: Optional[str]) -> Iterator[None]:
    """Whatever is asked in here is about this one person, and holds nothing
    from anyone else's chat. None: about nobody in particular."""
    before = _about.set(partner_id)
    try:
        yield
    finally:
        _about.reset(before)


def _listed() -> list[str]:
    return [part for part in re.split(r"[\s,;]+", _env("DIADI_GEMMA_PEOPLE")) if part]


def chosen() -> frozenset[str]:
    """The people whose chats may go to Amazon, by partner id. Empty when none
    are named, and when it is everyone."""
    return frozenset(part for part in _listed() if _PERSON.fullmatch(part))


def everyone() -> bool:
    """Whether Amazon's model is for all chats and calls. The word has to stand
    alone: beside a list of people it isn't believed."""
    return [part.lower() for part in _listed()] == [EVERYONE]


def amazon_set() -> bool:
    """Whether the text model's address is Amazon's, whoever it is for. An
    address nobody knows counts as well while there is a Bedrock project or a
    list of people: then it is Amazon's written wrong, and not one more place
    for everyone's chats to go. _problem() keeps the chosen ones from it."""
    url = _env("DIADI_TEXT_MODEL_URL")
    if not url or bedrock.is_amazon(url):
        return bool(url)
    return bool(bedrock.project() or _listed()) and not _openais(url)


def trying(partner_id: Optional[str]) -> bool:
    """Whether this one person was chosen by name to have Amazon's model."""
    return amazon_set() and partner_id is not None and partner_id in chosen()


def at_amazon(partner_id: Optional[str]) -> bool:
    """Whether what is asked about this person goes to Amazon."""
    return amazon_set() and (everyone() or trying(partner_id))


def _kept_from_amazon() -> bool:
    """Whether the request being made has to stay with the usual model."""
    return amazon_set() and not at_amazon(_about.get())


def settings() -> Settings:
    """As the environment has it now, for whom the request is about."""
    if _kept_from_amazon():
        return Settings(DEFAULT_MODEL, OPENAI_URL, _env("OPENAI_API_KEY"), "")
    return _as_set()


def _as_set() -> Settings:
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


def safety_settings() -> Optional[Settings]:
    """The model asked only whether someone may be at risk, or None when the
    read's own answer is all there is. It runs where the text model does, so
    without DIADI_TEXT_MODEL_URL its name isn't used."""
    named = _env("DIADI_SAFETY_MODEL")
    if not named or not _env("DIADI_TEXT_MODEL_URL") or _kept_from_amazon():
        return None
    return replace(settings(), model=named)


def _private(host: str) -> bool:
    try:
        return ipaddress.ip_address(host).is_private
    except ValueError:
        # localhost, a container's name, or a name only a private network knows.
        return "." not in host or host.endswith(".internal")


def problem() -> Optional[str]:
    """Why the model can't be asked at all, or None."""
    return _problem(settings())


def amazon_problem() -> Optional[str]:
    """Why Amazon can't be asked as things are set, or None, also when it isn't
    in use. For the start, where nobody's chat is being asked about."""
    return _problem(_as_set()) if amazon_set() else None


def _problem(now: Settings) -> Optional[str]:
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
    if not now.amazon and amazon_set():
        return (
            "DIADI_TEXT_MODEL_URL isn't an address of Amazon's, and "
            "DIADI_BEDROCK_PROJECT or DIADI_GEMMA_PEOPLE is set"
        )
    if now.amazon:
        # The model tested there misses most danger that is only hinted at
        # when it is asked along with everything else.
        if not _env("DIADI_SAFETY_MODEL"):
            return "DIADI_SAFETY_MODEL has to be named with a text model at Amazon"
        return bedrock.problem(now.url, now.key)
    return None


def available() -> bool:
    """Whether there is a model to ask. Not whether it is up."""
    return problem() is None


def is_openai() -> bool:
    return settings().openai


def company() -> Optional[str]:
    """The company that gets what is sent, or None for a server of one's own."""
    now = settings()
    return "OpenAI" if now.openai else "Amazon" if now.amazon else None


async def check_at_start() -> None:
    """At Amazon, whether Diadi can sign in and the project keeps nothing, for
    the log. No model is asked and nothing of anyone's is sent."""
    now = _as_set()
    if not now.amazon or amazon_problem():
        return
    # Checked with nobody chosen too: the way in can be tried before anyone's
    # chat may take it.
    whose = "everyone" if everyone() else f"{len(chosen())} chosen"
    if not everyone() and len(chosen()) < len(set(_listed()) - {NOBODY}):
        # How many only: what was written there may be a name.
        logger.warning("[TEXT MODEL] DIADI_GEMMA_PEOPLE holds something that is no one's id")
    try:
        await bedrock.ready(now.url, now.key)
        logger.info(
            f"[TEXT MODEL] Amazon: signed in, and the project keeps nothing. For: {whose}"
        )
    except bedrock.BedrockError as exc:
        logger.error(f"[TEXT MODEL] Amazon: nothing will be sent: {exc}")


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
# With Bedrock's JSON mode on, about half of this model's answers came back as
# broken scraps, and none of 270 without it (29 December 2026). Gemma 4 26B gave
# whole answers with it, and its question on risk was tested that way.
_NO_JSON_MODE = "gemma-4-31b"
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
    as_json = as_json and not (now.amazon and _NO_JSON_MODE in now.model)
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


def _make_client(now: Settings, timeout: float, auth: Any = None) -> Any:
    """The only place that makes one. A server that takes no key still gets a
    word, because the library asks for one, and never OpenAI's key. A redirect
    is not followed: it could take a chat to an address nobody chose. `auth`
    signs what goes to Amazon, in the project that keeps nothing."""
    import openai

    more: dict[str, Any] = {}
    if auth is not None:
        more["auth"] = auth
        if bedrock.transport is not None:
            more["transport"] = bedrock.transport
    return openai.AsyncOpenAI(
        api_key=now.key or "no-key",
        base_url=now.url,
        timeout=timeout,
        project=bedrock.project() if now.amazon else None,
        http_client=openai.DefaultAsyncHttpxClient(
            follow_redirects=False, timeout=timeout, **more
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
    safety: bool = False,
) -> str:
    """The model's answer, as text. `safety` asks the model named for that one
    question (DIADI_SAFETY_MODEL).

    `client` is a stand-in for tests and the walk-through. A setting that the
    server says it doesn't take is left out, or sent by its other name, and the
    same model is asked again. Anything else that goes wrong is raised.
    """
    now = safety_settings() if safety else settings()
    if now is None:
        raise TextModelError("DIADI_SAFETY_MODEL is not set")
    if client is None:
        wrong = problem()
        if wrong:
            raise NotAsked(wrong)
        if now.thinks:
            timeout += THINKING_SECS
        signed: tuple[Any, ...] = ()
        if now.amazon:
            try:
                signed = (await bedrock.ready(now.url, now.key),)
            except bedrock.BedrockError as exc:
                logger.error(f"[TEXT MODEL] Amazon: nothing was sent: {exc}")
                raise NotAsked(str(exc)) from None
        async with _make_client(now, timeout, *signed) as made:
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
        text = CutShort(text)
    if not text.strip():
        logger.error(f"[TEXT MODEL] {where}: an empty answer")
        raise TextModelError("an empty answer")
    return text


# ---------------------------------------------------------------------------
# Reading the answer
# ---------------------------------------------------------------------------

_STRING_OR_ID = re.compile(r'"(?:\\.|[^"\\])*"|\b[mk]\d+\b', re.DOTALL)
# Holiday messages ask under a name of their own (core/holiday_messages.py).
_ON_RISK = ("safety", "someone_at_risk")
# Not the words of the question said back ('"safety": true or false').
_SAID_AT_RISK = re.compile(
    r'"(?:safety|someone_at_risk)"\s*:\s*(?:true\b|"(?:true|yes)\b(?![^"]*\bfalse\b)[^"]*")'
    r"(?!\s*(?:[a-z|]|/(?!/)))",
    re.IGNORECASE,
)


class CutShort(str):
    """An answer that ran out of room before its end."""


def _one_word_on_risk(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """An object as json makes it, where the last of two keys holds, but for the
    answer on risk: given twice, a yes holds, and two that differ are no answer."""
    out = dict(pairs)
    for name in _ON_RISK:
        said = [value for key, value in pairs if key.strip().lower() == name]
        if len(said) > 1:
            risks: set[Optional[bool]] = set()
            for value in said:
                try:
                    risks.add(at_risk({"safety": value}))
                except ValueError:
                    risks.add(None)
            out[name] = True if True in risks else None if None in risks else False
    return out


def read_object(
    text: str, sure: Collection[str] = (), last: str = "", within: Collection[str] = ()
) -> dict[str, Any]:
    """The JSON object in an answer. Ids written without quotes (m12) are
    given them. Thinking shown before the answer is never read as the answer.
    An answer that can't be read raises ValueError, unless it says that someone
    may be at risk: then that is all it says.

    `sure`: keys that make an answer worth keeping when it was closed too soon
    and went on, most often with its `last` key (_closed_too_soon). `within`:
    the keys that may stand inside that one."""
    cut = isinstance(text, CutShort)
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
    after = text[match.end() :].strip("` \n") if match else ""
    if cut:
        # What it says on risk may be in the part that is gone.
        found, sure = "" if after else found, ()
    elif re.search(r"""\b(?:safety|someone_at_risk)\b["']?\s*:""", after, re.IGNORECASE):
        # Said again after the object: a yes counts below, and no is no answer.
        found, sure = "", ()
    for written in (found, _STRING_OR_ID.sub(_quoted, found)):
        try:
            data = json.loads(written, object_pairs_hook=_one_word_on_risk)
        except ValueError:
            continue
        if isinstance(data, dict):
            return data
    if _SAID_AT_RISK.search(text):
        return dict.fromkeys(_ON_RISK, True)
    if sure:
        kept = _closed_too_soon(text, sure, last, within)
        if kept is not None:
            logger.warning("[TEXT MODEL] an answer was closed too soon: its whole part was kept")
            return kept
    # From nothing: a parser's own error holds the text it couldn't read.
    raise ValueError("not a JSON object")


def _once(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """An object whose keys are each given once: twice, and which one holds is
    a guess."""
    if len({key for key, _ in pairs}) < len(pairs):
        raise ValueError("a key given twice")
    return dict(pairs)


_WHOLE = json.JSONDecoder(object_pairs_hook=_once)


def _closed_too_soon(
    text: str, sure: Collection[str], last: str, within: Collection[str]
) -> Optional[dict[str, Any]]:
    """An answer whose object ended early and went on after it, as Gemma does
    before its suggestions: {..., "safety": false}, "suggestions": [...]}.

    Only what can't be read two ways. The object has to be whole and hold every
    key in `sure`, with a plain no on whether someone may be at risk: nothing
    after it can answer that instead, and an answer that says anything more on
    it isn't read at all. What follows is added when it is whole too and gives
    only keys that are still missing; when it is a broken `last` key, that one is
    left out, unless more of the answer follows it: then where the object ended
    may be a chat's own words, copied into it. Anything else is None."""
    text = text[text.find("{") :]
    for written in (text, _STRING_OR_ID.sub(_quoted, text)):
        try:
            head, end = _WHOLE.raw_decode(written)
        except ValueError:
            continue
        if not isinstance(head, dict) or any(head.get(key) is None for key in sure):
            return None
        rest = written[end:]
        given = "|".join(map(re.escape, {*head, "safety"}))
        if re.search(rf"""["']?\b(?:{given})\b["']?\s*:""", rest, re.IGNORECASE):
            return None
        try:
            if at_risk(head):
                return None
        except ValueError:
            return None
        rest = re.sub(r"```(?:json)?", " ", rest).strip().lstrip("}, \n\t")
        if not rest:
            return head
        more = _whole_part(rest)
        if more is not None:
            # A key can be spelt so that the look above misses it.
            return None if {*more} & {*head, "safety"} else {**head, **more}
        if not last or not re.match(rf"""\{{?\s*["']?{re.escape(last)}\b""", rest):
            return None
        keys = {key.lower() for key in re.findall(r"""["'](\w+)["']\s*:""", rest)}
        return head if keys <= {last, *within} else None
    return None


def _whole_part(rest: str) -> Optional[dict[str, Any]]:
    """What follows an object closed too soon, as an object: with a brace of
    its own, only the last one, or none."""
    for written in (rest, "{" + rest, "{" + rest + "}"):
        try:
            more, end = _WHOLE.raw_decode(written)
        except ValueError:
            continue
        if isinstance(more, dict) and more and not written[end:].strip("} \n\t"):
            return more
    return None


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
