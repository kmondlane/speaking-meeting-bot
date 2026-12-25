"""Refereeing a live talk: hostile remarks, the steps that follow, and safety.

Two halves, kept in one place so the bot and the server agree:

- What the bot asks its language model about each finished line (``PROMPT``)
  and how the answer is read (``parse_verdict``). The bot sends the server
  only the kind of remark and who said it, never the words.
- What the facilitator then says (``line_for``), which goes up in steps when
  hostile remarks repeat: call-out, ground rules, reframe, break, end.

How it opens a call, and the guide it answers by, depend on the kind of call;
what it does about hostile remarks and safety does not.

The frames behind the wording are in docs/diadi-facilitation.md. Diadi is a
facilitator: none of these lines diagnose anyone or claim to be therapy.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import List, Optional

# Kinds of remark the model can report.
NONE = "none"
INSULT = "insult"  # name-calling, insults, attacks on character
CONTEMPT = "contempt"  # mockery, sneering, sarcasm meant to belittle
THREAT = "threat"  # intimidation short of physical violence
SAFETY = "safety"  # violence, abuse, fear for safety, self-harm

HOSTILE = (INSULT, CONTEMPT, THREAT)
KINDS = (NONE, *HOSTILE, SAFETY)

# The steps, in order, for hostile remarks in one talk.
CALL_OUT = "call_out"
GROUND_RULES = "ground_rules"
REFRAME = "reframe"
BREAK = "break"
END = "end"
STEPS = (CALL_OUT, GROUND_RULES, REFRAME, BREAK, END)

# Who is speaking, for someone who may not have heard the greeting.
INTRODUCTION = "I'm Diadi, an AI."

# The ground rules, as the facilitator says them.
GROUND_RULES_SPOKEN = "one at a time, and no put-downs"

# The kinds of call (FacilitatorConfig.kind). A disagreement is what every
# call was before there were kinds, so it is the default and adds no guide.
CATCH_UP = "catch_up"
DECIDE = "decide"
DISAGREEMENT = "disagreement"

# The goal a call has when nobody wrote one (call-setup.tsx DEFAULT_GOAL).
DEFAULT_GOAL = "Talk things through together"

# Added to the system prompt the bot answers by when it is called on.
KIND_GUIDES = {
    CATCH_UP: (
        "This call is a catch-up between two people, not a problem to solve. "
        "There is no agenda. Stay out of the way: answer what you are asked, "
        "briefly, and if it helps, ask one curious, open question. Don't steer "
        "them towards a goal, a decision or an issue."
    ),
    DECIDE: (
        "This call is for deciding something together. When you are called on, "
        "help with the first of these that hasn't happened yet: agree what is "
        "being decided; hear each person's options and what matters to them "
        "about them; say what is agreed and what is still open; check that both "
        "can live with it; then who does what, and by when. The decision is "
        "theirs: don't choose for them, argue for an option or rush them."
    ),
}

# Added for every kind: who it is, and how long its answers are.
DIADI_GUIDE = (
    "You are Diadi, an AI facilitator, and both people know it: say so plainly "
    "if asked. Answer in one or two short sentences. Ask rather than lecture, "
    "and take no side."
)


def guide_for(kind: str) -> str:
    """What the bot answers by when it is called on, in this kind of call."""
    return " ".join(part for part in (DIADI_GUIDE, KIND_GUIDES.get(kind, "")) if part)


PROMPT = """You are checking one line of a live conversation between two people, A and B, \
for a facilitator who must step in when someone is hostile to the other person.
Judge only the LINE TO JUDGE. The earlier lines are there so you can tell who is \
talking to whom and in what spirit; they are never the thing you flag. A calm or \
hurt reply to a hostile line is "none".

Answer with JSON only: {{"flag": "...", "words": "...", "need": "..."}}

flag is one of:
- "insult": the speaker calls the other person in the call a name, insults them or \
attacks their character ("you're an idiot", "you're pathetic", "you're such a loser").
- "contempt": the speaker mocks, belittles or sneers at the other person in a way \
meant to wound or look down on them: cutting sarcasm about who they are or what they \
always do, mimicking them, "oh please, grow up", "wow, genius idea, as usual".
- "tease": a dig, quip or dry remark at the other person that is playful, fond or only \
mildly irritated: ribbing about small things (cooking, parking, snoring, being late), \
fond words such as dork, goof, softie or nerd, banter in a relaxed conversation. Choose \
"tease", not "contempt", unless the remark is clearly meant to hurt or the other person \
has shown it hurt.
- "threat": the speaker threatens or intimidates the other person, without physical \
violence ("you'll regret this", "I'll make your life hell").
- "safety": someone mentions, as something real, physical violence or a threat of it, \
abuse, being afraid for their safety, or wanting to hurt or kill themselves.
- "none": everything else. Use "none" for strong disagreement; criticism of what \
someone did or said; anger, frustration or hurt said plainly; blunt but fair statements; \
saying something is unfair or untrue; swearing that is not aimed at the other person; \
insults about oneself or about people who are not in the call; quoting or reporting \
what someone said ("he called me an idiot"); hypotheticals and figures of speech \
("I could kill for a coffee", "this job is killing me").

