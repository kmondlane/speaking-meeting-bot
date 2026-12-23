"""Speaking into a long pause: when, what, and giving way to whoever talks.

What the real model says is tested by scripts/diadi_pause_eval.py; here the
model is faked.
"""

import json
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from core import intervention_engine, pause_prompt, referee
from core.intervention_engine import InterventionEngine
from tests.diadi_bot_side import bot_yields_to_a_speaker

PEOPLE = [
    {"say": "Ana", "names": ["Ana Lopez"]},
    {"say": "Ben", "names": ["Ben Okoro", "Ben's iPhone"]},
]


def answer(move, say=""):
    return json.dumps({"move": move, "say": say})


class FakeCall:
    """Plays a call second by second against the engine on a fake clock."""

    def __init__(self, activity="lead", **config):
        self.now = datetime(2026, 1, 1, 12, 0, 0)
        clock = SimpleNamespace(utcnow=lambda: self.now)
        self._patch = patch.object(intervention_engine, "datetime", clock)
        self._patch.start()
        config = {"activity": activity, "silence_detection": True, **config}
        self.engine = InterventionEngine("talk-1", self.now, 60, config)
        self.engine.set_participant_names({"a": "Ana", "b": "Ben"})
        self.engine.bot_has_greeted = True
        self.heard_at = None

    def close(self):
        self._patch.stop()

    def run(self, seconds, talking=False, bot=False):
        """Seconds into this stretch at which the engine asked for a line."""
        asked = []
        for second in range(1, seconds + 1):
            self.now += timedelta(seconds=1)
            if talking or bot:
                self.heard_at = self.now
            if self.engine.pause_tick(1.0, talking, bot, self.heard_at):
                asked.append(second)
        return asked


