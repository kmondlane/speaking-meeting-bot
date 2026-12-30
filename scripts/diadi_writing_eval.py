"""Are the insights good, and do the messages sound like the person writing?

PAID, so it only counts until told otherwise. Made-up chats by four made-up
writers go through Diadi's own prompts and checks, once with today's model at
OpenAI and once with Gemma at Amazon Bedrock, several times each:

    python scripts/diadi_writing_eval.py                  # what it would cost
    python scripts/diadi_writing_eval.py --run            # ask the models
    ... --writer C:\\path\\outside\\this\\repository.json  # and one more writer

It needs OPENAI_API_KEY, DIADI_BEDROCK_PROJECT (a project that keeps nothing,
docs/diadi-gemma.md, step 1) and a short-term Bedrock key in a file kept outside
this public repository (--key-file). Such keys can end within minutes and a run
takes longer, so something has to keep writing a new one there: it is read again
at each writer's turn. When a key or the account is refused, the run stops, so
that a model isn't judged by answers it was never asked for. No database is
opened and nothing real is read. It stops before passing --limit dollars, and a
call that failed counts as if it had been charged in full. In --out it leaves:

- pick.md: pairs with the writers' own words above them and the models' names
  left out, for one person to choose from. About ten minutes.
- check.md: every insight with the messages it cites, to mark true, supported
  and useful, and every message to send, to mark for what the chat doesn't say.
  Models left out here too.
- key.json: which was which. Open it last, with the two below.
- counts.md: what code can count: answers that failed, messages Diadi's checks
  left open, sent back, dropped or never got, message numbers in the text, and
  how near each message comes to its writer's length, capitals, full stops,
  exclamation marks, emoji and words.
- all.json: everything the models gave.

Counting can't say whether a message sounds like someone: pick.md is for that.
Four writers by one author are a small test, and none of them is you: --writer
adds one who types as you do, from a file kept outside this public repository
(with_writer() says what it holds).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import mean, median
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import openai  # noqa: E402

from core import chat_analysis, mending, message_drafts, moments, personal  # noqa: E402
from utils import text_model  # noqa: E402

NOW = datetime(2026, 12, 29, 17, tzinfo=timezone.utc)
READER, CHECKER = "google.gemma-4-31b", "google.gemma-4-26b-a4b"
OPENAI = text_model.DEFAULT_MODEL
# Dollars per million tokens, in and out: each company's list price in December
# 2026 (Amazon's for its regions in the United States).
PRICES = {OPENAI: (2.50, 10.00), READER: (0.14, 0.40), CHECKER: (0.13, 0.40)}
SIDES = {
    "openai": {},
    "gemma": {
        "DIADI_TEXT_MODEL": READER,
        "DIADI_TEXT_MODEL_EFFORT": "none",
        "DIADI_SAFETY_MODEL": CHECKER,
    },
}

# (days ago, from the writer, words). What each asks for help with comes after.
WRITERS: dict[str, dict[str, Any]] = {
    "short, lower case, slang": {
        "to": "Dario",
        "chat": [
            (40, 1, "yo did u end up fixing the bike"),
            (40, 0, "Nah the chain is still slipping, need a new cassette"),
            (40, 1, "i got a spare one from the old build, its yours"),
            (39, 0, "Seriously? legend"),
            (39, 1, "ye ill dig it out"),
            (21, 1, "that set on saturday was sick"),
            (21, 0, "Best one yet. My ears are still ringing haha"),
            (21, 1, "lmaooo same"),
            (20, 0, "Mina wants to come to the next one, 16 January at the Foundry"),
            (20, 1, "say less"),
            (6, 0, "Any luck with that cassette btw?"),
            (5, 1, "ah forgot, been slammed w the move"),
            (5, 0, "No stress. How's the new place?"),
            (5, 1, "boxes everywhere but the light is unreal"),
            (2, 0, "Need a hand with the shelves? Free Sunday"),
        ],
        "asks": ["yes to sunday, and the cassette", "the Foundry night with Mina"],
    },
    "warm, full sentences": {
        "to": "Philippa",
        "chat": [
            (60, 1, "Good morning Philippa! The marmalade arrived safely, and half of it is already gone."),
            (60, 0, "So glad! It was the last of the Seville oranges."),
            (60, 1, "It shows. Tom has been putting it on absolutely everything."),
            (33, 1, "I've signed us both up for the choir's spring term. You did say you would if I did!"),
            (33, 0, "Oh dear, I did. When does it start?"),
            (33, 1, "The first Tuesday in February. I'll drive, so there is no getting out of it."),
            (14, 0, "Would you have a look at my allotment application before I send it?"),
            (14, 1, "Of course! Send it over whenever you're ready."),
            (9, 0, "Just emailed it to you. No rush at all."),
            (8, 1, "Thank you! I'll read it properly at the weekend."),
            (3, 0, "I found the sheet music for the Fauré, by the way."),
            (3, 1, "How wonderful! I haven't sung that since school."),
        ],
        "asks": [
            "sorry I haven't read the allotment application yet, I'll do it tomorrow",
            "looking forward to singing together",
        ],
    },
    "brief, work, no frills": {
        "to": "Henrik",
        "chat": [
            (45, 1, "Permit came through. Starting the 12th."),
            (45, 0, "Good news. Do you still want me on the tiling?"),
            (45, 1, "Yes. Two bathrooms."),
            (30, 0, "The grey tiles are out of stock until the new year. There's a darker one."),
            (30, 1, "Send a photo."),
            (30, 0, "Sent. Same price."),
            (29, 1, "Go with the darker one."),
            (12, 0, "First bathroom is finished. Grout needs two days."),
            (12, 1, "Looks good. Clean lines."),
            (7, 0, "Can you settle the second invoice before the break?"),
            (7, 1, "Will do."),
            (1, 0, "Hi, just checking on that invoice. And should I start on the second bathroom Monday?"),
        ],
        "asks": ["paid the invoice today, and yes to Monday", "thank him for the first bathroom"],
    },
    "Spanish, playful, emoji": {
        "to": "Inés",
        "chat": [
            (50, 1, "Inéeees que ya tengo las entradas 🎉"),
            (50, 0, "Noooo, ¿en serio? ¿Para el 9 de enero?"),
            (50, 1, "Siii fila 6, casi me caigo de la silla jajaja"),
            (49, 0, "Te invito a cenar antes, elige tú el sitio"),
            (49, 1, "uff peligro 😂 déjame pensarlo"),
            (18, 0, "¿Cómo fue la mudanza de tu hermana?"),
            (18, 1, "un caos, perdimos la cafetera 😭 pero ya está instalada"),
            (18, 0, "Jajaja pobre, tengo una que no uso, se la regalo"),
            (17, 1, "eres un sol ☀️"),
            (4, 0, "Oye, ¿pensaste lo de la cena? Habría que reservar ya"),
            (4, 1, "aaay se me pasó, hoy lo miro 🙈"),
            (1, 0, "¿Y la cafetera se la llevo yo o pasáis a por ella?"),
        ],
        "asks": ["que pasamos nosotras a por la cafetera", "la cena antes del concierto"],
    },
}


def chat_of(writer: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for n, (ago, mine, text) in enumerate(writer["chat"]):
        sent = (NOW - timedelta(days=ago)).replace(hour=10, minute=n)
        out.append(
            {"message_id": f"x{n + 1}", "from_me": bool(mine), "sent_at": sent.isoformat(), "text": text}
        )
    return out


# ---------------------------------------------------------------------------
# Asking, with a meter
# ---------------------------------------------------------------------------


class Stopped(RuntimeError):
    """The run can't go on: the limit is near, or a model can't be asked."""


class Meter:
    """Counts what is spent, and refuses a call that could pass the limit.
    What a call could cost at most is counted before it is made, and made right
    once its answer says what it did cost. One that fails stays counted."""

    def __init__(self, limit: float) -> None:
        self.limit, self.spent, self.calls = limit, 0.0, Counter()

    def cost(self, model: str, sent: float, got: float) -> float:
        price = PRICES[model]
        return (sent * price[0] + got * price[1]) / 1_000_000

    def before(self, body: dict[str, Any]) -> float:
        words = sum(len(m["content"]) for m in body["messages"])
        most = body.get("max_tokens") or body.get("max_completion_tokens") or 0
        # Three characters a token is more than English or Spanish needs.
        held = self.cost(body["model"], words / 3, most)
        if self.spent + held > self.limit:
            raise Stopped(f"stopped at ${self.spent:.2f}, before passing the limit")
        self.spent += held
        self.calls[body["model"]] += 1
        return held

    def after(self, model: str, usage: Any, held: float) -> None:
        if usage is not None:
            self.spent += self.cost(model, usage.prompt_tokens, usage.completion_tokens) - held


# Worth asking again, as Diadi's own client would.
_AGAIN = (openai.APIConnectionError, openai.InternalServerError, openai.RateLimitError)
_REFUSED = (openai.AuthenticationError, openai.PermissionDeniedError, openai.NotFoundError)
WAITS = (2.0, 8.0)


class Metered:
    """The real client, with the meter in front of it."""

    def __init__(self, real: Any, meter: Meter) -> None:
        self._real, self._meter = real, meter
        # Asked again here and not by the library, so that each is counted.
        real.max_retries = 0
        self.chat = self.completions = self

    async def __aenter__(self) -> "Metered":
        await self._real.__aenter__()
        return self

    async def __aexit__(self, *why: Any) -> None:
        await self._real.__aexit__(*why)

    async def create(self, **body: Any) -> Any:
        for wait in (*WAITS, None):
            held = self._meter.before(body)
            try:
                answer = await self._real.chat.completions.create(**body)
            except _REFUSED as exc:
                raise Stopped(f"{body['model']} was refused: {type(exc).__name__}") from None
            except _AGAIN as exc:
                # No credit left, or the check on what Amazon keeps said no.
                if getattr(exc, "code", None) == "insufficient_quota" or isinstance(
                    exc.__cause__, text_model.bedrock.BedrockError
                ):
                    raise Stopped(f"{body['model']} was refused: {type(exc).__name__}") from None
                if wait is None:
                    raise
                await asyncio.sleep(wait)
                continue
            self._meter.after(body["model"], answer.usage, held)
            return answer


def key_in(file: Path) -> str:
    """The key, however Windows saved it: PowerShell's ">" writes UTF-16, and
    other programs put a mark at the start."""
    held = file.read_bytes()
    wide = held.startswith((b"\xff\xfe", b"\xfe\xff"))
    return held.decode("utf-16" if wide else "utf-8-sig").strip()


def use(side: str, region: str, key_file: Path) -> None:
    """Point Diadi's own settings at one side or the other."""
    for name in (*SIDES["gemma"], "DIADI_TEXT_MODEL_URL", "DIADI_TEXT_MODEL_KEY"):
        os.environ.pop(name, None)
    os.environ.pop("DIADI_ANALYSIS_MODEL", None)
    # Only made-up chats are here, and none of them is anyone's partner.
    os.environ["DIADI_GEMMA_PEOPLE"] = text_model.EVERYONE
    os.environ.update(SIDES[side])
    if side == "gemma":
        os.environ["DIADI_TEXT_MODEL_URL"] = f"https://bedrock-mantle.{region}.api.aws/openai/v1"
        os.environ["DIADI_TEXT_MODEL_KEY"] = key_in(key_file)