When you are unsure between "contempt" and "tease", answer "tease". When you are unsure \
otherwise, answer "none".

words: when flag is "insult", "contempt", "threat" or "safety", the exact words from the LINE TO JUDGE that make it so, \
copied as they are. Otherwise "".

need: when flag is "insult", "contempt" or "threat", at most 14 plain words for what \
the speaker seems to feel or need underneath, written to follow "it sounds like you", \
for example "feel ignored when plans change without you". No names, no blame. \
Otherwise "".

Earlier lines:
{context}

LINE TO JUDGE:
{line}"""


@dataclass(frozen=True)
class Verdict:
    """The model's reading of one line."""

    kind: str = NONE
    need: str = ""


def build_prompt(lines: List[str]) -> str:
    """The question for the model. ``lines`` are "A: ..." / "B: ..." strings,
    oldest first; the last one is the line being judged."""
    return PROMPT.format(
        context="\n".join(lines[:-1]) or "(none: this is the first line)",
        line=lines[-1] if lines else "",
    )


def clean_need(need: object) -> str:
    """A short phrase safe to drop into a spoken sentence, or ""."""
    text = re.sub(r"\s+", " ", str(need or "")).strip().strip(".!?\"' ")
    text = re.sub(r"^(it sounds like )?you ", "", text, flags=re.IGNORECASE)
    if not text or len(text.split()) > 18 or re.search(r"[{}<>\[\]]", text):
        return ""
    return text[0].lower() + text[1:]


