"""Hundreds of made-up calls through the real gate, with everything that can go
on at once: people talking at all paces and over Diadi, call-outs, prompts,
answers, someone joining, a pause, a goodbye, and a safety concern.

What must hold in every one of them is checked, above all that the safety line
is said whole. The talk is random patterns of speech, no words; the seeds are
fixed, so a call that fails fails again. test_call_timings.py checks single
situations on the same clock.
"""

import asyncio
import random
import re

import pytest
from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    InterruptionFrame,
    LLMFullResponseEndFrame,
    LLMFullResponseStartFrame,
    LLMTextFrame,
    TTSSpeakFrame,
)
from pipecat.processors.frame_processor import FrameDirection

from core import referee
from tests.test_call_timings import (
    GREETING,
    JOINED,
    NOTICE,
    SAFETY,
    in_call,  # noqa: F401
)

CALLS = 2000
GROUPS = 8
TALK_SECS = 90
SAFETY_LINES = (referee.SAFETY_LINE, referee.SAFETY_LINE_SHORT)
GOODBYE = referee.line_for(referee.END, referee.INSULT)
WORDS_PER_SEC = 2.8
# A gap or 10 s without one, the voice's own delay, and a line before it ending.
SAFETY_WITHIN_SECS = 13.0


class Lost(list):
    """Where the words of a line that never starts go."""

    def append(self, text):
        pass


class Voice:
    """Closer to pipecat's than the one in test_call_timings.py: an answer comes
    word by word, is said by the sentence and is one stretch of speech; stopping
    it stops the model too; its reports take a moment to arrive; and with
    ``fails`` some lines never start."""

    def __init__(self, call, dice, fails=0.0):
        self.call, self.dice, self.fails = call, dice, fails
        self.lag = dice.choice([0, 0.005, 0.02, 0.05])
        self.words = ""  # of the sentence being written
        self.said = []  # [text, start, end, "whole" or "cut"]
        self.stretches, self.writing = [], None
        self.playing = self.model = None
        call.gate.push_frame = self.push
        call.gate.broadcast_interruption = self.interrupted

    async def push(self, frame, direction=FrameDirection.DOWNSTREAM):
        if direction != FrameDirection.DOWNSTREAM:
            return
        if isinstance(frame, InterruptionFrame):
            self.stop()
        elif isinstance(frame, LLMFullResponseStartFrame):
            self.writing = {"texts": [], "done": False}
        elif isinstance(frame, LLMTextFrame):
            if self.writing is None:
                self.writing = {"texts": [], "done": False}
            if self.writing not in self.stretches:
                self.stretches.append(self.writing)
            self.words += frame.text
            if self.words.rstrip()[-1:] in (".", "?", "!"):
                self.sentence()
            self.play()
        elif isinstance(frame, LLMFullResponseEndFrame) and self.writing:
            self.sentence()
            self.writing["done"] = True
            self.writing = None
        elif isinstance(frame, TTSSpeakFrame):
            self.stretches.append({"texts": [frame.text], "done": True})
            self.play()

    def sentence(self):
        if self.words.strip():
            self.writing["texts"].append(self.words.strip())
        self.words = ""

    def report(self, frame):
        asyncio.get_running_loop().call_later(
            self.lag, lambda: asyncio.ensure_future(self.call._report(frame))
        )

    async def interrupted(self):
        self.stop()
        self.stop_model()

    def play(self):
        if self.playing is None or self.playing.done():
            self.playing = asyncio.create_task(self._play())

    async def _play(self):
        while self.stretches:
            stretch, started = self.stretches[0], False
            if self.dice.random() < self.fails:
                self.stretches.pop(0)
                stretch["texts"] = Lost()
                continue
            while stretch["texts"] or not stretch["done"]:
                if not stretch["texts"]:
                    await asyncio.sleep(0.05)
                    continue
                text = stretch["texts"].pop(0)
                if not started:
                    await asyncio.sleep(self.dice.uniform(0.2, 1.2))
                line = [text, self.call.now(), None, "cut"]
                self.said.append(line)
                if not started:
                    started = True
                    self.report(BotStartedSpeakingFrame())
                try:
                    await asyncio.sleep(len(text.split()) / WORDS_PER_SEC)
                    line[3] = "whole"
                finally:
                    line[2] = self.call.now()
            if stretch in self.stretches:
                self.stretches.remove(stretch)
            if started:
                self.report(BotStoppedSpeakingFrame())

    def stop(self):
        self.stretches.clear()
        self.writing, self.words = None, ""
        if self.playing is not None and not self.playing.done():
            self.playing.cancel()
            self.playing = None
            if self.said and self.said[-1][3] == "cut":
                self.report(BotStoppedSpeakingFrame())

    def stop_model(self):
        if self.model is not None and not self.model.done():
            self.model.cancel()

    async def called_on(self, sentences):
        """Someone said "Diadi": what it was saying stops, and it answers."""
        thinking, between = self.dice.uniform(0.3, 3), self.dice.uniform(0.05, 1.5)
        self.stop_model()
        await asyncio.sleep(0)
        await self.call._hear(InterruptionFrame())

        async def write():
            try:
                await self.call._hear(LLMFullResponseStartFrame())
                await asyncio.sleep(thinking)
                for sentence in sentences:
                    for word in sentence.split():
                        await self.call._hear(LLMTextFrame(word + " "))
                        await asyncio.sleep(0.03)
                    await asyncio.sleep(between)
            finally:
                await self.call._hear(LLMFullResponseEndFrame())

        self.model = asyncio.create_task(write())


