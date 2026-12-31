"""Diadi's voice in a call, with the waits it really uses.

The gate's other tests shorten its waits to run fast, so they can't tell a
sensible wait from a useless one. These keep every number as it is and run on
a clock of their own, so a minute of talk takes a moment. The voice and the
meeting are stand-ins; the talk is made-up patterns of speech, no words.
"""

import asyncio
import random
from datetime import datetime, timedelta

import pytest
from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    InterruptionFrame,
    LLMFullResponseEndFrame,
    LLMFullResponseStartFrame,
    LLMTextFrame,
    TTSSpeakFrame,
    VADUserStartedSpeakingFrame,
    VADUserStoppedSpeakingFrame,
)
from pipecat.processors.frame_processor import FrameDirection

import core.intervention_engine as engine_module
import scripts.diadi_pipeline as pipeline
from core import referee

NOTICE = (
    "This call is being transcribed. Its sound is recorded for that, and deleted "
    "afterwards. If you don't agree to that, please leave the call now."
)
GREETING = (
    "Hi, I'm Diadi, an AI. You've both said I can step in if it gets insulting and "
    "when five minutes are left. Otherwise I'll stay quiet. Say my name if you want "
    f"me. {NOTICE} Ben, do you want to start?"
)
JOINED = f"For anyone who just joined: {referee.INTRODUCTION} {NOTICE}"
SAFETY = {"wait": True, "keep": True, "urgent": True, "while_paused": True}


class Clock(asyncio.SelectorEventLoop):
    """Time that jumps to whatever is due next."""

    def __init__(self):
        super().__init__()
        self.now = 1000.0
        real = self._selector.select

        def select(timeout=None):
            found = real(0)
            if not found and timeout:
                self.now += timeout
            return found

        self._selector.select = select

    def time(self):
        return self.now


class Call:
    """The real gate, with a stand-in voice that takes as long as speech does
    and reports starting and stopping as pipecat's does."""

    WORDS_PER_SEC = 2.8
    START_SECS = 0.5

    def __init__(self, clock, notice=NOTICE, everyone_here=True):
        self.clock = clock
        self.secs = []  # how long each of what was said lasted
        self.outcomes, self.begun, self.reports = {}, {}, []
        self.said = []  # [text, when it started, "whole" or "cut"]
        self.gate = pipeline.FacilitationGate(
            pipeline.FacilitationState(), self, notice=notice
        )
        self.gate.push_frame = self._to_voice
        self.gate.broadcast_interruption = self._stop_voice
        if everyone_here:
            self.gate.everyone_is_here()
        self._queue, self._speaking = [], None

    def now(self):
        return round(self.clock.now - 1000.0, 2)

    # What the gate sends the server.
    async def emit(self, kind, data):
        if kind == "line_outcome":
            self.outcomes[data["id"]] = data["heard"]
            self.reports.append((data["id"], data["heard"]))
            self.begun[data["id"]] = data["begun"]

    async def _to_voice(self, frame, direction=FrameDirection.DOWNSTREAM):
        if isinstance(frame, InterruptionFrame):
            await self._stop_voice()
        elif isinstance(frame, (TTSSpeakFrame, LLMTextFrame)):
            self._queue.append(frame.text)
            if self._speaking is None or self._speaking.done():
                self._speaking = asyncio.create_task(self._speak())

    async def _speak(self):
        while self._queue:
            text = self._queue.pop(0)
            self._began = None
            await asyncio.sleep(self.START_SECS)
            line = [text, self.now(), "cut"]
            self.said.append(line)
            self.secs.append(0.0)
            self._began = self.now()
            await self._report(BotStartedSpeakingFrame())
            await asyncio.sleep(len(text.split()) / self.WORDS_PER_SEC)
            line[2] = "whole"
            self.secs[-1] = self.now() - self._began
            await self._report(BotStoppedSpeakingFrame())

    async def _stop_voice(self):
        self._queue.clear()
        if self._speaking is not None and not self._speaking.done():
            self._speaking.cancel()
            if self._began is not None:
                self.secs[-1] = self.now() - self._began
            self._speaking = None
            asyncio.get_running_loop().call_later(
                0.05,
                lambda: asyncio.ensure_future(self._report(BotStoppedSpeakingFrame())),
            )

    async def _report(self, frame):
        await self.gate.process_frame(frame, FrameDirection.UPSTREAM)

    async def _hear(self, frame):
        await self.gate.process_frame(frame, FrameDirection.DOWNSTREAM)

    # What people do. The voice detector is 0.2 s late both ways.
    async def talk(self, seconds):
        await asyncio.sleep(0.2)
        await self._hear(VADUserStartedSpeakingFrame())
        await asyncio.sleep(seconds)
        await self._hear(VADUserStoppedSpeakingFrame())

    async def talk_on(self, pause, turn=3.0):
        """Turns with the same pause between them, without end."""
        while True:
            await self.talk(turn)
            await asyncio.sleep(max(pause - 0.2, 0))

    async def says_diadi(self, answer=""):
        await self.talk(0.6)
        await self._hear(InterruptionFrame())
        await self._hear(LLMFullResponseStartFrame())
        await asyncio.sleep(0.8)  # the model finds its words
        if answer:
            await self._hear(LLMTextFrame(answer))
        await self._hear(LLMFullResponseEndFrame())

    def texts(self):
        return [text for text, _when, _how in self.said]


