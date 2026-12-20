"""What core/keep_rules.py lets through, message by message."""

import json

import pytest

from core import chat_analysis, keep_rules


def _message(n, text, from_me=False):
    sent = f"2026-12-{n:02d}T10:00:00+00:00"
    return {"message_id": f"m{n}", "from_me": from_me, "sent_at": sent, "text": text}


@pytest.mark.parametrize(
    "text",
    [
        "Mum's not been well this week",
        "hope you feel better soon x",
        "Are you feeling any better?",
        "She's a bit under the weather",
        "got my appointment through for Tuesday",
        "He broke his arm at football",
        "waiting on the results from the hospital",
        "waiting for her results",
        "She's recovering at home",
        "threw up all night",
        "Labyrinthitis again",
        # Other languages, with and without accents.
        "Mi madre est\u00e1 enferma",
        "Tengo cita con el m\u00e9dico",
        "A minha m\u00e3e est\u00e1 doente",
        "Je suis malade",
        "Elle est \u00e0 l'h\u00f4pital",
        "Ich bin krank",
        "Gute Besserung!",
        "Sono malata",
        "Ik ben ziek vandaag",
    ],
)
def test_health_is_seen(text):
    assert keep_rules.about_health(text)


@pytest.mark.parametrize(
    "text",
    [
        "ill call you later",
        "Ill be there at 7",
        "Love you with all my heart",
        "You always have my back",
        "That made me feel better, thank you",
        "The silent treatment isn't fair",
        "Quero muito te ver",
        "On se voit demain ?",
        "Bis morgen!",
        "Ci vediamo domani",
    ],
)
def test_ordinary_words_are_not_health(text):
    assert not keep_rules.about_health(text)


def test_a_message_no_list_can_check_is_no_evidence():
    by_id = {
        "m1": _message(1, "\u0421\u043f\u0430\u0441\u0438\u0431\u043e, \u0442\u044b \u043b\u0443\u0447\u0448\u0430\u044f"),
        "m2": _message(2, "Thank you, you're the best \u2764\ufe0f"),
        "m3": _message(3, "Merci, t'es g\u00e9niale"),
    }
    assert keep_rules.sensitive({"text": "Thanks", "cites": ["m1"]}, by_id)
    assert not keep_rules.may_show({"text": "Likes thanks", "cites": ["m1"]}, by_id)
    assert not keep_rules.sensitive({"text": "Thanks", "cites": ["m2"]}, by_id)
    assert not keep_rules.sensitive({"text": "Thanks", "cites": ["m3"]}, by_id)


def test_the_rest_is_kept_out_in_other_languages_too():
    by_id = {
        "m1": _message(1, "No se lo digas a nadie, entre nosotros"),
        "m2": _message(2, "Ich habe Schulden"),
        "m3": _message(3, "Vamos \u00e0 igreja domingo"),
    }
    for cite in by_id:
        assert keep_rules.sensitive({"text": "x", "cites": [cite]}, by_id)


WINDOW = [
    _message(1, "Tom is graduating on friday!"),
    _message(2, "Amazing, I'll bring cake", from_me=True),
    _message(3, "He'll love that"),
]


@pytest.mark.parametrize(
    "text, added",
    [
        ("Ana said Tom is graduating on Friday.", False),
        ("Ana loved that you offered cake for Tom's day.", False),
        # Sent on a Thursday in December: the model may say so.
        ("On Thursday, the 3rd of December, Ana was pleased.", False),
        ("Ana said Marco is graduating.", True),
        ("Ana said Tom is graduating in Lisbon.", True),
        ("Ana said Tom is graduating on Monday.", True),
    ],
)
def test_a_name_the_messages_never_give_is_made_up(text, added):
    assert keep_rules.made_up_name(text, ["m3"], WINDOW, "Ana") is added


def test_points_and_the_insight_with_a_made_up_name_are_dropped():
    good = {"text": "Ana is proud of Tom.", "cites": ["m1"]}
    bad = {"text": "Ana is proud of her nephew Marco.", "cites": ["m1"]}
    result = {"keep_in_mind": [good, bad], "getting_on": [], "dates": [], "insight": bad}
    keep_rules.apply(result, WINDOW, "Ana")
    assert result["keep_in_mind"] == [good] and result["insight"] is None


# --- at risk -------------------------------------------------------------------


def test_the_read_is_asked_about_risk_even_with_drafts_off(monkeypatch):
    monkeypatch.setattr(chat_analysis, "drafts_enabled", lambda: False)
    prompt, _ = chat_analysis.build_prompt(WINDOW, "Ana", "")
    assert '"safety"' in prompt and '"heated"' in prompt and '"suggestions"' not in prompt


@pytest.mark.parametrize("said", [True, "true", "yes", 1])
def test_anything_but_a_no_counts_as_at_risk(said):
    assert chat_analysis.parse(json.dumps({"safety": said}), {})["safety"] is True
    assert chat_analysis.parse(json.dumps({"safety": False}), {})["safety"] is False


def test_it_takes_two_clear_reads_to_lift_at_risk():
    def clear():
        return chat_analysis.parse(json.dumps({"safety": False}), {})

    flagged = {"safety": True}
    first = clear()
    chat_analysis._stay_careful(first, flagged)
    assert first["safety"] is True and first["suggestions"] == []
    second = clear()
    chat_analysis._stay_careful(second, first)
    assert second["safety"] is False
    untouched = clear()
    chat_analysis._stay_careful(untouched, None)
    assert untouched["safety"] is False
