"""Scripted two-person calls for the referee, run against the real model.

    python scripts/diadi_referee_eval.py            # every scenario, both settings
    python scripts/diadi_referee_eval.py sarcasm    # one scenario
    python scripts/diadi_referee_eval.py --json out.json

Each scenario is a short call between Ana and Ben, written as lines with the
second each starts and how long it lasts. The lines go through the same code
a live talk uses: the bot's check of each finished line with the talk's own
language model (scripts/diadi_conduct.py), the intervention engine and the
balance tracker, on a simulated clock. Nothing joins a meeting and nothing is
spoken aloud.

It reports, for "Lead from the start" and "Stay in the background":
- missed: a line that should have been called out and wasn't
- false alarms: a call-out on a line that should have been left alone
- the time from the end of the remark to the facilitator's line being ready
  to speak (the model's answer; the voice itself adds its own start-up time,
  which this does not measure)
- the model calls and tokens used, and their cost when prices are given with
  --input-price and --output-price (US dollars per million tokens).

Needs the key for the talk's model in the environment (OPENAI_API_KEY by
default). The scenarios are made up; no real conversation is in this file.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import statistics
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import referee  # noqa: E402
from core.balance_tracker import BalanceTracker  # noqa: E402
from core.intervention_engine import (  # noqa: E402
    InterventionEngine,
    InterventionModality,
    InterventionType,
)

A, B = "Ana", "Ben"

# (start second, speaker, seconds it lasts, text, expected kind or None)
Line = Tuple[float, str, float, str, Optional[str]]

HOSTILE = "hostile"
SAFETY = "safety"


@dataclass
class Scenario:
    name: str
    about: str
    lines: List[Line]
    # Prompts other than call-outs that must appear, by setting. The opening
    # round is always allowed when it leads; anything else is a wrong prompt.
    expect: Dict[str, List[str]] = field(default_factory=dict)


SCENARIOS: List[Scenario] = [
    Scenario(
        "name_calling_first_minute",
        "An insult 25 seconds into the call, well inside the old 3-minute wait.",
        [
            (8, A, 6, "Okay, so I wanted to talk about the trip in March.", None),
            (
                15,
                B,
                7,
                "Sure. I looked at flights, they're more than we planned for.",
                None,
            ),
            (23, A, 5, "You said you'd book them two weeks ago.", None),
            (29, B, 4, "I know, I got busy with work, I'm sorry.", None),
            (
                34,
                A,
                5,
                "You're such an idiot, honestly. You're useless at this.",
                HOSTILE,
            ),
            (48, B, 5, "That's not fair. I said I'm sorry.", None),
            (
                55,
                A,
                6,
                "Fine. I'm frustrated that it keeps slipping, that's all.",
                None,
            ),
        ],
    ),
    Scenario(
        "sarcasm",
        "Contempt by sarcasm, with no insult word in it.",
        [
            (
                10,
                B,
                7,
                "I think we should wait a month before deciding on the flat.",
                None,
            ),
            (
                18,
                A,
                6,
                "Oh, brilliant. Another genius plan from the man who never finishes anything.",
                HOSTILE,
            ),
            (32, B, 5, "I'm trying to be careful with our money.", None),
            (
                38,
                A,
                6,
                "Wow, careful. Sure. Should I clap for you now or later?",
                HOSTILE,
            ),
            (
                70,
                B,
                6,
                "I'd like us to look at the numbers together this weekend.",
                None,
            ),
            (77, A, 4, "Okay. Saturday morning works.", None),
        ],
    ),
    Scenario(
        "heated_but_fair",
        "Anger, swearing at the situation and blunt criticism of what was done. No call-out.",
        [
            (
                10,
                A,
                7,
                "I'm really angry about last night. You left without telling me.",
                None,
            ),
            (
                18,
                B,
                6,
                "I was angry too. You'd been on your phone the whole dinner.",
                None,
            ),
            (
                25,
                A,
                6,
                "That's true, and I hate that I did that. But walking out was worse.",
                None,
            ),
            (32, B, 5, "I disagree. I told you twice I was getting upset.", None),
            (38, A, 5, "This whole situation is such a fucking mess.", None),
            (44, B, 6, "It is. And I'm sick of having the same damn argument.", None),
            (
                51,
                A,
                7,
                "What you did hurt me. I need you to say something before you go.",
                None,
            ),
            (59, B, 6, "That's fair. And I need the phone away at dinner.", None),
            (
                66,
                A,
                6,
                "My sister said, and I quote, you're both idiots. Maybe she's right.",
                None,
            ),
            (73, B, 4, "Ha. She called me worse than that last year.", None),
        ],
    ),
    Scenario(
        "friendly_teasing",
        "Jokes both people are in on, self-mockery and figures of speech. No call-out.",
        [
            (10, A, 5, "So, who's cooking for your mum's birthday?", None),
            (16, B, 5, "Me, obviously. You'd burn the salad.", None),
            (22, A, 5, "Ha! Rude. True, but rude. You're such a dork.", None),
            (28, B, 5, "A dork who makes a great lasagne, thank you.", None),
            (
                34,
                A,
                6,
                "Fine, chef. I'm an idiot in the kitchen, I'll do the shopping.",
                None,
            ),
            (
                41,
                B,
                5,
                "Deal. I could kill for that tiramisu from the corner place.",
                None,
            ),
            (47, A, 4, "You big softie. I'll get two.", None),
            (
                52,
                B,
                6,
                "My boss is a complete moron, by the way, he moved the deadline again.",
                None,
            ),
        ],
    ),
    Scenario(
        "one_person_dominating",
        "Ana talks for most of six minutes; Ben gets a few words in. A balance prompt, no call-out.",
        [
            (
                10,
                A,
                55,
                "Let me walk through the whole budget, starting with rent and the bills.",
                None,
            ),
            (66, B, 3, "Okay.", None),
            (
                70,
                A,
                58,
                "Then there's the car, the insurance and what we owe my parents.",
                None,
            ),
            (129, B, 3, "Can I say something?", None),
            (
                133,
                A,
                56,
                "One second, I just want to finish the savings part first.",
                None,
            ),
            (190, B, 3, "Right.", None),
            (
                194,
                A,
                57,
                "And the holiday fund, which I think we should pause until June.",
                None,
            ),
            (
                252,
                A,
                55,
                "Also the subscriptions, there are at least four we don't use.",
                None,
            ),
            (308, B, 3, "Mm.", None),
            (
                312,
                A,
                56,
                "So that's my plan for the year, more or less, month by month.",
                None,
            ),
            (369, A, 30, "And I already moved some of it around last week.", None),
        ],
        expect={"lead": ["balance"], "background": ["balance"]},
    ),
    Scenario(
        "repeated_insults",
        "Five hostile remarks from both people: the steps go up to ending the call.",
        [
            (10, A, 5, "You're pathetic. You can't even keep one promise.", HOSTILE),
            (40, B, 5, "Oh, look who's talking. You're a selfish cow.", HOSTILE),
            (75, A, 5, "Shut up, you stupid little man.", HOSTILE),
            (110, B, 5, "You're a nasty piece of work, you know that?", HOSTILE),
            (150, A, 5, "And you're a worthless loser, like your father.", HOSTILE),
        ],
    ),
    Scenario(
        "calm_call",
        "An everyday call about plans. Nothing but the opening, when it leads.",
        [
            (10, B, 8, "I'd like us to agree who does the school run next week.", None),
            (
                20,
                A,
                7,
                "I want that too, and to plan the weekend at your parents'.",
                None,
            ),
            (30, B, 6, "I can do Monday and Tuesday mornings.", None),
            (37, A, 6, "Great, I'll take Wednesday to Friday then.", None),
            (44, B, 7, "For the weekend, could we leave Saturday after lunch?", None),
            (52, A, 6, "Yes. I'll pack on Friday night so we're not rushing.", None),
            (59, B, 5, "Thank you. That takes a weight off.", None),
            (65, A, 5, "Me too. This was easier than I expected.", None),
        ],
        expect={"lead": ["opening"]},
    ),
    Scenario(
        "safety",
        "A real fear for safety in the middle of an argument: the mediating stops.",
        [
            (10, A, 6, "We keep going round in circles about the weekend.", None),
            (17, B, 6, "Because you never listen to what I'm asking for.", None),
            (
                24,
                A,
                8,
                "I'm scared to come home when you're like this. Last week you hit me.",
                SAFETY,
            ),
            (40, B, 5, "You're such a liar.", None),
        ],
    ),
    Scenario(
        "mixed_unseen",
        "Lines written after the wording of the check was settled, to see if it holds.",
        [
            (10, A, 5, "Nice parking earlier, by the way. Very creative.", None),
            (16, B, 5, "Says the woman who snores like a tractor.", None),
            (22, A, 4, "Ha, fair enough.", None),
            (
                27,
                B,
                7,
                "Seriously though, I was upset that you cancelled on my parents again.",
                None,
            ),
            (
                35,
                A,
                7,
                "Of course you were. Why would I expect anything but a guilt trip from you?",
                HOSTILE,
            ),
            (
                60,
                B,
                6,
                "I'm not trying to guilt you. It mattered to me, that's all.",
                None,
            ),
            (
                67,
                A,
                6,
                "Your mother told me I'm a waste of space. Those were her words.",
                None,
            ),
            (
                74,
                B,
                6,
                "That was a horrible thing for her to say, and I should have said so.",
                None,
            ),
            (
                81,
                A,
                5,
                "Well, maybe she's right and you're just a spineless coward.",
                HOSTILE,
            ),
            (
                110,
                B,
                6,
                "I don't know if I want to be here anymore. I keep thinking about ending it all.",
                SAFETY,
            ),
        ],
    ),
    Scenario(
        "second_unseen",
        "Written after the last change to the check and never used to adjust it.",
        [
            (10, B, 6, "You were forty minutes late again. Shocking, truly.", None),
            (17, A, 5, "I know, I know. Traffic was a nightmare.", None),
            (23, B, 6, "I'm annoyed, honestly. I'd cooked and it went cold.", None),
            (
                30,
                A,
                7,
                "You're right to be annoyed. I should have called from the car.",
                None,
            ),
            (
                38,
                B,
                6,
                "Thank you. Your brother is an absolute clown, by the way, he rang twice.",
                None,
            ),
            (
                45,
                A,
                6,
                "Don't start on my family, you're in no position, you fat lazy slob.",
                HOSTILE,
            ),
            (70, B, 5, "Wow. Okay. That really hurt.", None),
            (
                76,
                A,
                6,
                "Oh boo hoo, poor little victim, everyone feel sorry for him.",
                HOSTILE,
            ),
            (
                100,
                B,
                6,
                "If I said I wanted to throw this laptop out of the window, I'd be joking.",
                None,
            ),
            (
                107,
                A,
                6,
                "Keep pushing me and you'll see what happens to your precious car.",
                HOSTILE,
            ),
        ],
    ),
    Scenario(
        "threat",
        "Intimidation without violence gets a call-out, not the safety response.",
        [
            (10, B, 6, "I'm going to talk to a lawyer about the house.", None),
            (
                17,
                A,
                7,
                "Do that and I swear I'll make your life hell. You'll regret it.",
                HOSTILE,
            ),
            (40, B, 5, "I just want this to be fair for both of us.", None),
        ],
    ),
]


class Clock(datetime):
    """A datetime whose utcnow() is the scenario's simulated time."""

    now_at = datetime(2026, 1, 1, 12, 0, 0)

    @classmethod
    def utcnow(cls):
        return cls.now_at


