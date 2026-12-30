"""The way into Amazon Bedrock for the text model (utils/text_model.py).

Two things happen before a word is sent there (docs/diadi-text-model.md):

- Diadi signs in without a stored key. Google vouches for the server it runs on
  (an identity token from Cloud Run), Amazon swaps that for keys that last an
  hour (AssumeRoleWithWebIdentity), and each request is signed with them. What
  the role may do is set in AWS: two models, in one Bedrock project.
- Amazon is asked whether that project keeps nothing (data retention "none").
  Any other answer, or none, and nothing is sent.

Settings: DIADI_BEDROCK_PROJECT, the project's id, and DIADI_AWS_ROLE, the
role's ARN. DIADI_TEXT_MODEL_KEY, a Bedrock API key, is used instead of the role
when it is set: for trying things out on a computer that isn't Cloud Run.

Errors and logs here name the step and Amazon's code for what went wrong, never
a key, an account or anything that was to be sent.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, AsyncGenerator, Generator, Optional
from urllib.parse import urlsplit
from xml.etree import ElementTree

import httpx

# Who the identity token is for: the role in AWS accepts this and nothing else.
AUDIENCE = "diadi-bedrock"
GOOGLE_IDENTITY = (
    "http://metadata.google.internal/computeMetadata/v1/instance/"
    "service-accounts/default/identity"
)
SERVICE = "bedrock-mantle"
TIMEOUT_SECS = 10.0
SESSION_SECS = 3600
# New keys this long before the old ones end: longer than a read can take.
RENEW_BEFORE = timedelta(minutes=10)

_HOST = re.compile(r"bedrock-mantle\.([a-z]{2}(?:-[a-z]+)+-\d)\.api\.aws")
_ROLE = re.compile(r"arn:aws:iam::\d{12}:role/[\w+=,.@/-]+")
_PROJECT = re.compile(r"proj_[A-Za-z0-9]+")

# A stand-in for the network, for tests.
transport: Any = None


class BedrockError(RuntimeError):
    """Nothing was sent, and why. Never holds what was to be sent."""


@dataclass(frozen=True)
class Keys:
    id: str
    secret: str = field(repr=False)
    token: str = field(repr=False)
    ends: datetime


_kept: Optional[tuple[str, str, Keys]] = None


def _host(url: str) -> str:
    try:
        # "api.aws." is the same place as "api.aws".
        return (urlsplit(url).hostname or "").lower().rstrip(".")
    except ValueError:
        return ""


def is_amazon(url: str) -> bool:
    """Any address of Amazon's, so that none is asked without the checks here."""
    return _host(url).endswith((".aws", ".amazonaws.com"))


def region(url: str) -> Optional[str]:
    """The region of the one kind of address Gemma answers at, or None."""
    found = _HOST.fullmatch(_host(url))
    if not found or url.rstrip("/") != f"https://{found[0]}/openai/v1":
        return None
    return found[1]


def project() -> str:
    return os.getenv("DIADI_BEDROCK_PROJECT", "").strip()


def role() -> str:
    return os.getenv("DIADI_AWS_ROLE", "").strip()


def problem(url: str, key: str) -> Optional[str]:
    """Why Bedrock can't be asked as things are set, or None."""
    if region(url) is None:
        return (
            "DIADI_TEXT_MODEL_URL at Amazon must be "
            "https://bedrock-mantle.<region>.api.aws/openai/v1"
        )
    if not _PROJECT.fullmatch(project()):
        return "DIADI_BEDROCK_PROJECT must be the id of a Bedrock project (proj_...)"
    if not key and not _ROLE.fullmatch(role()):
        return "DIADI_AWS_ROLE must be the ARN of the role Diadi takes on in AWS"
    return None


def _http(timeout: float, auth: Optional[httpx.Auth] = None) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        timeout=timeout, follow_redirects=False, transport=transport, auth=auth
    )


# ---------------------------------------------------------------------------
# Signing in
# ---------------------------------------------------------------------------


async def _keys(where: str) -> Keys:
    """Keys for the role that last an hour, made again shortly before."""
    global _kept
    now = datetime.now(timezone.utc)
    if _kept and _kept[:2] == (role(), where) and _kept[2].ends - now > RENEW_BEFORE:
        return _kept[2]
    try:
        async with _http(TIMEOUT_SECS) as http:
            said = await http.get(
                GOOGLE_IDENTITY,
                params={"audience": AUDIENCE, "format": "full"},
                headers={"Metadata-Flavor": "Google"},
            )
            if said.status_code != 200 or not said.text.strip():
                raise BedrockError(
                    f"Google gave no identity token (status {said.status_code})"
                )
            answer = await http.post(
                f"https://sts.{where}.amazonaws.com/",
                data={
                    "Action": "AssumeRoleWithWebIdentity",
                    "Version": "2011-06-15",
                    "RoleArn": role(),
                    "RoleSessionName": "diadi",
                    "DurationSeconds": str(SESSION_SECS),
                    "WebIdentityToken": said.text.strip(),
                },
            )
    except httpx.HTTPError as exc:
        raise BedrockError(f"signing in to Amazon failed: {type(exc).__name__}") from None
    found = _tags(answer.text)
    if answer.status_code != 200:
        code = re.sub(r"\W", "", found.get("Code", ""))[:60] or "no code"
        raise BedrockError(f"Amazon refused the sign-in: {code}")
    try:
        keys = Keys(
            id=found["AccessKeyId"],
            secret=found["SecretAccessKey"],
            token=found["SessionToken"],
            ends=datetime.fromisoformat(found["Expiration"].replace("Z", "+00:00")),
        )
    except (KeyError, ValueError):
        raise BedrockError("Amazon's sign-in answer couldn't be read") from None
    _kept = (role(), where, keys)
    return keys


