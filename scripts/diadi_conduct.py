"""Refereeing a Diadi talk, heard on the bot's side.

Each finished line goes to the talk's own language model with the few lines
before it, to tell a hostile remark aimed at the other person (name-calling,
insults, contempt, threats) or a safety concern from everything that only
sounds like one: a joke, a quote, swearing at nobody, a heated but fair point.
The question and how the answer is read are in core/referee.py.

The server gets only ``{"kind", "speaker"}`` and decides what the facilitator
says (core/intervention_engine.py on_conduct). What was said stays here, in
memory, for about a minute, and is never logged. The short phrase the model
gives for a reframe also stays here: the bot drops it into the line the
server sends.

When the model can't be asked (no key, an error, too slow) only the plainest
name-calling is caught, by a narrow word pattern.
"""

from __future__ import annotations

import asyncio
import time
from collections import deque
from typing import Awaitable, Callable, Deque, Dict, List, Optional, Set, Tuple

from pipecat.frames.frames import TranscriptionFrame, VADUserStartedSpeakingFrame
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

from core import referee
from core.speaker_match import VoiceNames, Word
from meetingbaas_pipecat.utils.logger import logger

Ask = Callable[[str], Awaitable[str]]


class ConductChecker:
    """Reads lines as they finish and says which kind each is.

    Kept apart from the pipeline so the scripted tests can drive it with the
    same model call the bot makes.
    """

    CONTEXT_LINES = 6
    CONTEXT_SECS = 90.0
    MIN_WORDS = 2
    TIMEOUT_SECS = 6.0

    def __init__(self, ask: Optional[Ask], clock: Callable[[], float] = time.monotonic):
        self._ask = ask
        self._clock = clock
        self._lines: Deque[Tuple[float, str, str]] = deque(maxlen=self.CONTEXT_LINES)
        self._labels: Dict[str, str] = {}
        self._warned = False
        self.calls = 0

    def _label(self, speaker: Optional[str]) -> str:
        """A or B for the model, so no name leaves the bot."""
        if not speaker:
            return "?"
        if speaker not in self._labels and len(self._labels) < 2:
            self._labels[speaker] = "AB"[len(self._labels)]
        return self._labels.get(speaker, "?")

    def context(self) -> List[str]:
        now = self._clock()
        return [
            f"{label}: {text}"
            for at, label, text in self._lines
            if now - at <= self.CONTEXT_SECS
        ]

    async def check(self, text: str, speaker: Optional[str] = None) -> referee.Verdict:
        """Add a finished line and return what it is."""
        text = (text or "").strip()
        self._lines.append((self._clock(), self._label(speaker), text))
        if len(text.split()) < self.MIN_WORDS:
            return referee.Verdict()
        if self._ask is not None:
            try:
                self.calls += 1
                answer = await asyncio.wait_for(
                    self._ask(referee.build_prompt(self.context())), self.TIMEOUT_SECS
                )
                return referee.parse_verdict(answer, text)
            except Exception as exc:
                if not self._warned:
                    # The error type only: the request carried what people said.
                    logger.warning(
                        f"[DIADI] Conduct check unavailable: {type(exc).__name__}"
                    )
                    self._warned = True
        if referee.obvious_insult(text):
            return referee.Verdict(referee.INSULT)
        return referee.Verdict()

    def clear(self) -> None:
        self._lines.clear()


def words_of(frame: TranscriptionFrame) -> List[Word]:
    """A line's words with the voice label and times, if the STT gives them."""
    try:
        words = frame.result.channel.alternatives[0].words or []
    except Exception:
        return []
    found = []
    for word in words:
        voice = getattr(word, "speaker", None)
        start = getattr(word, "start", None)
        end = getattr(word, "end", None)
        voice = None if voice is None else str(voice)
        found.append((voice, float(start or 0.0), float(end or 0.0)))
    return found


