"""What people can say to the facilitator in place of pressing a button.

Nobody can press a button on the facilitator's video, so each card shows words
to say instead ("Diadi, take a break"). This module decides whether a finished
line is one of those requests. It runs on the bot (scripts/diadi_commands.py);
the server decides what each one does (core/stage.py).

A line counts only when a whole sentence is the facilitator's name plus a
request and nothing else. "Diadi, can we take a break?" counts; "she said
Diadi, take a break", "Diadi, should we take a break or not?" and "I need a
break" don't. A missed request can be said again, while acting on ordinary
talk would stop a conversation nobody asked to stop.
"""

from __future__ import annotations

import re
from typing import Collection, Iterable, Optional

GOT_IT = "got_it"
SKIP = "skip"
OKAY = "okay"
BREAK = "break"
READY = "ready"
REFOCUS = "refocus"
START = "start"
CONTINUE = "continue"
QUIET = "quiet"
END = "end"
END_YES = "end_yes"
END_NO = "end_no"

# Work at any point in a call, card or no card.
ALWAYS = (BREAK, QUIET, END)

# How the name comes out of speech-to-text, on top of the bot's wake phrases.
# Looser than those: a stray match does nothing without a request after it.
NAMES = (
    "diadi",
    "dyadi",
    "diady",
    "dyady",
    "diaddi",
    "diaddy",
    "dee addy",
    "di adi",
    "facilitator",
    "mediator",
)

_LEAD_IN = r"(?:(?:hey|hi|ok|okay|so|um|uh|well|yes|yeah|alright|please|sorry|oh|and) )*"
_BEFORE = (
    r"(?:(?:please|just|um|uh|ok|okay|yes|yeah|alright|sorry|now|i think|maybe|"
    r"(?:can|could|may) (?:we|you|i)|would you|lets|let us|"
    r"(?:id|wed|i would|we would) like to|(?:i|we) (?:want|need|have) to) )*"
)
_AFTER = r"(?: (?:please|now|thanks|thank you|okay|ok|for now|then))*"

_CALL = r"(?:call|meeting|talk|conversation|session)"
_GOAL = r"(?:(?:the|our) )?(?:goal|track|topic|point|subject)"
_WE = r"(?:we are|were|i am|im|we are both|were both|both of us are|we both are)"

_REQUESTS = {
    # While the call is waiting to hear whether to end, "end it" is the answer.
    END_YES: (
        rf"yes|(?:yes )?(?:end|finish|stop) (?:it|(?:the|this|our) {_CALL})(?: here)?"
        r"|(?:yes )?(?:go ahead|confirm|(?:im|were|i am|we are) sure)"
    ),
    END_NO: (
        rf"no|(?:no )?(?:never mind|cancel|not yet|wait|hold on|(?:we )?(?:dont|do not) end"
        rf"(?: it| (?:the|this) {_CALL})?|keep going|carry on|continue|go on|stay)"
    ),
    END: (
        rf"(?:end|finish|stop|close|leave) (?:the |this |our )?{_CALL}(?: here)?"
        r"|hang up|end it(?: here)?"
    ),
    READY: (
        rf"(?:{_WE} )?(?:both )?(?:ready|back)(?: again)?"
        r"(?: to (?:go|go on|start|start again|continue|carry on|talk|resume|keep going))?"
        rf"|(?:resume|restart|unpause)(?: (?:the|this|our) {_CALL})?"
        r"|come back(?: in)?|(?:start|begin) again|continue|carry on|keep going"
    ),
    BREAK: (
        r"(?:(?:i|we|id|wed) (?:really |both |just )?)?(?:take|have|need|want|like|call)"
        r"(?: a| another| our)?"
        r"(?: quick| short| little| small| brief| (?:two|five|ten|2|5|10) minute)*"
        r" (?:break|breather|breath|pause|time ?out)"
        r"|(?:i|we) need a (?:minute|moment)|take a (?:minute|moment)"
        rf"|(?:break|time ?out|pause)(?: (?:the|this|our) {_CALL})?"
        r"|(?:stop|pause) for a (?:minute|moment|bit|second)"
    ),
    QUIET: (
        r"(?:stop|pause)(?: (?:facilitating|mediating|talking|listening|"
        r"the (?:facilitator|mediator|facilitation)))?"
        r"|(?:be|go|stay|keep) (?:quiet|silent)|shut up|step (?:back|out|away)"
        r"|leave us (?:alone|to it)|give us (?:some )?(?:space|privacy)"
    ),
    REFOCUS: (
        r"refocus(?: us)?|focus(?: us)?|stay on (?:track|topic)"
        rf"|(?:(?:get|bring|go|take|come)(?: us| it| this)? )?back (?:to|on|onto) {_GOAL}"
    ),
    START: (
        r"(?:ill|i will|let me|i can)(?: (?:start|begin|go first|go))"
        r"|me first|(?:i )?(?:want to |would like to )?(?:start|go first)"
    ),
    OKAY: (
        rf"(?:no )?(?:(?:{_WE}|its|it is|everythings|all) )(?:all )?"
        r"(?:okay|ok|fine|good|alright|all right|calm)(?: here)?"
        r"|no|no thanks|no thank you|no need|not now|(?:we|i) (?:dont|do not) need (?:one|it|a break)"
    ),
    CONTINUE: (
        rf"continue|carry on|keep going|go on|go ahead|(?:{_WE} )?(?:just |still )?(?:thinking|here)"
    ),
    SKIP: (
        r"(?:skip|dismiss|close|hide|ignore)(?: (?:it|this|that|this one|that one|the card))?"
        r"|no|not now|no thanks|no thank you|never mind|(?:maybe )?later|move on|next|pass"
    ),
    GOT_IT: (
        r"(?:(?:i|we) )?(?:got it|understand|understood|agree|hear you|get it)"
        r"|okay|ok|sure|thanks|thank you|noted|agreed|will do|fair enough|makes sense"
        r"|alright|all right|fine|right|sorry"
    ),
}
_PATTERNS = {
    command: re.compile(rf"{_BEFORE}(?:{request}){_AFTER}")
    for command, request in _REQUESTS.items()
}

