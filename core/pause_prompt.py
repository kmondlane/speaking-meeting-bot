"""What the facilitator says into a long pause.

The server decides when (core/intervention_engine.py ``pause_tick``) and the bot
decides what (scripts/diadi_pause.py), because only the bot has the words that
were said. This module holds the part both need to agree on: the question for
the talk's language model (``build_prompt``), how its answer is read
(``parse_answer``) and what is said when the model can't be asked.

The model sees the two people as A and B. It may write {A} or {B} where a name
belongs; the bot puts the name in, so no name goes with the question.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Dict, List, Optional

REFLECT = "reflect"  # say back what was heard and check it
QUESTION = "question"  # one open question towards the goal
INVITE = "invite"  # bring the quieter person in
QUIET = "quiet"  # leave the silence alone
MOVES = (REFLECT, QUESTION, INVITE, QUIET)

MAX_WORDS = 45

# What the web app shows when it speaks; the words themselves stay on the bot.
ON_SCREEN = "Take your time. Carry on when you're ready."

PROMPT = """You are Diadi, a calm and neutral facilitator in a live voice call between two \
people, A and B. Nobody has spoken for about half a minute. Decide whether to say one \
short thing that helps them carry on, and what.

What they want from this call{goal_by}: {goal}
{quieter}
The last part of the call, oldest first ("?" means it isn't clear which of them spoke; \
"Diadi" is you):
{lines}

Answer with JSON only: {{"move": "...", "say": "..."}}

move is one of:
- "reflect": say back in neutral words the main thing one of them, or both, said, and \
check whether you have it right.
- "question": one open question that follows from the last thing said and moves towards \
what they want from the call.
- "invite": ask the person who has said less for their view on the last thing discussed. \
Not when the last thing said was painful: stay with that instead.
- "quiet": say nothing, with "say" as "". Choose this when someone asked for a moment \
or for time to think or find their words, even if a question is waiting for them; when \
they went to get or look at something, or asked you to stay out of it; when they agreed to \
take a break; when they have finished or said goodbye; or when anyone mentioned \
violence, abuse or self-harm.

How to say it:
- One or two short sentences, 25 words at most, with one question at most. It is spoken \
aloud, so use plain, everyday words.
- Speak to them, not about them. Say "you" to the person you are speaking to, starting \
with their name, and "you both" or "each of you" to the two together. Say the other \
person's name when you mention them.
- Write {{A}} or {{B}} where a name belongs, exactly like that, with 's for something of \
theirs ({{A}}'s sister). For lines marked "?", nobody knows who spoke: say "one of you" \
or "you both" and use neither name.
- Never use he, she, him or her for A or B.

What to keep to:
- Get right who said what and who it is about. Say "you both" about a view or a wish \
only if both of them said it.
- Say only what the lines say. Do not add a feeling, a reason or a fact nobody gave. If \
someone sounded upset without saying why, ask instead of telling them.
- Do not take a side, judge, praise, advise, suggest a solution or ask one of them to \
give way.
- When something painful was said, such as a loss or a fear, slow down: name it simply \
in a few words and leave room. No practical question, no "what's your view".
- After an insult or a hurtful remark, never repeat it or go back over it. Ask what \
matters most to them now.
- Do not point out the silence or press them to speak.
- Do not say or ask again anything Diadi already said above. If Diadi's last line got no \
answer, say something lighter and different.

Examples of the tone:
- {{"move": "reflect", "say": "{{A}}, it sounds like the evenings matter most to you. Have I got that right?"}}
- {{"move": "question", "say": "What would a fair week look like for each of you?"}}
- {{"move": "invite", "say": "{{B}}, how does what {{A}} said about the house sit with you?"}}
- {{"move": "reflect", "say": "{{B}}, that sounds like a hard thing to carry. Take whatever time you need."}}"""

# Added when the model's first answer can't be used.
RETRY = """

Your last answer was {answer}
It can't be used: it repeats something Diadi said, or breaks a rule above. Write a \
different one, or choose "quiet"."""

# Used once each when the model can't be asked or its answer can't be used.
FALLBACKS = (
    "Take the time you need. When you're ready, what feels most important to say next?",
    "No rush. Is there anything either of you would like to add before you go on?",
)


@dataclass(frozen=True)
class PauseLine:
    """What to say into a pause; ``text`` is "" for staying quiet."""

    move: str
    text: str = ""