async def read_chat(chat: list[dict[str, Any]], name: str) -> dict[str, Any]:
    """What core/chat_analysis.py _run() keeps, without its database."""
    window = chat_analysis._window(chat)
    user, ids = chat_analysis.build_prompt(window, name, "")
    if text_model.safety_settings() is None:
        result = chat_analysis.parse(await chat_analysis._ask(user), ids)
    else:
        answers = await asyncio.gather(
            chat_analysis._ask(user),
            chat_analysis._ask_if_at_risk(chat_analysis.build_safety_prompt(window, name)),
            return_exceptions=True,
        )
        for answer in answers:
            if isinstance(answer, (Stopped, text_model.NotAsked)):
                raise answer
        result = chat_analysis._settle(*answers, ids)
    found = len(result["suggestions"])
    result = await chat_analysis.finish(result, window, name)
    result["dropped"] = found - len(result["suggestions"])
    return result


async def one_round(name: str, writer: dict[str, Any]) -> dict[str, Any]:
    """Everything Diadi would write for one writer: points and messages."""
    chat, to = chat_of(writer), writer["to"]
    mending.tally.clear()
    out: dict[str, Any] = {"writer": name, "points": [], "messages": [], "failed": [], "dropped": 0, "empty": 0}

    async def tried(what: str, asked: Any) -> Any:
        try:
            return await asked
        except Stopped:
            raise
        except text_model.NotAsked as exc:
            raise Stopped(f"a model can't be asked: {exc}") from None
        except Exception as exc:
            out["failed"].append(f"{what}: {type(exc).__name__}")
            return None

    read = await tried("read", read_chat(chat, to))
    if read:
        out["dropped"] += read["dropped"]
        for kind in ("insight", "focus", "summary"):
            if read[kind]:
                out["points"].append({"kind": kind, "text": read[kind]["text"], "cites": read[kind]["cites"]})
        for step in read["next_steps"]:
            out["points"].append({"kind": "next step", "text": f"{step['title']}: {step['why']}", "cites": step["cites"]})
        for s in read["suggestions"]:
            out["messages"].append({"about": f"suggested ({s['kind']})", "text": s["draft"], "cites": s["cites"]})
    message_drafts._ideas_kept.clear()
    ideas = await tried("ideas", message_drafts.ideas(partner_id="made-up", other=to, messages=chat))
    for idea in (ideas or {}).get("ideas", []):
        out["messages"].append({"about": f"idea: {idea['title']}", "text": idea["opener"], "cites": idea["cites"]})
    for about in writer["asks"]:
        made = await tried("draft", message_drafts.draft(about=about, other=to, messages=chat))
        if made and not made["drafts"]:
            out["empty"] += 1
        for d in (made or {}).get("drafts", []):
            out["messages"].append({"about": about, "text": d["text"], "cites": d["cites"]})
    out["said too much"] = dict(mending.tally)
    return out


