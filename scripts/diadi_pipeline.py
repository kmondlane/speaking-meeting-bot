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
from dataclasses import dataclass, field, replace
from typing import Any, Callable, Dict, List, Optional, Tuple

from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    Frame,
    InterruptionFrame,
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


def timed_words(frame: TranscriptionFrame) -> List[Tuple[str, float, float]]:
    """A line's words with when each began and ended, by the transcriber's own
    clock. Empty if it doesn't say."""
    try:
        words = frame.result.channel.alternatives[0].words or []
        return [
            (
                getattr(word, "punctuated_word", None) or word.word,
                float(word.start),
                float(word.end),
            )
            for word in words
        ]
    except Exception:
        return []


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
    # When the server last paused.
    paused_at: float = float("-inf")
    # When someone last asked for a pause aloud, and when the speech that isn't
    # transcribed yet began (None if none is waiting).
    asked_pause_at: float = float("-inf")
    # The pause before the newest one: someone may pause again at once.
    last_pause: Tuple[float, float] = (float("-inf"), float("-inf"))
    speech_from: Optional[float] = None

    # A finished line usually arrives about this long after its last word. That
    # varies, so a word this close to a pause counts as outside it: a concern
    # must not be lost, nor the first thing said once they are back.
    TRANSCRIBED_AFTER_SECS = 0.5
    PAUSE_EDGE_SECS = 0.5
    # Without word times: what was being said at the pause arrives within this.
    TRANSCRIBED_WITHIN_SECS = 3.0

    def pause(self, now: float) -> None:
        if self.resumed_at > self.paused_at:
            self.last_pause = (self.paused_at, self.resumed_at)
        self.paused = True
        self.paused_at = now

    def said_in_pause(self, frame: TranscriptionFrame) -> bool:
        """Whether this line was said during a pause, when Diadi listens only
        for its name. Not the same as arriving in one: transcribing takes a
        moment, and someone may press Pause, or resume, in that moment.

        A line that runs over either end is cut down to what was said outside
        the pause; the whole of it stays in ``diadi_whole_line``, for spoken
        requests. Decided once for each line, by the first who asks as it
        arrives, so read its text after asking.
        """
        known = getattr(frame, "diadi_said_in_pause", None)
        if known is None:
            frame.diadi_whole_line = frame.text
            known = self._leave_out_the_pause(frame, time.monotonic())
            frame.diadi_said_in_pause = known
            self.speech_from = None
        return known

    def _leave_out_the_pause(self, frame: TranscriptionFrame, now: float) -> bool:
        if self.paused and (
            self.paused_at - self.asked_pause_at <= self.TRANSCRIBED_WITHIN_SECS
        ):
            # Asked for aloud: lines come in order, so this one is after that.
            return True
        words = timed_words(frame)
        if not words:
            began = self.speech_from
            if self.paused:
                return (
                    began is None
                    or began > self.paused_at
                    or now - self.paused_at > self.TRANSCRIBED_WITHIN_SECS
                )
            # Most of it said before they were back.
            return began is not None and (
                self.paused_at < began and (began + now) / 2 < self.resumed_at
            )
        newest = (self.paused_at, float("inf") if self.paused else self.resumed_at)
        # When the line's own clock read zero.
        zero = now - self.TRANSCRIBED_AFTER_SECS - words[-1][2]
        kept = [
            word
            for word, start, _end in words
            if not any(
                began + self.PAUSE_EDGE_SECS < zero + start < over - self.PAUSE_EDGE_SECS
                for began, over in (self.last_pause, newest)
            )
        ]
        if len(kept) == len(words):
            return False
        # One or two words from the edge say nothing by themselves.
        if len(kept) < 3:
            return True
        frame.text = " ".join(kept)
        return False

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
            self._state.pause(time.monotonic())
            logger.info("[DIADI] Facilitation paused by the server")
            if self._speaker is not None:
                await self._speaker.stop_answering()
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
                    urgent=bool(data.get("urgent")),
                    soon=bool(data.get("soon")),
                    closing=bool(data.get("closing")),
                    line_id=str(data.get("line_id") or ""),
                    asks_break=bool(data.get("break")),
                )
        elif action == "everyone_here":
            if self._speaker is not None:
                self._speaker.everyone_is_here()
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

        if (
            isinstance(frame, VADUserStartedSpeakingFrame)
            and self._state is not None
            and self._state.speech_from is None
        ):
            self._state.speech_from = time.monotonic()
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
    urgent: bool = False
    greeting: bool = False
    # Takes a short gap after a few seconds: a call-out, which is for a moment
    # when a real gap may not come.
    soon: bool = False
    # Diadi's last words before it leaves the call.
    closing: bool = False
    # Said once already, and cut before it was heard.
    again: bool = False
    # How often the voice was given it and never began.
    lost: int = 0
    # It asks for a break; unheard, nobody is on one.
    asks_break: bool = False
    # What the server knows the line by; it is told whether it was heard.
    line_id: str = ""
    at: float = field(default_factory=lambda: time.monotonic())

    @property
    def must_be_heard(self) -> bool:
        """Never replaced by a newer line, and never dropped as out of date."""
        return self.keep or self.greeting or self.closing

    @property
    def is_notice(self) -> bool:
        """The recording notice on its own, which the greeting also says."""
        return self.keep and not self.urgent and not self.closing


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
    ``MUST_SAY_AFTER_SECS`` without a real gap they take a short one. An
    ``urgent`` line (safety) takes the first short one, stops whatever Diadi
    is saying, and what was waiting goes unsaid, except the recording notice.

    Whatever it says (the greeting, a line from the server, an answer when
    called on, a line into a pause) stops when someone talks over it for
    longer than a cough, as a person would. The wake-phrase turn strategy
    only lets someone who says "Diadi" interrupt, so this is what stops the
    rest. A ``keep`` line is said to the end, even if someone says "Diadi"
    over it: the answer waits until it is over. A greeting that is cut is said
    again in full once there's a gap, but only if it was cut before its
    recording notice: after that, only what is left of the notice's job is
    done. Cut again, the notice is said on its own, kept, with who is speaking.
    (Cut in its first seconds, nobody heard it: that doesn't count, a few times
    over.) Cut for a safety line, only the notice is still said. An answer isn't
    lost to someone talking while the model writes it: it waits for a short gap.
    Neither the greeting nor the notice is said while the talk is paused: they
    wait until it goes on. The greeting also waits, for a while, until both
    people are in the meeting.

    The server is told whether a line it gave a ``line_id`` was heard, so that
    a call-out nobody heard isn't counted as given, and Diadi doesn't leave
    before its ``closing`` words.
    """

    # How long nobody may have spoken before a waiting line goes out.
    GAP_SECS = 1.5
    # How long an ordinary line may wait before it is out of date.
    STALE_SECS = 15.0
    # After this long, the greeting and kept lines take a short gap instead.
    MUST_SAY_AFTER_SECS = 20.0
    SHORT_GAP_SECS = 0.4
    # A call-out, and Diadi's last words, take a short gap after this long.
    SOON_SECS = 4.0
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
    # Once the voice stops on a kept line, it stays protected this much longer,
    # in case the voice only caught its breath between sentences.
    KEEP_BREATH_SECS = 0.6
    # Someone who said "Diadi" gets an answer first: a waiting line gives it
    # this long to begin.
    ANSWER_DUE_SECS = 4.0
    # An answer that comes while someone is talking waits for a short gap.
    # After this long they have moved on, and it is dropped.
    ANSWER_WAIT_SECS = 10.0
    # A safety line that gets no gap at all is said anyway after this long.
    URGENT_AFTER_SECS = 10.0
    # The words Diadi leaves with don't wait for ever for a gap either: this
    # long, and if they are talked over then, URGENT_AFTER_SECS more.
    CLOSING_AFTER_SECS = 20.0
    # Once they are said nothing else begins, unless the call goes on after all.
    LEAVING_SECS = 6.0
    # The voice may fail to start on a line: a safety line is given to it again
    # this many times, others that must be heard once.
    URGENT_RETRIES = 3
    # A greeting cut short is said again in full this many times.
    GREETING_RETRIES = 1
    # Cut before this long, a greeting was hardly heard: it doesn't count as a
    # time it was said, up to this many starts in all.
    GREETING_HEARD_SECS = 4.0
    GREETING_STARTS = 3
    # How long the greeting waits for the second person to be in the meeting.
    # The meeting's list may miss someone, so not for ever.
    WAIT_FOR_BOTH_SECS = 30.0
    # The notice for someone who joins comes this long after they did
    # (recording_notice.WAIT_FOR_OTHERS_SECONDS, and a little for the way).
    JOINED_AGO_SECS = 3.5
    # A line cut short still counts as heard once this much of it was said.
    HEARD_SHARE = 0.5
    # What the slowest of the voices on offer comes to at normal speed, going
    # by its clip in web/public/voices (made at 1.2 times that).
    WORDS_PER_SEC = 2.8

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
        # Whether the voice has reported starting since the kept line went out.
        self._keep_started = False
        self._greeting_out = False
        self._greeting = ""
        self._greeting_cuts = 0
        self._greeting_starts = 0
        self._greeting_at = float("-inf")
        self._everyone_here = False
        # Whether anyone has heard who is speaking.
        self._introduced = False
        # A greeting is coming, but hasn't been given to the gate yet.
        self._greeting_due = False
        self._goodbye_at = float("-inf")
        # The server's line being said, when the voice started on it, and the
        # reports about lines still on their way to the server.
        self._current: Optional[_Line] = None
        self._voice_started_at: Optional[float] = None
        self._reports: set = set()
        self._yielding: Optional[asyncio.Task] = None
        self._reply: List[str] = []
        # The model's answer to someone who spoke during a kept line, until
        # that line is over.
        self._answer: List[Frame] = []
        self._answer_due_until = 0.0
        self._answer_since = 0.0
        # Whether the voice has been given words of the answer being written.
        self._answer_out = False
        # The rest of the answer being written is dropped: its start was cut.
        self._answer_cut = False
        # The voice has been given words of an answer, and not yet its end. It
        # may keep the last few until then, and nothing else begins before that.
        self._answer_open = False
        # Something is queued behind what the voice is saying now.
        self._behind = False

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
                if self._voice_started_at is None:
                    self._voice_started_at = time.monotonic()
                if self._protected():
                    self._keep = self._keep_started = True
                # Someone already talking when it starts is talking over it.
                if self._someone_speaking:
                    self._yield_soon()
            elif (self._protected() and not self._keep_started) or (
                self._line_in_flight() and self._voice_started_at is None
            ):
                # The line before this one, reported late: this one is still
                # on its way.
                pass
            elif self._stopped_too_soon():
                # Nor can this one be over yet. Its start was the late report
                # of the line before too, or the voice broke off.
                self._voice_started_at = None
                self._keep_started = False
                self._line_out_at = time.monotonic()
                self._watch(self._current)
            else:
                if self._keep:
                    self._keep_until = min(
                        self._keep_until, time.monotonic() + self.KEEP_BREATH_SECS
                    )
                if self._voice_started_at is not None:
                    self._line_over(heard=True)
                self._line_out_at = time.monotonic() if self._behind else None
                self._behind = False
                self._keep = False
                self._greeting_out = False
                # The gap a waiting line needs starts here: Diadi may just
                # have asked someone something.
                self._quiet_since = time.monotonic()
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
            if isinstance(frame, LLMTextFrame):
                self._answer_cut = True
            return
        if direction == FrameDirection.DOWNSTREAM:
            if isinstance(frame, InterruptionFrame):
                # Someone said "Diadi": what it is saying is cut, unless it is
                # a kept line. An answer still waiting is for something older.
                self._answer.clear()
                self._answer_due_until = time.monotonic() + self.ANSWER_DUE_SECS
                if self._protected():
                    return
                self._answer_open = False
                self._note_cut()
            elif isinstance(frame, LLMFullResponseStartFrame):
                self._answer_cut = False
            elif isinstance(frame, LLMTextFrame):
                if self._leaving() and not self._answer_open:
                    self._drop_answer()
                if self._answer_cut:
                    return
            if isinstance(
                frame,
                (LLMFullResponseStartFrame, LLMTextFrame, LLMFullResponseEndFrame),
            ) and (self._answer or self._protected() or self._answer_waits(frame)):
                if not self._answer:
                    self._answer_since = time.monotonic()
                self._answer.append(frame)
                self._start_worker()
                return
            self._note_own_words(frame)
        await self.push_frame(frame, direction)

    def _answer_waits(self, frame) -> bool:
        """Someone is talking as the answer comes: it isn't lost to that, it
        waits for them (_answer_ready)."""
        return (
            isinstance(frame, LLMTextFrame)
            and self._someone_speaking
            and not self._answer_out
        )

    def _stopped_too_soon(self) -> bool:
        """The voice reports the end of a line it can't have said yet."""
        if self._current is None or self._voice_started_at is None:
            return False
        whole = len(self._current.text.split()) / self.WORDS_PER_SEC
        said = time.monotonic() - self._voice_started_at
        return said < whole * self.HEARD_SHARE

    def _protected(self) -> bool:
        """A kept line is being said, or is on its way to the voice."""
        return (self._keep and self._bot_speaking) or (
            time.monotonic() < self._keep_until
        )

    def _note_own_words(self, frame) -> None:
        """Pass on what the facilitator says, so a pause line can follow it,
        and note that a line is on its way to the voice."""
        if isinstance(frame, TTSSpeakFrame):
            self._line_going_out(frame.text)
            self._on_said(frame.text)
        elif isinstance(frame, LLMFullResponseStartFrame):
            self._answer_due_until = 0.0
            self._answer_out = False
            if not self._state.paused:
                # Paused, its words are dropped: nothing is on its way.
                self._line_going_out("")
            self._reply = []
        elif isinstance(frame, LLMTextFrame):
            self._reply.append(frame.text)
            self._answer_open = True
            if frame.text.strip() and self._voice_idle():
                # The model began on it long ago, or during a pause.
                self._line_going_out("")
        elif isinstance(frame, LLMFullResponseEndFrame):
            self._answer_open = False
            if self._reply:
                self._on_said("".join(self._reply))
                self._reply = []
            elif not self._line:
                # The model had nothing to say, so nothing is on its way.
                self._behind = False
                if not self._bot_speaking:
                    self._line_out_at = None

    def _line_in_flight(self) -> bool:
        return self._line_out_at is not None and (
            time.monotonic() - self._line_out_at < self.LINE_START_SECS
        )

    def _voice_idle(self) -> bool:
        """Diadi isn't saying anything, and nothing is on its way to the voice."""
        return not (
            self._bot_speaking or self._line_in_flight() or self._protected()
        )

    def _line_going_out(
        self, text: str, keep: bool = False, greeting: bool = False
    ) -> None:
        now = time.monotonic()
        if not self._voice_idle():
            # Queued behind what is being said: one protected line in the
            # stream protects the stream until the voice stops.
            self._keep = self._keep or keep
            self._greeting_out = self._greeting_out or greeting
            self._behind = self._bot_speaking
        else:
            self._keep = keep
            self._greeting_out = greeting
            self._behind = False
        if keep:
            self._keep_started = False
            words = len(text.split())
            self._keep_until = max(
                self._keep_until,
                now + words * self.KEEP_SECS_PER_WORD + self.KEEP_MARGIN_SECS,
            )
        self._line_out_at = now
        self._line = text
        if not self._behind:
            self._voice_started_at = None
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
        self._greeting_due = False
        await self._hold(_Line(text, greeting=True))

    def expect_greeting(self) -> None:
        """A greeting will come once the bot is in the meeting (``greet``)."""
        self._greeting_due = True

    async def stop_answering(self) -> None:
        """The call was just paused: an answer stops there, rather than a few
        stray words of it coming out. A line from the server is finished."""
        if self._current is None and not self._line and self._saying_something():
            await self._stop_speaking()
        else:
            await self._abandon_answer()

    def everyone_is_here(self) -> None:
        """Both people are in the meeting: the greeting needn't wait longer."""
        self._everyone_here = True

    async def say(
        self,
        text: str,
        wait: bool = False,
        while_paused: bool = False,
        keep: bool = False,
        urgent: bool = False,
        soon: bool = False,
        closing: bool = False,
        line_id: str = "",
        asks_break: bool = False,
    ) -> None:
        """Speak a line from the server (an intervention), unless paused.

        The line enters the pipeline here, after the LLM, so it is spoken as
        written and goes to TTS like the bot's own words. With ``wait`` it is
        held until there's a real gap and Diadi isn't speaking; a newer held
        line replaces an older one. ``while_paused`` is for an answer to
        something asked of it, which is spoken during a pause too. With
        ``keep`` it is said to the end even if someone talks over it, and is
        never dropped or replaced. ``urgent`` is for safety: it stops whatever
        Diadi is saying and goes out as soon as nobody is mid-sentence.
        ``soon`` takes a short gap after a few seconds. ``closing`` is for its
        last words: never dropped or replaced, and said again, to the end, if
        they are cut at the start. With ``line_id`` the server is told what
        became of the line (``line_outcome``).
        """
        line = _Line(
            text,
            wait=wait,
            while_paused=while_paused,
            keep=keep,
            urgent=urgent,
            soon=soon or closing,
            closing=closing,
            line_id=line_id,
            asks_break=asks_break,
        )
        if self._state.paused and not while_paused and not line.is_notice:
            logger.info("[DIADI] Not speaking an intervention: facilitation is paused")
            self._report(line, heard=False)
            return
        if line.is_notice and (
            time.monotonic() - self._greeting_at < self.JOINED_AGO_SECS
        ):
            # They were there before the greeting began, and it says the notice.
            return
        # A line the server sends counts as speech: a pause line being written
        # at the same moment gives way to it.
        self._speech_starts += 1
        if not wait and not keep:
            await self._speak(line)
            return
        await self._hold(line)

    async def _hold(self, line: _Line) -> None:
        if line.urgent:
            # Nothing else is worth saying after it, but the notice is owed.
            await self._abandon_answer()
            owed = any(held.greeting for held in self._waiting)
            self._keep_waiting(lambda held: held.keep and not held.closing)
            if owed:
                self._owe_notice()
        elif not line.must_be_heard:
            # A newer line replaces an older one that is still waiting.
            self._keep_waiting(lambda held: held.must_be_heard)
        self._waiting.append(line)
        if self._next_line() is line and self._ready(line):
            self._waiting.remove(line)
            await self._speak(line)
            return
        self._start_worker()

    def _keep_waiting(self, wanted: Callable[[_Line], bool]) -> None:
        """Drop the waiting lines that aren't ``wanted``."""
        dropped = [held for held in self._waiting if not wanted(held)]
        self._waiting = [held for held in self._waiting if wanted(held)]
        for line in dropped:
            self._report(line, heard=False)

    def _report(self, line: _Line, heard: bool, begun: bool = False) -> None:
        """Tell the server what became of a line: only its id, whether it was
        heard, and if not, whether it was at least begun."""
        if line.asks_break and not heard:
            self._state.break_asked = False
        if line.closing and heard:
            self._goodbye_at = time.monotonic()
        if not line.line_id or self._emitter is None:
            return
        task = asyncio.create_task(
            self._emitter.emit(
                "line_outcome",
                {"id": line.line_id, "heard": heard, "begun": heard or begun},
            )
        )
        self._reports.add(task)
        task.add_done_callback(self._reports.discard)

    def _line_over(self, heard: bool) -> None:
        """The voice is done with the line it was given, or never began it."""
        line, self._current = self._current, None
        self._voice_started_at = None
        if line is not None:
            if heard and (line.greeting or referee.INTRODUCTION in line.text):
                self._introduced = True
            self._report(line, heard)

    async def _never_began(self, line: _Line) -> None:
        """Without a word from the voice, a line wasn't heard."""
        await asyncio.sleep(self.LINE_START_SECS)
        if self._current is line and self._voice_started_at is None:
            if line.lost < (self.URGENT_RETRIES if line.urgent else line.must_be_heard):
                # The server hears of it once it is over: it may be leaving.
                self._current = None
                # What the voice is stuck on would hold the next try up too,
                # and a start this late would say it twice.
                self._keep = False
                self._keep_until = 0.0
                await self._stop_speaking()
                await self._hold(replace(line, lost=line.lost + 1, at=time.monotonic()))
            else:
                self._line_over(heard=False)

    def _owe_notice(self, introduce: bool = False) -> None:
        """The recording notice hasn't been heard whole: say it on its own.
        ``introduce`` adds who is speaking, where the greeting never got to."""
        if self._notice and not any(held.is_notice for held in self._waiting):
            who = f"{referee.INTRODUCTION} " if introduce else ""
            self._waiting.append(_Line(who + self._notice, keep=True))

    def _start_worker(self) -> None:
        if self._worker is None or self._worker.done():
            self._worker = asyncio.create_task(self._say_when_ready())

    def _leaving(self) -> bool:
        """Its last words were just heard: the call is about to end."""
        return time.monotonic() - self._goodbye_at < self.LEAVING_SECS

    def _blocked(self, line: _Line) -> bool:
        """It can't be said yet whatever the talk does, so it holds up nothing
        that can."""
        if self._state.paused and not line.while_paused:
            return True
        if not line.urgent and self._leaving():
            return True
        if line.greeting:
            return not self._everyone_here and (
                time.monotonic() - line.at < self.WAIT_FOR_BOTH_SECS
            )
        # The greeting says the notice, so that one goes first.
        if line.is_notice:
            return any(held.greeting for held in self._waiting)
        # A prompt is never the first thing anyone hears from it.
        return (
            not self._introduced
            and not (line.urgent or line.closing or line.while_paused)
            and (
                self._greeting_due
                or any(
                    held.greeting or referee.INTRODUCTION in held.text
                    for held in self._waiting
                )
            )
        )

    def _next_line(self) -> Optional[_Line]:
        """Safety first, then its last words, the greeting, the recording
        notice and the rest, oldest first. None if nothing can be said yet.

        A call-out takes a short gap sooner than an owed notice or a greeting
        that was cut, and would go out of date behind them, so it may pass once
        they know who is speaking."""
        waiting = [line for line in self._waiting if not self._blocked(line)]
        first = self._first_of(waiting)
        if first is not None and (first.is_notice or first.greeting):
            if not self._ready(first):
                for line in waiting:
                    if line.soon and self._ready(line):
                        return line
        return first

    @staticmethod
    def _first_of(waiting: List[_Line]) -> Optional[_Line]:
        for wanted in (
            lambda line: line.urgent,
            lambda line: line.closing,
            lambda line: line.greeting,
            lambda line: line.keep,
            lambda line: True,
        ):
            for line in waiting:
                if wanted(line):
                    return line
        return None

    def _ready(self, line: _Line) -> bool:
        if not self._voice_idle() or self._blocked(line):
            return False
        waited = time.monotonic() - line.at
        if line.urgent and (
            self.is_quiet(self.SHORT_GAP_SECS) or waited >= self.URGENT_AFTER_SECS
        ):
            return True
        if line.closing and waited >= (
            self.URGENT_AFTER_SECS if line.again else self.CLOSING_AFTER_SECS
        ):
            return True
        if self._answer or time.monotonic() < self._answer_due_until:
            return False
        if not line.wait or self.is_quiet():
            return True
        if line.soon:
            patience = self.SOON_SECS
        elif line.must_be_heard:
            patience = self.MUST_SAY_AFTER_SECS
        else:
            return False
        return waited >= patience and self.is_quiet(self.SHORT_GAP_SECS)

    async def _say_when_ready(self) -> None:
        while self._waiting or self._answer:
            await self._drop_an_old_answer()
            if self._answer_ready():
                await self._pass_on_answer()
                continue
            self._drop_what_is_over()
            line = self._next_line()
            if line is not None:
                if line.urgent and self._must_stop_for_safety():
                    await self._stop_speaking()
                if self._ready(line):
                    self._waiting.remove(line)
                    await self._speak(line)
                    continue
            await asyncio.sleep(0.1)

    def _drop_what_is_over(self) -> None:
        """Drop the waiting lines that are out of date, or not for a pause."""
        for line in list(self._waiting):
            if (
                self._state.paused
                and not line.while_paused
                and not (line.greeting or line.is_notice)
            ):
                why = "facilitation is paused"
            elif (
                not line.must_be_heard
                and time.monotonic() - line.at > self.STALE_SECS
            ):
                why = "it was out of date"
            else:
                continue
            self._waiting.remove(line)
            self._report(line, heard=False)
            logger.info(f"[DIADI] Dropped a held line: {why}")

    def _must_stop_for_safety(self) -> bool:
        """Something else is being said: even a recording notice, which is said
        again afterwards, but not another safety line."""
        if self._current is not None and self._current.urgent:
            return False
        if self._voice_idle():
            return False
        self._keep = False
        self._keep_until = 0.0
        return True

    async def _drop_an_old_answer(self) -> None:
        if not self._answer:
            return
        if self._protected():
            # Its own wait starts when the kept line is over.
            self._answer_since = time.monotonic()
            return
        if time.monotonic() - self._answer_since >= self.ANSWER_WAIT_SECS:
            logger.info("[DIADI] Dropped an answer: nobody stopped to hear it")
            await self._abandon_answer()
            if not self._bot_speaking:
                self._line_out_at = None

    def _drop_answer(self) -> None:
        """Nor the rest of it, if the model is still writing."""
        self._answer.clear()
        self._answer_cut = True

    async def _abandon_answer(self) -> None:
        """Drop it, and what the voice still holds of it."""
        if self._answer_open:
            await self._stop_speaking()
        else:
            self._drop_answer()

    def _answer_ready(self) -> bool:
        """An answer is waiting, and can be heard now."""
        return (
            bool(self._answer)
            and not self._leaving()
            and not self._protected()
            and self.is_quiet(self.SHORT_GAP_SECS)
        )

    async def _pass_on_answer(self) -> None:
        """The answer that waited for a kept line, or for someone to finish."""
        self._answer_out = True
        if not self._bot_speaking:
            # On its way from now, however long ago the model began on it.
            self._line_out_at = None
        while self._answer:
            frame = self._answer.pop(0)
            if self._state.paused and isinstance(frame, LLMTextFrame):
                self._answer_cut = True
                continue
            self._note_own_words(frame)
            await self.push_frame(frame, FrameDirection.DOWNSTREAM)

    async def _speak(self, line: _Line) -> None:
        if self._answer_open:
            # An answer whose end never came: the line would queue behind it.
            await self._stop_speaking()
        if line.greeting:
            self._greeting_starts += 1
            self._greeting_at = time.monotonic()
            # The greeting says the notice, so whoever just joined hears it.
            self._waiting = [held for held in self._waiting if not held.is_notice]
        self._on_said(line.text)
        self._line_going_out(line.text, line.keep, line.greeting)
        self._current = line
        self._watch(line)
        await self.push_frame(TTSSpeakFrame(line.text), FrameDirection.DOWNSTREAM)

    def _watch(self, line: _Line) -> None:
        """Notice if the voice never begins on it."""
        if line.line_id or line.must_be_heard:
            watch = asyncio.create_task(self._never_began(line))
            self._reports.add(watch)
            watch.add_done_callback(self._reports.discard)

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
            or self._protected()
            or self._waiting
            or since != self._speech_starts
        ):
            logger.info("[DIADI] Not speaking into the pause: it is over")
            return False
        await self._speak(_Line(text))
        return True

    def _saying_something(self) -> bool:
        """Something it can be stopped from saying: not a kept line."""
        return not self._protected() and not self._voice_idle()

    def _can_be_talked_over(self) -> bool:
        """What it is saying, or a line on its way to the voice. Not an answer
        the model is still writing: nobody has heard a word of it."""
        thinking = not self._line and self._voice_started_at is None
        return self._saying_something() and not thinking

    def _yield_soon(self) -> None:
        if self._can_be_talked_over() and (
            self._yielding is None or self._yielding.done()
        ):
            self._yielding = asyncio.create_task(self._yield_to_speaker())

    async def _yield_to_speaker(self) -> None:
        await asyncio.sleep(self.YIELD_AFTER_SECS)
        if not (self._can_be_talked_over() and self._someone_speaking):
            return
        logger.info("[DIADI] Someone started talking: the facilitator stops")
        await self._stop_speaking()

    async def _stop_speaking(self) -> None:
        """Stop what is being said, and what is left of an answer with it."""
        self._drop_answer()
        self._answer_open = False
        self._note_cut()
        await self.broadcast_interruption()

    def _note_cut(self) -> None:
        """What was being said has been cut. A greeting is said again, in full
        once, then only its recording notice, said to the end."""
        if not self._saying_something():
            return
        cut, greeting = self._line, self._greeting_out
        line, said = self._current, 0.0
        if self._voice_started_at is not None:
            said = time.monotonic() - self._voice_started_at
        self._current = None
        self._voice_started_at = None
        self._line_out_at = None
        self._line = ""
        self._behind = False
        self._greeting_out = False
        safety = any(held.urgent for held in self._waiting)
        # The voice reports stopping too, perhaps after a kept line has gone
        # out (see process_frame).
        self._bot_speaking = False
        if line is not None and not line.greeting:
            whole = len(line.text.split()) / self.WORDS_PER_SEC
            if said >= whole * self.HEARD_SHARE:
                self._report(line, heard=True)
            elif line.closing and not safety:
                # It doesn't go without saying so: this time to the end.
                self._waiting.append(
                    replace(line, keep=True, again=True, at=time.monotonic())
                )
                self._start_worker()
            else:
                self._report(line, heard=False, begun=said > 0)
        if not greeting and not (self._notice and self._notice in cut):
            return
        if greeting and said >= self.GREETING_HEARD_SECS:
            self._introduced = True
        if greeting and self._greeting and not safety:
            before, _, after = self._greeting.partition(self._notice or "\n")
            words = said * self.WORDS_PER_SEC
            told = len(self._greeting.split()) - len(after.split())
            if self._notice and after and words >= told:
                return  # only the question was left, and they are answering it
            if self._notice and words >= len(before.split()):
                self._owe_notice()
                self._start_worker()
                return
            if said >= self.GREETING_HEARD_SECS:
                self._greeting_cuts += 1
            if (
                self._greeting_cuts <= self.GREETING_RETRIES
                and self._greeting_starts < self.GREETING_STARTS
            ):
                self._waiting.append(_Line(self._greeting, greeting=True))
                self._start_worker()
                return
        self._owe_notice(introduce=greeting and not safety)
        self._start_worker()

    async def cleanup(self):
        for task in (self._worker, self._yielding, *self._reports):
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
    from core import voice_commands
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
        said_in_pause=state.said_in_pause,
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
            said_in_pause=state.said_in_pause,
            remember_need=remember_need,
            voices=voices,
        ),
        pause,
    ]
    if goal.strip() and ask is not None:
        from scripts.diadi_goal import GoalDriftProcessor

        after_stt.append(
            GoalDriftProcessor(
                emitter,
                goal,
                ask,
                is_paused=lambda: state.paused,
                said_in_pause=state.said_in_pause,
            )
        )

    def heard_command(command: str) -> None:
        if command in (voice_commands.BREAK, voice_commands.QUIET):
            state.asked_pause_at = time.monotonic()

    # Last, so a line that is also hostile has already been judged. Nothing said
    # in a pause gets past it, to the model or to what the model is told later.
    after_stt.append(
        CommandProcessor(
            emitter,
            names,
            active=lambda: state.settings.get("commands"),
            speaker_of=speaker_of or (lambda: None),
            said_in_pause=state.said_in_pause,
            is_paused=lambda: state.paused,
            on_command=heard_command,
        )
    )
    before_tts = [gate]
    return before_stt, after_stt, before_tts
