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

import asyncio
import json
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    LLMFullResponseEndFrame,
    LLMFullResponseStartFrame,
    LLMTextFrame,
    OutputTransportMessageFrame,
    SystemFrame,
    TextFrame,
    TTSSpeakFrame,
    TranscriptionFrame,
    VADUserStartedSpeakingFrame,
    VADUserStoppedSpeakingFrame,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

from core import referee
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
    # What the last hostile line seemed to need, for a reframe. Never sent on.
    need: str = ""
    # It has asked for a break nobody has paused for; talk_on_break counts the
    # talk since, which shows the break is over or was never taken.
    break_asked: bool = False
    talk_on_break: float = 0.0
    # When the server last resumed. A button press makes no speech frame, so it
    # doesn't restart the pipeline's idle timer (see BreakIdle).
    resumed_at: float = float("-inf")

    def resume(self, now: float) -> None:
        self.paused = self.break_asked = False
        self.resumed_at = now

    @property
    def on_break(self) -> bool:
        return self.paused or self.break_asked

    def talked(self, seconds: float) -> None:
        if self.break_asked:
            self.talk_on_break += seconds
            self.break_asked = self.talk_on_break < referee.BREAK_OVER_SECS


class BreakIdle:
    """Whether the pipeline's idle timeout should end a Diadi bot.

    Pipecat ends a pipeline after 5 minutes with nobody speaking, which is how
    the bot leaves an empty call. During a break, or while paused, a silence is
    expected, so it waits referee.BREAK_WAIT_SECS in all. Resuming counts as
    activity, so the usual silence starts again from there.
    """

    def __init__(self, state: FacilitationState, clock: Callable[[], float] = time.monotonic):
        self._state = state
        self._clock = clock
        self._since = self._last = float("-inf")

    def should_end(self, idle_secs: float) -> bool:
        """Asked after each ``idle_secs`` of silence."""
        now = self._clock()
        if not self._state.on_break:
            return now - self._state.resumed_at >= idle_secs
        # A longer gap since last asked means someone spoke in between.
        if now - self._last > idle_secs * 1.5:
            self._since = now - idle_secs
        self._last = now
        return now - self._since >= referee.BREAK_WAIT_SECS


class ControlMessageProcessor(FrameProcessor):
    """Consumes control messages from the server and updates the state."""

    def __init__(
        self,
        state: FacilitationState,
        speaker: "FacilitationGate | None" = None,
        on_pause_request: Callable[[Dict[str, Any]], None] = lambda data: None,
    ):
        super().__init__()
        self._state = state
        self._speaker = speaker
        self._on_pause_request = on_pause_request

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
            self._state.resume(time.monotonic())
            logger.info("[DIADI] Facilitation resumed by the server")
        elif action == "speak":
            if data.get("break"):
                self._state.break_asked = True
                self._state.talk_on_break = 0.0
            text = str(data.get("text") or "").strip()
            if text and self._speaker is not None:
                # A reframe arrives with a slot for the phrase only the bot has.
                text = referee.fill_need(text, self._state.need)
                await self._speaker.say(
                    text,
                    wait=bool(data.get("wait")),
                    while_paused=bool(data.get("while_paused")),
                    keep=bool(data.get("keep")),
                )
        elif action == "speak_into_pause":
            # The bot finds the words itself (scripts/diadi_pause.py).
            self._on_pause_request(data)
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

    def __init__(self, emitter: EventEmitter, state: Optional[FacilitationState] = None):
        super().__init__()
        self._emitter = emitter
        self._state = state
        self._is_speaking = False
        self._since = 0.0

    async def process_frame(self, frame, direction: FrameDirection):
        await super().process_frame(frame, direction)

        if isinstance(frame, VADUserStartedSpeakingFrame) and not self._is_speaking:
            self._is_speaking = True
            self._since = time.monotonic()
            await self._emitter.emit("speech_activity", {"is_speaking": True})
        elif isinstance(frame, VADUserStoppedSpeakingFrame) and self._is_speaking:
            self._is_speaking = False
            if self._state is not None:
                self._state.talked(time.monotonic() - self._since)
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