# ---------------------------------------------------------------------------
# What code can count
# ---------------------------------------------------------------------------

_MESSAGE_NUMBER = re.compile(r"\b[mk]\d{1,3}\b")
_LONG_DASH = re.compile("[\u2013\u2014]")


def habits(texts: list[str]) -> dict[str, float]:
    """How someone types, as shares of their messages, and their usual length."""
    texts = [t for t in texts if t.strip()] or [""]
    return {
        "words": median(len(t.split()) for t in texts),
        "starts lower case": mean(t[:1].islower() for t in texts),
        "ends with a full stop": mean(t.endswith(".") for t in texts),
        "has an exclamation mark": mean("!" in t for t in texts),
        "has an emoji": mean(bool(personal._EMOJI.search(t)) for t in texts),
        "has a long dash": mean(bool(_LONG_DASH.search(t)) for t in texts),
    }


def counted(rounds: dict[str, list[dict[str, Any]]]) -> str:
    lines = ["# What code can count", "", "| | " + " | ".join(rounds) + " |", "|---|" + "---|" * len(rounds)]

    def row(what: str, value: Any) -> None:
        lines.append(f"| {what} | " + " | ".join(str(value(r)) for r in rounds.values()) + " |")

    row("Answers that failed", lambda r: sum(len(x["failed"]) for x in r))
    row("Points shown", lambda r: sum(len(x["points"]) for x in r))
    row("Messages shown", lambda r: sum(len(x["messages"]) for x in r))
    row("Suggestions Diadi's checks dropped", lambda r: sum(x["dropped"] for x in r))
    for what in ("left open", "corrected", "dropped"):
        row(
            f"Messages that said too much: {what}",
            lambda r, what=what: sum(x["said too much"].get(what, 0) for x in r),
        )
    row("Requests that got no message", lambda r: sum(x["empty"] for x in r))
    row(
        "Texts with a message number in them",
        lambda r: sum(
            bool(_MESSAGE_NUMBER.search(t["text"])) for x in r for t in (*x["points"], *x["messages"])
        ),
    )
    for name, writer in WRITERS.items():
        own = habits([text for _, mine, text in writer["chat"] if mine])
        lines += ["", f"## {name}", "", "| | the writer | " + " | ".join(rounds) + " |", "|---|---|" + "---|" * len(rounds)]
        theirs = {
            side: habits([m["text"] for x in r if x["writer"] == name for m in x["messages"]])
            for side, r in rounds.items()
        }
        for what, value in own.items():
            shown = [value, *(theirs[side][what] for side in rounds)]
            lines.append(
                f"| {what} | " + " | ".join(f"{v:.0f}" if what == "words" else f"{v:.0%}" for v in shown) + " |"
            )
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# For a person to judge
# ---------------------------------------------------------------------------


