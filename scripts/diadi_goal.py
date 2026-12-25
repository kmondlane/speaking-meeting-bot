"""Goal drift for a Diadi talk, checked on the bot's side.

The facilitator's goal-drift nudge (core/intervention_engine.py) needs to know
whether the pair is still talking about the goal they set. The server never
receives what people say, so the bot decides: about once a minute it asks the
talk's own language model whether the last two minutes of speech are about the
goal, and sends the server only the answer, ``{"on_goal": true|false}``.

What was said is kept in memory for at most two minutes and never logged. When
the model can't be asked (no key, an error, an unclear answer) nothing is sent,
so the server keeps assuming the talk is on its goal: a missed nudge is better
than a wrong one.
"""

from __future__ import annotations

import asyncio
import os
import time
from collections import deque
from typing import Awaitable, Callable, Deque, Optional, Tuple

from pipecat.frames.frames import TranscriptionFrame
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

from meetingbaas_pipecat.utils.logger import logger

Ask = Callable[[str], Awaitable[str]]

PROMPT = (
    "Two people are in a facilitated conversation. The goal they agreed on is:\n"
    "{goal}\n\n"
    "This is what they said in the last couple of minutes:\n"
    "{text}\n\n"
    "Is the conversation still about that goal, or about something that "
    "clearly bears on it? Answer with one word: yes or no."
)


def parse_answer(answer: str) -> Optional[bool]:
    """yes -> True, no -> False, anything else -> None (unclear)."""
    word = (answer or "").strip().strip(".!\"' ").lower().split()
    if not word:
        return None
    if word[0].startswith("yes"):
        return True
    if word[0].startswith("no"):
        return False
    return None


class GoalDriftProcessor(FrameProcessor):
    """Sends whether the talk is on its goal, never what was said."""

    WINDOW_SECS = 120.0
    CHECK_EVERY_SECS = 60.0
    FIRST_CHECK_AFTER_SECS = 120.0
    MIN_WORDS = 25
    TIMEOUT_SECS = 15.0

    def __init__(
        self,
        emitter,
        goal: str,
        ask: Ask,
        is_paused: Callable[[], bool] = lambda: False,
        clock: Callable[[], float] = time.monotonic,
        said_in_pause: Callable[[TranscriptionFrame], bool] = lambda frame: False,
    ):
        super().__init__()
        self._emitter = emitter
        self._goal = goal.strip()
        self._ask = ask
        self._is_paused = is_paused
        self._clock = clock
        self._said_in_pause = said_in_pause
        self._heard: Deque[Tuple[float, str]] = deque()
        self._first_heard_at: Optional[float] = None
        self._last_check_at: Optional[float] = None
        self._task: Optional[asyncio.Task] = None
        self._warned = False

    def _prune(self, now: float) -> None:
        while self._heard and now - self._heard[0][0] > self.WINDOW_SECS:
            self._heard.popleft()

    def _due(self, now: float) -> bool:
        if self._first_heard_at is None or self._is_paused():
            return False
        if now - self._first_heard_at < self.FIRST_CHECK_AFTER_SECS:
            return False
        if self._last_check_at is not None and now - self._last_check_at < self.CHECK_EVERY_SECS:
            return False
        if self._task is not None and not self._task.done():
            return False
        words = sum(len(text.split()) for _, text in self._heard)
        return words >= self.MIN_WORDS

    async def check(self) -> Optional[bool]:
        """Ask the model about the current window and send the answer."""
        text = "\n".join(text for _, text in self._heard)
        try:
            answer = await asyncio.wait_for(
                self._ask(PROMPT.format(goal=self._goal, text=text)), self.TIMEOUT_SECS
            )
        except Exception as exc:
            if not self._warned:
                # The error type only: the request carried what people said.
                logger.warning(f"[DIADI] Goal check unavailable: {type(exc).__name__}")
                self._warned = True
            return None
        on_goal = parse_answer(answer)
        if on_goal is not None and not self._is_paused():
            await self._emitter.emit("goal", {"on_goal": on_goal})
        return on_goal

    async def process_frame(self, frame, direction: FrameDirection):
        await super().process_frame(frame, direction)

        if direction == FrameDirection.DOWNSTREAM and isinstance(frame, TranscriptionFrame):
            private = self._said_in_pause(frame)  # May shorten its text.
            text = (frame.text or "").strip()
            if text and not private:
                now = self._clock()
                if self._first_heard_at is None:
                    self._first_heard_at = now
                self._heard.append((now, text))
                self._prune(now)
                if self._due(now):
                    self._last_check_at = now
                    self._task = asyncio.create_task(self.check())

        await self.push_frame(frame, direction)

    async def cleanup(self):
        if self._task is not None and not self._task.done():
            self._task.cancel()
        self._heard.clear()
        await super().cleanup()


def build_goal_asker(persona: Optional[dict], max_tokens: int = 16) -> Optional[Ask]:
    """A one-question client for the talk's own LLM provider, or None.

    Uses the same provider, model and key as the facilitator's voice, so a
    talk needs no extra account. Returns None when the key is missing or the
    SDK isn't installed; the goal check is then simply off. ``max_tokens`` is
    the room for the answer: one word here, a line of JSON for the referee
    (scripts/diadi_conduct.py).
    """
    from utils.llm_config import (
        ANTHROPIC_THINKING_ON_MODES,
        DEFAULT_ZAI_BASE_URL,
        resolve_anthropic_thinking,
        resolve_llm_model,
        resolve_llm_provider,
    )

    try:
        provider = resolve_llm_provider(persona)
        model = resolve_llm_model(provider, persona)
    except Exception:
        return None

    if provider == "anthropic":
        key = (os.getenv("ANTHROPIC_API_KEY") or "").strip()
        if not key:
            return None
        try:
            import anthropic
        except ImportError:
            return None
        client = anthropic.AsyncAnthropic(api_key=key)
        mode = resolve_anthropic_thinking(model)
        thinking_on = mode in ANTHROPIC_THINKING_ON_MODES

        async def ask_anthropic(prompt: str) -> str:
            kwargs: dict = dict(
                model=model,
                max_tokens=1024 if thinking_on else max_tokens,
                messages=[{"role": "user", "content": prompt}],
            )
            if mode != "omit":
                kwargs["thinking"] = {"type": mode}
            if thinking_on:
                kwargs["extra_body"] = {"output_config": {"effort": "low"}}
            reply = await client.messages.create(**kwargs)
            return "".join(
                getattr(block, "text", "") for block in reply.content
                if getattr(block, "type", "") == "text"
            )

        return ask_anthropic

    try:
        import openai
    except ImportError:
        return None

    if provider == "zai":
        key = (os.getenv("ZAI_API_KEY") or "").strip()
        if not key:
            return None
        base_url = (os.getenv("ZAI_BASE_URL") or "").strip() or DEFAULT_ZAI_BASE_URL
        client = openai.AsyncOpenAI(api_key=key, base_url=base_url)
        limit = {"max_tokens": max_tokens}
    else:
        key = (os.getenv("OPENAI_API_KEY") or "").strip()
        if not key:
            return None
        client = openai.AsyncOpenAI(api_key=key)
        # Newer OpenAI models take max_completion_tokens; leave room in case
        # the model reasons before its one-word answer.
        limit = {"max_completion_tokens": 400}

    async def ask_openai(prompt: str) -> str:
        reply = await client.chat.completions.create(
            model=model, messages=[{"role": "user", "content": prompt}], **limit
        )
        return reply.choices[0].message.content or ""

    return ask_openai