def _voice_of(frame: TranscriptionFrame) -> Optional[str]:
    """The diarized voice that said most of a line, if the STT labels voices."""
    try:
        words = frame.result.channel.alternatives[0].words or []
    except Exception:
        return None
    counts: Dict[str, int] = {}
    for word in words:
        voice = getattr(word, "speaker", None)
        if voice is not None:
            counts[str(voice)] = counts.get(str(voice), 0) + 1
    return f"voice {max(counts, key=counts.get)}" if counts else None


class ConductProcessor(FrameProcessor):
    """Sends the kind of each hostile or unsafe line, never the line."""

    # How often the meeting's speaker is noted, for learning whose voice is whose.
    NOTE_SECS = 0.25
    # What was being said when someone paused is transcribed within this long.
    TRANSCRIBED_WITHIN_SECS = 3.0

    def __init__(
        self,
        emitter,
        ask: Optional[Ask],
        speaker_of: Callable[[], Optional[str]] = lambda: None,
        is_paused: Callable[[], bool] = lambda: False,
        paused_at: Callable[[], float] = lambda: float("-inf"),
        remember_need: Callable[[str], None] = lambda need: None,
        voices: Optional[VoiceNames] = None,
    ):
        super().__init__()
        self._emitter = emitter
        self._checker = ConductChecker(ask)
        self._speaker_of = speaker_of
        self._is_paused = is_paused
        self._paused_at = paused_at
        self._remember_need = remember_need
        self._judging: Set[asyncio.Task] = set()
        # When someone last began to speak.
        self._speech_at = float("inf")
        self._voices = voices or VoiceNames()
        self._noting: Optional[asyncio.Task] = None

    async def _note(self) -> None:
        while True:
            self._voices.shown(self._speaker_of())
            await asyncio.sleep(self.NOTE_SECS)

    async def _judge(self, text: str, voice: Optional[str], speaker: Optional[str]) -> None:
        """Side by side, so a slow model never puts a safety concern behind the
        lines before it. Each still sees those: they are noted in order."""
        verdict = await self._checker.check(text, voice)
        if verdict.kind == referee.NONE:
            return
        # While paused only a safety concern goes, for a line said before the
        # pause. It is still raised, and the call is marked so that what was
        # said is never sent on for a summary.
        if self._is_paused() and verdict.kind != referee.SAFETY:
            return
        if verdict.need and not self._is_paused():
            self._remember_need(verdict.need)
        data = {"kind": verdict.kind}
        if speaker:
            data["speaker"] = speaker
        await self._emitter.emit("conduct", data)

    def _said_before_the_pause(self) -> bool:
        """A line that arrives during a pause, but was begun before it."""
        paused_at = self._paused_at()
        return (
            self._speech_at <= paused_at
            and time.monotonic() - paused_at <= self.TRANSCRIBED_WITHIN_SECS
        )

    async def process_frame(self, frame, direction: FrameDirection):
        await super().process_frame(frame, direction)

        if self._noting is None:
            self._noting = asyncio.create_task(self._note())
        if isinstance(frame, VADUserStartedSpeakingFrame):
            self._speech_at = time.monotonic()  # Travels both ways.

        if direction == FrameDirection.DOWNSTREAM and isinstance(
            frame, TranscriptionFrame
        ):
            text = (frame.text or "").strip()
            if text and (not self._is_paused() or self._said_before_the_pause()):
                # The transcriber's voice label keeps A and B apart for the
                # model. The meeting's name goes to the server only when the
                # voice is known to be theirs (core/speaker_match.py).
                words = words_of(frame)
                shown = self._speaker_of()
                self._voices.learn(words, shown)
                judging = asyncio.create_task(
                    self._judge(
                        text,
                        _voice_of(frame) or shown,
                        self._voices.agreed(words, shown),
                    )
                )
                self._judging.add(judging)
                judging.add_done_callback(self._judging.discard)

        await self.push_frame(frame, direction)

    async def cleanup(self):
        for task in (*self._judging, self._noting):
            if task is not None and not task.done():
                task.cancel()
        self._checker.clear()
        await super().cleanup()
