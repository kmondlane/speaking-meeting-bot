"""Diadi's facilitation processors in the bot (scripts/diadi_pipeline.py).

These run in the Pipecat child only for bots started for a talk. Each test
drives a processor directly, as tests/test_idle_reengagement.py does.
"""

import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock


def _control(action, **data):
    from pipecat.frames.frames import TextFrame

    return TextFrame(json.dumps({"type": "control", "data": {"action": action, **data}}))


class DiadiTalkIdTest(unittest.TestCase):
    def test_only_bots_started_for_a_talk_get_a_talk_id(self):
        from scripts.diadi_pipeline import diadi_talk_id

        self.assertEqual(diadi_talk_id({"diadi_talk_id": "talk-1"}), "talk-1")
        self.assertIsNone(diadi_talk_id({"name": "Any persona"}))
        self.assertIsNone(diadi_talk_id(None))


class WireFormatTest(unittest.TestCase):
    """Bot and server agree on the wire format (bot side runs in its own process)."""

    def test_talk_events_reach_the_server_as_protobuf_text_frames(self):
        from protobufs import frames_pb2
        from tests.diadi_bot_side import bot_serializes_events

        payload = {"type": "speech_activity", "data": {"is_speaking": True}}
        (data,) = bot_serializes_events([payload])

        frame = frames_pb2.Frame()
        frame.ParseFromString(data)
        self.assertTrue(frame.HasField("text"))
        self.assertEqual(json.loads(frame.text.text), payload)

    def test_server_pause_reaches_the_bot_and_silences_it(self):
        from protobufs import frames_pb2
        from tests.diadi_bot_side import bot_receives_control

        # Built the way TalkService._notify_pipecat sends it.
        wire = frames_pb2.Frame()
        wire.text.text = json.dumps({"type": "control", "data": {"action": "pause"}})

        self.assertEqual(
            bot_receives_control(wire.SerializeToString()),
            {
                "is_text_frame": True,
                "paused": True,
                "control_passed_on": 0,
                "bot_words_passed_on": 0,
            },
        )


class RunningPipelineTest(unittest.TestCase):
    def test_bot_speaks_interventions_and_pause_silences_it(self):
        from tests.diadi_bot_side import bot_pipeline_words_through_pause

        self.assertEqual(
            bot_pipeline_words_through_pause(),
            ["before", "Bob, we haven't heard from you yet.", "after"],
        )

    def test_a_diadi_pipeline_asks_before_it_ends_on_silence(self):
        from tests.diadi_bot_side import bot_idle_timeouts_before_it_ends

        self.assertEqual(bot_idle_timeouts_before_it_ends(), [0.3, 0.3, 0.3])


class TimeUpTest(unittest.IsolatedAsyncioTestCase):
    async def test_timer_ends_the_talk_when_time_runs_out(self):
        from datetime import datetime, timedelta
        from unittest.mock import patch

        from core import talk_store

        talk_store.TALK_TIMER_STATE["t1"] = talk_store.TalkTimerState(
            started_at=datetime.utcnow() - timedelta(minutes=31)
        )
        try:
            with patch.object(talk_store, "end_talk_when_time_is_up", new=AsyncMock()) as end:
                await talk_store._run_talk_timer("t1", 30)
                await talk_store.TALK_END_TASKS["t1"]
            end.assert_awaited_once_with("t1")
        finally:
            talk_store.TALK_TIMER_STATE.pop("t1", None)
            talk_store.TALK_END_TASKS.pop("t1", None)


class SpeakInterventionTest(unittest.IsolatedAsyncioTestCase):
    async def _spoken(
        self, modality, interrupt_authority=True, kind=None, metadata=None
    ):
        from types import SimpleNamespace
        from unittest.mock import patch

        from app.services.talk_service import talk_service
        from core.intervention_engine import InterventionType
        from core.talk_store import speak_intervention

        talk = SimpleNamespace(
            id="talk-1",
            client_id="client-1",
            facilitator=SimpleNamespace(interrupt_authority=interrupt_authority),
        )
        intervention = SimpleNamespace(
            modality=modality, message="Bob, your turn.",
            type=kind or InterventionType.BALANCE,
            metadata=metadata or {},
            id="line-1",
        )
        with patch.object(talk_service, "_notify_pipecat", new=AsyncMock()) as notify:
            await speak_intervention(talk, intervention)
        return notify

    async def test_voice_interventions_are_sent_to_the_bot_to_speak(self):
        from core.intervention_engine import InterventionModality

        notify = await self._spoken(InterventionModality.VOICE)
        notify.assert_awaited_once_with(
            "client-1",
            {
                "action": "speak",
                "text": "Bob, your turn.",
                "wait": True,
                "line_id": "line-1",
            },
        )

    async def test_the_bot_is_told_when_the_line_asks_for_a_break(self):
        from core import referee
        from core.intervention_engine import InterventionModality

        notify = await self._spoken(
            InterventionModality.VOICE, metadata={"step": referee.BREAK}
        )
        self.assertTrue(notify.await_args.args[1]["break"])

    async def test_visual_interventions_stay_on_screen(self):
        from core.intervention_engine import InterventionModality

        (await self._spoken(InterventionModality.VISUAL)).assert_not_awaited()

    async def test_no_spoken_interventions_without_interrupt_authority(self):
        from core.intervention_engine import InterventionModality

        notify = await self._spoken(InterventionModality.VOICE, interrupt_authority=False)
        notify.assert_not_awaited()

    async def test_a_call_out_is_spoken_even_without_interrupt_authority(self):
        # It waits for the speaker to finish, so it interrupts nobody.
        from core.intervention_engine import InterventionModality, InterventionType

        notify = await self._spoken(
            InterventionModality.VOICE,
            interrupt_authority=False,
            kind=InterventionType.CONDUCT,
        )
        notify.assert_awaited_once()


class ControlAndGateTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from scripts.diadi_pipeline import (
            ControlMessageProcessor,
            FacilitationGate,
            FacilitationState,
        )

        self.state = FacilitationState()
        self.control = ControlMessageProcessor(self.state)
        self.control.push_frame = AsyncMock()
        self.gate = FacilitationGate(self.state)
        self.gate.push_frame = AsyncMock()

    async def test_pause_and_resume_control_messages_are_consumed(self):
        from pipecat.processors.frame_processor import FrameDirection

        await self.control.process_frame(_control("pause"), FrameDirection.DOWNSTREAM)
        self.assertTrue(self.state.paused)
        await self.control.process_frame(_control("resume"), FrameDirection.DOWNSTREAM)
        self.assertFalse(self.state.paused)
        await self.control.process_frame(
            _control("update_settings", settings={"silence_detection": False}),
            FrameDirection.DOWNSTREAM,
        )
        self.assertEqual(self.state.settings, {"silence_detection": False})
        self.control.push_frame.assert_not_awaited()

    async def test_transcripts_and_other_text_pass_through_control(self):
        from pipecat.frames.frames import TextFrame, TranscriptionFrame
        from pipecat.processors.frame_processor import FrameDirection

        transcript = TranscriptionFrame(
            json.dumps({"type": "control", "data": {"action": "pause"}}),
            "participant",
            "2026-12-10T12:00:00Z",
        )
        plain = TextFrame("hello")
        for frame in (transcript, plain):
            await self.control.process_frame(frame, FrameDirection.DOWNSTREAM)
        self.assertFalse(self.state.paused)
        self.assertEqual(self.control.push_frame.await_count, 2)

    async def test_gate_drops_the_bots_words_only_while_paused(self):
        from pipecat.frames.frames import (
            LLMFullResponseStartFrame,
            LLMTextFrame,
            TTSSpeakFrame,
        )
        from pipecat.processors.frame_processor import FrameDirection

        words = LLMTextFrame("Let's hear from Bob.")
        await self.gate.process_frame(words, FrameDirection.DOWNSTREAM)
        self.gate.push_frame.assert_awaited_once_with(words, FrameDirection.DOWNSTREAM)

        self.gate.push_frame.reset_mock()
        self.state.paused = True
        for frame in (LLMTextFrame("Still talking"), TTSSpeakFrame("Hello")):
            await self.gate.process_frame(frame, FrameDirection.DOWNSTREAM)
        self.gate.push_frame.assert_not_awaited()

        # The end of an answer whose start was dropped makes no sense alone.
        self.state.paused = False
        await self.gate.process_frame(words, FrameDirection.DOWNSTREAM)
        self.gate.push_frame.assert_not_awaited()
        start = LLMFullResponseStartFrame()
        for frame in (start, words):
            await self.gate.process_frame(frame, FrameDirection.DOWNSTREAM)
        self.assertEqual(
            [call.args[0] for call in self.gate.push_frame.await_args_list],
            [start, words],
        )


class EventProcessorsTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from scripts.diadi_pipeline import EventEmitter

        self.output = SimpleNamespace(send_message=AsyncMock())
        self.emitter = EventEmitter(self.output, "talk-1")

    def _sent(self):
        return [call.args[0].message for call in self.output.send_message.await_args_list]

    async def test_speech_activity_is_sent_once_per_change(self):
        from pipecat.frames.frames import (
            VADUserStartedSpeakingFrame,
            VADUserStoppedSpeakingFrame,
        )
        from pipecat.processors.frame_processor import FrameDirection
        from scripts.diadi_pipeline import SpeechActivityProcessor

        processor = SpeechActivityProcessor(self.emitter)
        processor.push_frame = AsyncMock()
        # The user aggregator broadcasts each voice detection frame both ways.
        for frame, direction in (
            (VADUserStartedSpeakingFrame(), FrameDirection.UPSTREAM),
            (VADUserStartedSpeakingFrame(), FrameDirection.DOWNSTREAM),
            (VADUserStoppedSpeakingFrame(), FrameDirection.UPSTREAM),
            (VADUserStoppedSpeakingFrame(), FrameDirection.DOWNSTREAM),
        ):
            await processor.process_frame(frame, direction)

        self.assertEqual(
            self._sent(),
            [
                {"type": "speech_activity", "data": {"is_speaking": True}, "session_id": "talk-1"},
                {"type": "speech_activity", "data": {"is_speaking": False}, "session_id": "talk-1"},
            ],
        )
        self.assertEqual(processor.push_frame.await_count, 4)

    async def test_diarized_transcript_reports_talk_time_per_speaker(self):
        from pipecat.frames.frames import TranscriptionFrame
        from pipecat.processors.frame_processor import FrameDirection
        from scripts.diadi_pipeline import DiarizationProcessor

        def word(speaker, start, end):
            return SimpleNamespace(speaker=speaker, start=start, end=end)

        result = SimpleNamespace(
            channel=SimpleNamespace(
                alternatives=[
                    SimpleNamespace(
                        words=[word(0, 0.0, 0.5), word(0, 0.5, 1.0), word(1, 1.2, 1.5)]
                    )
                ]
            )
        )
        frame = TranscriptionFrame("hi there you", "participant", "2026-12-10T12:00:00Z")
        frame.result = result

        processor = DiarizationProcessor(self.emitter)
        processor.push_frame = AsyncMock()
        await processor.process_frame(frame, FrameDirection.DOWNSTREAM)

        self.assertEqual(
            self._sent(),
            [
                {
                    "type": "speaker_durations",
                    "data": {"durations_ms": {"0": 1000, "1": 300}},
                    "session_id": "talk-1",
                }
            ],
        )
        processor.push_frame.assert_awaited_once_with(frame, FrameDirection.DOWNSTREAM)

    async def test_transcript_without_speaker_labels_sends_nothing(self):
        from pipecat.frames.frames import TranscriptionFrame
        from pipecat.processors.frame_processor import FrameDirection
        from scripts.diadi_pipeline import DiarizationProcessor

        processor = DiarizationProcessor(self.emitter)
        processor.push_frame = AsyncMock()
        frame = TranscriptionFrame("hello", "participant", "2026-12-10T12:00:00Z")
        await processor.process_frame(frame, FrameDirection.DOWNSTREAM)

        self.output.send_message.assert_not_awaited()
        processor.push_frame.assert_awaited_once()

    async def test_tension_sends_only_a_level_never_the_words(self):
        from pipecat.frames.frames import TranscriptionFrame
        from pipecat.processors.frame_processor import FrameDirection
        from scripts.diadi_pipeline import TensionProcessor

        processor = TensionProcessor(self.emitter)
        processor.push_frame = AsyncMock()
        calm = TranscriptionFrame("Let's plan the weekend", "participant", "2026-12-12T12:00:00Z")
        sharp = TranscriptionFrame("You never listen, it's pathetic", "participant", "2026-12-12T12:00:05Z")
        await processor.process_frame(calm, FrameDirection.DOWNSTREAM)
        await processor.process_frame(sharp, FrameDirection.DOWNSTREAM)

        sent = self._sent()
        self.assertEqual([m["type"] for m in sent], ["tension", "tension"])
        self.assertEqual(sent[0]["data"], {"level": 0.0})
        self.assertGreater(sent[1]["data"]["level"], 0.0)
        self.assertEqual(set(sent[1]["data"]), {"level"})
        self.assertEqual(processor.push_frame.await_count, 2)


class SpeaksOnlyWhenCalledOnTest(unittest.TestCase):
    """The facilitator answers when called on, not on every turn."""

    def test_the_model_is_asked_only_about_turns_that_call_on_it(self):
        from app.services.talk_service import FACILITATOR_WAKE_PHRASES
        from tests.diadi_bot_side import bot_turns_from_speech
        from utils.wake_phrases import wake_phrases_for

        said = [
            "I think we should launch in March",
            "Maybe we should see a mediator about this",
            "Diadi, what have we agreed so far?",
            "March still feels too early to me",
        ]
        heard = bot_turns_from_speech(
            said, wake_phrases_for("Neutral Mediator", FACILITATOR_WAKE_PHRASES)
        )

        self.assertEqual(heard["asked"], ["Diadi, what have we agreed so far?"])
        # Talk the facilitator stays out of still counts as speech, not silence.
        self.assertEqual(heard["speaking"], [True, False] * len(said))


class BuildProcessorsTest(unittest.TestCase):
    def test_pause_state_is_shared_between_control_and_gate(self):
        from scripts.diadi_pipeline import (
            ControlMessageProcessor,
            FacilitationGate,
            build_diadi_processors,
        )

        before_stt, after_stt, before_tts = build_diadi_processors(
            SimpleNamespace(send_message=AsyncMock()), "talk-1"
        )
        control = next(p for p in before_stt if isinstance(p, ControlMessageProcessor))
        gate = before_tts[0]
        self.assertIsInstance(gate, FacilitationGate)
        self.assertIs(control._state, gate._state)
        # Talk time, tension, the referee, spoken requests and speaking into a
        # pause.
        self.assertEqual(len(after_stt), 5)
