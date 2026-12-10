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
