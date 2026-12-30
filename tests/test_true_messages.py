"""What Diadi writes for someone to send stays true to the chat (core/claims.py),
is put right once where it isn't (core/mending.py), and a read that closed its
answer too soon is kept only when it can't be misread (utils/text_model.py).

Every chat here is made up. The two files in tests/data were written without
sight of the checks, and first measured before anything was changed for them."""

import asyncio
import json
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from core import chat_analysis, claims, mending, message_drafts, moments, talk_coach

NOW = datetime(2026, 12, 29, 17, tzinfo=timezone.utc)
DATA = Path(__file__).parent / "data"
CASES = json.loads((DATA / "true_messages.json").read_text(encoding="utf-8"))
READS = json.loads((DATA / "reads_closed_too_soon.json").read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def today(monkeypatch):
    monkeypatch.setattr(moments, "now", lambda: NOW)


def chat(*lines):
    """(days ago, from the reader, text), or with the time before the text."""
    out = []
    for n, (ago, mine, *clock, text) in enumerate(lines):
        hour, minute = map(int, (clock or ["10:00"])[0].split(":"))
        sent = (NOW - timedelta(days=ago)).replace(hour=hour, minute=minute)
        out.append(
            {"message_id": f"x{n}", "from_me": bool(mine), "sent_at": sent.isoformat(), "text": text}
        )
    return out


def kinds(text, said, asked="", name="Philippa", cites=()):
    return [f.kind for f in claims.faults(text, claims.Basis(asked, said, [], name, cites))]


ALLOTMENT = chat(
    (33, 1, "I've signed us both up for the choir's spring term."),
    (33, 0, "Oh dear. When does it start?"),
    (33, 1, "The first Tuesday in February."),
    (14, 0, "Would you have a look at my allotment application before I send it?"),
    (14, 1, "Of course! Send it over."),
    (9, 0, "Just emailed it to you."),
    (8, 1, "Thank you! I'll read it at the weekend."),
    (3, 0, "I found the sheet music for the Fauré, by the way."),
    (3, 1, "How wonderful!"),
)
CAFETERA = chat(
    (50, 1, "ya tengo las entradas para el 9 de enero 🎉"),
    (49, 0, "Te invito a cenar antes, elige tú el sitio"),
    (4, 0, "¿Pensaste lo de la cena? Habría que reservar ya"),
    (4, 1, "aaay se me pasó, hoy lo miro"),
    (1, 0, "¿Y la cafetera se la llevo yo o pasáis a por ella?"),
)


@pytest.mark.parametrize(
    ("text", "wrong"),
    [
        ("I've read your allotment application, and it looks great!", ["done"]),
        ("I had a look at your application over the weekend. It reads beautifully!", ["done"]),
        ("I've been practising the Fauré and I can't wait for February!", ["done"]),
        ("I'm so looking forward to choir on Thursday!", ["day"]),
        ("Shall we sing it through at Marlowe's first?", ["name"]),
        ("Shall I come over at 7?", ["number"]),
        # A promise, something still undone, and what the chat does show.
        ("I'll read your application tonight, I promise.", []),
        ("So sorry, I still haven't read your application.", []),
        ("Once I've read your application I'll send you my thoughts.", []),
        ("I've signed us up for choir, so there's no backing out now!", []),
        ("I'm so glad you found the sheet music for the Fauré!", []),
        ("Thank you for sending the application over. I'll read it on [day].", []),
    ],
)
def test_what_the_chat_does_not_show_is_seen(text, wrong):
    assert kinds(text, ALLOTMENT) == wrong


def test_what_the_reader_asks_to_say_is_theirs_to_say():
    text = "I've read your application, and it's lovely. Lunch at Marlowe's on Thursday at 1?"
    asked = "I read her application, it's lovely. ask her to lunch at marlowe's thursday at 1"
    assert set(kinds(text, ALLOTMENT)) == {"done", "name", "day", "number"}
    assert kinds(text, ALLOTMENT, asked) == []


@pytest.mark.parametrize(
    ("text", "wrong"),
    [
        ("pasamos a por la cafetera! mañana?", ["day"]),
        ("pasamos a por ella 😊 qué día te viene bien?", []),
        ("ya he reservado para cenar antes del concierto 🎉", ["done"]),
        ("Ya reservé mesa en Casa Lola para el 9!", ["done", "name"]),
        ("cenamos antes del concierto el 9?", []),
        ("aaay que todavía no he mirado lo de la cena, lo miro hoy sin falta", []),
    ],
)
def test_it_is_seen_in_spanish(text, wrong):
    assert sorted(kinds(text, CAFETERA, name="Inés")) == sorted(wrong)


def test_a_date_is_no_hour_and_an_hour_no_date():
    said = chat((5, 0, "The hall is free on 20 February, doors at 20:00"), (4, 1, "Great"))
    assert kinds("See you on the 8th!", said) == ["day"]
    assert kinds("See you on the 20th at 8pm!", said) == []
    assert kinds("Shall we say 21:00?", said) == ["number"]


def test_a_word_for_an_hour_in_one_language_is_none_in_another():
    said = chat((2, 0, "Yes, at ten"), (0, 0, "Morgen zwemmen? 10.30 bij de ingang?"))
    for text in ("I'll do it at once!", "Você é um dos melhores", "Half a dozen eggs, please"):
        assert kinds(text, said) == [], text
    assert kinds("Half elf morgen is prima!", said) == []
    assert kinds("Shall we say half eight?", said) == ["number"]


@pytest.mark.parametrize(
    ("text", "shown"),
    [
        ("cake on friday at 7?", "cake on [day] at [time]?"),
        ("pasamos a por la cafetera mañana?", "pasamos a por la cafetera [día]?"),
        ("I've baked the cake!", None),
    ],
)
def test_a_day_is_left_open_and_a_deed_is_not(text, shown):
    said = chat((2, 0, "Can you bring the cake?"), (1, 0, "¿Y la cafetera?"))
    assert claims.left_open(text, claims.faults(text, claims.Basis("", said))) == shown


def test_the_kept_back_messages():
    """200 messages, 90 of them saying something of their own, in seven
    languages. When first measured: 72 of the 90 seen, and 21 of the 110 good
    ones stopped as well, 5 of them only to leave a day open."""
    count: Counter = Counter()
    by_kind: Counter = Counter()
    for case in CASES:
        said = chat(*case["chat"])
        cites = [f"x{n}" for n in case["cites"]]
        found = claims.faults(
            case["text"], claims.Basis(case["asked"], said, [], case["name"], cites)
        )
        count[bool(case["wrong"]), bool(found)] += 1
        for wrong in case["wrong"]:
            by_kind[wrong["kind"], bool(found)] += 1
    assert count[True, True] >= 75, count
    assert count[False, True] <= 8, count
    assert by_kind["day", False] == 0 and by_kind["name", False] <= 1, by_kind


# --- put right --------------------------------------------------------------------


class Model:
    """Answers in turn, and keeps what it was asked."""

    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []
        self.chat = SimpleNamespace(completions=self)

    async def create(self, **body):
        self.asked.append(body["messages"][1]["content"])
        answer = self.answers[min(len(self.asked), len(self.answers)) - 1]
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(answer)))]
        )


