"""Hears the requests that stand in for the cards' buttons, on the bot's side.

Watches finished lines for the facilitator's name plus a request
(core/voice_commands.py). The server gets only which request it was and who
made it, never the words, and decides what to do (core/stage.py). A line that
was a request stops here, so the language model doesn't answer it as well.

It keeps listening while the facilitator is paused: that is how a call comes
back from a break. Nothing else heard then is acted on.
"""

from __future__ import annotations

import time
from typing import Any, Callable, Collection, Iterable, Optional

from pipecat.frames.frames import TranscriptionFrame
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

from core import voice_commands


class CommandProcessor(FrameProcessor):
    """Turns "Diadi, take a break" into an event for the server."""

    def __init__(
        self,
        emitter: Any,
        names: Iterable[str] = (),
        active: Callable[[], Optional[Collection[str]]] = lambda: None,
        speaker_of: Callable[[], Optional[str]] = lambda: None,
    ):
        super().__init__()
        self._emitter = emitter
        self._matcher = voice_commands.CommandMatcher(names)
        self._active = active
        self._speaker_of = speaker_of

    async def process_frame(self, frame, direction: FrameDirection):
        await super().process_frame(frame, direction)

        if direction == FrameDirection.DOWNSTREAM and isinstance(frame, TranscriptionFrame):
            # What the server last said is on offer; before that, the few
            # requests that always work.
            active = self._active()
            speaker = self._speaker_of()
            command = self._matcher.match(
                frame.text or "",
                voice_commands.ALWAYS if active is None else active,
                now=time.monotonic(),
                speaker=speaker,
            )
            if command:
                data = {"command": command}
                if speaker:
                    data["speaker"] = speaker
                await self._emitter.emit("command", data)
                return

        await self.push_frame(frame, direction)
