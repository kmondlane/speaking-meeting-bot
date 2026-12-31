"""Read a WhatsApp chat export ("Export chat", without media) into messages.

WhatsApp writes one of two line shapes, by phone:

    iPhone:   [13/03/2025, 09:41:22] Dana: Are we still on for Sunday?
    Android:  13/03/2025, 09:41 - Dana: Are we still on for Sunday?

Dates follow the phone's locale (day or month first, 2- or 4-digit years,
12- or 24-hour clock). A message can run over several lines; lines without a
sender ("Messages and calls are end-to-end encrypted…") are WhatsApp's own
and are skipped. Media becomes a word, as with the gateway ("[photo]").
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

import pytz

from core.chat_media import kind_of_text
from core.whatsapp_gateway import LONGEST, ChatMessage

# The file sent (a .txt, or an iPhone's .zip) and the chat text inside it.
MAX_UPLOAD_BYTES = 6 * 1024 * 1024
MAX_BYTES = 10 * 1024 * 1024
MAX_NAME = 60

# Invisible marks WhatsApp puts around names and numbers. The left-to-right
# mark (U+200E) is kept until each message is read: an iPhone starts
# WhatsApp's own notices with it, under the chat's name, and media lines too.
_LRM = "\u200e"
_MARKS = dict.fromkeys(map(ord, "\u200f\u202a\u202c\u202f\ufeff"), None)
_LINE = re.compile(
    r"^\[?(?P<date>\d{1,4}[./-]\d{1,2}[./-]\d{1,4}),?\s+"
    r"(?P<time>\d{1,2}[:.]\d{2}(?:[:.]\d{2})?)(?:\s*(?P<ampm>[AaPp]\.?\s?[Mm]\.?))?"
    r"(?:\]\s*|\s+[-–]\s+)"
    r"(?P<rest>.*)$"
)
# WhatsApp's own notice at the start of a group, on an English phone.
_GROUP_MADE = re.compile(r"\bcreated (?:this )?group\b", re.IGNORECASE)
_MEDIA = {
    "image omitted": "[photo]",
    "video omitted": "[video]",
    "audio omitted": "[voice note]",
    "sticker omitted": "[sticker]",
    "gif omitted": "[GIF]",
    "document omitted": "[document]",
    "<media omitted>": "[media]",
}


class ExportError(ValueError):
    """The file isn't a WhatsApp chat export Diadi can read."""


@dataclass(frozen=True)
class Parsed:
    senders: list[str]
    lines: list[tuple[str, datetime, str]]  # (sender, when, text)


def _date_order(dates: list[str]) -> str:
    """'dmy', 'mdy' or 'ymd', from the dates in the file."""
    firsts, seconds = [], []
    for d in dates:
        parts = re.split(r"[./-]", d)
        if len(parts[0]) == 4:
            return "ymd"
        firsts.append(int(parts[0]))
        seconds.append(int(parts[1]))
    if any(f > 12 for f in firsts):
        return "dmy"
    if any(s > 12 for s in seconds):
        return "mdy"
    return "dmy"  # most of the world; can't be told apart from the file


def _when(date: str, time: str, ampm: Optional[str], order: str) -> Optional[datetime]:
    parts = [int(p) for p in re.split(r"[./-]", date)]
    if order == "ymd":
        year, month, day = parts
    elif order == "mdy":
        month, day, year = parts
    else:
        day, month, year = parts
    if year < 100:
        year += 2000
    clock = [int(p) for p in re.split(r"[:.]", time)]
    hour, minute = clock[0], clock[1]
    second = clock[2] if len(clock) > 2 else 0
    if ampm:
        pm = ampm.lower().startswith("p")
        hour = hour % 12 + (12 if pm else 0)
    try:
        # The export has no time zone: this is the phone's local time, moved
        # to UTC by to_messages with the browser's time zone.
        return datetime(year, month, day, hour, minute, second, tzinfo=timezone.utc)
    except ValueError:
        return None