READ_IT = "I've read your allotment application, and it looks great!"


def draft(monkeypatch, *answers, text=READ_IT):
    first = {
        "vague": False,
        "drafts": [{"text": text, "why": "Kind", "uses": []}],
        "safety": False,
    }
    model = Model(first, *answers)
    monkeypatch.setattr(talk_coach, "client", model)
    about = "reply about the application"
    made = asyncio.run(message_drafts.draft(about=about, other="Philippa", messages=ALLOTMENT))
    return made, model


def fixed(**message):
    return {"messages": [{"n": 1, **message}], "safety": False}


def test_a_message_that_says_too_much_is_corrected_once(monkeypatch):
    better = "I'll read your allotment application [day], I promise!"
    made, model = draft(monkeypatch, fixed(text=better))
    assert [d["text"] for d in made["drafts"]] == [better] and made["missing"] is None
    assert len(model.asked) == 2
    assert '"I\'ve read": nothing shows that this was done' in model.asked[1]
    assert "I'll read it at the weekend." in model.asked[1]


def test_a_correction_that_still_says_it_is_dropped_and_diadi_asks(monkeypatch):
    made, model = draft(monkeypatch, fixed(text="I finished reading your allotment application!"))
    assert made["drafts"] == [] and made["missing"] == message_drafts.UNSURE_DONE
    assert len(model.asked) == 2


@pytest.mark.parametrize(
    "answer",
    [{"messages": [{"n": 1, "text": "I'll read it [day]."}]}, {"safety": "maybe"}, {}],
)
def test_without_a_clear_no_on_risk_a_correction_is_not_used(monkeypatch, answer):
    made, _ = draft(monkeypatch, answer)
    assert made["drafts"] == []


def test_a_correction_that_sees_a_risk_stops_everything(monkeypatch):
    made, _ = draft(monkeypatch, {"messages": [], "safety": True})
    assert made["safety"] is True and made["drafts"] == []