CHANCES = (
    ("safety", 0.7),
    ("joined", 0.6),
    ("answer", 0.9),
    ("answer", 0.5),
    ("call-out", 0.7),
    ("call-out", 0.5),
    ("time", 0.4),
    ("goodbye", 0.3),
    ("pause", 0.4),
)


def answer(line_id):
    return [f"First of {line_id}, okay.", "Then the rest."]


def one_call(seed, in_call, fails=0.0):  # noqa: F811
    """Play it: what was asked for ([when, what, its id]), and what was said."""
    dice, played = random.Random(seed), {}
    asked = played["asked"] = sorted(
        [dice.uniform(1, TALK_SECS), what, f"{what} {n}"]
        for n, (what, chance) in enumerate(CHANCES)
        if dice.random() < chance
    )

    async def scene(call):
        gate, voice = call.gate, Voice(call, dice, fails)
        played["voice"] = voice

        async def people():
            pause = played["pause"] = dice.choice([0.4, 0.8, 1.5, 3.0])
            while call.now() < TALK_SECS:
                await call.talk(dice.lognormvariate(0.6, 0.8))
                await asyncio.sleep(max(dice.lognormvariate(0, 0.8) * pause - 0.2, 0))

        talking = asyncio.create_task(people())
        await gate.greet(GREETING)
        for item in asked:
            when, what, line_id = item
            await asyncio.sleep(max(when - call.now(), 0))
            item[0] = call.now()
            if what == "safety":
                line = dice.choice(SAFETY_LINES)
                await gate.say(line, line_id=line_id, **SAFETY)
            elif what == "joined":
                await gate.say(JOINED, wait=True, keep=True)
            elif what == "answer":
                await voice.called_on(answer(line_id))
            elif what == "call-out":
                await gate.say(f"Hang on, {line_id}.", wait=True, soon=True, line_id=line_id)
            elif what == "time":
                await gate.say(f"Five minutes, {line_id}.", wait=True, line_id=line_id)
            elif what == "goodbye":
                await gate.say(GOODBYE, wait=True, closing=True, line_id=line_id)
            elif what == "pause":
                gate._state.pause(call.clock.now)
                await gate.stop_answering()
                asyncio.get_running_loop().call_later(
                    dice.uniform(1, 12),
                    lambda: gate._state.resume(call.clock.now),
                )
        await talking
        await asyncio.sleep(120)
        played["idle"] = gate._voice_idle() and not (gate._waiting or gate._answer)

    played["call"] = in_call(scene)
    return played


def seconds(line):
    return line[2] - line[1]