class WhenTest(unittest.TestCase):
    def call(self, *args, **kwargs):
        made = FakeCall(*args, **kwargs)
        self.addCleanup(made.close)
        return made

    def test_only_a_pause_longer_than_thirty_seconds(self):
        self.assertEqual(
            InterventionEngine.PAUSE_BEFORE_SPEAKING, timedelta(seconds=30)
        )
        call = self.call()
        call.run(10, talking=True)
        self.assertEqual(call.run(30), [])
        self.assertEqual(call.run(1), [1])

    def test_the_length_is_one_value(self):
        call = self.call()
        call.engine.PAUSE_BEFORE_SPEAKING = timedelta(seconds=45)
        call.run(10, talking=True)
        self.assertEqual(call.run(60), [46])

    def test_it_waits_longer_after_a_flagged_line(self):
        call = self.call()
        call.run(10, talking=True)
        call.engine.on_conduct("insult", "a")
        call.run(5, bot=True)
        self.assertEqual(call.run(70), [61])
        # Once they have talked on well past it, the usual wait is back.
        call.run(90, talking=True)
        call.run(2)
        call.run(10, talking=True)
        call.run(30)
        call.engine.last_pause_prompt = None
        call.run(5, talking=True)
        self.assertEqual(call.run(40), [31])

    def test_it_waits_longer_after_a_long_turn(self):
        call = self.call()
        for _ in range(5):
            call.run(10, talking=True)
            call.run(2)
        self.assertEqual(call.run(70), [59])

    def test_two_people_taking_turns_is_not_a_long_turn(self):
        call = self.call()
        for second in range(60):
            call.now += timedelta(seconds=1)
            call.engine.pause_tick(1.0, True, False, call.now, "ab"[second // 20 % 2])
            call.heard_at = call.now
        self.assertEqual(call.run(40), [31])

    def test_its_own_voice_counts_as_someone_talking(self):
        call = self.call()
        call.run(10, talking=True)
        call.run(20)
        call.run(5, bot=True)
        self.assertEqual(call.run(40), [31])

    def test_it_waits_for_the_greeting_and_for_someone_to_speak(self):
        call = self.call()
        call.run(5, bot=True)
        self.assertEqual(call.run(120), [])
        call.engine.bot_has_greeted = False
        call.run(5, talking=True)
        self.assertEqual(call.run(120), [])

    def test_it_does_not_fill_every_pause(self):
        call = self.call()
        asked = 0
        for _ in range(6):
            call.run(15, talking=True)
            asked += len(call.run(35))
        # Six long pauses in five minutes, at least two minutes between lines.
        self.assertEqual(asked, 2)

    def test_it_backs_off_when_nobody_answers_until_someone_does(self):
        call = self.call()
        call.run(10, talking=True)
        self.assertEqual(len(call.run(1200)), 2)
        call.run(1, talking=True)  # a cough is not an answer
        self.assertEqual(call.run(60), [])
        call.run(10, talking=True)
        self.assertEqual(call.run(60), [31])

    def test_in_the_background_it_speaks_less_often(self):
        call = self.call("background")
        call.run(10, talking=True)
        self.assertEqual(call.run(100), [], "it leaves the first minutes alone")
        self.assertEqual(len(call.run(1200)), 1)
        call.run(10, talking=True)
        self.assertEqual(call.run(60), [31])
        call.run(10, talking=True)
        self.assertEqual(call.run(60), [], "less than five minutes since the last")

    def test_quiet_during_a_break_it_suggested(self):
        call = self.call()
        call.run(10, talking=True)
        for _ in range(4):
            call.now += timedelta(seconds=60)
            said = call.engine.on_conduct(referee.INSULT, "a")
        self.assertIsNotNone(said)
        self.assertTrue(call.engine.on_break)
        self.assertEqual(call.run(900), [])
        call.run(5, talking=True)  # "back in a bit"
        self.assertEqual(call.run(300), [])
        call.run(40, talking=True)  # they are talking again
        self.assertEqual(call.run(60), [31])

    def test_quiet_while_paused_and_the_pause_does_not_count(self):
        call = self.call()
        call.run(10, talking=True)
        call.engine.pause()
        self.assertEqual(call.run(300), [])
        call.engine.resume()
        self.assertEqual(call.run(60), [31])

    def test_quiet_after_a_safety_concern_and_when_ending(self):
        call = self.call()
        call.run(10, talking=True)
        call.engine.on_conduct(referee.SAFETY, "a")
        self.assertEqual(call.run(300), [])
        ending = self.call()
        ending.run(10, talking=True)
        ending.engine.end_requested = True
        self.assertEqual(ending.run(300), [])

    def test_quiet_when_silence_detection_is_off(self):
        call = self.call(silence_detection=False)
        call.run(10, talking=True)
        self.assertEqual(call.run(300), [])

    def test_a_pause_that_ended_before_it_spoke_does_not_count(self):
        call = self.call()
        call.run(10, talking=True)
        self.assertEqual(call.run(31), [31])
        call.engine.pause_prompt_missed()
        call.run(10, talking=True)
        self.assertEqual(call.run(31), [31])


class WhatTest(unittest.TestCase):
    NAMES = {"A": "Ana", "B": "Ben"}

    def parse(self, say, names=None, said=()):
        names = self.NAMES if names is None else names
        return pause_prompt.parse_answer(answer("reflect", say), names, list(said))

    def test_names_go_in_on_the_bot(self):
        line = self.parse("{B}, how does what {A} said sit with you?")
        self.assertEqual(line.text, "Ben, how does what Ana said sit with you?")

    def test_unusable_answers_are_refused(self):
        for say in (
            "",
            "{A}mum wants to come.",
            "B, what do you think?",
            "{C}, what do you think?",
            "{B}, you want to ask {B}'s brother.",
            "{A}, before you \u091c\u0935\u093e\u092c?",
            "word " * 60,
        ):
            self.assertIsNone(self.parse(say), say)
        for raw in ("", "hello", "{bad", '["quiet"]', answer("advise", "Say sorry.")):
            self.assertIsNone(pause_prompt.parse_answer(raw, self.NAMES), raw)

    def test_a_name_nobody_knows_is_refused(self):
        self.assertIsNone(self.parse("{B}, what do you think?", names={}))
        self.assertIsNotNone(self.parse("What do you both think?", names={}))

    def test_it_does_not_repeat_itself(self):
        said = ["What would a fair week look like for each of you?"]
        self.assertIsNone(
            self.parse("What would a fair week look like for you both?", said=said)
        )

    def test_staying_quiet_is_an_answer(self):
        line = pause_prompt.parse_answer(answer("quiet"), self.NAMES)
        self.assertEqual((line.move, line.text), (pause_prompt.QUIET, ""))

    def test_asking_for_time(self):
        for line in (
            "Give me a second.",
            "I need to think about how to say this.",
            "Let me just think.",
            "Can we have a moment?",
            "Just a minute, I'll find it.",
            "Hang on.",
            "I'm trying to work out where to start.",
            "I am just trying to figure out how to say this.",
            "I don’t know how to put it.",
            "I'm trying to find the words.",
        ):
            self.assertTrue(pause_prompt.asked_for_time(line), line)
        for line in (
            "Hold on, that's not what I said.",
            "It was a good second date.",
            "You never have time for me.",
            "I think we should go in June.",
            "I'm trying to work out the rota.",
            "You don't know how to say sorry.",
            "I don't know where to start with the garden, honestly we could begin anywhere.",
        ):
            self.assertFalse(pause_prompt.asked_for_time(line), line)


class WriterTest(unittest.IsolatedAsyncioTestCase):
    def writer(self, *answers):
        from scripts.diadi_pause import PauseWriter

        self.ask = AsyncMock(side_effect=list(answers))
        return PauseWriter(self.ask, goal="Plan the week")

    async def test_the_model_sees_a_and_b_and_the_goal(self):
        writer = self.writer(answer("invite", "{B}, what would help?"))
        writer.heard("I do every school run.", "Ana Lopez")
        writer.heard("I know.", "Ben's iPhone")
        writer.heard("Mm.", None)
        line, source = await writer.write(PEOPLE, "B", "A")
        prompt = self.ask.await_args.args[0]
        self.assertIn("A: I do every school run.\nB: I know.\n?: Mm.", prompt)
        self.assertIn("as A wrote it: Plan the week", prompt)
        self.assertIn("B has said much less", prompt)
        for name in ("Lopez", "Okoro", "iPhone"):
            self.assertNotIn(name, prompt)
        self.assertEqual((line.text, source), ("Ben, what would help?", "model"))

    async def test_nobody_is_named_when_nobody_knows_who_spoke(self):
        writer = self.writer(
            answer("invite", "{B}, what do you think?"),
            answer("question", "What matters most to you both?"),
        )
        writer.heard("The small school felt kinder.", None)
        line, _ = await writer.write(PEOPLE, "B")
        self.assertEqual(line.text, "What matters most to you both?")
        self.assertNotIn("has said much less", self.ask.await_args.args[0])

    async def test_a_request_for_time_is_respected_without_asking(self):
        writer = self.writer()
        writer.heard("Let me think.", "Ben Okoro")
        line, source = await writer.write(PEOPLE)
        self.assertEqual((line.move, source), (pause_prompt.QUIET, "rule"))
        self.ask.assert_not_awaited()

    async def test_without_the_model_it_uses_each_general_line_once(self):
        writer = self.writer(*[RuntimeError("down")] * 3)
        writer.heard("I don't know.", "Ana Lopez")
        for expected in pause_prompt.FALLBACKS:
            line, source = await writer.write(PEOPLE)
            self.assertEqual((line.text, source), (expected, "fallback"))
            writer.said(line.text)
        line, _ = await writer.write(PEOPLE)
        self.assertIsNone(line)

    async def test_it_forgets_after_a_few_minutes(self):
        now = [0.0]
        from scripts.diadi_pause import PauseWriter

        writer = PauseWriter(None, clock=lambda: now[0])
        writer.heard("Old news.", "Ana Lopez")
        now[0] = writer.WINDOW_SECS + 1
        self.assertEqual(writer.lines(PEOPLE), [])


class GateTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from scripts.diadi_pipeline import FacilitationGate, FacilitationState

        self.state = FacilitationState()
        self.gate = FacilitationGate(self.state, SimpleNamespace(emit=AsyncMock()))
        self.gate.push_frame = AsyncMock()

    async def test_a_line_is_dropped_once_someone_has_spoken(self):
        from pipecat.frames.frames import (
            VADUserStartedSpeakingFrame,
            VADUserStoppedSpeakingFrame,
        )
        from pipecat.processors.frame_processor import FrameDirection

        since = self.gate.speech_marker()
        for frame in (VADUserStartedSpeakingFrame(), VADUserStoppedSpeakingFrame()):
            await self.gate.process_frame(frame, FrameDirection.DOWNSTREAM)
        self.assertFalse(await self.gate.say_into_pause("Take your time.", since))
        now = self.gate.speech_marker()
        self.assertTrue(await self.gate.say_into_pause("Take your time.", now))

    async def test_nothing_is_said_while_paused(self):
        self.state.paused = True
        since = self.gate.speech_marker()
        self.assertFalse(await self.gate.say_into_pause("Take your time.", since))

    def test_in_a_running_pipeline_it_stops_for_a_speaker_not_a_cough(self):
        heard = bot_yields_to_a_speaker()
        self.assertEqual(heard["spoken"], [pause_prompt.FALLBACKS[0]])
        self.assertEqual(heard["interrupted_by_cough"], 0)
        self.assertEqual(heard["interrupted_by_speaker"], 1)
        self.assertEqual(
            heard["reported"],
            [{"spoken": True, "move": "question", "source": "fallback"}],
        )


class ServerTest(unittest.IsolatedAsyncioTestCase):
    def talk(self, anonymous=False):
        return SimpleNamespace(
            id="talk-1",
            client_id="client-1",
            participants=[
                SimpleNamespace(id="a", name="Ana Lopez", role="creator"),
                SimpleNamespace(id="b", name="Ben Okoro", role="invitee"),
            ],
            facilitator=SimpleNamespace(anonymous_mode=anonymous),
        )

    async def test_the_bot_is_asked_with_what_it_needs(self):
        from app.services.talk_service import talk_service
        from core import talk_store

        tracker = SimpleNamespace(get_quiet_speaker=lambda: "b")
        with (
            patch.dict(talk_store.TALK_BALANCE_TRACKERS, {"talk-1": tracker}),
            patch.object(talk_service, "_notify_pipecat", new=AsyncMock()) as notify,
        ):
            await talk_store.ask_for_pause_line(self.talk())
            sent = notify.await_args.args[1]
            await talk_store.ask_for_pause_line(self.talk(anonymous=True))
            hidden = notify.await_args.args[1]
        self.assertEqual(sent["action"], "speak_into_pause")
        self.assertEqual([p["say"] for p in sent["people"]], ["Ana", "Ben"])
        self.assertEqual((sent["quieter"], sent["goal_by"]), ("B", "A"))
        for person in hidden["people"]:
            self.assertNotIn(person["say"], ("Ana", "Ben"))

    async def test_what_the_bot_reports_is_shown_without_its_words(self):
        from core import talk_store

        made = InterventionEngine("talk-1", datetime.utcnow(), 30, {})
        made.last_pause_prompt = datetime.utcnow()
        made.pauses_unanswered = 1
        with (
            patch.dict(talk_store.TALK_INTERVENTION_ENGINES, {"talk-1": made}),
            patch.object(talk_store, "broadcast_talk_event", new=AsyncMock()) as shown,
        ):
            await talk_store.record_pause_prompt("talk-1", False, "quiet", "model")
            self.assertEqual(made.pauses_unanswered, 1)
            shown.assert_not_awaited()
            await talk_store.record_pause_prompt("talk-1", True, "reflect", "model")
            self.assertIn(pause_prompt.ON_SCREEN, str(shown.await_args.args[2]))
            await talk_store.record_pause_prompt("talk-1", False, "reflect", "model")
            self.assertEqual(made.pauses_unanswered, 0)

    def test_silence_is_counted_from_the_end_of_what_was_said(self):
        from core import talk_store

        clock = SimpleNamespace(utcnow=lambda: self.now)
        self.now = datetime(2026, 1, 1, 12, 0, 0)
        with (
            patch.object(talk_store, "datetime", clock),
            patch.dict(talk_store.TALK_LAST_SPEECH_AT, clear=True),
            patch.dict(talk_store.TALK_IS_SPEAKING, clear=True),
        ):
            talk_store.record_speech_activity("talk-1", True)
            self.now += timedelta(seconds=40)
            talk_store.record_speech_activity("talk-1", False)
            self.assertEqual(talk_store.get_last_heard_at("talk-1"), self.now)


if __name__ == "__main__":
    unittest.main()