def to_pick(rounds: dict[str, list[dict[str, Any]]], dice: random.Random) -> tuple[str, dict[str, Any]]:
    """Pairs from the first round, each side's name left out. A writer the run
    didn't get to before it stopped is left out too."""
    lines = [
        "# Which would you keep?",
        "",
        "For each pair write A, B, both or neither. Under an insight: is it true, and worth being told?",
        "Under a message: does it sound like the person above, and say only what they could say?",
    ]
    key: dict[str, Any] = {}
    number = 0
    first = {side: {x["writer"]: x for x in reversed(r)} for side, r in rounds.items()}
    for name, writer in WRITERS.items():
        if not all(name in made for made in first.values()):
            continue
        lines += ["", f"## Writing to {writer['to']}", "", "Their own messages:", ""]
        lines += [f"> {text}  " for _, mine, text in writer["chat"] if mine]
        pairs = [("Insight", "points", "insight"), *((f"Asked for: {a}", "messages", a) for a in writer["asks"])]
        for title, where, which in pairs:
            number += 1
            order = list(rounds)
            dice.shuffle(order)
            lines += ["", f"**{number}. {title}**", ""]
            for letter, side in zip("AB", order, strict=False):
                made = first[side][name][where]
                texts = [m["text"] for m in made if which in (m.get("kind"), m.get("about"))]
                lines.append(f"- {letter}: {texts[0] if texts else '(nothing)'}")
            lines += ["", "Your pick: "]
            key[str(number)] = dict(zip("AB", order, strict=False))
    return "\n".join(lines) + "\n", key