@dataclass
class _Line:
    """A line waiting for its moment."""

    text: str
    wait: bool = True
    while_paused: bool = False
    keep: bool = False
    greeting: bool = False
    at: float = field(default_factory=time.monotonic)

    @property
    def must_be_heard(self) -> bool:
        """Never replaced by a newer line, and never dropped as out of date."""
        return self.keep or self.greeting


class FacilitationGate(FrameProcessor):
    """Keeps the facilitator quiet while the talk is paused, waits for a real
    gap before it speaks, and lets anyone talk over it.

    Sits between the LLM and TTS. While paused, the bot's words (LLM text and
    TTSSpeakFrame) are dropped, so pausing a talk stops the bot speaking;
    timing and system frames still pass, so the pipeline stays healthy. It
    is also where the greeting and the interventions the server asks the bot
    to speak come in.

    A line that waits (the greeting, most lines from the server) goes out only
    when Diadi isn't already speaking and nobody has spoken for ``GAP_SECS``:
    not on a breath, not in a pause meant for the other person. An ordinary
    line that waits longer than ``STALE_SECS`` is out of date and dropped, and
    a newer one replaces it. The greeting and lines marked ``keep`` (a safety
    concern, the recording notice) are never replaced or dropped; after
    ``MUST_SAY_AFTER_SECS`` without a real gap they take a short one.

    Whatever it says (the greeting, a line from the server, an answer when
    called on, a line into a pause) stops when someone talks over it for
    longer than a cough, as a person would. The wake-phrase turn strategy
    only lets someone who says "Diadi" interrupt, so this is what stops the
    rest. A ``keep`` line is said to the end, and a line that is speaking when
    one is due stops for it. A greeting that is cut is said again in full once
    there's a gap; cut again, its recording notice is said on its own, kept.
    """

    # How long nobody may have spoken before a waiting line goes out.
    GAP_SECS = 1.5
    # How long an ordinary line may wait before it is out of date.
    STALE_SECS = 15.0
    # After this long, the greeting and kept lines take a short gap instead.
    MUST_SAY_AFTER_SECS = 20.0
    SHORT_GAP_SECS = 0.4
    # How long someone talks over the facilitator before it stops. Long
    # enough that a cough doesn't cut it off.
    YIELD_AFTER_SECS = 0.4
    # A line sent to the voice counts as being said for this long, even before
    # the voice reports it has started (or if it never does).
    LINE_START_SECS = 10.0
    # A kept line is protected for at least this long a word, plus a margin,
    # whatever the voice reports: Diadi speaks at about 2.5 words a second.
    KEEP_SECS_PER_WORD = 0.5
    KEEP_MARGIN_SECS = 2.0
    # A greeting cut short is said again in full this many times.
    GREETING_RETRIES = 1

    def __init__(
        self,
        state: FacilitationState,
        emitter: "EventEmitter | None" = None,
        on_said: Callable[[str], None] = lambda text: None,
        notice: str = "",
    ):
        super().__init__()
        self._state = state
        self._emitter = emitter
        self._on_said = on_said
        self._notice = (notice or "").strip()
        self._someone_speaking = False
        self._bot_speaking = False
        self._quiet_since = time.monotonic()
        # Lines waiting for a gap, and the task that says them.
        self._waiting: List[_Line] = []
        self._worker: Optional[asyncio.Task] = None
        # Counts every start of speech, by anyone, so a line written for a
        # pause can tell whether that pause is still going.
        self._speech_starts = 0
        # The line being said: when it went to the voice, its words, whether
        # it is said to the end whatever happens, and whether it's the greeting.
        self._line_out_at: Optional[float] = None
        self._line = ""
        self._keep = False
        self._keep_until = 0.0
        self._greeting_out = False
        self._greeting = ""
        self._greeting_cuts = 0
        self._yielding: Optional[asyncio.Task] = None
        self._reply: List[str] = []

    async def process_frame(self, frame, direction: FrameDirection):
        await super().process_frame(frame, direction)

        # The voice detector's frames travel both ways; either counts.
        if isinstance(frame, VADUserStartedSpeakingFrame):
            if not self._someone_speaking:
                self._speech_starts += 1
            self._someone_speaking = True
            self._yield_soon()
        elif isinstance(frame, VADUserStoppedSpeakingFrame):
            self._someone_speaking = False
            self._quiet_since = time.monotonic()
        elif isinstance(frame, (BotStartedSpeakingFrame, BotStoppedSpeakingFrame)):
            started = isinstance(frame, BotStartedSpeakingFrame)
            if started and not self._bot_speaking:
                self._speech_starts += 1
            self._bot_speaking = started
            if started:
                # Someone already talking when it starts is talking over it.
                if self._someone_speaking:
                    self._yield_soon()
            else:
                self._line_out_at = None
                self._keep = False
                self._greeting_out = False
            # Seen once per direction; the server only needs to know which.
            if direction == FrameDirection.UPSTREAM and self._emitter is not None:
                await self._emitter.emit(
                    "bot_speaking",
                    {"is_speaking": isinstance(frame, BotStartedSpeakingFrame)},
                )

        if (
            self._state.paused
            and direction == FrameDirection.DOWNSTREAM
            and not isinstance(frame, SystemFrame)
            and isinstance(frame, (TextFrame, TTSSpeakFrame))
        ):
            return
        if direction == FrameDirection.DOWNSTREAM:
            self._note_own_words(frame)
        await self.push_frame(frame, direction)

    def _note_own_words(self, frame) -> None:
        """Pass on what the facilitator says, so a pause line can follow it,
        and note that a line is on its way to the voice."""
        if isinstance(frame, TTSSpeakFrame):
            self._line_going_out(frame.text)
            self._on_said(frame.text)
        elif isinstance(frame, LLMFullResponseStartFrame):
            self._line_going_out("")
            self._reply = []
        elif isinstance(frame, LLMTextFrame):
            self._reply.append(frame.text)
        elif isinstance(frame, LLMFullResponseEndFrame) and self._reply:
            self._on_said("".join(self._reply))
            self._reply = []

    def _line_in_flight(self) -> bool:
        return self._line_out_at is not None and (
            time.monotonic() - self._line_out_at < self.LINE_START_SECS
        )

    def _voice_idle(self) -> bool:
        """Diadi isn't saying anything, and nothing is on its way to the voice."""
        return not self._bot_speaking and not self._line_in_flight()

    def _line_going_out(
        self, text: str, keep: bool = False, greeting: bool = False
    ) -> None:
        now = time.monotonic()
        if self._bot_speaking or self._line_in_flight():
            # Queued behind what is being said: one protected line in the
            # stream protects the stream until the voice stops.
            self._keep = self._keep or keep
            self._greeting_out = self._greeting_out or greeting
        else:
            self._keep = keep
            self._greeting_out = greeting
        if keep:
            words = len(text.split())
            self._keep_until = max(
                self._keep_until,
                now + words * self.KEEP_SECS_PER_WORD + self.KEEP_MARGIN_SECS,
            )
        self._line_out_at = now
        self._line = text
        if self._someone_speaking:
            self._yield_soon()

    def is_quiet(self, gap: Optional[float] = None) -> bool:
        """Nobody is speaking and hasn't been for a real gap."""
        gap = self.GAP_SECS if gap is None else gap
        return (
            not self._someone_speaking
            and time.monotonic() - self._quiet_since >= gap
        )

    async def greet(self, text: str) -> None:
        """Say the greeting once there's a gap. It is never dropped, and if
        it's cut short it is said again (see the class docstring)."""
        self._greeting = text
        await self._hold(_Line(text, while_paused=True, greeting=True))

    async def say(
        self,
        text: str,
        wait: bool = False,
        while_paused: bool = False,
        keep: bool = False,
    ) -> None:
        """Speak a line from the server (an intervention), unless paused.

        The line enters the pipeline here, after the LLM, so it is spoken as
        written and goes to TTS like the bot's own words. With ``wait`` it is
        held until there's a real gap and Diadi isn't speaking; a newer held
        line replaces an older one. ``while_paused`` is for an answer to
        something asked of it, which is spoken during a pause too. With
        ``keep`` it is said to the end even if someone talks over it, and is
        never dropped or replaced.
        """
        if self._state.paused and not while_paused:
            logger.info("[DIADI] Not speaking an intervention: facilitation is paused")
            return
        # A line the server sends counts as speech: a pause line being written
        # at the same moment gives way to it.
        self._speech_starts += 1
        if not wait and not keep:
            await self._speak(text)
            return
        await self._hold(_Line(text, wait=wait, while_paused=while_paused, keep=keep))

    async def _hold(self, line: _Line) -> None:
        if not line.must_be_heard:
            # A newer line replaces an older one that is still waiting.
            self._waiting = [held for held in self._waiting if held.must_be_heard]
        self._waiting.append(line)
        if not self._waiting[1:] and self._ready(line):
            self._waiting.remove(line)
            await self._speak(line.text, line.keep, line.greeting)
            return
        if self._worker is None or self._worker.done():
            self._worker = asyncio.create_task(self._say_when_ready())

    def _next_line(self) -> _Line:
        """Kept lines first, then the greeting, then the rest, oldest first."""
        for wanted in (lambda line: line.keep, lambda line: line.greeting):
            for line in self._waiting:
                if wanted(line):
                    return line
        return self._waiting[0]

    def _ready(self, line: _Line) -> bool:
        if not self._voice_idle():
            return False
        if not line.wait or self.is_quiet():
            return True
        waited = time.monotonic() - line.at
        return (
            line.must_be_heard
            and waited >= self.MUST_SAY_AFTER_SECS
            and self.is_quiet(self.SHORT_GAP_SECS)
        )

    async def _say_when_ready(self) -> None:
        while self._waiting:
            line = self._next_line()
            if self._state.paused and not line.while_paused:
                self._waiting.remove(line)
                logger.info("[DIADI] Dropped a held line: facilitation is paused")
                continue
            if (
                not line.must_be_heard
                and time.monotonic() - line.at > self.STALE_SECS
            ):
                self._waiting.remove(line)
                logger.info("[DIADI] Dropped a held line: it was out of date")
                continue
            if line.keep and self._saying_something():
                # A safety line doesn't wait behind an ordinary one.
                await self._stop_speaking()
            if self._ready(line):
                self._waiting.remove(line)
                await self._speak(line.text, line.keep, line.greeting)
                continue
            await asyncio.sleep(0.1)

    async def _speak(
        self, text: str, keep: bool = False, greeting: bool = False
    ) -> None:
        self._on_said(text)
        self._line_going_out(text, keep, greeting)
        await self.push_frame(TTSSpeakFrame(text), FrameDirection.DOWNSTREAM)

    def speech_marker(self) -> int:
        """Changes whenever anyone, the facilitator included, starts speaking."""
        return self._speech_starts

    async def say_into_pause(self, text: str, since: int) -> bool:
        """Speak a line written for a pause; False if the pause is over.

        ``since`` is the ``speech_marker`` from when the line was asked for.
        Unlike ``say`` it is never held for later: once someone has spoken, a
        line about the silence is out of date. Like every line, it stops if
        someone talks over it.
        """
        if (
            self._state.paused
            or self._someone_speaking
            or self._bot_speaking
            or self._waiting
            or since != self._speech_starts
        ):
            logger.info("[DIADI] Not speaking into the pause: it is over")
            return False
        await self._speak(text)
        return True

    def _saying_something(self) -> bool:
        if self._keep or time.monotonic() < self._keep_until:
            return False
        return self._bot_speaking or self._line_in_flight()

    def _yield_soon(self) -> None:
        if self._saying_something() and (
            self._yielding is None or self._yielding.done()
        ):
            self._yielding = asyncio.create_task(self._yield_to_speaker())

    async def _yield_to_speaker(self) -> None:
        await asyncio.sleep(self.YIELD_AFTER_SECS)
        if not (self._saying_something() and self._someone_speaking):
            return
        logger.info("[DIADI] Someone started talking: the facilitator stops")
        await self._stop_speaking()

    async def _stop_speaking(self) -> None:
        """Stop what is being said. A greeting cut short is said again, in
        full once, then only its recording notice, said to the end."""
        cut, greeting = self._line, self._greeting_out
        self._line_out_at = None
        self._line = ""
        self._greeting_out = False
        await self.broadcast_interruption()
        # The voice reports stopping too; a kept line that follows is
        # protected by its own time (_keep_until) if that report comes late.
        self._bot_speaking = False
        if greeting and self._greeting:
            self._greeting_cuts += 1
            if self._greeting_cuts <= self.GREETING_RETRIES:
                await self._hold(
                    _Line(self._greeting, while_paused=True, greeting=True)
                )
                return
        if self._notice and (greeting or self._notice in cut):
            await self._hold(_Line(self._notice, while_paused=True, keep=True))

    async def cleanup(self):
        for task in (self._worker, self._yielding):
            if task is not None and not task.done():
                task.cancel()
        await super().cleanup()


