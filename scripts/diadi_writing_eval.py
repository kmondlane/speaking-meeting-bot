"""Are the insights good, and do the messages sound like the person writing?

PAID, so it only counts until told otherwise. Made-up chats by four made-up
writers go through Diadi's own prompts and checks, once with today's model at
OpenAI and once with Gemma at Amazon Bedrock, several times each:

    python scripts/diadi_writing_eval.py                  # what it would cost
    python scripts/diadi_writing_eval.py --run            # ask the models

It needs OPENAI_API_KEY, DIADI_BEDROCK_PROJECT and a short-term Bedrock key
in a file (--key-file, read again before every call, because such keys end
within minutes; kept outside this public repository). No database is opened and nothing real is read. It stops before
passing --limit dollars. In --out it leaves:

- pick.md: pairs with the writers' own words above them and the models' names
  left out, for one person to choose from. About ten minutes.
- check.md: every insight with the messages it cites, to mark true, supported
  and useful, and every message to send, to mark for what the chat doesn't say.
  Models left out here too.
- key.json: which was which. Open it last.
- counts.md: what code can count: answers that failed, messages Diadi's checks
  dropped or never got, message numbers in the text, and how near each message comes to its
  writer's length, capitals, full stops, exclamation marks, emoji and words.

Counting can't say whether a message sounds like someone: pick.md is for that.
Four writers by one author are a small test, and none of them is you.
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

from core import chat_analysis, keep_rules, message_drafts, moments, personal  # noqa: E402
from utils import text_model  # noqa: E402

NOW = datetime(2026, 12, 29, 17, tzinfo=timezone.utc)
READER, CHECKER = "google.gemma-4-31b", "google.gemma-4-26b-a4b"
OPENAI = text_model.DEFAULT_MODEL
# Dollars per million tokens, in and out. OpenAI's list price for its model;
# Amazon's for the reader. The checker's is a guess on the high side.
PRICES = {OPENAI: (2.50, 10.00), READER: (0.14, 0.40), CHECKER: (0.28, 0.80)}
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


class OverLimit(RuntimeError):
    pass


class Meter:
    """Counts what is spent, and refuses a call that could pass the limit."""

    def __init__(self, limit: float) -> None:
        self.limit, self.spent, self.calls = limit, 0.0, Counter()

    def cost(self, model: str, sent: float, got: float) -> float:
        price = PRICES[model]
        return (sent * price[0] + got * price[1]) / 1_000_000

    def before(self, body: dict[str, Any]) -> None:
        words = sum(len(m["content"]) for m in body["messages"])
        most = body.get("max_tokens") or body.get("max_completion_tokens") or 0
        # Three characters a token is more than English or Spanish needs.
        if self.spent + self.cost(body["model"], words / 3, most) > self.limit:
            raise OverLimit(f"stopped at ${self.spent:.2f}, before passing the limit")

    def after(self, model: str, usage: Any) -> None:
        self.calls[model] += 1
        self.spent += self.cost(model, usage.prompt_tokens, usage.completion_tokens)


class Metered:
    """The real client, with the meter in front of it."""

    def __init__(self, real: Any, meter: Meter) -> None:
        self._real, self._meter = real, meter
        self.chat = self.completions = self

    async def __aenter__(self) -> "Metered":
        await self._real.__aenter__()
        return self

    async def __aexit__(self, *why: Any) -> None:
        await self._real.__aexit__(*why)

    async def create(self, **body: Any) -> Any:
        self._meter.before(body)
        answer = await self._real.chat.completions.create(**body)
        self._meter.after(body["model"], answer.usage)
        return answer


def use(side: str, region: str, key_file: Path) -> None:
    """Point Diadi's own settings at one side or the other."""
    for name in (*SIDES["gemma"], "DIADI_TEXT_MODEL_URL", "DIADI_TEXT_MODEL_KEY"):
        os.environ.pop(name, None)
    os.environ.pop("DIADI_ANALYSIS_MODEL", None)
    os.environ.update(SIDES[side])
    if side == "gemma":
        os.environ["DIADI_TEXT_MODEL_URL"] = f"https://bedrock-mantle.{region}.api.aws/openai/v1"
        os.environ["DIADI_TEXT_MODEL_KEY"] = key_file.read_text(encoding="utf-8").strip()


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
            if isinstance(answer, OverLimit):
                raise answer
        result = chat_analysis._settle(*answers, ids)
    found = len(result["suggestions"])
    chat_analysis._goal_rules(result, window, name)
    chat_analysis._draft_rules(result, window, name)
    keep_rules.apply(result, window, name)
    keep_rules.standing(result, window)
    result["dropped"] = found - len(result["suggestions"])
    return result


async def one_round(name: str, writer: dict[str, Any]) -> dict[str, Any]:
    """Everything Diadi would write for one writer: points and messages."""
    chat, to = chat_of(writer), writer["to"]
    out: dict[str, Any] = {"writer": name, "points": [], "messages": [], "failed": [], "dropped": 0, "empty": 0}

    async def tried(what: str, asked: Any) -> Any:
        try:
            return await asked
        except OverLimit:
            raise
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
    """Pairs from the first round, each side's name left out."""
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
        lines += ["", f"## Writing to {writer['to']}", "", "Their own messages:", ""]
        lines += [f"> {text}  " for _, mine, text in writer["chat"] if mine]
        pairs = [("Insight", "points", "insight"), *((f"Asked for: {a}", "messages", a) for a in writer["asks"])]
        for title, where, which in pairs:
            number += 1
            order = list(rounds)
            dice.shuffle(order)
            lines += ["", f"**{number}. {title}**", ""]
            for letter, side in zip("AB", order, strict=False):
                made = first[side].get(name, {}).get(where, [])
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
        check = len(chat_analysis.build_safety_prompt(chat, writer["to"])) / 4
        jobs = [(read, 1100), *[(short, 250)] * (1 + len(writer["asks"]))]
        for model in (OPENAI, READER):
            total += sum(Meter(0).cost(model, *job) for job in jobs)
            calls += len(jobs)
        total += Meter(0).cost(CHECKER, check, 40)
        calls += 1
    return total * rounds, calls * rounds


async def run(args: argparse.Namespace) -> None:
    meter = Meter(args.limit)
    make = text_model._make_client
    text_model._make_client = lambda *a: Metered(make(*a), meter)
    rounds: dict[str, list[dict[str, Any]]] = {side: [] for side in SIDES}
    try:
        for _ in range(args.rounds):
            for name, writer in WRITERS.items():
                for side in SIDES:
                    use(side, args.region, args.key_file)
                    rounds[side].append(await one_round(name, writer))
                    print(f"{side}, {name}: ${meter.spent:.3f} so far")
    except OverLimit as exc:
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


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--run", action="store_true", help="ask the models, which costs money")
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--limit", type=float, default=2.00, help="dollars")
    parser.add_argument("--region", default="us-east-2")
    parser.add_argument("--key-file", type=Path, default=Path.home() / "diadi-bedrock-key.txt")
    parser.add_argument("--out", type=Path, default=Path.home() / "diadi-writing-eval")
    parser.add_argument("--seed", type=int, default=random.randrange(10**6))
    args = parser.parse_args()
    moments.now = lambda: NOW
    dollars, calls = estimate(args.rounds)
    print(f"{calls} calls, about ${dollars:.2f}; it stops before ${args.limit:.2f}")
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
