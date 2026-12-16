"""Diadi facilitation processors for the Pipecat child (scripts/meetingbaas.py).

Ported from the fork's pipecat 0.0.69 pipeline to pipecat 1.12. They are only
added to the pipeline when the bot was started for a Diadi talk, which the
parent marks with persona_data["diadi_talk_id"] (app/services/talk_service.py).

Server and child talk over the same protobuf socket as the audio:
- child -> server: events as JSON in a TextFrame ({"type", "data"}), read by
  app/diadi_websockets.py. The server's protobufs/frames.proto has no
  MessageFrame, so transport messages are re-wrapped as text frames by
  DiadiProtobufSerializer (scripts/diadi_serializer.py).
- server -> child: {"type": "control", "data": {"action": ...}} in a TextFrame,
  consumed by ControlMessageProcessor before it can reach the LLM or TTS.
  While paused, FacilitationGate drops the bot's words before TTS.
"""

import json
from dataclasses import dataclass, field
from typing import Any, Dict, Optional

from pipecat.frames.frames import (
    OutputTransportMessageFrame,
    SystemFrame,
    TextFrame,
    TTSSpeakFrame,
    TranscriptionFrame,
    VADUserStartedSpeakingFrame,
    VADUserStoppedSpeakingFrame,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

from core.tension import TensionMeter
from meetingbaas_pipecat.utils.logger import logger


def diadi_talk_id(persona: Optional[dict]) -> Optional[str]:
    """The talk this bot facilitates, or None for an ordinary /bots bot."""
    if not isinstance(persona, dict):
        return None
    talk_id = persona.get("diadi_talk_id")
    return str(talk_id) if talk_id else None


@dataclass
class FacilitationState:
    """Facilitation control state received from the server."""

    paused: bool = False
    settings: Dict[str, Any] = field(default_factory=dict)


class ControlMessageProcessor(FrameProcessor):
    """Consumes control messages from the server and updates the state."""

    def __init__(self, state: FacilitationState, speaker: "FacilitationGate | None" = None):
        super().__init__()
        self._state = state
        self._speaker = speaker

    async def process_frame(self, frame, direction: FrameDirection):
        await super().process_frame(frame, direction)

        # Only plain text frames from the server; a TranscriptionFrame is a
        # TextFrame too and must pass untouched.
        if direction != FrameDirection.DOWNSTREAM or type(frame) is not TextFrame:
            await self.push_frame(frame, direction)
            return

        raw = (frame.text or "").strip()
        if not raw:
            return

        try:
            message = json.loads(raw)
        except json.JSONDecodeError:
            await self.push_frame(frame, direction)
            return

        if not isinstance(message, dict) or message.get("type") != "control":
            await self.push_frame(frame, direction)
            return

        data = message.get("data") or {}
        action = data.get("action")
        if action == "pause":
            self._state.paused = True
            logger.info("[DIADI] Facilitation paused by the server")
        elif action == "resume":
            self._state.paused = False
            logger.info("[DIADI] Facilitation resumed by the server")
        elif action == "speak":
            text = str(data.get("text") or "").strip()
            if text and self._speaker is not None:
                await self._speaker.say(text)
        elif action == "update_settings":
            settings = data.get("settings") or {}
            if isinstance(settings, dict):
                self._state.settings.update(settings)
                logger.info(f"[DIADI] Settings updated: {settings}")
        else:
            logger.warning(f"[DIADI] Unknown control action: {action}")
        # Control messages stop here.


class EventEmitter:
    """Sends structured events back to the server over the Pipecat transport."""

    def __init__(self, output_transport, talk_id: Optional[str] = None):
        self._output = output_transport
        self._talk_id = talk_id

    async def emit(self, event_type: str, data: Dict[str, Any]) -> None:
        payload: Dict[str, Any] = {"type": event_type, "data": data}
        if self._talk_id:
            payload["session_id"] = self._talk_id
        try:
            await self._output.send_message(OutputTransportMessageFrame(message=payload))
        except Exception as exc:
            logger.error(f"[DIADI] Failed to send {event_type}: {exc}")


class SpeechActivityProcessor(FrameProcessor):
    """Emits speech_activity events whenever anyone in the talk speaks.

    Uses the voice detector's frames, not the user turn frames: the
    facilitator only takes a turn when it is called on, so turn frames would
    report two people talking to each other as silence. The user aggregator
    owns VAD and broadcasts these frames both ways, so a processor placed
    before it sees them travelling upstream. Either direction counts; state
    dedupes.
    """

    def __init__(self, emitter: EventEmitter):
        super().__init__()
        self._emitter = emitter
        self._is_speaking = False

    async def process_frame(self, frame, direction: FrameDirection):
        await super().process_frame(frame, direction)

        if isinstance(frame, VADUserStartedSpeakingFrame) and not self._is_speaking:
            self._is_speaking = True
            await self._emitter.emit("speech_activity", {"is_speaking": True})
        elif isinstance(frame, VADUserStoppedSpeakingFrame) and self._is_speaking:
            self._is_speaking = False
            await self._emitter.emit("speech_activity", {"is_speaking": False})

        await self.push_frame(frame, direction)


class DiarizationProcessor(FrameProcessor):
    """Emits per-speaker talk time from Deepgram's diarized final transcripts.

    Needs DeepgramSTTService with diarize=True; with any other STT the frames
    carry no speaker labels and nothing is emitted.
    """

    def __init__(self, emitter: EventEmitter):
        super().__init__()
        self._emitter = emitter

    @staticmethod
    def _extract_durations(frame: TranscriptionFrame) -> Dict[str, int]:
        result = getattr(frame, "result", None)
        try:
            alternatives = result.channel.alternatives
        except Exception:
            return {}
        if not alternatives:
            return {}

        durations: Dict[str, int] = {}
        for word in getattr(alternatives[0], "words", None) or []:
            speaker = getattr(word, "speaker", None)
            start = getattr(word, "start", None)
            end = getattr(word, "end", None)
            if speaker is None or start is None or end is None:
                continue
            duration_ms = int(max((end - start) * 1000, 0))
            if duration_ms > 0:
                key = str(speaker)
                durations[key] = durations.get(key, 0) + duration_ms
        return durations

    async def process_frame(self, frame, direction: FrameDirection):
        await super().process_frame(frame, direction)

        if direction == FrameDirection.DOWNSTREAM and isinstance(frame, TranscriptionFrame):
            durations = self._extract_durations(frame)
            if durations:
                await self._emitter.emit("speaker_durations", {"durations_ms": durations})

        await self.push_frame(frame, direction)


class TensionProcessor(FrameProcessor):
    """Sends how tense the talk sounds, so the facilitator can offer a break.

    Scores each final transcript with core.tension on the bot's side and sends
    only the running level (0 to 1), never the words. The server keeps the
    latest level and offers a cool-down when it stays high (escalation).
    """

    def __init__(self, emitter: EventEmitter, meter: Optional[TensionMeter] = None):
        super().__init__()
        self._emitter = emitter
        self._meter = meter or TensionMeter()

    async def process_frame(self, frame, direction: FrameDirection):
        await super().process_frame(frame, direction)

        if direction == FrameDirection.DOWNSTREAM and isinstance(frame, TranscriptionFrame):
            text = (frame.text or "").strip()
            if text:
                level = self._meter.add(text)
                await self._emitter.emit("tension", {"level": round(level, 3)})

        await self.push_frame(frame, direction)


class FacilitationGate(FrameProcessor):
    """Keeps the facilitator quiet while the talk is paused.

    Sits between the LLM and TTS. While paused, the bot's words (LLM text and
    TTSSpeakFrame) are dropped, so pausing a talk stops the bot speaking;
    timing and system frames still pass, so the pipeline stays healthy. It
    is also where interventions the server asks the bot to speak come in.
    """

    def __init__(self, state: FacilitationState):
        super().__init__()
        self._state = state

    async def process_frame(self, frame, direction: FrameDirection):
        await super().process_frame(frame, direction)

        if (
            self._state.paused
            and direction == FrameDirection.DOWNSTREAM
            and not isinstance(frame, SystemFrame)
            and isinstance(frame, (TextFrame, TTSSpeakFrame))
        ):
            return
        await self.push_frame(frame, direction)

    async def say(self, text: str) -> None:
        """Speak a line from the server (an intervention), unless paused.

        The line enters the pipeline here, after the LLM, so it is spoken as
        written and goes to TTS like the bot's own words.
        """
        if self._state.paused:
            logger.info("[DIADI] Not speaking an intervention: facilitation is paused")
            return
        await self.push_frame(TTSSpeakFrame(text), FrameDirection.DOWNSTREAM)


def build_diadi_processors(output_transport, talk_id: str, goal: str = "", ask=None):
    """Processors for a Diadi bot: (before STT, after STT, before TTS).

    With the talk's goal and a way to ask its LLM (scripts/diadi_goal.py), the
    bot also reports whether the talk is on its goal, for the drift nudge.
    """
    emitter = EventEmitter(output_transport, talk_id)
    state = FacilitationState()
    gate = FacilitationGate(state)
    before_stt = [ControlMessageProcessor(state, speaker=gate), SpeechActivityProcessor(emitter)]
    after_stt = [DiarizationProcessor(emitter), TensionProcessor(emitter)]
    if goal.strip() and ask is not None:
        from scripts.diadi_goal import GoalDriftProcessor

        after_stt.append(
            GoalDriftProcessor(emitter, goal, ask, is_paused=lambda: state.paused)
        )
    before_tts = [gate]
    return before_stt, after_stt, before_tts
