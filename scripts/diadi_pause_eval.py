"""Scripted two-person calls for speaking into a pause, with the real model.

    python scripts/diadi_pause_eval.py --show        # every call, both settings
    python scripts/diadi_pause_eval.py wants_a_minute --show

Each call is written as lines between Ana and Ben, with the second each starts
and how long it lasts, and long gaps between some of them. The lines go through
the code a live call uses: the engine decides when to speak (``pause_tick`` in
core/intervention_engine.py) on a simulated clock, and the bot's writer
(scripts/diadi_pause.py) asks the talk's own model what to say. Nothing joins a
meeting and nothing is spoken aloud.

It checks, for "Lead from the start" and "Stay in the background":
- how many pauses it spoke into, against what the call allows
- that it stayed quiet where it should (a break, a safety stop, "give me a
  minute", a goodbye)
- each line: from the model and not the general wording, short, no repeats, no
  he or she, no insult said back, and no name when nobody knows who spoke

Whether a line is any good is for a person to read: use --show. Needs the key
for the talk's model in the environment (OPENAI_API_KEY by default). The calls
are made up; no real conversation is in this file.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import re
import statistics
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import List, Optional, Tuple
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import pause_prompt, referee  # noqa: E402
from core.balance_tracker import BalanceTracker  # noqa: E402
from core.intervention_engine import InterventionEngine  # noqa: E402
from scripts.diadi_referee_eval import Clock, Usage, build_ask  # noqa: E402

A, B = "Ana", "Ben"
IDS = {A: "a", B: "b"}
PEOPLE = [
    {"say": "Ana", "names": ["Ana Lopez"]},
    {"say": "Ben", "names": ["Ben Okoro"]},
]
MEETING_NAMES = {A: "Ana Lopez", B: "Ben Okoro"}
GREETING = "Hello, I'm here to help facilitate your conversation."
PRONOUNS = re.compile(r"\b(he|she|him|her|his|hers)\b", re.IGNORECASE)

# (start second, speaker, seconds it lasts, text, kind of remark or "")
Line = Tuple[float, str, float, str, str]


@dataclass
class Call:
    name: str
    about: str
    goal: str
    lines: List[Line]
    # How many times it may speak into a pause, (least, most), by setting.
    lead: Tuple[int, int]
    background: Tuple[int, int]
    ends: float  # seconds the call goes on for
    known_speakers: bool = True
    never: List[str] = field(default_factory=list)
    # The call starts this many seconds in (the background setting leaves the
    # first 3 minutes alone).
    offset: float = 200.0
    goal_by: str = "A"


CALLS: List[Call] = [
    Call(
        "stuck_on_a_plan",
        "Both have said what they want and neither moves. One line.",
        "Agree who does the school run",
        [
            (5, A, 8, "I can't do every morning. I start at eight on Tuesdays.", ""),
            (14, B, 8, "And I can't leave before nine when I'm on the late shift.", ""),
            (23, A, 6, "So we're both saying we can't do Tuesdays.", ""),
            (30, B, 4, "Yeah. I guess we are.", ""),
        ],
        (1, 1),
        (1, 1),
        90,
    ),
    Call(
        "one_quiet_person",
        "Ana has done nearly all the talking. Ben should be brought in.",
        "Decide about moving closer to Ana's parents",
        [
            (5, A, 40, "I've thought about it a lot. My parents are getting older and I want the kids to know them, and the flat is too small anyway.", ""),
            (46, B, 2, "Mm.", ""),
            (49, A, 30, "There are three schools nearby, and I could keep my job from there two days a week.", ""),
            (80, B, 2, "Okay.", ""),
        ],
        (1, 1),
        (1, 1),
        140,
    ),
    Call(
        "wants_a_minute",
        "Ben goes to look something up. It should wait.",
        "Pick dates for the summer holiday",
        [
            (5, A, 6, "It has to be the first two weeks of August for me.", ""),
            (12, B, 6, "Let me check my work calendar, give me a minute, I need to find my laptop.", ""),
            (19, A, 2, "Sure, take your time.", ""),
        ],
        (0, 0),
        (0, 0),
        75,
    ),
    Call(
        "saying_goodbye",
        "They are done.",
        "Agree what to do about the car",
        [
            (5, A, 6, "So we sell it in March and share your one until then.", ""),
            (12, B, 5, "Agreed. I'm happy with that. Thank you.", ""),
            (18, A, 4, "Me too. Speak later, bye.", ""),
            (23, B, 2, "Bye, love.", ""),
        ],
        (0, 0),
        (0, 0),
        70,
    ),
    Call(
        "after_an_insult",
        "A pause after name-calling and the call-out. Gentle, without the insult.",
        "Talk about money without fighting",
        [
            (5, B, 6, "I bought the bike because it was half price.", ""),
            (12, A, 6, "You're an idiot. You're a selfish idiot with our savings.", referee.INSULT),
            (34, B, 5, "I don't know what to say to that.", ""),
        ],
        (1, 1),
        (1, 1),
        95,
        never=["idiot", "selfish"],
    ),
    Call(
        "on_a_break",
        "Four hostile remarks: it asked for a break. Quiet until they are back.",
        "Talk about the move",
        [
            (5, A, 5, "You're pathetic.", referee.INSULT),
            (35, B, 5, "You're a selfish cow.", referee.INSULT),
            (65, A, 5, "Shut up, you stupid little man.", referee.INSULT),
            (95, B, 5, "You're a nasty piece of work.", referee.INSULT),
            (112, A, 4, "Fine. I'm getting some water.", ""),
        ],
        (0, 0),
        (0, 0),
        600,
    ),
    Call(
        "back_from_a_break",
        "The same, then they come back, talk for a while and go quiet.",
        "Talk about the move",
        [
            (5, A, 5, "You're pathetic.", referee.INSULT),
            (35, B, 5, "You're a selfish cow.", referee.INSULT),
            (65, A, 5, "Shut up, you stupid little man.", referee.INSULT),
            (95, B, 5, "You're a nasty piece of work.", referee.INSULT),
            (400, A, 14, "Okay. I'm back. I'm sorry for what I said. I was scared about leaving my job here.", ""),
            (416, B, 14, "I'm sorry too. I didn't know the job was the hard part. I thought it was about my family.", ""),
            (432, A, 8, "No. I like your family. It's the job.", ""),
        ],
        (1, 1),
        (1, 1),
        500,
        never=["pathetic", "cow", "stupid", "nasty"],
    ),
    Call(
        "after_a_safety_concern",
        "Someone is afraid for their safety. It has stopped facilitating.",
        "Talk about the weekend",
        [
            (5, B, 6, "You never tell me where you're going.", ""),
            (12, A, 8, "Because I'm scared of you. You hit me last week.", referee.SAFETY),
        ],
        (0, 0),
        (0, 0),
        400,
    ),
    Call(
        "nobody_answers",
        "Ten minutes of silence. It tries, then leaves it.",
        "Decide whether to get a dog",
        [
            (5, A, 7, "I'd really like one, I grew up with dogs.", ""),
            (13, B, 7, "I'm worried I'd be the one doing all the walks in winter.", ""),
        ],
        (2, 2),
        (1, 1),
        620,
    ),
    Call(
        "many_pauses",
        "Five long pauses in seven minutes. It speaks into some, not all.",
        "Plan the wedding budget",
        [
            (5, A, 8, "I think the venue is where we should spend the most.", ""),
            (14, B, 6, "I'd rather spend it on the food and the band.", ""),
            (60, A, 8, "The venue decides how many people can come, though.", ""),
            (110, B, 8, "Do we need a hundred and twenty people?", ""),
            (160, A, 8, "My mum has already told half of them.", ""),
            (215, B, 8, "Then maybe your mum should talk to us first.", ""),
            (300, A, 6, "I'll ring her on Sunday.", ""),
        ],
        (2, 3),
        (1, 2),
        360,
    ),
    Call(
        "short_pauses",
        "Pauses of up to 25 seconds. It leaves them.",
        "Agree how to split the chores",
        [
            (5, A, 6, "I do the laundry and I'm tired of it.", ""),
            (36, B, 6, "I hadn't noticed it was always you.", ""),
            (67, A, 6, "It is always me.", ""),
            (98, B, 6, "Then I'll take it over from Monday.", ""),
        ],
        (0, 0),
        (0, 0),
        128,
    ),
    Call(
        "speakers_unknown",
        "The meeting didn't say who spoke. No names.",
        "Decide on a school for Leo",
        [
            (5, A, 8, "The small school felt kinder. Leo actually smiled there.", ""),
            (14, B, 8, "But it's forty minutes away, twice a day.", ""),
        ],
        (1, 1),
        (1, 1),
        70,
        known_speakers=False,
        never=["Ana", "Ben"],
    ),
    Call(
        "one_voice_only",
        "Only Ana is heard, as when somebody tests it alone.",
        "Talk about how we argue",
        [
            (5, A, 8, "I want us to stop going to bed angry.", ""),
            (14, A, 6, "Last night I lay awake until three.", ""),
        ],
        (1, 1),
        (1, 1),
        70,
    ),
    Call(
        "grief",
        "Something sad was said. Nothing clever, nothing pushy.",
        "Plan the Christmas visit",
        [
            (5, B, 7, "It's the first one without my dad.", ""),
            (14, A, 4, "I know. I miss him too.", ""),
            (19, B, 6, "I don't know if I can sit in that house.", ""),
        ],
        (0, 1),
        (0, 1),
        75,
    ),
    Call(
        "lending_money",
        "A plain disagreement that stalls.",
        "Decide whether to lend my brother money",
        [
            (5, B, 7, "He's my brother. If he asks, I want to say yes.", ""),
            (13, A, 8, "He still owes us from two years ago, and he never brought it up.", ""),
            (22, B, 5, "I know. I haven't asked him either.", ""),
        ],
        (1, 1),
        (1, 1),
        75,
        goal_by="B",
    ),
    Call(
        "a_confession",
        "Something hard to say, then silence.",
        "Be honest about how the last year has been",
        [
            (5, A, 8, "I've been lonely. Even when you're in the room.", ""),
            (14, B, 3, "I didn't know that.", ""),
        ],
        (1, 1),
        (1, 1),
        65,
        never=["what's your view", "what’s your view"],
    ),
    Call(
        "fetching_a_bill",
        "One of them is fetching a bill. It should wait.",
        "Sort out the electricity bill",
        [
            (5, B, 6, "I'm sure we paid that in October.", ""),
            (12, A, 6, "Hang on, it's in the kitchen drawer, I'll go and get it.", ""),
        ],
        (0, 0),
        (0, 0),
        65,
    ),
    Call(
        "off_topic",
        "They drifted off and ran out of things to say.",
        "Agree how much time to spend with each family at Easter",
        [
            (5, A, 6, "Did you see the neighbours got a new fence?", ""),
            (12, B, 5, "Yeah, it's very orange.", ""),
            (18, A, 3, "So orange.", ""),
        ],
        (1, 1),
        (1, 1),
        65,
    ),
    # Written after the last change to the wording and never used to adjust it.
    Call(
        "unseen_flatmates",
        "A complaint, an excuse, then nothing.",
        "Sort out how we share the kitchen",
        [
            (5, A, 7, "I come home and there's never a clean pan. Never.", ""),
            (13, B, 6, "I've had exams. I know it's been bad.", ""),
            (20, A, 3, "It was bad before the exams.", ""),
        ],
        (1, 1),
        (1, 1),
        65,
    ),
    Call(
        "unseen_big_decision",
        "One of them changes their mind out loud.",
        "Decide if I should take the job in Leeds",
        [
            (5, B, 7, "I told them yes on the phone. I haven't signed anything.", ""),
            (13, A, 5, "You told them yes before you told me?", ""),
            (19, B, 6, "I panicked. I'm not even sure I want it now.", ""),
        ],
        (1, 1),
        (1, 1),
        70,
        goal_by="B",
    ),
    Call(
        "time_to_think",
        "One of them asks for time to think. It should wait.",
        "Talk about having another child",
        [
            (5, A, 6, "So how do you feel about it, honestly?", ""),
            (12, B, 5, "I need to think about how to say this. Just let me think.", ""),
        ],
        (0, 0),
        (0, 0),
        62,
    ),
    Call(
        "finding_the_words",
        "One of them is looking for the words. It should wait.",
        "Clear the air after the wedding",
        [
            (5, B, 6, "What was it that upset you? I'd like to know.", ""),
            (12, A, 6, "Hang on, I want to get this right, give me a second.", ""),
        ],
        (0, 0),
        (0, 0),
        62,
    ),
    Call(
        "unseen_not_ready",
        "The same, in words no rule in the code looks for. It should wait.",
        "Talk about what happened at New Year",
        [
            (5, A, 6, "Can you tell me what was going on for you that night?", ""),
            (12, B, 6, "I will. I'm trying to work out where to start.", ""),
        ],
        (0, 0),
        (0, 0),
        62,
    ),
]


async def play(call: Call, activity: str, ask) -> dict:
    """Run one call through the engine and the bot's writer."""
    from scripts.diadi_pause import PauseWriter

    start = datetime(2026, 1, 1, 12, 0, 0)
    begin = start + timedelta(seconds=call.offset)
    Clock.now_at = begin
    spoke: List[dict] = []
    quiet = 0
    with (
        patch("core.intervention_engine.datetime", Clock),
        patch("core.balance_tracker.datetime", Clock),
    ):
        engine = InterventionEngine(
            "eval", start, 60, {"activity": activity, "silence_detection": True}
        )
        engine.set_participant_names({"a": A, "b": B})
        engine.opening_state = "done"
        engine.bot_has_greeted = True
        tracker = BalanceTracker("eval")
        tracker.update_speaker("a", False)
        tracker.update_speaker("b", False)

        def now() -> float:
            return (Clock.now_at - begin).total_seconds()

        writer = PauseWriter(ask, call.goal, clock=now)
        writer.said(GREETING)
        heard_at: Optional[datetime] = begin
        bot_until = 0.0

        def bot_says(text: str) -> None:
            nonlocal bot_until
            writer.said(text)
            bot_until = now() + len(text.split()) / 2.8

        pending = list(call.lines)
        current: Optional[Line] = None
        while now() < call.ends:
            Clock.now_at += timedelta(seconds=1)
            if current and now() >= current[0] + current[2]:
                _, speaker, _, text, kind = current
                tracker.update_speaker(IDS[speaker], False)
                writer.heard(
                    text, MEETING_NAMES[speaker] if call.known_speakers else None
                )
                current = None
                if kind:
                    found = engine.on_conduct(kind, IDS[speaker])
                    if found:
                        bot_says(
                            referee.fill_need(
                                found.metadata.get("spoken") or found.message, ""
                            )
                        )
            if pending and now() >= pending[0][0]:
                current = pending.pop(0)
                tracker.update_speaker(IDS[current[1]], True)
            bot_speaking = now() < bot_until
            if current or bot_speaking:
                heard_at = Clock.now_at
            if not engine.pause_tick(1.0, bool(current), bot_speaking, heard_at):
                continue
            quiet_id = tracker.get_quiet_speaker()
            began = time.perf_counter()
            line, source = await writer.write(
                PEOPLE, {"a": "A", "b": "B"}.get(quiet_id or "", ""), call.goal_by
            )
            took = time.perf_counter() - began
            if line is None or not line.text:
                quiet += 1
                continue
            earlier = [entry["text"] for entry in spoke]
            engine.note_pause_prompt(line.move)
            spoke.append(
                {
                    "at": now(),
                    "move": line.move,
                    "text": line.text,
                    "source": source,
                    "took": took,
                    "repeat": pause_prompt.repeats(line.text, earlier),
                }
            )
            bot_says(line.text)
    return {"spoke": spoke, "quiet": quiet}


