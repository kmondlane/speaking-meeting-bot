"""Which spoken lines count as a request to the facilitator, and which don't."""

import pytest

from core import voice_commands as vc
from core.voice_commands import CommandMatcher

# What is active with each card up, as core/stage.py sends it.
NOTE = {vc.GOT_IT, vc.SKIP, *vc.ALWAYS}
TENSION = {vc.OKAY, *vc.ALWAYS}
DRIFT = {vc.REFOCUS, vc.SKIP, *vc.ALWAYS}
START = {vc.START, vc.SKIP, *vc.ALWAYS}
SILENCE = {vc.CONTINUE, vc.SKIP, *vc.ALWAYS}
PAUSED = {vc.READY, vc.END}
ENDING = {vc.END_YES, vc.END_NO, vc.BREAK, vc.QUIET}
NOTHING = set(vc.ALWAYS)


def heard(text, active, **kwargs):
    return CommandMatcher(["neutral mediator", "hey facilitator"]).match(text, active, **kwargs)


@pytest.mark.parametrize(
    "text, active, command",
    [
        ("Diadi, take a break.", NOTHING, vc.BREAK),
        ("Hey Diadi, can we take a break please?", NOTHING, vc.BREAK),
        ("Diadi, let's take a breath.", TENSION, vc.BREAK),
        ("Dyadi, I need a break", NOTHING, vc.BREAK),
        ("Diadi, I think we need a short break.", NOTHING, vc.BREAK),
        ("This is too much. Diadi, let’s pause.", NOTHING, vc.BREAK),
        ("Let's take a five minute break, Diadi.", NOTHING, vc.BREAK),
        ("Okay Diadi. Take a break.", NOTHING, vc.BREAK),
        ("Neutral Mediator, take a break", NOTHING, vc.BREAK),
        ("Diadi, we're okay.", TENSION, vc.OKAY),
        ("Diadi, no, we're fine, thanks.", TENSION, vc.OKAY),
        ("We are both good, Diadi", TENSION, vc.OKAY),
        ("Diadi, got it.", NOTE, vc.GOT_IT),
        ("Got it, Diadi.", NOTE, vc.GOT_IT),
        ("Diadi, okay.", NOTE, vc.GOT_IT),
        ("Thank you, Diadi!", NOTE, vc.GOT_IT),
        ("Diadi, I understand.", NOTE, vc.GOT_IT),
        ("Diadi, skip this one.", NOTE, vc.SKIP),
        ("Diadi, not now.", DRIFT, vc.SKIP),
        ("Diadi, refocus.", DRIFT, vc.REFOCUS),
        ("Diadi, bring us back to the goal", DRIFT, vc.REFOCUS),
        ("Diadi, can you get us back on track?", DRIFT, vc.REFOCUS),
        ("Diadi, I'll start.", START, vc.START),
        ("Diadi, let me go first", START, vc.START),
        ("Diadi, continue.", SILENCE, vc.CONTINUE),
        ("Diadi, we're just thinking", SILENCE, vc.CONTINUE),
        ("Diadi, I'm ready.", PAUSED, vc.READY),
        ("Diadi, we're ready to continue.", PAUSED, vc.READY),
        ("We're back, Diadi.", PAUSED, vc.READY),
        ("Diadi, resume the call", PAUSED, vc.READY),
        ("Diadi, stop facilitating.", NOTHING, vc.QUIET),
        ("Diadi, please be quiet.", NOTHING, vc.QUIET),
        ("Diadi, stop.", NOTHING, vc.QUIET),
        ("Diadi, end the call.", NOTHING, vc.END),
        ("Diadi, can you end this call now please", PAUSED, vc.END),
        ("Diadi, yes, end it.", ENDING, vc.END_YES),
        ("Diadi, yes.", ENDING, vc.END_YES),
        ("Diadi, end the call.", ENDING, vc.END_YES),
        ("Diadi, no, keep going.", ENDING, vc.END_NO),
        ("Diadi, don't end it", ENDING, vc.END_NO),
    ],
)
def test_natural_ways_of_asking(text, active, command):
    assert heard(text, active) == command


@pytest.mark.parametrize(
    "text",
    [
        # No name.
        "Let's take a break.",
        "I need a break from all this.",
        "Okay, got it.",
        "We're ready.",
        "End the call.",
        "Yes, end it.",
        # Talking about the facilitator, or repeating what was said.
        "She said Diadi, take a break.",
        "You can just say Diadi, take a break.",
        "Did you tell Diadi to take a break?",
        "Diadi takes a break when you ask.",
        "I think Diadi should end the call.",
        "Last time Diadi ended the call.",
        "Diadi said take a break",
        # Asked against, or not a request.
        "Diadi, don't take a break.",
        "Diadi, we don't want to end the call.",
        "Diadi, we're not ready.",
        "Diadi, we're not okay.",
        "Diadi, should we take a break?",
        # A request that goes on to mean something else.
        "Diadi, take a break from blaming me and help.",
        "Diadi, end the call with a summary of what we agreed.",
        "Diadi, I got it wrong last week.",
        "Diadi, stop them from interrupting me.",
        "Diadi, I'll start by saying I'm sorry.",
        "Diadi, okay, but what do you think?",
        "Diadi, what do you think?",
        "Diadi",
        "",
    ],
)
def test_ordinary_talk_does_nothing(text):
    everything = set(vc._PATTERNS)
    assert heard(text, everything) is None


def test_only_what_is_on_offer_counts():
    assert heard("Diadi, got it.", NOTHING) is None
    assert heard("Diadi, we're ready.", NOTHING) is None
    assert heard("Diadi, yes.", NOTHING) is None
    # Nothing can start a second break during one.
    assert heard("Diadi, take a break.", PAUSED) is None


def test_the_name_can_come_in_a_line_of_its_own():
    matcher = CommandMatcher()
    assert matcher.match("Diadi.", NOTHING, now=10) is None
    assert matcher.match("Take a break.", NOTHING, now=12) == vc.BREAK
    # Used up, too late, or said by the other person.
    assert matcher.match("Take a break.", NOTHING, now=13) is None
    matcher.match("Diadi.", NOTHING, now=20)
    assert matcher.match("Take a break.", NOTHING, now=30) is None
    matcher.match("Diadi.", NOTHING, now=40, speaker="Ana")
    assert matcher.match("Take a break.", NOTHING, now=41, speaker="Ben") is None


def test_every_card_phrase_is_understood():
    """What a card tells people to say must work while that card is up."""
    from core import stage

    for card in stage.all_cards():
        for phrase in card.say:
            assert heard(phrase, card.active()), (card.kind, phrase)