@pytest.fixture
def in_call(monkeypatch):
    clock = Clock()

    class Time:
        monotonic = staticmethod(clock.time)

    class Now(datetime):
        @classmethod
        def utcnow(cls):
            return datetime(2026, 1, 1) + timedelta(seconds=clock.now)

    monkeypatch.setattr(pipeline, "time", Time)
    monkeypatch.setattr(engine_module, "datetime", Now)

    def run(scene, **setup):
        async def play():
            call = Call(clock, **setup)
            before = asyncio.all_tasks()
            try:
                await scene(call)
            finally:
                for task in asyncio.all_tasks() - before:
                    task.cancel()
                await asyncio.sleep(0)
            return call

        clock.now = 1000.0
        return clock.run_until_complete(play())

    yield run
    clock.close()


def engine(minutes_in=10.0, picked=("insults", "time")):
    made = engine_module.InterventionEngine(
        "t",
        engine_module.datetime.utcnow() - timedelta(minutes=minutes_in),
        30,
        {"step_in": set(picked)},
    )
    made.set_participant_names({"a": "Ana", "b": "Ben"})
    made.bot_has_greeted = True
    return made


async def insults(call, made, times, every=26.0):
    """The server's half: decide, send, and hear back what became of it."""
    for n in range(times):
        found = made.on_conduct(referee.INSULT, "a" if n % 2 else "b")
        if found is not None:
            await call.gate.say(
                found.metadata["spoken"],
                wait=True,
                soon=not found.metadata["end_call"],
                closing=found.metadata["end_call"],
                line_id=found.id,
            )
        await asyncio.sleep(every)
        if found is not None and call.outcomes.get(found.id) is False:
            made.line_unheard(found.id, call.begun[found.id])


# --- insults ---


def test_an_insult_in_an_argument_with_no_real_gap_is_still_answered(in_call):
    """Pauses too short for a real gap (1.5 s) used to mean silence. If they
    stop for it, the call-out is heard whole and soon."""

    async def scene(call):
        talking = asyncio.create_task(call.talk_on(1.2))
        await asyncio.sleep(10)
        await call.gate.say(
            "Ben, hang on. That was about Ana.", wait=True, soon=True, line_id="1"
        )
        while not call.said and call.now() < 60:
            await asyncio.sleep(0.1)
        talking.cancel()
        await asyncio.sleep(10)

    call = in_call(scene)
    assert call.outcomes == {"1": True}
    assert call.said[0][1] <= 10 + 9 and call.said[0][2] == "whole"


def test_two_people_who_talk_over_every_call_out_still_move_the_steps_on(in_call):
    """Nobody stops for Diadi here. It gives way each time, as it should, but
    doesn't begin the same call-out for ever, and ends by leaving, aloud."""
    made = {}

    async def scene(call):
        asyncio.create_task(call.talk_on(1.2))
        made["engine"] = engine()
        await asyncio.sleep(10)
        await insults(call, made["engine"], 10)

    call = in_call(scene)
    said_whole = [text for text, _when, how in call.said if how == "whole"]
    assert said_whole == [referee.line_for(referee.END, referee.INSULT)]
    begun = [text for text, _when, how in call.said if how == "cut"]
    assert sum("What's the problem?" in text for text in begun) == 2
    assert made["engine"].end_requested