def build_prompt(
    lines: List[str], goal: str = "", quieter: str = "", goal_by: str = ""
) -> str:
    """The question for the model. ``lines`` are "A: ...", "B: ...", "?: ..."
    and "Diadi: ..." strings, oldest first. ``quieter`` and ``goal_by`` (who wrote
    the goal, so whose "my" it is) are "A", "B" or ""."""
    return PROMPT.format(
        goal_by=f", as {goal_by} wrote it" if goal_by else "",
        goal=" ".join((goal or "").split()) or "(they didn't say)",
        quieter=f"{quieter} has said much less so far.\n" if quieter else "",
        lines="\n".join(lines) or "(nothing was heard clearly)",
    )


_ASKED_FOR_TIME = re.compile(
    r"\b(?:give|gimme|need|take|want|have)\b(?: me| us)?(?: just)?"
    r" (?:a|one|another|some)(?: little| quick)?"
    r" (?:sec|second|minute|min|moment|time to think)\b"
    r"|\b(?:just|wait) (?:a|one) (?:sec|second|minute|min|moment)\b"
    r"|\blet me (?:just )?(?:think|find the words|look|check|get)\b"
    r"|\bneed to think\b|\bbear with me\b|\bbe right back\b"
    r"|\b(?:hang|hold) on[.!]?$"
    # Only where the line trails off there, not "where to start with the garden".
    r"|(?:\b(?:i[’']?m|i am)(?: just| still)? trying to (?:work out|figure out|find)"
    r"|\bi (?:really |just )?(?:don[’']?t|do not) know)"
    r" (?:where to (?:start|begin)|how to (?:say|put)(?: this| it| that)?|the words)"
    r"[.!…]*$",
    re.IGNORECASE,
)


def asked_for_time(last_line: str) -> bool:
    """Whether the last thing said asks the others to wait.

    Checked in code because the model, told to stay quiet then, often spoke
    anyway in the scripted calls. Being wrong here only costs one prompt.
    """
    return bool(_ASKED_FOR_TIME.search((last_line or "").strip()))


def _words(text: str) -> set:
    return set(re.findall(r"[a-z']+", (text or "").lower()))


def repeats(text: str, said: List[str]) -> bool:
    """Whether a line says much the same as one the facilitator already said."""
    words = _words(text)
    for earlier in said:
        other = _words(earlier)
        if words and other and len(words & other) / len(words | other) >= 0.6:
            return True
    return False


# A label the model left in the sentence instead of writing {A} or {B}. "A" on
# its own is usually the article, so only its uses as a name count.
_BARE_LABEL = re.compile(r"(?<!\{)\bB\b(?!\})|(?<!\{)\bA(?:,|'s\b| and\b)")


def parse_answer(
    answer: str, names: Optional[Dict[str, str]] = None, said: List[str] = ()
) -> Optional[PauseLine]:
    """Read the model's answer; None when it can't be used.

    ``names`` gives what to call A and B. A line is refused if it names someone
    whose name isn't known, leaves a label in, runs long, or repeats something the
    facilitator already said.
    """
    match = re.search(r"\{.*\}", answer or "", re.DOTALL)
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    move = str(data.get("move") or "").strip().lower()
    if move not in MOVES:
        return None
    if move == QUIET:
        return PauseLine(QUIET)
    text = re.sub(r"\s+", " ", str(data.get("say") or "")).strip().strip('"')
    # "{A}mum" would be read out as nonsense.
    if re.search(r"\w\{[AB]\}|\{[AB]\}\w", text):
        return None
    # "{B}, you want to ask {B}'s brother" talks to and about the same person.
    addressed = re.match(r"\{[AB]\}(?=,)", text)
    if addressed and addressed.group(0) in text[addressed.end() :]:
        return None
    # A small model sometimes drops in a word from another script.
    if any(ch.isalpha() and ord(ch) > 0x24F for ch in text):
        return None
    if not text or len(text.split()) > MAX_WORDS or _BARE_LABEL.search(text):
        return None
    for label, name in (names or {}).items():
        if name:
            text = text.replace("{" + label + "}", name)
    if re.search(r"[{}<>\[\]]", text) or repeats(text, list(said)):
        return None
    return PauseLine(move, text[0].upper() + text[1:])


def fallback(said: List[str]) -> Optional[PauseLine]:
    """A general line that hasn't been used yet, or None."""
    for text in FALLBACKS:
        if not repeats(text, list(said)):
            return PauseLine(QUESTION, text)
    return None