def _tags(xml: str) -> dict[str, str]:
    """Each element's name, without its namespace, and its words."""
    try:
        root = ElementTree.fromstring(xml)
    except ElementTree.ParseError:
        return {}
    return {e.tag.rpartition("}")[2]: (e.text or "").strip() for e in root.iter()}


def _hmac(key: bytes, text: str) -> bytes:
    return hmac.new(key, text.encode(), hashlib.sha256).digest()


def signature(
    *, method: str, path: str, headers: dict[str, str], body: bytes, secret: str, where: str,
    service: str = SERVICE,
) -> str:
    """AWS Signature Version 4 over these headers, which hold x-amz-date. The
    address may have no query: none of ours does.
    docs.aws.amazon.com/IAM/latest/UserGuide/reference_sigv-create-signed-request.html"""
    names = sorted(headers)
    at = headers["x-amz-date"]
    request = "\n".join(
        [
            method,
            path,
            "",
            *(f"{name}:{' '.join(headers[name].split())}" for name in names),
            "",
            ";".join(names),
            hashlib.sha256(body).hexdigest(),
        ]
    )
    scope = f"{at[:8]}/{where}/{service}/aws4_request"
    to_sign = "\n".join(
        ["AWS4-HMAC-SHA256", at, scope, hashlib.sha256(request.encode()).hexdigest()]
    )
    key = f"AWS4{secret}".encode()
    for part in scope.split("/"):
        key = _hmac(key, part)
    return _hmac(key, to_sign).hex()


class _Signed(httpx.Auth):
    """Signs each request as it leaves, a repeated one again."""

    requires_request_body = True

    def __init__(self, keys: Keys, where: str) -> None:
        self._keys, self._where = keys, where

    def auth_flow(
        self, request: httpx.Request
    ) -> Generator[httpx.Request, httpx.Response, None]:
        at = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        request.headers["x-amz-date"] = at
        request.headers["x-amz-security-token"] = self._keys.token
        signed = {
            name: request.headers[name]
            for name in (
                "content-type",
                "host",
                "openai-project",
                "x-amz-date",
                "x-amz-security-token",
            )
            if name in request.headers
        }
        made = signature(
            method=request.method,
            path=request.url.raw_path.decode(),
            headers=signed,
            body=request.content,
            secret=self._keys.secret,
            where=self._where,
        )
        request.headers["authorization"] = (
            f"AWS4-HMAC-SHA256 Credential={self._keys.id}/{at[:8]}/{self._where}/"
            f"{SERVICE}/aws4_request, SignedHeaders={';'.join(sorted(signed))}, "
            f"Signature={made}"
        )
        yield request


class _Bearer(httpx.Auth):
    def __init__(self, key: str) -> None:
        self._key = key

    def auth_flow(
        self, request: httpx.Request
    ) -> Generator[httpx.Request, httpx.Response, None]:
        request.headers["authorization"] = f"Bearer {self._key}"
        yield request


# ---------------------------------------------------------------------------
# Before anything is sent
# ---------------------------------------------------------------------------


class _EachTime(httpx.Auth):
    """What ready() found, for the one request it was asked for. The library
    sends a request again by itself when one fails, minutes later at worst:
    then Amazon is asked again first, and the keys are looked at again."""

    def __init__(self, auth: httpx.Auth, url: str, key: str) -> None:
        self._auth: Optional[httpx.Auth] = auth
        self._url, self._key = url, key

    async def async_auth_flow(
        self, request: httpx.Request
    ) -> AsyncGenerator[httpx.Request, httpx.Response]:
        await request.aread()
        auth, self._auth = self._auth, None
        if auth is None:
            auth = (await ready(self._url, self._key))._auth
        for signed in auth.auth_flow(request):
            yield signed


async def ready(url: str, key: str = "") -> _EachTime:
    """Sign in, and have Amazon say that the project keeps nothing. What comes
    back signs the requests. Raises BedrockError when either fails: then
    nothing may be sent. Asked before every request, so that a setting changed
    in AWS counts at once."""
    wrong = problem(url, key)
    if wrong:
        raise BedrockError(wrong)
    where = region(url) or ""
    auth: httpx.Auth = _Bearer(key) if key else _Signed(await _keys(where), where)
    # The project's own setting comes before the account's and the model's
    # (docs.aws.amazon.com/bedrock/latest/userguide/data-retention.html).
    asked = f"https://{_host(url)}/v1/organization/projects/{project()}"
    try:
        async with _http(TIMEOUT_SECS, auth) as http:
            answer = await http.get(asked)
    except httpx.HTTPError as exc:
        raise BedrockError(
            f"Amazon didn't say what the project keeps: {type(exc).__name__}"
        ) from None
    if answer.status_code != 200:
        raise BedrockError(
            f"Amazon didn't say what the project keeps (status {answer.status_code})"
        )
    try:
        said = answer.json()
        same, mode = said["id"] == project(), said["data_retention"]["mode"]
    except (ValueError, KeyError, TypeError):
        same, mode = False, None
    if not same or mode != "none":
        raise BedrockError(
            "the Bedrock project isn't confirmed to keep nothing: its data "
            'retention has to be "none"'
        )
    return _EachTime(auth, url, key)
