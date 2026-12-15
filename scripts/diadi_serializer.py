"""Wire format for a Diadi bot's talk events (see scripts/diadi_pipeline.py).

Kept in its own module because pipecat's protobuf serializer registers
"frames.proto", as does the server's protobufs/frames_pb2.py; the two can't be
imported into one process. The bot imports this; the server never does.
"""

import json

from pipecat.frames.frames import (
    OutputTransportMessageFrame,
    OutputTransportMessageUrgentFrame,
    TextFrame,
)
from pipecat.serializers.protobuf import ProtobufFrameSerializer


class DiadiProtobufSerializer(ProtobufFrameSerializer):
    """Sends transport messages as TextFrame JSON, which the server can parse."""

    async def serialize(self, frame):
        if isinstance(frame, (OutputTransportMessageFrame, OutputTransportMessageUrgentFrame)):
            payload = frame.message
            if not isinstance(payload, str):
                payload = json.dumps(payload)
            frame = TextFrame(payload)
        return await super().serialize(frame)