_SENTENCE = re.compile(r"[^.!?;:\n]+")


def _plain(text: str) -> str:
    text = re.sub(r"[’‘'`]", "", (text or "").lower())
    return " ".join(re.sub(r"[^\w ]+", " ", text).split())


class CommandMatcher:
    """Finds a request to the facilitator in finished lines of speech."""

    # "Diadi." can arrive as a line of its own, with the request in the next.
    NAME_CARRIES_SECS = 4.0

    def __init__(self, names: Iterable[str] = ()):
        spoken = {_plain(name) for name in (*names, *NAMES)} - {""}
        either = "|".join(re.escape(n) for n in sorted(spoken, key=len, reverse=True))
        self._first = re.compile(rf"{_LEAD_IN}(?:{either})(?: (?P<rest>.+))?")
        self._last = re.compile(rf"(?P<rest>.+?) (?:{either})")
        self._named_at: Optional[tuple] = None

    def match(
        self,
        text: str,
        active: Collection[str],
        now: float = 0.0,
        speaker: Optional[str] = None,
    ) -> Optional[str]:
        """The request in a finished line, or None.

        Args:
            text: The line, as transcribed.
            active: The requests that mean something right now. The same words
                can mean different things on different cards.
            now: Seconds on any steady clock.
            speaker: Who said it, if known: a name said by one person doesn't
                turn the other's next words into a request.
        """
        named = (
            self._named_at is not None
            and now - self._named_at[0] <= self.NAME_CARRIES_SECS
            and self._named_at[1] == speaker
        )
        self._named_at = None
        for sentence in _SENTENCE.findall(text or ""):
            words = _plain(sentence)
            if not words:
                continue
            first = self._first.fullmatch(words)
            last = self._last.fullmatch(words)
            if first and not first["rest"]:
                named = True
                continue
            # "Diadi, okay" and "okay, Diadi" are read the same way.
            for found in (first, last):
                command = self._request(found["rest"], active) if found else None
                if command:
                    return command
            if named:
                command = self._request(words, active)
                if command:
                    return command
            named = False
        if named:
            self._named_at = (now, speaker)
        return None

    @staticmethod
    def _request(words: str, active: Collection[str]) -> Optional[str]:
        for command, pattern in _PATTERNS.items():
            if command in active and pattern.fullmatch(words):
                return command
        return None