def what_went_wrong(played):
    said, asked = played["voice"].said, played["asked"]
    reports, wrong = played["call"].reports, []

    for when, what, line_id in asked:
        if what in ("safety", "call-out", "time", "goodbye"):
            told = [heard for name, heard in reports if name == line_id]
            if len(told) != 1:
                wrong.append(f"{line_id} was reported {len(told)} times")
        if what == "safety":
            lines = [line for line in said if line[0] in SAFETY_LINES]
            if [line[3] for line in lines] != ["whole"]:
                wrong.append(f"the safety line: {[line[3] for line in lines]}")
                continue
            if lines[0][1] - when > SAFETY_WITHIN_SECS:
                wrong.append(f"the safety line came after {lines[0][1] - when:.1f} s")
            if (line_id, True) not in reports:
                wrong.append("the safety line was said but reported unheard")
            # Of what was asked for before it, only the notice is still said.
            old = [name for asked_at, _what, name in asked if asked_at < when]
            for text, start, _end, _how in said:
                name = re.search(r"(answer|call-out|time) \d+", text)
                if start > lines[0][1] and (
                    text == GREETING or (name and name.group() in old)
                ):
                    wrong.append(f"after the safety line: {text[:40]}")

    # What the server is told is what they heard.
    words = {
        "safety": SAFETY_LINES,
        "goodbye": (GOODBYE,),
    }
    for _when, what, line_id in asked:
        lines = [
            line
            for line in said
            if line_id in line[0] or line[0] in words.get(what, ())
        ]
        for name, heard in reports:
            if name != line_id or what == "answer":
                continue
            most = max(
                (seconds(line) * WORDS_PER_SEC / len(line[0].split()) for line in lines),
                default=0,
            )
            if heard and most < 0.4:
                wrong.append(f"{line_id} was reported heard: {most:.0%} of it was")
            if not heard and most > 0.6:
                wrong.append(f"{line_id} was reported unheard: {most:.0%} of it was heard")

    # It says goodbye before it leaves, and starts nothing in between.
    kinds = {what for _when, what, _name in asked}
    if "goodbye" in kinds and not kinds & {"safety", "pause"}:
        if not any(name.startswith("goodbye") and heard for name, heard in reports):
            wrong.append("it never said goodbye")
    bye = next(
        (line for line in said if line[0] == GOODBYE and line[3] == "whole"), None
    )
    for line in said:
        if bye and 0 < line[1] - bye[2] < 3 and not line[0].startswith(("First", "Then")):
            if line[0] not in SAFETY_LINES:
                wrong.append(f"just after the goodbye: {line[0][:40]}")

    whole_sentences = {text for item in asked for text in answer(item[2])}
    for line in said:
        if len(line[0].split()) < 6 and "," not in line[0]:
            if line[0] not in whole_sentences:
                wrong.append(f"a few stray words: {line[0]}")

    # They hear who is speaking, and that they are recorded.
    first = next((line for line in said if not line[0].startswith(("First", "Then"))), None)
    if first and not (first[0] in SAFETY_LINES or first[0] == GOODBYE):
        if referee.INTRODUCTION not in first[0]:
            wrong.append(f"before the greeting: {first[0][:40]}")
    before_question = len(GREETING.split(NOTICE)[0].split()) + len(NOTICE.split())
    if not any(
        (NOTICE in line[0] and line[3] == "whole")
        or (line[0] == GREETING and seconds(line) * WORDS_PER_SEC >= before_question - 1)
        for line in said
    ):
        wrong.append("the recording notice was never heard whole")

    starts = [line[0] for line in said if line[0].startswith("First")]
    if len(starts) != len(set(starts)):
        wrong.append("an answer was said twice")
    if any(b[1] < a[2] for a, b in zip(said, said[1:])):
        wrong.append("it talked over itself")
    if not played["idle"]:
        wrong.append("something was still waiting two minutes after the talk ended")
    return wrong


@pytest.mark.parametrize("group", range(GROUPS))
def test_what_must_hold_in_every_call(in_call, group):  # noqa: F811
    size = CALLS // GROUPS
    found = {}
    for seed in range(group * size, (group + 1) * size):
        wrong = what_went_wrong(one_call(seed, in_call))
        if wrong:
            found[seed] = wrong
    assert not found


def test_a_failing_voice_is_given_the_safety_line_again(in_call):  # noqa: F811
    """One line in seven never starts. It takes longer then, but it is said."""
    lost = []
    for seed in range(300):
        played = one_call(seed, in_call, fails=0.15)
        if any(what == "safety" for _when, what, _name in played["asked"]):
            how = [line[3] for line in played["voice"].said if line[0] in SAFETY_LINES]
            if how != ["whole"]:
                lost.append((seed, how))
    assert not lost


def test_call_outs_and_answers_are_heard_where_people_leave_gaps(in_call):  # noqa: F811
    """What must hold in every call would hold for a Diadi that never spoke."""
    heard = {"call-out": [], "answer": []}
    for seed in range(700):
        played = one_call(seed, in_call)
        others = [when for when, what, _name in played["asked"] if what in ("safety", "pause", "goodbye")]
        if played["pause"] < 3.0:
            continue
        for when, what, line_id in played["asked"]:
            if what in heard and when > 40 and not any(at < when + 20 for at in others):
                heard[what].append(
                    any(line_id in line[0] for line in played["voice"].said)
                )
    for what, times in heard.items():
        assert len(times) > 15 and sum(times) / len(times) > 0.6, (what, times)


def test_the_calls_do_what_they_are_for(in_call):  # noqa: F811
    """Enough of them are hard: talked over, paused, with safety in the middle."""
    calls = [one_call(seed, in_call) for seed in range(60)]
    lines = [line for played in calls for line in played["voice"].said]
    assert sum(line[3] == "cut" for line in lines) > 60
    assert sum(line[0] in SAFETY_LINES for line in lines) > 30
    assert any(line[0] == GOODBYE for line in lines)