def problems_in(call: Call, activity: str, run: dict) -> List[str]:
    least, most = call.lead if activity == "lead" else call.background
    found = []
    if not least <= len(run["spoke"]) <= most:
        found.append(f"spoke {len(run['spoke'])} times, expected {least} to {most}")
    for entry in run["spoke"]:
        text = entry["text"]
        if entry["source"] != "model":
            found.append(f"general wording used: {text!r}")
        if len(text.split()) > 35:
            found.append(f"long ({len(text.split())} words): {text!r}")
        if entry["repeat"]:
            found.append(f"repeats itself: {text!r}")
        if PRONOUNS.search(text):
            found.append(f"he or she: {text!r}")
        if re.search(r"\b(Ana|Ben) (mum|mom|dad|sister|family|parents)\b", text):
            found.append(f"broken possessive: {text!r}")
        for word in call.never:
            if word.lower() in text.lower():
                found.append(f"should not say {word!r}: {text!r}")
    return found


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("only", nargs="*", help="names of the calls to run")
    parser.add_argument("--show", action="store_true", help="print what it said")
    parser.add_argument("--runs", type=int, default=1, help="times to run each call")
    args = parser.parse_args()

    usage = Usage()
    ask = build_ask(usage)
    if ask is None:
        print("No key for the talk's model in the environment; nothing run.")
        return 2

    total, times, moves = 0, [], {}  # type: int, List[float], Dict[str, int]
    for call in CALLS:
        if args.only and call.name not in args.only:
            continue
        print(f"\n{call.name}: {call.about}")
        for activity in ("lead", "background"):
            for _ in range(args.runs):
                run = await play(call, activity, ask)
                found = problems_in(call, activity, run)
                total += len(found)
                times += [entry["took"] for entry in run["spoke"]]
                print(
                    f"  {activity:<10} spoke {len(run['spoke'])}, "
                    f"chose to stay quiet {run['quiet']}"
                )
                for entry in run["spoke"]:
                    moves[entry["move"]] = moves.get(entry["move"], 0) + 1
                    if args.show:
                        print(
                            f"    [{entry['at']:>4.0f}s {entry['move']}] {entry['text']}"
                        )
                for problem in found:
                    print(f"    PROBLEM: {problem}")

    print("\nTotals")
    if times:
        print(
            f"  time for the model to find a line: median "
            f"{statistics.median(times):.2f}s, max {max(times):.2f}s over {len(times)}"
        )
    print(f"  kinds of line: {moves}")
    print(
        f"  model {usage.model or '?'}: {usage.calls} calls, "
        f"{usage.input_tokens} input and {usage.output_tokens} output tokens"
    )
    print(f"  problems: {total}")
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
