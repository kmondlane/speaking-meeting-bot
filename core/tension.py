"""Tension in a live talk, scored from what people say.

The bot scores each finished utterance on its own machine and sends only a
number to the server, so no words leave the bot for this. The cues follow
the Gottman Institute's "Four Horsemen" of conflict that predict a
relationship going badly (criticism, contempt, defensiveness, stonewalling),
plus swearing and absolutist words ("always", "never"), which mark more
heated, black-and-white talk.

This is a word list, so it is crude: it is English only, misses sarcasm and
tone of voice, and can be fooled by quoting ("she said 'you never listen'").
That is why the facilitator steps in only when tension stays high for a
while (see InterventionEngine._check_escalation), and the step is a gentle
offer of a break. Calibrate it on real talks before trusting it further.
"""

import math
import re
import time
from typing import Dict, List, Optional, Tuple

# (cue name, weight, patterns). Each cue counts once per utterance.
CUES: List[Tuple[str, float, List[str]]] = [
    (
        "criticism",
        0.35,
        [
            r"\byou (always|never)\b",
            r"\bwhat'?s wrong with you\b",
            r"\bwhy can'?t you\b",
            r"\byou don'?t (even )?care\b",
            r"\byou'?re (so|such an?) \w+",
        ],
    ),
    (
        "contempt",
        0.5,
        [
            r"\b(pathetic|ridiculous|stupid|idiot|idiotic|moron|disgusting|useless)\b",
            r"\bgrow up\b",
            r"\bget over it\b",
            r"\bare you (kidding|serious)\b",
            r"^\s*whatever\b",
        ],
    ),
    (
        "defensiveness",
        0.25,
        [
            r"\b(it'?s|that'?s|this is) not my fault\b",
            r"\bi didn'?t do anything\b",
            r"\bwhat about you\b",
            r"\bnot my problem\b",
            r"\bthat'?s not true\b",
        ],
    ),
    (
        "stonewalling",
        0.3,
        [
            r"\bi'?m done\b",
            r"\bi (don'?t|do not) want to talk\b",
            r"\bforget it\b",
            r"\bleave me alone\b",
            r"\bshut up\b",
        ],
    ),
    ("swearing", 0.3, [r"\b(fuck\w*|shit\w*|bullshit|goddamn\w*|damn it)\b"]),
]

ABSOLUTES = r"\b(always|never|nothing|everything|everyone|nobody|completely|totally)\b"
ABSOLUTE_WEIGHT = 0.05
MAX_ABSOLUTES = 3

_COMPILED = [
    (name, weight, [re.compile(p, re.IGNORECASE) for p in patterns])
    for name, weight, patterns in CUES
]
_ABSOLUTES = re.compile(ABSOLUTES, re.IGNORECASE)


def utterance_cues(text: str) -> Dict[str, float]:
    """The cues an utterance shows, with their weights."""
    found = {
        name: weight
        for name, weight, patterns in _COMPILED
        if any(p.search(text) for p in patterns)
    }
    absolutes = len(_ABSOLUTES.findall(text))
    if absolutes:
        found["absolutes"] = ABSOLUTE_WEIGHT * min(absolutes, MAX_ABSOLUTES)
    return found


def utterance_score(text: str) -> float:
    """How tense one utterance reads, from 0 (calm) to 1."""
    return min(1.0, sum(utterance_cues(text).values()))


class TensionMeter:
    """Running tension for a talk.

    Each utterance moves the level part of the way towards its own score, so
    one sharp line raises it a little and several in a row raise it a lot,
    while calm lines bring it back down. With no one speaking it fades by
    half every HALF_LIFE seconds.
    """

    WEIGHT = 0.4
    HALF_LIFE = 30.0

    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._level = 0.0
        self._at: Optional[float] = None

    def level(self) -> float:
        if self._at is None:
            return 0.0
        elapsed = max(self._clock() - self._at, 0.0)
        return self._level * math.pow(0.5, elapsed / self.HALF_LIFE)

    def add(self, text: str) -> float:
        """Score an utterance and return the new level."""
        current = self.level()
        self._level = current + self.WEIGHT * (utterance_score(text) - current)
        self._at = self._clock()
        return self._level
