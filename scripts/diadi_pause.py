"""Speaking into a long pause, on the bot's side.

The server says when (core/intervention_engine.py ``pause_tick``) with a
``speak_into_pause`` control message. The bot then asks the talk's own language
model for one short line based on what was just said and the talk's goal
(core/pause_prompt.py), and speaks it only if nobody has started talking in the
meantime. If someone talks over it, it stops (FacilitationGate).

What was said is kept in memory for a few minutes, never logged and never sent
to the server, which only learns whether the bot spoke and which kind of line.
"""

from __future__ import annotations

import asyncio
import re
import time
from collections import deque
from typing import Any, Awaitable, Callable, Deque, Dict, List, Optional, Tuple

from pipecat.frames.frames import TranscriptionFrame
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

from core import pause_prompt
from core.speaker_match import VoiceNames
from scripts.diadi_conduct import words_of
from meetingbaas_pipecat.utils.logger import logger

Ask = Callable[[str], Awaitable[str]]

LABELS = ("A", "B")


def label_for(speaker: Optional[str], people: List[Dict[str, Any]]) -> str:
    """"A" or "B" for a name the meeting shows, or "?" when it isn't clear.

    ``people`` comes from the server: for each of the two, what to call them
    ("say") and the names they may have in the meeting ("names").
    """
    if not speaker:
        return "?"
    pairs = list(zip(LABELS, people))
    for label, person in pairs:
        if speaker in (person.get("names") or []):
            return label

    def words(name: str) -> set:
        return {w for w in re.findall(r"\w+", str(name).lower()) if len(w) > 1}

    shared = [
        label
        for label, person in pairs
        if any(words(speaker) & words(name) for name in person.get("names") or [])
    ]
    return shared[0] if len(shared) == 1 else "?"


class PauseWriter:
    """Remembers the last few minutes and writes one line for a pause.

    Kept apart from the pipeline so the scripted calls
    (scripts/diadi_pause_eval.py) drive it with the same model call.
    """

    MAX_LINES = 20
    WINDOW_SECS = 240.0
    MAX_LINE_CHARS = 400
    TIMEOUT_SECS = 8.0

    def __init__(
        self,
        ask: Optional[Ask],
        goal: str = "",
        clock: Callable[[], float] = time.monotonic,
    ):
        self._ask = ask
        self._goal = goal
        self._clock = clock
        # (when, the meeting's name for the speaker, words); "Diadi" is None.
        self._lines: Deque[Tuple[float, Optional[str], bool, str]] = deque(
            maxlen=self.MAX_LINES
        )
        self._said: Deque[str] = deque(maxlen=12)
        self._warned = False

    def _prune(self) -> None:
        now = self._clock()
        while self._lines and now - self._lines[0][0] > self.WINDOW_SECS:
            self._lines.popleft()

    def heard(self, text: str, speaker: Optional[str] = None) -> None:
        text = (text or "").strip()
        if text:
            self._lines.append(
                (self._clock(), speaker, False, text[-self.MAX_LINE_CHARS :])
            )
            self._prune()

    def said(self, text: str) -> None:
        """Something the facilitator said, so it isn't said again."""
        text = (text or "").strip()
        if text:
            self._said.append(text)
            self._lines.append(
                (self._clock(), None, True, text[-self.MAX_LINE_CHARS :])
            )
            self._prune()

    def lines(self, people: List[Dict[str, Any]]) -> List[str]:
        self._prune()
        return [
            f"{'Diadi' if own else label_for(speaker, people)}: {text}"
            for _, speaker, own, text in self._lines
        ]

    async def write(
        self,
        people: Optional[List[Dict[str, Any]]] = None,
        quieter: str = "",
        goal_by: str = "",
    ) -> Tuple[Optional[pause_prompt.PauseLine], str]:
        """The line and where it came from ("model", "rule" or "fallback")."""
        people = people or []
        names = {
            label: str(person.get("say") or "")
            for label, person in zip(LABELS, people)
        }
        lines = self.lines(people)
        if not any(line[0] in LABELS and line[1] == ":" for line in lines):
            # Nobody knows who said any of it, so no one can be named.
            names, quieter = {}, ""
        heard = [text for _, _, own, text in self._lines if not own]
        if heard and pause_prompt.asked_for_time(heard[-1]):
            return pause_prompt.PauseLine(pause_prompt.QUIET), "rule"
        if self._ask is not None and heard:
            prompt = pause_prompt.build_prompt(lines, self._goal, quieter, goal_by)
            try:
                # An answer that can't be used (a repeat, say) gets one retry.
                for _ in range(2):
                    answer = await asyncio.wait_for(
                        self._ask(prompt), self.TIMEOUT_SECS
                    )
                    line = pause_prompt.parse_answer(answer, names, list(self._said))
                    if line is not None:
                        return line, "model"
                    prompt += pause_prompt.RETRY.format(answer=(answer or "")[:300])
            except Exception as exc:
                if not self._warned:
                    # The error type only: the request carried what people said.
                    logger.warning(
                        f"[DIADI] Pause line unavailable: {type(exc).__name__}"
                    )
                    self._warned = True
        return pause_prompt.fallback(list(self._said)), "fallback"

    def clear(self) -> None:
        self._lines.clear()
        self._said.clear()


class PauseProcessor(FrameProcessor):
    """Listens for the pause line and speaks one when the server asks."""

    def __init__(
        self,
        emitter,
        gate,
        ask: Optional[Ask],
        goal: str = "",
        speaker_of: Callable[[], Optional[str]] = lambda: None,
        is_paused: Callable[[], bool] = lambda: False,
        voices: Optional[VoiceNames] = None,
        said_in_pause: Optional[Callable[[TranscriptionFrame], bool]] = None,
    ):
        super().__init__()
        self._said_in_pause = said_in_pause or (lambda frame: is_paused())
        self._emitter = emitter
        self._gate = gate
        self._speaker_of = speaker_of
        self._is_paused = is_paused
        # Shared with the referee, which does the learning.
        self._voices = voices or VoiceNames()
        self._task: Optional[asyncio.Task] = None
        self.writer = PauseWriter(ask, goal)

    def request(self, data: Dict[str, Any]) -> None:
        """The server says the pause has been long enough. One at a time."""
        if self._is_paused() or (self._task is not None and not self._task.done()):
            return
        self._task = asyncio.create_task(self._speak(data))

    async def _speak(self, data: Dict[str, Any]) -> None:
        since = self._gate.speech_marker()
        people = data.get("people")
        line, source = await self.writer.write(
            people if isinstance(people, list) else [],
            str(data.get("quieter") or ""),
            str(data.get("goal_by") or ""),
        )
        spoken = bool(line and line.text) and await self._gate.say_into_pause(
            line.text, since
        )
        await self._emitter.emit(
            "pause_prompt",
            {
                "spoken": spoken,
                "move": line.move if line else pause_prompt.QUIET,
                "source": source,
            },
        )

    async def process_frame(self, frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if (
            direction == FrameDirection.DOWNSTREAM
            and isinstance(frame, TranscriptionFrame)
            and not self._said_in_pause(frame)
        ):
            self.writer.heard(
                frame.text or "",
                self._voices.agreed(words_of(frame), self._speaker_of()),
            )
        await self.push_frame(frame, direction)

    async def cleanup(self):
        if self._task is not None and not self._task.done():
            self._task.cancel()
        self.writer.clear()
        await super().cleanup()