def parse(data: bytes) -> Parsed:
    """Read an export. Raises ExportError if nothing in it looks like a chat."""
    if len(data) > MAX_BYTES:
        raise ExportError("That file is too big. Export the chat without media.")
    text = data.decode("utf-8-sig", errors="replace").translate(_MARKS)
    raw: list[list] = []  # [date, time, ampm, sender, lines of text]
    iphone = None
    group = False
    for line in text.splitlines():
        match = _LINE.match(line)
        # One file has one shape: a line of the other is words someone pasted.
        if match and iphone is None:
            iphone = line.startswith("[")
        if match and line.startswith("[") is iphone:
            rest = match["rest"]
            sender, sep, body = rest.partition(": ")
            if not sep or body.startswith(_LRM):
                group = group or bool(_GROUP_MADE.search(rest))
            if not sep:
                raw.append([None, None, None, None, None])  # WhatsApp's own line
                continue
            raw.append(
                [
                    match["date"],
                    match["time"],
                    match["ampm"],
                    sender.replace(_LRM, "").strip(),
                    [body],
                ]
            )
        elif raw and raw[-1][3] is not None:
            raw[-1][4].append(line)
    raw = [r for r in raw if r[3] is not None]
    if not raw:
        raise ExportError("That doesn't look like a WhatsApp chat export.")
    order = _date_order([r[0] for r in raw])
    lines = []
    for date, time, ampm, sender, written in raw:
        when = _when(date, time, ampm, order)
        if when is None:
            continue
        # Joined here, not line by line: a message of many lines took minutes.
        body = "\n".join(written)
        marked = body.lstrip().startswith(_LRM)
        body = body.replace(_LRM, "").strip()
        lowered = body.lower()
        if lowered in _MEDIA:
            body = _MEDIA[lowered]
        elif lowered.startswith("<attached:"):
            body = "[attachment]"
        elif marked:
            continue  # WhatsApp's own notice, under the chat's name
        if body:
            lines.append((sender, when, body))
    if not lines:
        raise ExportError("That doesn't look like a WhatsApp chat export.")
    senders = list(dict.fromkeys(s for s, _, _ in lines))
    # In a chat with one person, everyone but you is them: a group's messages
    # would all be put down to one. A name this long is a notice of WhatsApp's.
    if group or sum(len(s) <= MAX_NAME for s in senders) > 2:
        raise ExportError(
            "That looks like a group chat. Export your chat with one person."
        )
    return Parsed(senders=senders, lines=lines)


def who_is_me(parsed: Parsed, partner_name: str, me: Optional[str]) -> Optional[str]:
    """The sender who is the importer, or None when Diadi can't tell.

    Given `me`, it must be one of the senders. Otherwise, in a two-person
    chat where one sender's name matches the partner's, the other is you."""
    if me is not None:
        return me if me in parsed.senders else None
    if len(parsed.senders) == 1:
        return None
    if len(parsed.senders) != 2:
        return None
    wanted = partner_name.strip().lower()
    first = wanted.split()[0] if wanted else ""
    matches = [
        s
        for s in parsed.senders
        if s.lower() == wanted or s.lower().split()[0] == first
    ]
    if len(matches) != 1:
        return None
    return next(s for s in parsed.senders if s != matches[0])


def _zone(name: Optional[str]) -> Optional[pytz.BaseTzInfo]:
    """The named time zone ("Europe/London"), or None if there's no such zone."""
    if not name:
        return None
    try:
        return pytz.timezone(name)
    except (pytz.UnknownTimeZoneError, ValueError):
        return None


def to_messages(
    parsed: Parsed,
    me: str,
    utc_offset_minutes: int = 0,
    time_zone: Optional[str] = None,
) -> list[ChatMessage]:
    """Messages to keep, in UTC.

    `time_zone` is the phone's zone ("Europe/London"), taken from the browser
    that sends the file. Each message is moved to UTC with the offset its own
    date had there, so a chat that runs across a clock change lines up with
    what the linked phone gave. Without a zone Diadi knows, every message
    gets `utc_offset_minutes` (London in summer: 60).

    Each id comes from its content, so sending the same export twice, or one
    that overlaps an earlier one, adds nothing twice."""
    zone = _zone(time_zone)
    shift = timedelta(minutes=max(-14 * 60, min(14 * 60, utc_offset_minutes)))
    out = []
    repeats: dict[tuple, int] = {}
    for sender, when, body in parsed.lines:
        from_me = sender == me
        if zone is not None:
            # In the hour a clock goes back, a time happens twice; Diadi takes
            # the later one. A time skipped when it goes forward is read with
            # the offset from before the change.
            local = zone.localize(when.replace(tzinfo=None), is_dst=False)
            stamp = local.astimezone(timezone.utc).isoformat()
        else:
            stamp = (when - shift).isoformat()
        # "ok" twice in one minute is two messages: number the repeats.
        same = (stamp[:16], from_me, body)
        repeats[same] = repeats.get(same, 0) + 1
        key = f"{stamp[:16]}|{int(from_me)}|{body}|{repeats[same]}"
        digest = hashlib.sha256(key.encode()).hexdigest()
        media = kind_of_text(body)
        # The id is from all of it, so a file sent before still adds nothing twice.
        out.append(ChatMessage(f"x_{digest[:32]}", from_me, stamp, body[:LONGEST], media))
    return out