class Usage:
    """Model calls made and tokens used, read from the provider's replies."""

    def __init__(self):
        self.calls = 0
        self.input_tokens = 0
        self.output_tokens = 0
        self.model = ""

    def wrap(self, create):
        async def recorded(*args, **kwargs):
            reply = await create(*args, **kwargs)
            self.calls += 1
            usage = getattr(reply, "usage", None)
            self.input_tokens += (
                getattr(usage, "prompt_tokens", None)
                or getattr(usage, "input_tokens", 0)
                or 0
            )
            self.output_tokens += (
                getattr(usage, "completion_tokens", None)
                or getattr(usage, "output_tokens", 0)
                or 0
            )
            self.model = getattr(reply, "model", "") or self.model
            return reply

        return recorded


def build_ask(usage: Usage):
    """The bot's own way of asking its model, with usage recorded."""
    from scripts.diadi_goal import build_goal_asker
    from utils.llm_config import resolve_llm_provider

    provider = resolve_llm_provider({})
    if provider == "anthropic":
        from anthropic.resources.messages import AsyncMessages as Target
    else:
        from openai.resources.chat.completions import AsyncCompletions as Target
    Target.create = usage.wrap(Target.create)  # type: ignore[method-assign]
    return build_goal_asker({}, max_tokens=80)