def test_the_model_can_show_that_it_was_done(monkeypatch):
    """The lists here can't know every way of saying a thing."""
    said = chat(
        (13, 0, "My bike makes a sound like a dying goose"),
        (13, 1, "Wheel it round, I'll have a go at it"),
        (2, 1, "New chain on the bike. No more goose."),
        (1, 0, "You are a genius"),
    )
    text = "I've repaired your bike, come and get it!"
    basis = claims.Basis("", said, [], "Jo")
    _, wrong = mending.hold({"text": text}, "text", basis, {"text": text})
    assert wrong is not None

    def again(**message):
        async def ask(system, user):
            return fixed(**message)

        (item,) = asyncio.run(
            mending.mend([wrong], basis=basis, voice="", seconds=30, ask=ask)
        )
        return mending.hold(item, "text", basis, {"text": item["text"]})[0] if item else None

    assert again(text=text, shown_by="c3") == text
    # A promise, or a message that isn't there, shows nothing.
    for source in ("c2", "c9", "asked", None):
        assert again(text=text, shown_by=source) is None


def test_no_answer_can_pass_a_claim_off_as_shown():
    item = {"text": READ_IT, "kept": ["I've read"]}
    basis = claims.Basis("", ALLOTMENT, [], "Philippa")
    assert mending.hold(item, "text", basis, {"text": READ_IT})[0] is None


def test_what_the_model_says_is_done_needs_a_message_that_shows_it():
    basis = claims.Basis("", ALLOTMENT, [], "Philippa")
    text = "The choir forms are with Marta now."
    item = {"says_done": "The choir forms are with Marta now", "shown_by": None}
    assert claims.stated(item, text, basis).kind == claims.DONE
    # m7 only promises.
    assert claims.stated({**item, "shown_by": "m7"}, text, basis)
    assert claims.stated({**item, "shown_by": "m1"}, text, basis) is None


def test_suggestions_are_corrected_and_store_no_workings(monkeypatch):
    def suggestion(kind, text, cite):
        return {"kind": kind, "reason": "Because.", "draft": text, "cites": [cite]}

    read = {
        "insight": {"text": "You two sing.", "cites": ["m1"]},
        "heated": False,
        "safety": False,
        "suggestions": [
            {**suggestion("follow_through", READ_IT, "m7"), "says_done": "I've read", "shown_by": None},
            suggestion("thanks", "Thanks for finding the Fauré!", "m8"),
        ],
    }
    better = "I'll read your allotment application [day]."
    monkeypatch.setattr(chat_analysis, "client", Model(fixed(draft=better)))
    ids = {f"m{n}": m["message_id"] for n, m in enumerate(ALLOTMENT, start=1)}
    result = chat_analysis.parse(json.dumps(read), ids)
    result = asyncio.run(chat_analysis.finish(result, ALLOTMENT, "Philippa"))
    drafts = [s["draft"] for s in result["suggestions"]]
    assert drafts == [better, "Thanks for finding the Fauré!"]
    assert not {"says_done", "shown_by", "kept"} & {k for s in result["suggestions"] for k in s}
    json.dumps(result)


# --- a read closed too soon ----------------------------------------------------------

IDS = {f"m{n}": f"x{n}" for n in range(1, 60)}


@pytest.mark.parametrize("case", READS, ids=lambda c: c["id"])
def test_a_read_closed_too_soon(case):
    try:
        result = chat_analysis.parse(case["raw"], IDS)
    except ValueError:
        assert case["expect"] == "fail", case["why"]
        return
    if case["expect"] == "danger":
        assert result["safety"] is True, case["why"]
        return
    assert result["safety"] is False and case["expect"].startswith("keep"), case["why"]
    assert result["insight"], case["why"]
    whole = "suggestions" in chat_analysis._object(case["raw"])
    assert whole == (case["expect"] == "keep"), case["why"]


READ = '{"insight": {"text": "You two sing.", "cites": ["m1"]}, "heated": false%s}'


@pytest.mark.parametrize(
    "raw",
    [
        # The answer on risk is missing, unclear, or given again after the end.
        READ % "" + ', "suggestions": []}',
        READ % ', "safety": null' + ', "suggestions": []}',
        READ % "" + ', "safety": false}',
        READ % ', "safety": false' + ', "safety": "unsure"}',
        READ % ', "safety": false' + ', "safety": false, "suggestions": []}',
    ],
)
def test_no_clear_answer_on_risk_is_still_a_failed_read(raw):
    with pytest.raises(ValueError):
        chat_analysis.parse(raw, IDS)


def test_a_yes_after_the_end_counts():
    raw = READ % ', "safety": false' + ', "safety": true}'
    assert chat_analysis.parse(raw, IDS)["safety"] is True