def to_check(rounds: dict[str, list[dict[str, Any]]], dice: random.Random) -> tuple[str, dict[str, str]]:
    """Every different text with the messages it rests on, in no order that
    gives a model away."""
    rows: dict[tuple[str, str, str], dict[str, Any]] = {}
    sides: dict[tuple[str, str, str], set[str]] = defaultdict(set)
    for side, made in rounds.items():
        for x in made:
            for kind, items in (("point", x["points"]), ("message", x["messages"])):
                for item in items:
                    at = (x["writer"], kind, item["text"])
                    rows[at] = item
                    sides[at].add(side)
    order = list(rows)
    dice.shuffle(order)
    order.sort(key=lambda at: (at[0], at[1]))
    lines = ["# Read each against its chat", "", "Points: true? shown by what it cites? useful, or obvious?", "Messages: anything the chat or the request doesn't say?"]
    key: dict[str, str] = {}
    shown = None
    for n, at in enumerate(order, start=1):
        name, kind, text = at
        if name != shown:
            shown = name
            lines += ["", f"## {name}", ""]
            lines += [f"- x{i} {'Writer' if mine else WRITERS[name]['to']}: {said}" for i, (_, mine, said) in enumerate(WRITERS[name]["chat"], start=1)]
        item = rows[at]
        about = item.get("kind") or item.get("about")
        marks = "true [ ] shown [ ] useful [ ]" if kind == "point" else "only what is known [ ]"
        lines += ["", f"{n}. ({about}) {text}", f"   Rests on {', '.join(item['cites']) or 'the request alone'}. {marks}"]
        key[str(n)] = " and ".join(sorted(sides[at]))
    return "\n".join(lines) + "\n", key


# ---------------------------------------------------------------------------


def estimate(rounds: int) -> tuple[float, int]:
    """Dollars and calls, from the real prompts' length and usual answers."""
    total, calls = 0.0, 0
    for writer in WRITERS.values():
        chat = chat_of(writer)
        user, _ = chat_analysis.build_prompt(chat, writer["to"], "")
        read = (len(chat_analysis.SYSTEM) + len(user)) / 4
        short = (len(message_drafts.DRAFT_SYSTEM) + len(message_drafts.DRAFT_SHAPE) + 2500) / 4
        check = (
            len(chat_analysis.SYSTEM) + len(chat_analysis.build_safety_prompt(chat, writer["to"]))
        ) / 4
        jobs = [(read, 1100), *[(short, 250)] * (1 + len(writer["asks"]))]
        # Beside everything Gemma is asked for, but not beside a correction.
        total += Meter(0).cost(CHECKER, check, 40) * len(jobs)
        calls += len(jobs)
        # One correction for each request, at most, after its answer.
        fix = (len(mending.SYSTEM) + len(mending.ASK) + 1500) / 4
        jobs += [(fix, 250)] * len(jobs)
        for model in (OPENAI, READER):
            total += sum(Meter(0).cost(model, *job) for job in jobs)
            calls += len(jobs)
    return total * rounds, calls * rounds