def build_diadi_processors(
    output_transport,
    talk_id: str,
    goal: str = "",
    ask=None,
    referee_ask=None,
    speaker_of=None,
    names=(),
    state: Optional[FacilitationState] = None,
    notice: str = "",
):
    """Processors for a Diadi bot: (before STT, after STT, before TTS).

    With the talk's goal and a way to ask its LLM (scripts/diadi_goal.py), the
    bot also reports whether the talk is on its goal, for the drift nudge.
    ``referee_ask`` asks the same LLM about each line for the referee
    (scripts/diadi_conduct.py), and for something to say into a long pause
    (scripts/diadi_pause.py); without it only plain name-calling is caught and
    a pause gets a general line.
    ``speaker_of`` gives the meeting's name for whoever just spoke, if known.
    ``names`` are what the facilitator answers to, for requests said to it
    (scripts/diadi_commands.py). ``state`` lets the caller see a break.
    ``notice`` is the recording notice in the greeting, said again if the
    greeting is talked over.
    """
    from scripts.diadi_commands import CommandProcessor
    from scripts.diadi_conduct import ConductProcessor
    from scripts.diadi_pause import PauseProcessor
    from core.speaker_match import VoiceNames

    emitter = EventEmitter(output_transport, talk_id)
    state = state or FacilitationState()
    voices = VoiceNames()
    gate = FacilitationGate(
        state, emitter, on_said=lambda text: pause.writer.said(text), notice=notice
    )
    pause = PauseProcessor(
        emitter,
        gate,
        referee_ask,
        goal=goal,
        speaker_of=speaker_of or (lambda: None),
        is_paused=lambda: state.paused,
        voices=voices,
    )
    before_stt = [
        ControlMessageProcessor(state, speaker=gate, on_pause_request=pause.request),
        SpeechActivityProcessor(emitter, state),
    ]

    def remember_need(need: str) -> None:
        state.need = need

    after_stt = [
        DiarizationProcessor(emitter),
        TensionProcessor(emitter),
        ConductProcessor(
            emitter,
            referee_ask,
            speaker_of=speaker_of or (lambda: None),
            is_paused=lambda: state.paused,
            remember_need=remember_need,
            voices=voices,
        ),
        pause,
    ]
    if goal.strip() and ask is not None:
        from scripts.diadi_goal import GoalDriftProcessor

        after_stt.append(
            GoalDriftProcessor(emitter, goal, ask, is_paused=lambda: state.paused)
        )
    # Last, so a line that is also hostile has already been judged.
    after_stt.append(
        CommandProcessor(
            emitter,
            names,
            active=lambda: state.settings.get("commands"),
            speaker_of=speaker_of or (lambda: None),
        )
    )
    before_tts = [gate]
    return before_stt, after_stt, before_tts