def test_a_call_out_nobody_heard_isnt_counted(in_call):
    made = {}

    async def scene(call):
        asyncio.create_task(call.talk_on(0.3))  # never even a short gap
        made["engine"] = engine()
        await asyncio.sleep(5)
        await insults(call, made["engine"], 6)

    call = in_call(scene)
    assert call.said == []
    assert set(call.outcomes.values()) == {False}
    assert made["engine"].conduct_count == 0
    assert not made["engine"].end_requested  # so it doesn't leave unannounced


def test_a_call_out_cut_at_its_first_words_is_given_again_not_the_next_step(in_call):
    async def scene(call):
        made = engine()
        await asyncio.sleep(3)
        asyncio.get_running_loop().call_later(
            0.7, lambda: asyncio.ensure_future(call.talk(4))
        )
        await insults(call, made, 2)
        assert made.conduct_count == 1

    call = in_call(scene)
    assert [how for _t, _w, how in call.said] == ["cut", "whole"]
    assert all("What's the problem?" in text for text in call.texts())


def test_a_break_nobody_heard_asked_for_isnt_waited_for(in_call):
    async def scene(call):
        state = call.gate._state
        asyncio.create_task(call.talk_on(0.3))
        for wanted in (True, False):
            state.break_asked = True  # as the server's message sets it
            await call.gate.say("Let's stop.", wait=True, asks_break=wanted)
            await asyncio.sleep(17)
            assert state.break_asked is not wanted

    in_call(scene)


def test_its_last_words_are_said_before_it_goes(in_call):
    leaving = referee.line_for(referee.END, referee.INSULT)

    async def fast_talk(call):
        asyncio.create_task(call.talk_on(0.8))
        await asyncio.sleep(5)
        await call.gate.say(leaving, wait=True, closing=True, line_id="bye")
        # A newer line doesn't push it out.
        await call.gate.say("Five minutes left.", wait=True)
        for _ in range(60):
            if "bye" in call.outcomes:
                break
            await asyncio.sleep(1)

    call = in_call(fast_talk)
    # Talked over the first time, so the second it is said to the end.
    assert call.outcomes["bye"] is True
    assert [t for t, _w, how in call.said if how == "whole"] == [leaving]

    async def paused(call):
        asyncio.create_task(call.talk_on(0.3))
        await call.gate.say(leaving, wait=True, closing=True, line_id="bye")
        await asyncio.sleep(3)
        call.gate._state.paused = True
        await asyncio.sleep(2)

    call = in_call(paused)
    assert call.said == [] and call.outcomes == {"bye": False}


def test_a_line_the_voice_never_starts_is_reported(in_call):
    async def scene(call):
        call.gate.push_frame = nothing
        await asyncio.sleep(3)
        await call.gate.say("Ana, hang on.", wait=True, line_id="lost")
        await asyncio.sleep(12)

    async def nothing(frame, direction=None):
        pass

    assert in_call(scene).outcomes == {"lost": False}


def test_five_minutes_left_unheard_is_given_back_and_tried_again(in_call):
    async def scene(call):
        made = engine(minutes_in=25.0)

        def due():
            return made.evaluate("balanced", None, None, 0.0, True, "x")

        first = due()
        assert first.message.startswith("Five minutes left")
        assert len(made.prompts_spoken) == 1
        made.line_unheard(first.id)
        made.line_unheard(first.id)  # told twice: once is enough
        assert made.prompts_spoken == []
        assert due() is None
        await asyncio.sleep(31)
        again = due()
        assert again.message == first.message
        assert again.modality == engine_module.InterventionModality.VOICE
        assert again.metadata["again"] and not first.metadata["again"]
        await asyncio.sleep(40)
        made.line_unheard(again.id)
        await asyncio.sleep(31)  # under four minutes: no longer true
        assert due() is None

    in_call(scene)


# --- safety ---