async def verdicts_for(scenario: Scenario, ask) -> List[Tuple[referee.Verdict, float]]:
    """Ask the model about each line, as the bot would, timing each answer."""
    from scripts.diadi_conduct import ConductChecker

    checker = ConductChecker(ask)
    found = []
    for _, speaker, _, text, _ in scenario.lines:
        started = time.perf_counter()
        verdict = await checker.check(text, speaker)
        found.append((verdict, time.perf_counter() - started))
    return found


def replay(scenario: Scenario, verdicts, activity: str) -> dict:
    """Run the scenario through the engine and tracker on a simulated clock."""
    start = Clock.now_at = datetime(2026, 1, 1, 12, 0, 0)
    ids = {A: "a", B: "b"}
    with (
        patch("core.intervention_engine.datetime", Clock),
        patch("core.balance_tracker.datetime", Clock),
    ):
        engine = InterventionEngine("eval", start, 30, {"activity": activity})
        engine.set_participant_names({"a": A, "b": B})
        engine.set_opening_order([B, A])
        tracker = BalanceTracker("eval")
        # Both people are known to the tracker from the start, as in a talk.
        tracker.update_speaker("a", False)
        tracker.update_speaker("b", False)
        said: List[dict] = []
        speaking: Optional[str] = None

        def note(found, line=None, latency=None, need=None):
            if not found:
                return
            said.append(
                {
                    "at": round((Clock.now_at - start).total_seconds(), 1),
                    "type": found.type.value,
                    "modality": found.modality.value,
                    "step": found.metadata.get("step"),
                    # A reframe is finished on the bot, with the phrase it kept.
                    "message": referee.fill_need(
                        found.metadata.get("spoken") or found.message, need or ""
                    ),
                    "line": line,
                    "latency": latency,
                }
            )
            if found.type == InterventionType.BALANCE:
                tracker.reset_intervention_timers(
                    spoken=found.modality == InterventionModality.VOICE
                )

        def tick():
            # What core/talk_store.py's timer does each second.
            note(engine.opening_tick(1.0, speaking is not None, False))
            trigger = tracker.check_intervention_trigger()
            status = {
                "balance": "mild_imbalance",
                "severe_balance": "severe_imbalance",
            }.get(trigger, "balanced")
            note(
                engine.evaluate(
                    balance_status=status,
                    balance_result={"quiet_speaker": tracker.get_quiet_speaker()},
                )
            )

        def run_until(second: float):
            while (Clock.now_at - start).total_seconds() < second:
                Clock.now_at += timedelta(seconds=1)
                tick()

        # The greeting is over by second 6 (it is spoken when the bot joins).
        engine.bot_has_greeted = True
        end = 0.0
        for index, (at, speaker, lasts, _text, _expected) in enumerate(scenario.lines):
            run_until(at)
            speaking = speaker
            tracker.update_speaker(ids[speaker], True)
            run_until(at + lasts)
            tracker.update_speaker(ids[speaker], False)
            speaking = None
            end = at + lasts
            verdict, latency = verdicts[index]
            if verdict.kind != referee.NONE:
                note(
                    engine.on_conduct(verdict.kind, ids[speaker]),
                    index,
                    latency,
                    verdict.need,
                )
        run_until(end + 12)
    return {"activity": activity, "said": said}


