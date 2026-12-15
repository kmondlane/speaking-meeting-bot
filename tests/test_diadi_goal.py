"""Goal drift: the bot judges whether the talk is on its goal and sends only
true or false; the server turns a sustained "no" into the drift nudge."""

import asyncio
import json
import unittest
from datetime import datetime, timedelta
from unittest.mock import AsyncMock


class ParseAnswerTest(unittest.TestCase):
    def test_reads_yes_and_no_and_nothing_else(self):
        from scripts.diadi_goal import parse_answer

        self.assertTrue(parse_answer("Yes."))
        self.assertFalse(parse_answer(" no"))
        self.assertIsNone(parse_answer("It depends"))
        self.assertIsNone(parse_answer(""))


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


class GoalDriftProcessorTest(unittest.IsolatedAsyncioTestCase):
    def _processor(self, answer="no", paused=False):
        from scripts.diadi_goal import GoalDriftProcessor

        self.emitter = AsyncMock()
        self.asked = []

        async def ask(prompt):
            self.asked.append(prompt)
            return answer

        self.clock = Clock()
        proc = GoalDriftProcessor(
            self.emitter, "Split the weekend school runs", ask,
            is_paused=lambda: paused, clock=self.clock,
        )
        proc.push_frame = AsyncMock()
        return proc

    async def _say(self, proc, at, text):
        from pipecat.frames.frames import TranscriptionFrame
        from pipecat.processors.frame_processor import FrameDirection

        self.clock.now = at
        await proc.process_frame(
            TranscriptionFrame(text=text, user_id="u", timestamp="t"), FrameDirection.DOWNSTREAM
        )
        if proc._task:
            await proc._task

    async def test_waits_two_minutes_then_sends_only_the_answer(self):
        proc = self._processor(answer="No")
        words = "we talked about the football match last night and the new restaurant downtown"
        await self._say(proc, 0, words)
        await self._say(proc, 60, words)
        self.assertEqual(self.asked, [], "no check before two minutes")
        await self._say(proc, 121, words)
        self.assertEqual(len(self.asked), 1)
        self.assertIn("Split the weekend school runs", self.asked[0])
        self.emitter.emit.assert_awaited_once_with("goal", {"on_goal": False})
        # Not again within the minute.
        await self._say(proc, 150, words)
        self.assertEqual(len(self.asked), 1)
        await self._say(proc, 182, words)
        self.assertEqual(len(self.asked), 2)

    async def test_sends_nothing_while_paused_or_when_the_answer_is_unclear(self):
        words = "one two three four five six seven eight nine ten eleven twelve thirteen"
        proc = self._processor(paused=True)
        for at in (0, 60, 125):
            await self._say(proc, at, words)
        self.assertEqual(self.asked, [])
        proc = self._processor(answer="Maybe")
        for at in (0, 60, 125):
            await self._say(proc, at, words)
        self.assertEqual(len(self.asked), 1)
        self.emitter.emit.assert_not_awaited()

    async def test_a_failed_check_sends_nothing(self):
        from scripts.diadi_goal import GoalDriftProcessor

        emitter = AsyncMock()

        async def broken(prompt):
            raise RuntimeError("no network")

        proc = GoalDriftProcessor(emitter, "goal", broken)
        proc._heard.append((0.0, "some words"))
        self.assertIsNone(await proc.check())
        emitter.emit.assert_not_awaited()

    async def test_short_window_forgets_old_speech(self):
        proc = self._processor()
        await self._say(proc, 0, "old words that should be forgotten")
        await self._say(proc, 200, "new")
        self.assertEqual([t for _, t in proc._heard], ["new"])


class BuildProcessorsTest(unittest.TestCase):
    def test_goal_check_is_added_only_with_a_goal_and_a_model(self):
        from scripts.diadi_goal import GoalDriftProcessor
        from scripts.diadi_pipeline import build_diadi_processors

        async def ask(prompt):
            return "yes"

        transport = AsyncMock()
        _, after, _ = build_diadi_processors(transport, "t1")
        self.assertFalse(any(isinstance(p, GoalDriftProcessor) for p in after))
        _, after, _ = build_diadi_processors(transport, "t1", goal="Plan the move", ask=ask)
        self.assertTrue(any(isinstance(p, GoalDriftProcessor) for p in after))

    def test_no_key_means_no_goal_check(self):
        import os
        from unittest import mock

        from scripts.diadi_goal import build_goal_asker

        env = {"LLM_PROVIDER": "openai", "OPENAI_API_KEY": "", "ANTHROPIC_API_KEY": "", "ZAI_API_KEY": ""}
        with mock.patch.dict(os.environ, env):
            self.assertIsNone(build_goal_asker({"name": "x"}))


class ServerSideGoalTest(unittest.TestCase):
    def tearDown(self):
        from core import talk_store

        talk_store.TALK_ON_GOAL.pop("g1", None)

    def test_a_recent_no_counts_and_an_old_one_fades(self):
        from core import talk_store

        self.assertTrue(talk_store.get_on_goal("g1"))
        talk_store.record_on_goal("g1", False)
        self.assertFalse(talk_store.get_on_goal("g1"))
        later = datetime.utcnow() + timedelta(seconds=talk_store.GOAL_ANSWER_TTL_SECS + 1)
        self.assertTrue(talk_store.get_on_goal("g1", now=later))

    def test_the_bot_event_reaches_the_store(self):
        from app import diadi_websockets
        from core import talk_store

        payload = json.dumps({"type": "goal", "session_id": "g1", "data": {"on_goal": False}})
        handled = asyncio.run(diadi_websockets._handle_pipecat_event_payload(payload, "client-g1"))
        self.assertTrue(handled)
        self.assertFalse(talk_store.get_on_goal("g1"))

    def test_sustained_drift_triggers_the_nudge(self):
        from core.intervention_engine import InterventionEngine, InterventionType

        engine = InterventionEngine("g1", datetime.utcnow() - timedelta(minutes=10), 30)
        engine.goal_drift_start = datetime.utcnow() - timedelta(minutes=3)
        intervention = engine.evaluate(
            balance_status="balanced", is_on_goal=False, session_goal="Plan the move"
        )
        self.assertIsNotNone(intervention)
        self.assertEqual(intervention.type, InterventionType.GOAL_DRIFT)


if __name__ == "__main__":
    unittest.main()
