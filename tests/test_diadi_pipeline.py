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


class SerializerTest(unittest.IsolatedAsyncioTestCase):
    async def test_talk_events_travel_as_protobuf_text_frames(self):
        from pipecat.frames.frames import OutputTransportMessageFrame
        from protobufs import frames_pb2
        from scripts.diadi_pipeline import DiadiProtobufSerializer

        payload = {"type": "speech_activity", "data": {"is_speaking": True}}
        data = await DiadiProtobufSerializer().serialize(
            OutputTransportMessageFrame(message=payload)
        )

        frame = frames_pb2.Frame()
        frame.ParseFromString(data)
        self.assertTrue(frame.HasField("text"))
        self.assertEqual(json.loads(frame.text.text), payload)

    async def test_server_control_message_arrives_as_a_text_frame(self):
        from pipecat.frames.frames import TextFrame
        from protobufs import frames_pb2
        from scripts.diadi_pipeline import DiadiProtobufSerializer

        # Built the way TalkService._notify_pipecat sends it.
        wire = frames_pb2.Frame()
        wire.text.text = json.dumps({"type": "control", "data": {"action": "pause"}})

        frame = await DiadiProtobufSerializer().deserialize(wire.SerializeToString())
        self.assertIsInstance(frame, TextFrame)
        self.assertEqual(json.loads(frame.text)["data"]["action"], "pause")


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
        from pipecat.frames.frames import LLMTextFrame, TTSSpeakFrame
        from pipecat.processors.frame_processor import FrameDirection

        words = LLMTextFrame("Let's hear from Bob.")
        await self.gate.process_frame(words, FrameDirection.DOWNSTREAM)
        self.gate.push_frame.assert_awaited_once_with(words, FrameDirection.DOWNSTREAM)

        self.gate.push_frame.reset_mock()
        self.state.paused = True
        for frame in (LLMTextFrame("Still talking"), TTSSpeakFrame("Hello")):
            await self.gate.process_frame(frame, FrameDirection.DOWNSTREAM)
        self.gate.push_frame.assert_not_awaited()

        self.state.paused = False
        await self.gate.process_frame(words, FrameDirection.DOWNSTREAM)
        self.gate.push_frame.assert_awaited_once_with(words, FrameDirection.DOWNSTREAM)


class EventProcessorsTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from scripts.diadi_pipeline import EventEmitter

        self.output = SimpleNamespace(send_message=AsyncMock())
        self.emitter = EventEmitter(self.output, "talk-1")

    def _sent(self):
        return [call.args[0].message for call in self.output.send_message.await_args_list]

    async def test_speech_activity_is_sent_once_per_change(self):
        from pipecat.frames.frames import UserStartedSpeakingFrame, UserStoppedSpeakingFrame
        from pipecat.processors.frame_processor import FrameDirection
        from scripts.diadi_pipeline import SpeechActivityProcessor

        processor = SpeechActivityProcessor(self.emitter)
        processor.push_frame = AsyncMock()
        # The user aggregator broadcasts each turn frame both ways.
        for frame, direction in (
            (UserStartedSpeakingFrame(), FrameDirection.UPSTREAM),
            (UserStartedSpeakingFrame(), FrameDirection.DOWNSTREAM),
            (UserStoppedSpeakingFrame(), FrameDirection.UPSTREAM),
            (UserStoppedSpeakingFrame(), FrameDirection.DOWNSTREAM),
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
        self.assertEqual(len(after_stt), 1)
