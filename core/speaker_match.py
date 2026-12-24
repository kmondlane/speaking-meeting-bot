"""Whether a name can be put to a line someone said in a call.

The meeting's name is read when the finished line arrives, so while the other
person is already answering it is theirs. The transcriber's voice label comes
with the words but says nothing about who it is. So the bot learns which voice
goes with which name, and names a line only when the two agree. Anything
unclear means no name, never a guess. Kept in memory for the call, not logged.
"""

from __future__ import annotations

import time
from collections import Counter, deque
from typing import Callable, Deque, Dict, List, Optional, Tuple

# One word as the transcriber gave it: (voice label, start, end) in seconds.
Word = Tuple[Optional[str], float, float]


class VoiceNames:
    """Learns which voice is which name, from lines only one name was shown for."""

    # A line says which voice it is when one label covers this much of it.
    MIN_SHARE = 0.8
    # A line teaches only when it is this long. The meeting's names over that
    # time must all be the same one, so a late transcript shows both people.
    MIN_WORDS = 4
    MIN_LINE_SECS = 3.0
    # A voice has a name after this many such lines, this many of them alike.
    MIN_SAMPLES = 3
    MIN_AGREEMENT = 0.75
    KEEP_SECS = 60.0

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._shown: Deque[Tuple[float, Optional[str]]] = deque()
        self._counts: Dict[str, Counter] = {}

    def shown(self, name: Optional[str]) -> None:
        """Who the meeting shows speaking now, noted a few times a second."""
        now = self._clock()
        self._shown.append((now, name))
        while now - self._shown[0][0] > self.KEEP_SECS:
            self._shown.popleft()

    def voice_of(self, words: List[Word]) -> Optional[str]:
        """The one voice that said a line, or None when labels don't say."""
        counts = Counter(voice for voice, _, _ in words if voice is not None)
        if not counts:
            return None
        voice, said = counts.most_common(1)[0]
        return voice if said >= self.MIN_SHARE * len(words) else None

    def learn(self, words: List[Word], name: Optional[str]) -> None:
        """Count a finished line towards its voice, if it is a clear one."""
        voice = self.voice_of(words)
        if voice is None or not name or len(words) < self.MIN_WORDS:
            return
        length = words[-1][2] - words[0][1]
        if length < self.MIN_LINE_SECS:
            return
        since = self._clock() - length
        during = [seen for at, seen in self._shown if at >= since]
        if any(seen and seen != name for seen in during):
            return
        if not during or during.count(name) * 2 < len(during):
            return
        self._counts.setdefault(voice, Counter())[name] += 1

    def _learnt(self, voice: str) -> Optional[str]:
        counts = self._counts.get(voice)
        if not counts:
            return None
        name, times = counts.most_common(1)[0]
        total = sum(counts.values())
        if total < self.MIN_SAMPLES or times < self.MIN_AGREEMENT * total:
            return None
        return name

    def agreed(self, words: List[Word], name: Optional[str]) -> Optional[str]:
        """``name`` if this line's voice is known to be theirs, else None.

        Another voice must be known by another name too: with only one voice
        learnt, it could be the name of whoever usually answers it.
        """
        voice = self.voice_of(words)
        if voice is None or not name or self._learnt(voice) != name:
            return None
        others = (self._learnt(other) for other in self._counts if other != voice)
        return name if any(o and o != name for o in others) else None
