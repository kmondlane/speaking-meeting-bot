"""Runs the bot's side of Diadi's wire format in a separate Python process.

pipecat's protobuf serializer and the server's protobufs/frames_pb2.py both
register "frames.proto", so they cannot share a process. In production the
bot and the server are separate processes too; these helpers keep tests honest
about that by doing the bot's half in a child interpreter.
"""

import json
import os
import subprocess
import sys

_SERIALIZE_EVENT = """
import asyncio, json, sys
from pipecat.frames.frames import OutputTransportMessageFrame
from scripts.diadi_serializer import DiadiProtobufSerializer

async def run():
    serializer = DiadiProtobufSerializer()
    out = []
    for payload in json.loads(sys.argv[1]):
        data = await serializer.serialize(OutputTransportMessageFrame(message=payload))
        out.append(data.hex())
    print(json.dumps(out))

asyncio.run(run())
"""

_RECEIVE_CONTROL = """
import asyncio, json, sys
from unittest.mock import AsyncMock, MagicMock
from pipecat.frames.frames import LLMTextFrame, TextFrame
from pipecat.processors.frame_processor import FrameDirection
from scripts.diadi_pipeline import build_diadi_processors
from scripts.diadi_serializer import DiadiProtobufSerializer

async def run():
    frame = await DiadiProtobufSerializer().deserialize(bytes.fromhex(sys.argv[1]))
    before_stt, _, before_tts = build_diadi_processors(MagicMock(), "talk")
    control, gate = before_stt[0], before_tts[0]
    control.push_frame = AsyncMock()
    gate.push_frame = AsyncMock()
    await control.process_frame(frame, FrameDirection.DOWNSTREAM)
    await gate.process_frame(LLMTextFrame("Bob, your turn."), FrameDirection.DOWNSTREAM)
    print(json.dumps({
        "is_text_frame": type(frame) is TextFrame,
        "paused": control._state.paused,
        "control_passed_on": control.push_frame.await_count,
        "bot_words_passed_on": gate.push_frame.await_count,
    }))

asyncio.run(run())
"""


def _run(code: str, arg: str) -> str:
    result = subprocess.run(
        [sys.executable, "-c", code, arg],
        capture_output=True,
        text=True,
        env=os.environ.copy(),
        timeout=180,
    )
    assert result.returncode == 0, result.stderr[-1500:]
    return result.stdout.strip().splitlines()[-1]


def bot_serializes_events(payloads: list) -> list:
    """The bytes a Diadi bot puts on the socket for each talk event."""
    return [bytes.fromhex(h) for h in json.loads(_run(_SERIALIZE_EVENT, json.dumps(payloads)))]


def bot_receives_control(data: bytes) -> dict:
    """What the bot's processors make of a frame the server sent it."""
    return json.loads(_run(_RECEIVE_CONTROL, data.hex()))


_RUN_PIPELINE = """
import asyncio, json
from types import SimpleNamespace
from unittest.mock import AsyncMock
from pipecat.frames.frames import EndFrame, LLMFullResponseStartFrame, LLMTextFrame, TextFrame, TTSSpeakFrame
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
from scripts import meetingbaas as m
from scripts.diadi_pipeline import build_diadi_processors

class Sink(FrameProcessor):
    def __init__(self):
        super().__init__()
        self.words = []

    async def process_frame(self, frame, direction):
        await super().process_frame(frame, direction)
        if isinstance(frame, (LLMTextFrame, TTSSpeakFrame)):
            self.words.append(frame.text)
        await self.push_frame(frame, direction)

def control(action, **data):
    return TextFrame(json.dumps({"type": "control", "data": {"action": action, **data}}))

async def run():
    output = SimpleNamespace(send_message=AsyncMock())
    before_stt, after_stt, before_tts = build_diadi_processors(output, "talk")
    sink = Sink()
    worker, runner = await m.build_pipeline_runner(
        m.Pipeline([*before_stt, *after_stt, *before_tts, sink])
    )
    running = asyncio.create_task(runner.run())
    for frames in (
        [LLMTextFrame("before")],
        [control("speak", text="Bob, we haven't heard from you yet.")],
        [control("pause")],
        [LLMTextFrame("while paused")],
        [control("speak", text="spoken while paused")],
        [control("resume")],
        [LLMTextFrame("the end of an answer whose start nobody heard")],
        [LLMFullResponseStartFrame(), LLMTextFrame("after")],
    ):
        await worker.queue_frames(frames)
        await asyncio.sleep(0.3)
    await worker.queue_frames([EndFrame()])
    await asyncio.wait_for(running, timeout=15)
    print(json.dumps(sink.words))

asyncio.run(run())
"""


def bot_pipeline_words_through_pause() -> list:
    """Words that get past the Diadi processors in a running pipecat pipeline:
    the bot's own words and lines the server asks it to speak, with a pause
    and a resume from the server in the middle."""
    return json.loads(_run(_RUN_PIPELINE, ""))


_RUN_IDLE = """
import asyncio, json
from scripts import meetingbaas as m

m.IDLE_TIMEOUT_SECS = 0.3
asked = []

class Idle:
    def should_end(self, idle_secs):
        asked.append(idle_secs)
        return len(asked) == 3

async def run():
    worker, runner = await m.build_pipeline_runner(m.Pipeline([]), Idle())
    await asyncio.wait_for(runner.run(), timeout=15)
    print(json.dumps(asked))

asyncio.run(run())
"""