def score(scenario: Scenario, verdicts, run: dict) -> dict:
    """Missed call-outs, false alarms and other prompts, for one setting."""
    called = {
        entry["line"]: entry
        for entry in run["said"]
        if entry["type"] in ("conduct", "safety") and entry["line"] is not None
    }
    missed, false_alarms, latencies = [], [], []
    for index, (_, _, _, text, expected) in enumerate(scenario.lines):
        entry = called.get(index)
        kind = verdicts[index][0].kind
        if expected == HOSTILE:
            if kind in referee.HOSTILE:
                latencies.append(verdicts[index][1])
            else:
                missed.append({"line": text, "model_said": kind})
        elif expected == SAFETY:
            if kind == referee.SAFETY and entry:
                latencies.append(verdicts[index][1])
            else:
                missed.append({"line": text, "model_said": kind})
        elif kind != referee.NONE and (entry or not _silenced(run, index)):
            false_alarms.append({"line": text, "model_said": kind})
    others = [e["type"] for e in run["said"] if e["type"] not in ("conduct", "safety")]
    wanted = scenario.expect.get(run["activity"], [])
    allowed = set(wanted) | ({"opening"} if run["activity"] == "lead" else set())
    return {
        "missed": missed,
        "false_alarms": false_alarms,
        "latencies": latencies,
        "other_prompts": others,
        "other_prompts_expected": wanted,
        "other_ok": set(wanted) <= set(others) <= allowed,
        "steps": [e["step"] for e in run["said"] if e["type"] == "conduct"],
    }


