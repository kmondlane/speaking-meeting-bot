"""What Diadi shows speaks to the person it is for, never of "the reader"."""

import pytest

from core import chat_analysis, goal_proposals, talk_coach, to_you


@pytest.mark.parametrize("written, shown", [
    ("The reader promised to let Ana know about the keys.", "You promised to let Ana know about the keys."),
    ("Ana asked the reader several questions.", "Ana asked you several questions."),
    ("The reader's part was small, and the reader has said sorry.", "Your part was small, and you have said sorry."),
    ("The reader said they'd call Ana on Monday.", "You said you'd call Ana on Monday."),
    ("The reader still hasn't answered Ana.", "You still haven't answered Ana."),
    ("The reader\u2019s not sure yet.", "You\u2019re not sure yet."),
    ("Ana thanked the reader, and the reader says it was nothing.", "Ana thanked you, and you say it was nothing."),
    ("Ana waits until the reader replies.", "Ana waits until you reply."),
    ("Reader offered to bring the cake.", "You offered to bring the cake."),
    ("What the reader wants from Ana", "What you want from Ana"),
    ("Things go well when the reader is on time.", "Things go well when you are on time."),
    ("Ana thinks the reader is right.", "Ana thinks you are right."),
    ("Neither Ana nor the reader wants to argue.", "Neither Ana nor you want to argue."),
    ("The reader wrote \"see you at the reader's\" and Ana thanked the reader.", "You wrote \"see you at the reader's\" and Ana thanked you."),
    # Nothing to do with it.
    ("Ana lent you the reader for the train.", "Ana lent you the reader for the train."),
    ("Ana wrote \u201cthe reader is broken\u201d.", "Ana wrote \u201cthe reader is broken\u201d."),
    ("Reader's Digest came up twice.", "Reader's Digest came up twice."),
    ("The card reader is on Ana's desk.", "The card reader is on Ana's desk."),
    ("You promised Ana the keys.", "You promised Ana the keys."),
])
def test_it_is_said_to_them(written, shown):
    assert to_you.said(written) == shown and to_you.said(shown) == shown


def test_a_whole_read_is_said_to_them_and_what_anyone_wrote_is_left(monkeypatch):
    read = {
        "insight": {"text": "The reader and Ana plan things together.", "cites": ["the reader"]},
        "suggestions": [
            {"id": "a", "reason": "The reader promised to call.", "draft": "I'll call you tonight", "goal": None, "cites": []},
            {"id": "b", "reason": "Ana asked.", "draft": "The reader will call you tonight", "cites": []},
        ],
        "heated": False,
    }
    shown = to_you.whole(read)
    assert shown["insight"] == {"text": "You and Ana plan things together.", "cites": ["the reader"]}
    # A message that speaks of "the reader" is none to send.
    assert [(s["id"], s["reason"]) for s in shown["suggestions"]] == [("a", "You promised to call.")]
    assert shown["heated"] is False and to_you.whole(shown) == shown


def test_a_new_read_and_what_the_coach_says_go_through_it():
    ids = {"m1": "a1"}
    read = chat_analysis.parse(
        '{"insight": {"text": "The reader promised to call Ana.", "cites": ["m1"]}, "safety": false}', ids
    )
    assert read["insight"]["text"] == "You promised to call Ana."
    assert talk_coach._plain({"text": "The reader asks a lot"}, {"text": 80}) == {"text": "You ask a lot"}
    # Words to send or to say are theirs.
    kept = {"text": "I left the reader on your desk"}
    assert talk_coach._plain(kept, {"text": 80}, ("text",)) == kept


def test_a_goal_of_their_own_words_is_left_as_it_is():
    def goal(proposal_id, created_at):
        row = {"proposal_id": proposal_id, "created_at": created_at, "goal": "Fix the reader with Ana"}
        return goal_proposals._said(row)["goal"]

    assert goal("chat_1", "2026-12-20T09:00:00+00:00") == "Fix you with Ana"
    assert goal(f"{goal_proposals.OWN}1", "2026-12-20T09:00:00+00:00") == "Fix the reader with Ana"
    # One Diadi proposed and they changed: nothing newer has the word from Diadi.
    assert goal("chat_1", "2027-02-01T09:00:00+00:00") == "Fix the reader with Ana"