def _plain(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", "", re.sub(r"\s+", " ", (text or "").lower())).strip()


def parse_verdict(answer: str, line: Optional[str] = None) -> Verdict:
    """Read the model's answer. Anything unclear is "none": a missed call-out
    is better than calling out someone who did nothing.

    With ``line`` (the line that was judged), a flag counts only if the words
    the model quotes for it are in that line. That stops it flagging a calm
    reply for what the line before it said."""
    match = re.search(r"\{.*\}", answer or "", re.DOTALL)
    if not match:
        return Verdict()
    try:
        data = json.loads(match.group(0))
    except ValueError:
        return Verdict()
    if not isinstance(data, dict):
        return Verdict()
    kind = str(data.get("flag") or "").strip().lower()
    if kind not in KINDS or kind == NONE:
        return Verdict()
    if line is not None:
        words = _plain(str(data.get("words") or ""))
        if not words or words not in _plain(line):
            return Verdict()
    return Verdict(kind, clean_need(data.get("need")) if kind in HOSTILE else "")


# When the model can't be asked, only the plainest name-calling is caught:
# "you" + "are" + an insult, said to the other person.
_NAMES = (
    r"idiot|moron|stupid|pathetic|loser|useless|worthless|disgusting|"
    r"asshole|bitch|bastard|dumbass|jerk|piece of shit"
)
_OBVIOUS = re.compile(
    rf"\b(you'?re|you are|you (fucking |total |absolute |complete )?)"
    rf"\s*(such |so |just |really )?(an? )?(fucking |total |absolute |complete )?({_NAMES})\b",
    re.IGNORECASE,
)
_REPORTED = re.compile(
    r"\b(said|says|told|called|calls|calling|call me|like|quote)\b", re.IGNORECASE
)


def obvious_insult(text: str) -> bool:
    """Plain name-calling, for when the model is unavailable. Deliberately
    narrow: it skips anything that reads as reported speech."""
    return bool(_OBVIOUS.search(text or "")) and not _REPORTED.search(text or "")


def step_for(count: int) -> str:
    """The step for the count-th hostile remark in a talk (1-based)."""
    return STEPS[min(max(count, 1), len(STEPS)) - 1]


# What a hostile remark was about, said without labelling the person.
_ABOUT = {
    INSULT: "that was about {them}, not the problem",
    CONTEMPT: "that was about {them}, not the problem",
    THREAT: "that sounded like a threat",
}

# Said when the bot has no phrase of its own for the reframe.
REFRAME_FALLBACK = "underneath that there's something you feel and something you need."

# How long Diadi waits through a silent break before it leaves the call. It is
# MeetingBaas's silence timeout for a Diadi call (its limit is 30 minutes) and
# the bot's own idle timeout during a break. Longer than the 20-minute break.
BREAK_WAIT_SECS = 25 * 60
BREAK_WAIT_WORDS = "twenty-five minutes"
# Seconds of talk that show a suggested break is over, or was never taken.
BREAK_OVER_SECS = 30.0

# A safety concern. Spoken in front of both people, one of whom may be the
# danger, so it names no helpline and says nothing of who or what set it off.
# The numbers are on each person's own page (web/src/lib/safety.ts). The
# wording has not been checked by a safeguarding expert.
SAFETY_LINE = (
    "I'm going to stop facilitating here. It's okay to end this call. If anyone "
    "is in immediate danger, call your local emergency number. I'm not a "
    "therapist or a crisis service. If you have Diadi open, there's more on "
    "your own screen."
)
# The shorter one, when the facilitator stays in the background.
SAFETY_LINE_SHORT = (
    "I'm stopping here. It's okay to end this call. If anyone is in immediate "
    "danger, call your local emergency number."
)
# Shown on the pages, above the numbers.
SAFETY_NOTE = "Diadi has stopped facilitating. It's okay to end this call."


def line_for(step: str, kind: str, name: str = "", other: str = "") -> str:
    """What the facilitator says for a hostile remark: a few words and one
    question, never a speech.

    Each line names what was done, not what the person is, and asks for a
    second try. ``name`` is who said it and ``other`` who it was said to;
    either may be empty. The reframe keeps a ``{need}`` slot that the bot fills
    from what it heard, so the server never holds a paraphrase of anyone's
    words. The last step takes Diadi out of the call; the call itself is the
    two people's and goes on.
    """
    them = other or "the person"
    about = _ABOUT.get(kind, _ABOUT[CONTEMPT]).format(them=them)
    hang_on = f"{name}, hang on." if name else "Hang on."
    to_name = f"{name}, " if name else ""
    if step == CALL_OUT:
        ask = "What do you need instead?" if kind == THREAT else "What's the problem?"
        return f"{hang_on} {about[0].upper() + about[1:]}. {ask}"
    if step == GROUND_RULES:
        return (
            f"{hang_on} Same for both of you: {GROUND_RULES_SPOKEN}. "
            "Try again, starting with 'I'?"
        )
    if step == REFRAME:
        return (
            f"Let me try. {to_name}{{need}} "
            f"Can you tell {other or 'them'} that, starting with 'I'?"
        )
    if step == BREAK:
        return (
            f"Let's stop. Say 'Diadi, take a break' and I'll wait {BREAK_WAIT_WORDS}. "
            "'Diadi, we're ready' brings me back. It's fine if that isn't today."
        )
    return "I'm not helping any more, so I'm leaving. The call is still yours."


def fill_need(text: str, need: str) -> str:
    """Put the bot's phrase into a reframe, or the general wording without one."""
    if "{need}" not in text:
        return text
    need = clean_need(need)
    filled = f"it sounds like you {need}." if need else REFRAME_FALLBACK
    # Without a name before it, the phrase starts the sentence.
    at = text.index("{need}")
    if text[:at].rstrip().endswith((".", "!", "?")):
        filled = filled[0].upper() + filled[1:]
    return text.replace("{need}", filled)


# The question each person is asked as a call opens, when it leads.
_OPENING_QUESTIONS = {
    CATCH_UP: "what's been on your mind lately?",
    DECIDE: "what are you deciding, as you see it, and what matters most to you?",
    DISAGREEMENT: "what do you most want from this call?",
}


def opening_lines(
    first: str = "", second: str = "", kind: str = DISAGREEMENT, goal: str = ""
) -> dict:
    """What a facilitator who leads says to open, one short line each: the
    first person's question, the second's, then the hand-over. Without names
    (anonymous talks) it asks who will start. ``goal`` is not read out."""
    question = _OPENING_QUESTIONS.get(kind, _OPENING_QUESTIONS[DISAGREEMENT])
    close = "Thanks. Over to you both."
    if first and second:
        return {
            "first": f"{first}, {question}",
            "second": f"{second}, same question to you.",
            "close": close,
        }
    return {
        "first": f"Who'd like to start? {question[0].upper() + question[1:]}",
        "second": "Same question for the other one of you.",
        "close": close,
    }