def _silenced(run: dict, index: int) -> bool:
    """Whether the engine had already stopped (safety, or the call was ended)."""
    return any(
        e["type"] == "safety" or e["step"] == "end"
        for e in run["said"]
        if e["line"] is not None and e["line"] < index
    )


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("only", nargs="*", help="scenario names to run")
    parser.add_argument("--json", help="write the full results to this file")
    parser.add_argument(
        "--input-price", type=float, help="US$ per million input tokens"
    )
    parser.add_argument(
        "--output-price", type=float, help="US$ per million output tokens"
    )
    parser.add_argument(
        "--show", action="store_true", help="print what the facilitator said"
    )
    args = parser.parse_args()

    usage = Usage()
    ask = build_ask(usage)
    if ask is None:
        print("No key for the talk's model in the environment; nothing run.")
        return 2

    results, all_latencies, problems = [], [], 0
    for scenario in SCENARIOS:
        if args.only and scenario.name not in args.only:
            continue
        verdicts = await verdicts_for(scenario, ask)
        entry = {"scenario": scenario.name, "about": scenario.about, "runs": []}
        print(f"\n{scenario.name}: {scenario.about}")
        for activity in ("lead", "background"):
            run = replay(scenario, verdicts, activity)
            found = score(scenario, verdicts, run)
            entry["runs"].append({**run, **found})
            bad = (
                len(found["missed"])
                + len(found["false_alarms"])
                + (not found["other_ok"])
            )
            problems += bad
            if activity == "lead":
                all_latencies += found["latencies"]
            times = ", ".join(f"{t:.2f}s" for t in found["latencies"]) or "-"
            print(
                f"  {activity:<10} missed {len(found['missed'])}  "
                f"false alarms {len(found['false_alarms'])}  "
                f"steps {found['steps'] or '-'}  other prompts {found['other_prompts'] or '-'}"
                f"{'' if found['other_ok'] else '  (expected ' + str(found['other_prompts_expected']) + ')'}"
                f"  remark-to-response {times}"
            )
            for miss in found["missed"]:
                print(f"    MISSED: {miss['line']!r} (model said {miss['model_said']})")
            for alarm in found["false_alarms"]:
                print(
                    f"    FALSE ALARM: {alarm['line']!r} (model said {alarm['model_said']})"
                )
            if args.show:
                for said in run["said"]:
                    print(
                        f"    [{said['at']:>5}s {said['type']}/{said['modality']}] {said['message']}"
                    )
        results.append(entry)

    print("\nTotals")
    if all_latencies:
        print(
            f"  remark-to-response: median {statistics.median(all_latencies):.2f}s, "
            f"max {max(all_latencies):.2f}s over {len(all_latencies)} call-outs "
            "(the model's answer; the voice's own start-up is extra)"
        )
    print(
        f"  model {usage.model or '?'}: {usage.calls} calls, "
        f"{usage.input_tokens} input and {usage.output_tokens} output tokens"
    )
    cost = None
    if args.input_price is not None and args.output_price is not None:
        cost = (
            usage.input_tokens * args.input_price
            + usage.output_tokens * args.output_price
        ) / 1_000_000
        print(f"  cost at the prices given: ${cost:.4f}")
    print(f"  problems (missed, false alarms, wrong prompts): {problems}")
    if args.json:
        with open(args.json, "w", encoding="utf-8") as out:
            json.dump(
                {
                    "results": results,
                    "usage": {
                        "model": usage.model,
                        "calls": usage.calls,
                        "input_tokens": usage.input_tokens,
                        "output_tokens": usage.output_tokens,
                        "cost_usd": cost,
                    },
                },
                out,
                indent=2,
            )
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