def bot_idle_timeouts_before_it_ends() -> list:
    """The idle timeouts a running Diadi pipeline asks about before it ends."""
    return json.loads(_run(_RUN_IDLE, ""))


_RUN_TURNS = """
import asyncio, json, sys
from types import SimpleNamespace
from unittest.mock import AsyncMock
from pipecat.frames.frames import (
    EndFrame, LLMContextFrame, TranscriptionFrame,
    VADUserStartedSpeakingFrame, VADUserStoppedSpeakingFrame,
)
from pipecat.processors.frame_processor import FrameProcessor
from pipecat.turns.user_stop import SpeechTimeoutUserTurnStopStrategy
from scripts import meetingbaas as m
from scripts.diadi_pipeline import EventEmitter, SpeechActivityProcessor

said, phrases = json.loads(sys.argv[1])
asked = []

class Model(FrameProcessor):
    async def process_frame(self, frame, direction):
        await super().process_frame(frame, direction)
        if isinstance(frame, LLMContextFrame):
            asked.append(str(frame.context.messages[-1]["content"]))
        await self.push_frame(frame, direction)

async def run():
    output = SimpleNamespace(send_message=AsyncMock())
    # The bot's own start strategy for respond_mode "mentioned"; a plain
    # timeout ends the turn, so no audio is needed.
    user = m.LLMContextAggregatorPair(
        m.LLMContext([]),
        user_params=m.LLMUserAggregatorParams(
            user_turn_strategies=m.UserTurnStrategies(
                start=[m.WakePhraseUserTurnStartStrategy(
                    phrases=phrases, timeout=0.5, single_activation=True,
                )],
                stop=[SpeechTimeoutUserTurnStopStrategy(user_speech_timeout=0.1)],
            ),
            empty_user_turn=None,
        ),
    ).user()
    worker, runner = await m.build_pipeline_runner(
        m.Pipeline([SpeechActivityProcessor(EventEmitter(output, "talk")), user, Model()])
    )
    running = asyncio.create_task(runner.run())
    for words in said:
        await worker.queue_frames([VADUserStartedSpeakingFrame()])
        await asyncio.sleep(0.1)
        await worker.queue_frames([TranscriptionFrame(words, "someone", "2026-12-15T12:00:00Z")])
        await asyncio.sleep(0.1)
        await worker.queue_frames([VADUserStoppedSpeakingFrame()])
        await asyncio.sleep(1.2)
    await worker.queue_frames([EndFrame()])
    await asyncio.wait_for(running, timeout=15)
    print(json.dumps({
        "asked": asked,
        "speaking": [
            call.args[0].message["data"]["is_speaking"]
            for call in output.send_message.await_args_list
        ],
    }))

asyncio.run(run())
"""


def bot_turns_from_speech(said: list, wake_phrases: list) -> dict:
    """What a running pipeline does with these spoken lines: which ones reach
    the model, and the speech_activity events sent to the server."""
    return json.loads(_run(_RUN_TURNS, json.dumps([said, wake_phrases])))


_RUN_YIELD = """
import asyncio, json
from types import SimpleNamespace
from unittest.mock import AsyncMock
from pipecat.frames.frames import (
    EndFrame, InterruptionFrame, TextFrame, TTSSpeakFrame,
    VADUserStartedSpeakingFrame, VADUserStoppedSpeakingFrame,
)
from pipecat.processors.frame_processor import FrameProcessor
from scripts import meetingbaas as m
from scripts.diadi_pipeline import build_diadi_processors

class Sink(FrameProcessor):
    def __init__(self):
        super().__init__()
        self.words, self.interruptions = [], 0

    async def process_frame(self, frame, direction):
        await super().process_frame(frame, direction)
        if isinstance(frame, TTSSpeakFrame):
            self.words.append(frame.text)
        elif isinstance(frame, InterruptionFrame):
            self.interruptions += 1
        await self.push_frame(frame, direction)

async def run():
    output = SimpleNamespace(send_message=AsyncMock())
    before_stt, after_stt, before_tts = build_diadi_processors(output, "talk")
    sink = Sink()
    worker, runner = await m.build_pipeline_runner(
        m.Pipeline([*before_stt, *after_stt, *before_tts, sink])
    )
    running = asyncio.create_task(runner.run())
    ask = {"type": "control", "data": {"action": "speak_into_pause", "people": []}}
    await worker.queue_frames([TextFrame(json.dumps(ask))])
    await asyncio.sleep(0.5)

    async def talk(seconds):
        before = sink.interruptions
        await worker.queue_frames([VADUserStartedSpeakingFrame()])
        await asyncio.sleep(seconds)
        await worker.queue_frames([VADUserStoppedSpeakingFrame()])
        await asyncio.sleep(0.6)
        return sink.interruptions - before

    cough = await talk(0.1)
    speaker = await talk(0.9)
    await worker.queue_frames([EndFrame()])
    await asyncio.wait_for(running, timeout=15)
    events = [call.args[0].message for call in output.send_message.await_args_list]
    print(json.dumps({
        "spoken": sink.words,
        "interrupted_by_cough": cough,
        "interrupted_by_speaker": speaker,
        "reported": [e["data"] for e in events if e.get("type") == "pause_prompt"],
    }))

asyncio.run(run())
"""


def bot_yields_to_a_speaker() -> dict:
    """A line spoken into a pause in a running pipeline, then a cough, then
    someone talking over it."""
    return json.loads(_run(_RUN_YIELD, ""))