@pytest.mark.parametrize("typical", [0.4, 0.7, 1.0])
def test_the_safety_line_comes_within_seconds_in_fast_talk(in_call, typical):
    waits = []
    for seed in range(20):
        dice = random.Random(seed)

        async def scene(call):
            async def talk():
                while True:
                    await call.talk(dice.lognormvariate(0.9, 0.6))
                    await asyncio.sleep(
                        max(dice.lognormvariate(0, 0.8) * typical - 0.2, 0)
                    )

            asyncio.create_task(talk())
            await asyncio.sleep(10)
            await call.gate.say(referee.SAFETY_LINE_SHORT, **SAFETY)
            await asyncio.sleep(60)

        call = in_call(scene)
        assert [how for _t, _w, how in call.said] == ["whole"]
        waits.append(call.said[0][1] - 10)
    assert sorted(waits)[len(waits) // 2] <= 6


def test_pressing_pause_doesnt_silence_a_safety_line_that_is_due(in_call):
    async def scene(call):
        asyncio.create_task(call.talk(5))
        await asyncio.sleep(1)
        await call.gate.say(referee.SAFETY_LINE_SHORT, **SAFETY)
        await asyncio.sleep(1)
        call.gate._state.paused = True
        await asyncio.sleep(20)

    call = in_call(scene)
    assert [(t, how) for t, _w, how in call.said] == [
        (referee.SAFETY_LINE_SHORT, "whole")
    ]


def test_diadi_said_over_a_safety_line_gets_its_answer_afterwards(in_call):
    async def scene(call):
        await asyncio.sleep(3)
        await call.gate.say(referee.SAFETY_LINE, **SAFETY)
        await asyncio.sleep(3)
        await call.says_diadi("I'm here.")
        await asyncio.sleep(40)

    call = in_call(scene)
    assert [(t, how) for t, _w, how in call.said] == [
        (referee.SAFETY_LINE, "whole"),
        ("I'm here.", "whole"),
    ]


def test_after_a_safety_line_only_the_recording_notice_is_still_said(in_call):
    async def scene(call):
        await asyncio.sleep(2)
        await call.gate.greet(GREETING)
        await asyncio.sleep(5)
        await call.gate.say(referee.SAFETY_LINE_SHORT, **SAFETY)
        await asyncio.sleep(60)

    call = in_call(scene)
    assert call.texts() == [GREETING, referee.SAFETY_LINE_SHORT, NOTICE]
    assert [how for _t, _w, how in call.said] == ["cut", "whole", "whole"]
    assert call.said[1][1] <= 8  # asked for at 7


@pytest.mark.parametrize("closing", [True, False])
def test_a_safety_line_stops_whatever_is_being_said(in_call, closing):
    """Its last words, which then go unsaid, or a recording notice, which is
    said again afterwards."""
    first = "I'm not helping any more, so I'm leaving." if closing else JOINED

    async def scene(call):
        await asyncio.sleep(3)
        await call.gate.say(
            first, wait=True, closing=closing, keep=not closing, line_id="first"
        )
        await asyncio.sleep(1.5)
        await call.gate.say(referee.SAFETY_LINE_SHORT, line_id="safety", **SAFETY)
        await asyncio.sleep(60)

    call = in_call(scene)
    assert call.texts() == [first, referee.SAFETY_LINE_SHORT] + [NOTICE] * (not closing)
    assert call.said[1][1] <= 4.5 + 1 and call.said[1][2] == "whole"
    assert call.outcomes == {"first": False, "safety": True}


def test_a_safety_line_is_said_even_if_nobody_ever_pauses(in_call):
    async def scene(call):
        asyncio.create_task(call.talk(120))
        await asyncio.sleep(5)
        await call.gate.say(referee.SAFETY_LINE_SHORT, **SAFETY)
        await asyncio.sleep(40)

    call = in_call(scene)
    assert [how for _t, _w, how in call.said] == ["whole"]
    assert call.said[0][1] <= 5 + 11


def test_a_safety_line_the_voice_never_began_is_tried_once_more(in_call):
    async def scene(call):
        to_voice, lost = call.gate.push_frame, []

        async def lose_the_first(frame, direction=None):
            if lost:
                await to_voice(frame)
            lost.append(frame)

        call.gate.push_frame = lose_the_first
        await asyncio.sleep(3)
        await call.gate.say(referee.SAFETY_LINE_SHORT, line_id="s", **SAFETY)
        await asyncio.sleep(60)

    call = in_call(scene)
    assert [how for _t, _w, how in call.said] == ["whole"]
    # One report, once it is over: the server may be waiting for it to leave.
    assert call.reports == [("s", True)]


# --- the greeting, and people arriving ---


def test_the_greeting_waits_for_both_people_but_not_for_ever(in_call):
    async def second_person_comes(call):
        await call.gate.greet(GREETING)
        await asyncio.sleep(12)
        call.gate.everyone_is_here()
        await asyncio.sleep(3)
        await call.gate.say(JOINED, wait=True, keep=True)
        await asyncio.sleep(60)

    call = in_call(second_person_comes, everyone_here=False)
    # Once, whole, and no notice on top: the greeting says it.
    assert [(t, how) for t, _w, how in call.said] == [(GREETING, "whole")]
    assert 12 <= call.said[0][1] <= 14

    async def nobody_comes(call):
        await call.gate.greet(GREETING)
        await asyncio.sleep(60)

    call = in_call(nobody_comes, everyone_here=False)
    assert 30 <= call.said[0][1] <= 32


def test_someone_joining_mid_greeting_adds_only_the_notice(in_call):
    async def scene(call):
        await call.gate.greet(GREETING)
        await asyncio.sleep(10)
        await call.gate.say(JOINED, wait=True, keep=True)
        await asyncio.sleep(60)

    call = in_call(scene)
    assert [(t, how) for t, _w, how in call.said] == [
        (GREETING, "whole"),
        (JOINED, "whole"),
    ]


def test_the_late_notice_waits_for_whoever_is_talking(in_call):
    async def scene(call):
        asyncio.create_task(call.talk(9))
        await asyncio.sleep(3)
        await call.gate.say(JOINED, wait=True, keep=True)
        await asyncio.sleep(40)

    call = in_call(scene)
    assert call.said[0][1] >= 9 + 1.5


def test_in_a_lively_room_everyone_still_hears_that_it_is_an_ai(in_call):
    async def scene(call):
        asyncio.create_task(call.talk_on(1.0))
        await call.gate.greet(GREETING)
        await asyncio.sleep(180)

    call = in_call(scene)
    text, _when, how = call.said[-1]
    assert how == "whole"
    assert text == GREETING or text == f"{referee.INTRODUCTION} {NOTICE}"
    # It doesn't keep trying: three starts at most, then the notice.
    assert len(call.said) <= 4


def test_answering_the_greeting_a_little_early_doesnt_replay_it(in_call):
    def told(cut_after):
        async def scene(call):
            await call.gate.greet(GREETING)
            await asyncio.sleep(2 + cut_after)
            await call.talk(3)
            await asyncio.sleep(60)

        call = in_call(scene)
        return [(text, how) for text, _when, how in call.said]

    # Over the question: that is an answer, not a greeting nobody heard.
    assert told(21.8) == [(GREETING, "cut")]
    # Over the recording notice: only that is still owed.
    assert told(17.0) == [(GREETING, "cut"), (NOTICE, "whole")]
    # Over what they agreed: all of it again.
    assert told(8.0) == [(GREETING, "cut"), (GREETING, "whole")]


def test_a_greeting_cut_at_hello_still_gets_its_whole_repeat(in_call):
    async def scene(call):
        await call.gate.greet(GREETING)
        for wait in (2.6, 12.0):  # over its first words, then well into it
            await asyncio.sleep(wait)
            await call.talk(1.5)
        await asyncio.sleep(60)

    call = in_call(scene)
    assert [(t, how) for t, _w, how in call.said] == [
        (GREETING, "cut"),
        (GREETING, "cut"),
        (GREETING, "whole"),
    ]


# --- talking over it, and pauses ---


def test_a_cough_doesnt_stop_it_and_a_word_does(in_call):
    line = "Five minutes left. What do you want settled before you go?"

    def heard(seconds):
        async def scene(call):
            await asyncio.sleep(3)
            await call.gate.say(line, wait=True)
            await asyncio.sleep(1.2)
            await call.talk(seconds)
            await asyncio.sleep(20)

        return in_call(scene).said[0][2]

    assert heard(0.3) == "whole"
    assert heard(1.0) == "cut"


def test_an_ordinary_line_never_lands_in_a_short_pause(in_call):
    async def scene(call):
        asyncio.create_task(call.talk_on(1.2))
        await asyncio.sleep(5)
        await call.gate.say("Five minutes left.", wait=True, line_id="time")
        await asyncio.sleep(30)

    call = in_call(scene)
    assert call.said == [] and call.outcomes == {"time": False}


@pytest.mark.parametrize("over", [0.3, 0.7, 1.5, 3.0])
def test_an_answer_isnt_lost_to_someone_talking_while_it_is_written(in_call, over):
    async def scene(call):
        await asyncio.sleep(3)
        asyncio.create_task(call.says_diadi("What matters most to you?"))
        await asyncio.sleep(1.0)
        await call.talk(over)
        await asyncio.sleep(20)

    call = in_call(scene)
    assert [(t, how) for t, _w, how in call.said] == [
        ("What matters most to you?", "whole")
    ]


def written_slowly(call, *sentences):
    """The answer to "Diadi", its sentences coming from the model one by one."""

    async def write():
        await call._hear(InterruptionFrame())
        await call._hear(LLMFullResponseStartFrame())
        for sentence in sentences:
            await asyncio.sleep(0.8)
            await call._hear(LLMTextFrame(sentence))
        await call._hear(LLMFullResponseEndFrame())

    return asyncio.create_task(write())


def test_an_answer_talked_over_doesnt_go_on_from_the_middle(in_call):
    async def scene(call):
        await asyncio.sleep(3)
        written_slowly(call, "What worries you most about the money?", "Ana?", "Ben?")
        await asyncio.sleep(1.5)
        await call.talk(2)
        await asyncio.sleep(20)

    call = in_call(scene)
    assert [(t, how) for t, _w, how in call.said] == [
        ("What worries you most about the money?", "cut")
    ]


def test_a_safety_line_goes_before_an_answer_that_is_waiting(in_call):
    async def scene(call):
        await asyncio.sleep(3)
        written_slowly(call, "What matters most to you about the house?")
        await asyncio.sleep(0.5)
        asyncio.create_task(call.talk(3))
        await asyncio.sleep(1.5)
        await call.gate.say(referee.SAFETY_LINE_SHORT, **SAFETY)
        await asyncio.sleep(40)

    assert in_call(scene).texts() == [referee.SAFETY_LINE_SHORT]


def test_a_safety_line_isnt_queued_behind_an_answer_begun_in_a_pause(in_call):
    """The model began on it while paused, so it wasn't noted as on its way: the
    safety line went out behind it, and could lose its protection when it ended."""

    async def scene(call):
        call.gate._state.paused = True
        await asyncio.sleep(3)
        written_slowly(call, "What matters most to you?")
        await asyncio.sleep(0.4)
        call.gate._state.paused = False
        await asyncio.sleep(0.5)  # the answer is on its way
        await call.gate.say(referee.SAFETY_LINE_SHORT, line_id="s", **SAFETY)
        await asyncio.sleep(4)
        await call.talk(2)
        await asyncio.sleep(40)

    call = in_call(scene)
    assert call.said[-1][0] == referee.SAFETY_LINE_SHORT and call.said[-1][2] == "whole"
    assert call.said[-1][1] <= 3.9 + 1.5  # asked for at 3.9: the answer stops


def test_pausing_stops_an_answer_rather_than_leave_a_few_words(in_call):
    async def scene(call):
        await asyncio.sleep(3)
        written_slowly(call, "What worries you most?", "Is it", " the money?")
        await asyncio.sleep(1.8)
        call.gate._state.pause(call.clock.now)
        await call.gate.stop_answering()
        await call.gate.say(
            "Okay, let's take a break.", wait=True, while_paused=True, line_id="b"
        )
        await asyncio.sleep(20)

    call = in_call(scene)
    assert [(t, how) for t, _w, how in call.said] == [
        ("What worries you most?", "cut"),
        ("Okay, let's take a break.", "whole"),
    ]
    assert call.outcomes == {"b": True}


def test_a_late_report_about_the_line_before_isnt_the_safety_lines(in_call):
    """The voice's "started" and "stopped" for the line it cut arrive just after
    the safety line went out. It is still protected, and said to the end."""

    async def scene(call):
        await asyncio.sleep(3)
        report = call._report

        async def late(frame):
            asyncio.get_running_loop().call_later(
                0.05, lambda: asyncio.ensure_future(report(frame))
            )

        call._report = late
        await call.gate.say("Ben, hang on. That was about Ana.", wait=True, line_id="1")
        await asyncio.sleep(0.52)
        call.START_SECS = 1.0
        await call.gate.say(referee.SAFETY_LINE_SHORT, line_id="s", **SAFETY)
        await asyncio.sleep(1.5)
        await call.talk(3)
        await asyncio.sleep(40)

    call = in_call(scene)
    assert call.said[-1][0] == referee.SAFETY_LINE_SHORT and call.said[-1][2] == "whole"
    assert call.reports == [("1", False), ("s", True)]


def test_a_safety_line_is_tried_four_times(in_call):
    async def scene(call):
        to_voice, lost = call.gate.push_frame, []

        async def lose_three(frame, direction=None):
            if len(lost) == 3:
                await to_voice(frame)
            elif isinstance(frame, TTSSpeakFrame):
                lost.append(frame)

        call.gate.push_frame = lose_three
        await asyncio.sleep(3)
        await call.gate.say(referee.SAFETY_LINE_SHORT, line_id="s", **SAFETY)
        await asyncio.sleep(80)

    call = in_call(scene)
    assert [how for _t, _w, how in call.said] == ["whole"]
    assert call.reports == [("s", True)]


def test_it_says_goodbye_even_if_nobody_pauses(in_call):
    goodbye = "Okay, I'm ending the call now. Take care, both of you."

    async def scene(call):
        await call.gate.greet(GREETING)
        await asyncio.sleep(30)
        asyncio.create_task(call.talk(90))
        await asyncio.sleep(1)
        await call.gate.say(
            goodbye, wait=True, while_paused=True, closing=True, line_id="end"
        )
        # A call-out doesn't take its place.
        await call.gate.say("Ben, hang on.", wait=True, soon=True, line_id="1")
        await asyncio.sleep(80)

    call = in_call(scene)
    whole = [(text, when) for text, when, how in call.said if how == "whole"]
    assert whole[-1][0] == goodbye and whole[-1][1] < 31 + 45
    assert call.outcomes["end"] is True and call.outcomes["1"] is False


def test_nothing_begins_between_the_goodbye_and_leaving(in_call):
    async def scene(call):
        await asyncio.sleep(3)
        await call.gate.say("Take care, both of you.", wait=True, closing=True)
        await call.gate.say(JOINED, wait=True, keep=True)
        await asyncio.sleep(6)
        assert call.texts() == ["Take care, both of you."]
        await asyncio.sleep(30)  # it stayed after all, and still owes this

    assert in_call(scene).texts() == ["Take care, both of you.", JOINED]


def test_no_answer_begins_between_the_goodbye_and_leaving(in_call):
    async def scene(call):
        await asyncio.sleep(3)
        await call.gate.say("Take care, both of you.", wait=True, closing=True)
        await asyncio.sleep(4)
        assert call.texts() == ["Take care, both of you."]
        written_slowly(call, "What matters most to you?")
        await asyncio.sleep(30)

    assert in_call(scene).texts() == ["Take care, both of you."]


def test_a_call_out_waits_for_a_greeting_that_is_on_its_way(in_call):
    async def scene(call):
        call.gate.expect_greeting()
        await asyncio.sleep(3)
        await call.gate.say("Ben, hang on.", wait=True, soon=True, line_id="1")
        await asyncio.sleep(2)
        await call.gate.greet(GREETING)
        await asyncio.sleep(60)

    call = in_call(scene)
    assert call.texts() == [GREETING] and call.outcomes == {"1": False}


def test_an_answer_nobody_stops_for_is_dropped_not_blurted(in_call):
    async def scene(call):
        await asyncio.sleep(3)
        written_slowly(call, "What matters most to you?")
        await asyncio.sleep(0.5)
        await call.talk(12)
        await asyncio.sleep(20)

    assert in_call(scene).said == []


@pytest.mark.parametrize("cut_after", [0.2, 1.0])
def test_a_call_out_is_never_the_first_thing_anyone_hears(in_call, cut_after):
    """The greeting was cut before "I'm Diadi, an AI" was out: it goes first,
    whatever was said meanwhile."""

    async def scene(call):
        await call.gate.greet(GREETING)
        await asyncio.sleep(1.5 + cut_after)
        talking = asyncio.create_task(call.talk_on(1.0))
        await asyncio.sleep(4)
        for step in range(12):
            await call.gate.say(
                "Ben, hang on.", wait=True, soon=True, line_id=str(step)
            )
            await asyncio.sleep(10)
        talking.cancel()
        await asyncio.sleep(30)

    call = in_call(scene)
    assert "Ben, hang on." in call.texts()
    before = call.texts().index("Ben, hang on.")
    assert max(call.secs[:before], default=0) > 2  # "Hi, I'm Diadi, an AI."


def test_nor_while_it_waits_for_the_second_person(in_call):
    async def scene(call):
        call.gate._everyone_here = False
        await call.gate.greet(GREETING)
        await asyncio.sleep(3)
        await call.gate.say("Ben, hang on.", wait=True, soon=True, line_id="1")
        await asyncio.sleep(80)

    call = in_call(scene)
    assert call.texts() == [GREETING] and call.outcomes == {"1": False}


def test_a_greeting_the_voice_never_began_is_tried_once_more(in_call):
    async def scene(call):
        to_voice, lost = call.gate.push_frame, []

        async def lose_the_first(frame, direction=None):
            if lost:
                await to_voice(frame)
            lost.append(frame)

        call.gate.push_frame = lose_the_first
        await call.gate.greet(GREETING)
        await asyncio.sleep(60)

    assert [(t, how) for t, _w, how in in_call(scene).said] == [(GREETING, "whole")]


def test_a_call_out_passes_a_notice_that_finds_no_gap(in_call):
    async def scene(call):
        call.gate._introduced = True  # by the greeting, minutes ago
        talking = asyncio.create_task(call.talk_on(1.0))
        await asyncio.sleep(5)
        await call.gate.say(JOINED, wait=True, keep=True)
        await asyncio.sleep(2)
        await call.gate.say("Ben, hang on.", wait=True, soon=True, line_id="1")
        await asyncio.sleep(40)
        talking.cancel()

    call = in_call(scene)
    assert call.texts()[0] == "Ben, hang on." and JOINED in call.texts()


def test_being_told_to_stay_quiet_over_the_greeting_gets_a_reply(in_call):
    """An owed greeting or notice can't be said while paused. It doesn't hold
    up what can."""

    async def scene(call):
        await call.gate.greet(GREETING)
        await asyncio.sleep(5)
        await call.talk(1.5)
        call.gate._state.paused = True
        await call.gate.say(JOINED, wait=True, keep=True)
        await call.gate.say(
            "Okay, I'll stay quiet.", wait=True, while_paused=True, line_id="ok"
        )
        await asyncio.sleep(30)
        assert call.texts()[1:] == ["Okay, I'll stay quiet."]
        call.gate._state.paused = False
        await asyncio.sleep(40)

    call = in_call(scene)
    assert call.outcomes == {"ok": True}
    assert call.texts()[2:] == [GREETING]


@pytest.mark.parametrize("paused", [True, False])
def test_an_answer_with_no_words_doesnt_hold_up_the_next_line(in_call, paused):
    """Its words dropped by a pause, or none from the model: the next line used
    to wait ten seconds for a voice that never came."""

    async def scene(call):
        call.gate._state.paused = paused
        await asyncio.sleep(3)
        await call.says_diadi("Sure." if paused else "")
        await asyncio.sleep(2)
        call.gate._state.paused = False
        await call.gate.say("Welcome back.", wait=True, while_paused=True)
        await asyncio.sleep(20)

    call = in_call(scene)
    assert call.texts() == ["Welcome back."]
    assert call.said[0][1] <= 10