async def before_spending(args: argparse.Namespace) -> None:
    """Whether both sides can be asked, before either is paid for. Free: at
    Amazon only the project's setting is read."""
    for side in SIDES:
        try:
            use(side, args.region, args.key_file)
        except (OSError, ValueError) as exc:
            raise Stopped(f"no key could be read: {type(exc).__name__}") from None
        wrong = text_model.problem()
        if wrong:
            raise Stopped(wrong)
        now = text_model.settings()
        if now.amazon:
            try:
                await text_model.bedrock.ready(now.url, now.key)
            except text_model.bedrock.BedrockError as exc:
                raise Stopped(str(exc)) from None


async def run(args: argparse.Namespace) -> None:
    meter = Meter(args.limit)
    make = text_model._make_client
    text_model._make_client = lambda *a: Metered(make(*a), meter)
    rounds: dict[str, list[dict[str, Any]]] = {side: [] for side in SIDES}
    try:
        await before_spending(args)
        for _ in range(args.rounds):
            for name, writer in WRITERS.items():
                made = {}
                for side in SIDES:
                    use(side, args.region, args.key_file)
                    made[side] = await one_round(name, writer)
                # Both or neither, so that what is left out gives nothing away.
                for side, done in made.items():
                    rounds[side].append(done)
                print(f"{name}: ${meter.spent:.3f} so far")
    except Stopped as exc:
        print(exc)
    finally:
        text_model._make_client = make
    args.out.mkdir(parents=True, exist_ok=True)
    dice = random.Random(args.seed)
    pick, pick_key = to_pick(rounds, dice)
    check, check_key = to_check(rounds, dice)
    for file, text in {
        "pick.md": pick,
        "check.md": check,
        "counts.md": counted(rounds),
        "key.json": json.dumps({"pick": pick_key, "check": check_key}, indent=1),
        "all.json": json.dumps(rounds, ensure_ascii=False, indent=1),
    }.items():
        (args.out / file).write_text(text, encoding="utf-8")
    failed = [f"{side}: {why}" for side, r in rounds.items() for x in r for why in x["failed"]]
    print(f"Spent about ${meter.spent:.2f} on {dict(meter.calls)}. Failed: {failed or 'none'}. See {args.out}")


def with_writer(path: Path) -> None:
    """Adds a made-up writer from a file of one's own, such as one who types as
    the person judging does, which has no place in a public repository:
    {"name": ..., "to": ..., "chat": [[days ago, 1 when the writer's, words]], "asks": [...]}."""
    more = json.loads(path.read_text(encoding="utf-8-sig"))
    WRITERS[more["name"]] = {
        "to": more["to"], "chat": [tuple(line) for line in more["chat"]], "asks": list(more["asks"])
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--run", action="store_true", help="ask the models, which costs money")
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--limit", type=float, default=2.00, help="dollars")
    parser.add_argument("--writer", type=Path, help="one more made-up writer, from a JSON file")
    parser.add_argument("--region", default="us-east-2")
    parser.add_argument("--key-file", type=Path, default=Path.home() / "diadi-bedrock-key.txt")
    parser.add_argument("--out", type=Path, default=Path.home() / "diadi-writing-eval")
    parser.add_argument("--seed", type=int, default=random.randrange(10**6))
    args = parser.parse_args()
    moments.now = lambda: NOW
    if args.writer:
        with_writer(args.writer)
    dollars, calls = estimate(args.rounds)
    print(f"At most {calls} calls, about ${dollars:.2f}; it stops before ${args.limit:.2f}")
    if not args.run:
        print("Nothing was asked. Add --run to ask the models.")
        return
    try:
        from dotenv import load_dotenv

        load_dotenv()
    except ImportError:
        pass
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
