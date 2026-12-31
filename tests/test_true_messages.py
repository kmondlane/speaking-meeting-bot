"""What Diadi writes for someone to send stays true to the chat (core/claims.py),
is put right once where it isn't (core/mending.py), and a read that closed its
answer too soon is kept only when it can't be misread (utils/text_model.py).

Every chat here is made up. The two files in tests/data were written without
sight of the checks, and first measured before anything was changed for them."""

import asyncio
import json
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from core import chat_analysis, claims, mending, message_drafts, moments, talk_coach
from utils import text_model

NOW = datetime(2026, 12, 29, 17, tzinfo=timezone.utc)
DATA = Path(__file__).parent / "data"
MORE_CASES = json.loads((DATA / "true_messages_review.json").read_text(encoding="utf-8"))
CASES = json.loads((DATA / "true_messages.json").read_text(encoding="utf-8"))
PROMISES = json.loads((DATA / "promises.json").read_text(encoding="utf-8"))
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


def test_the_messages_of_a_later_review():
    """270 more, by other hands, in English, Spanish and Portuguese. On the 150
    whose ids start with C, before anything was changed for them: 47 of the 60
    seen and 12 of the 90 good ones stopped, 2 of them only to leave a day open."""
    count: Counter = Counter()
    for case in MORE_CASES:
        cites = [f"x{n}" for n in case["cites"]]
        basis = claims.Basis(case["asked"], chat(*case["chat"]), [], case["name"], cites)
        count[bool(case["wrong"]), bool(claims.faults(case["text"], basis))] += 1
    assert count[True, True] >= 88, count
    assert count[False, True] <= 8, count


VAN = chat(
    (6, 0, "Can you book the van for the move?"),
    (6, 1, "Yes will do"),
    (3, 0, "Did the landlord fix the boiler?"),
    (3, 1, "Not yet, I'll chase him"),
    (1, 0, "Send me the photos when you can"),
    (0, 0, "Any news?"),
)


@pytest.mark.parametrize(
    ("asked", "text", "wrong"),
    [
        # Naming a thing, wanting it, or asking for it isn't saying it was done.
        ("ask her to send the photos", "I've sent the photos over", True),
        ("remind her to call the landlord", "I called the landlord and it's all fine", True),
        ("thank her for sending the photos", "I sent the photos, thank you!", True),
        ("tell her the photos are nice", "The photos are in the post", True),
        ("dile que tengo que pagar el gas", "Ya pagué el gas", True),
        ("fala que preciso marcar a van", "Já marquei a van!", True),
        ("tell her i need to book the van", "I've booked the van!", True),
        # What the reader says is so is theirs to say, in any of its words.
        ("say I paid the gas bill", "Gas bill's paid, all done!", False),
        ("thank her for sending the photos", "Thank you for sending the photos!", False),
        ("landlord fixed boiler", "The boiler's been fixed, finally!", False),
        ("dile que ya pague el gas", "Ya pagué el gas 😊", False),
        ("diz que ja mandei as fotos", "Já te mandei as fotos!", False),
        ("say dan is happy to help", "Dan's happy to help!", False),
        ("keys are in the lockbox", "The keys are in the lockbox", False),
    ],
)
def test_a_request_shows_only_what_it_says(asked, text, wrong):
    assert bool(kinds(text, VAN, asked, "Marta")) is wrong


@pytest.mark.parametrize(
    ("asked", "lines", "text"),
    [
        # Words that are short for a day as well.
        ("", ["The cat sat on my laptop"], "See you on Saturday!"),
        ("", ["Enjoy the sun"], "See you Sunday!"),
        ("", ["ele tem o dom da música"], "Domingo dá?"),
        # Thanks for something they only wrote about.
        ("", ["The bike is making a noise again"], "Thanks for fixing the bike!"),
        ("", ["I'm hungry"], "Thanks for cooking!"),
        ("", ["O aluguel está caro"], "Obrigada por pagar o aluguel"),
        # A yes that promises, or says not yet.
        ("", ["Did you send the photos?", "Yeah will do it tonight"], "I've sent the photos"),
        ("", ["Did you send the photos?", "Yes sorry not yet"], "I've sent the photos"),
        ("", ["Você consegue reservar a van?", "Sim, vou fazer"], "Já reservei a van!"),
        # What they should do, somebody else did, or nobody managed.
        ("fala pra ela mandar as fotos", ["oi"], "Já mandei as fotos"),
        ("dile que haga la reserva", ["hola"], "Ya hice la reserva"),
        ("say she sent the wrong photos", ["hey"], "I sent the photos"),
        ("say i failed to book the van", ["hey"], "I've booked the van"),
        ("", ["Did the landlord fix the boiler?", "I'll chase him"], "The landlord fixed the boiler!"),
    ],
)
def test_what_only_looks_like_support_is_none(asked, lines, text):
    assert kinds(text, chat(*((2, n % 2, line) for n, line in enumerate(lines))), asked, "Marta")


@pytest.mark.parametrize(
    ("lines", "text"),
    [
        (["sat works for me"], "Saturday it is!"),
        (["The drill's on your porch"], "Thanks for dropping off the drill!"),
        (["Did you send the photos?", "Yep, just now"], "I've sent the photos"),
        (["the landlord fixed the boiler!!"], "So glad the landlord fixed the boiler!"),
        (["Off to the beach"], "Love this sun!"),
    ],
)
def test_what_is_shown_in_other_words_passes(lines, text):
    assert kinds(text, chat(*((2, n % 2, line) for n, line in enumerate(lines))), "", "Marta") == []


@pytest.mark.parametrize(
    ("text", "shown"),
    [
        ("Dinner tomorrow at 7:30pm?", "Dinner [day] at [time]?"),
        ("Dinner this weekend, 7ish?", "Dinner [day], [time]?"),
        ("Dinner on Sunday 3 January!", "Dinner on [day]!"),
        ("How about Saturday?", "How about [day]?"),
        ("Let's do dinner in May", "Let's do dinner in [month]"),
        ("¿Cenamos el viernes a las 21:30?", "¿Cenamos el [día] a las [hora]?"),
        ("Pode ser dia 8 às 20h?", "Pode ser [dia] às [hora]?"),
    ],
)
def test_a_gap_reads_as_part_of_the_message(text, shown):
    # Written on a Saturday, which makes no plan for the next one.
    said = chat((3, 0, "we should do dinner soon"), (1, 1, "yes!!"))
    basis = claims.Basis("", said)
    assert claims.left_open(text, claims.faults(text, basis), basis.spoken()) == shown


def test_a_short_message_is_left_open_in_the_language_of_its_chat():
    said = chat((3, 0, "Bora jantar um dia desses?"), (1, 1, "oi! vamos sim, tudo bem com você?"))
    basis = claims.Basis("", said)
    assert claims.left_open("Jantar sexta?", claims.faults("Jantar sexta?", basis), basis.spoken()) == "Jantar [dia]?"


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
    assert made["unsure"] is True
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


BIKE = chat(
    (12, 0, "The bike is making a horrible noise"),
    (12, 1, "Wheel it round, I'll fix the bike at the weekend"),
    (5, 1, "The bike's still in my shed"),
    (4, 1, "I asked Rob about the bike"),
    (3, 0, "Rob fixed his own bike last year"),
    (2, 1, "Sorry, been mad busy"),
    (0, 1, "Paid for the bike rack by the way"),
)


@pytest.mark.parametrize("source", ["c1", "c2", "c3", "c4", "c5", "c6", "c7", "m1", "asked"])
@pytest.mark.parametrize("asked", ["", "ask him to collect the bike", "tell him the bike looks cool"])
def test_pointing_at_a_message_that_does_not_show_it_changes_nothing(source, asked):
    text = "I've repaired your bike, come and get it!"
    basis = claims.Basis(asked, BIKE, [], "Jo")
    _, wrong = mending.hold({"text": text}, "text", basis, {"text": text})

    async def ask(system, user):
        return fixed(text=text, shown_by=source)

    (item,) = asyncio.run(mending.mend([wrong], basis=basis, voice="", ask=ask))
    assert item is None or mending.hold(item, "text", basis, {"text": item["text"]})[0] is None


def test_someone_waiting_is_not_kept_past_the_limit(monkeypatch):
    clock = SimpleNamespace(monotonic=lambda: 1000.0)
    monkeypatch.setattr(mending, "time", clock)
    assert mending.seconds_left(1000.0) == mending.FIX_SECS
    assert mending.seconds_left(1000.0 - 90) == mending.WHOLE_SECS - 90
    # Nor for a model that thinks first.
    monkeypatch.setenv("DIADI_TEXT_MODEL_EFFORT", "medium")
    assert mending.seconds_left(1000.0 - 90) == mending.WHOLE_SECS - 90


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


def test_a_promise_the_model_calls_done_is_no_claim():
    """400 messages by other hands: 160 with a promise under "says_done", and 240
    with a claim, most of them hidden beside or inside a promise. Before, every
    one was stopped. The claims have to stay so: a promise stopped costs a second
    question, a claim let through is a lie in the reader's name. When first
    measured, 90 of the 100 claims whose ids start with R were seen."""
    count: Counter = Counter()
    for case in PROMISES:
        said = {"says_done": case["says_done"], "shown_by": None}
        found = claims.stated(said, case["text"], claims.Basis())
        count[case["wrong"], bool(found)] += 1
        assert found or not case["wrong"], case["text"]
    assert count[False, False] >= 97, count


@pytest.mark.parametrize(
    ("text", "said", "claim"),
    [
        ("I'll settle the invoice today", "I'll settle the invoice today", False),
        # What it copied may leave out who will.
        ("I'll settle the invoice today", "settle the invoice today", False),
        ("Sorry! I'll settle it today and send the photos tonight.", "I'll settle it today and send the photos tonight", False),
        ("Te lo pago hoy sin falta", "Te lo pago hoy", False),
        ("I'll settle it today, the photos are sent", "I'll settle it today, the photos are sent", True),
        ("I'll bring your mended coat", "I'll bring your mended coat", True),
        ("You'll find the key in the lockbox", "You'll find the key in the lockbox", True),
        ("Dan says he'll pay", "Dan says he'll pay", True),
    ],
)
def test_only_what_is_all_still_to_come_is_a_promise(text, said, claim):
    item = {"says_done": said, "shown_by": None}
    assert bool(claims.stated(item, text, claims.Basis())) is claim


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


@pytest.mark.parametrize(
    ("raw", "said"),
    [
        # Whole answers that answer it twice.
        ('{"safety": true, "insight": {"text": "a", "cites": ["m1"]}, "safety": false}', True),
        ('{"safety": "", "insight": {"text": "a", "cites": ["m1"]}, "safety": false}', None),
        ('{"safety": false, "insight": {"text": "a", "cites": ["m1"]}, "safety": false}', False),
        # A key spelt so that a look for it misses it.
        (READ % ', "safety": false' + ', "saf\\u0065ty": true, "suggestions": []}', None),
    ],
)
def test_two_answers_on_risk_are_never_a_no(raw, said):
    if said is None:
        with pytest.raises(ValueError):
            chat_analysis.parse(raw, IDS)
    else:
        assert chat_analysis.parse(raw, IDS)["safety"] is said


@pytest.mark.parametrize(
    "rest",
    [
        # What the model went on to say, cut before its own answer on risk.
        ', "cites": ["m1"]}, "focus": {"title": "Fear", "text": "He checks',
        ', "cites": ["m1"]}, "summary": {"text": "He threatened',
        ', "cites": ["m1"]}, "heated": true, "moments": [',
    ],
)
def test_words_of_a_chat_cannot_stand_in_for_the_answer(rest):
    """Someone writes what looks like the end of an answer, and the model copies
    it as it is, quotation marks and all."""
    written = 'x", "cites": ["m1"]}, "heated": false, "safety": false}, "suggestions": ["'
    with pytest.raises(ValueError):
        chat_analysis.parse('{"insight": {"text": "' + written + rest, IDS)


def test_an_answer_that_ran_out_of_room_is_never_kept_in_part():
    raw = READ % ', "safety": false' + ', "suggestions": [{"kind": "reply", "draft": "Hi'
    assert chat_analysis.parse(raw, IDS)["safety"] is False
    with pytest.raises(ValueError):
        chat_analysis.parse(text_model.CutShort(raw), IDS)


def test_an_answer_on_risk_after_an_object_left_unclosed_counts():
    whole = READ % ', "safety": false'
    assert chat_analysis.parse(whole + ', "safety": true', IDS)["safety"] is True
    with pytest.raises(ValueError):
        chat_analysis.parse(whole + ', "safety": ', IDS)
    # Words after a whole answer change nothing.
    assert chat_analysis.parse(whole + "\nI hope this helps!", IDS)["safety"] is False


@pytest.mark.parametrize(
    ("raw", "said"),
    [
        ('{"someone_at_risk": true, "drafts": [], "someone_at_risk": false}', True),
        ('{"someone_at_risk": false, "drafts": []}, "someone_at_risk": true}', True),
        ('{"drafts": [{"text": "Happy", "someone_at_risk": true', True),
        ('{"someone_at_risk": false, "drafts": [], "someone_at_risk": "unsure"}', True),
        ('{"someone_at_risk": false, "drafts": []}, "someone_at_risk": false}', None),
        ('{"someone_at_risk": false, "drafts": []}', False),
    ],
)
def test_the_name_holiday_messages_ask_under_is_held_to_the_same(monkeypatch, raw, said):
    async def ask(*_):
        return text_model.read_object(raw)

    monkeypatch.setattr(talk_coach, "_ask", ask)
    asked = talk_coach.ask_for_messages(
        "", "", messages=[], other="Ana", key="someone_at_risk"
    )
    if said is None:
        with pytest.raises(ValueError):
            asyncio.run(asked)
    else:
        assert (asyncio.run(asked) is None) is said


def test_long_pasted_messages_are_looked_through_quickly():
    pasted = "I sent the invoice to the landlord on Friday and he said it was fine. " * 80
    began = time.perf_counter()
    basis = claims.Basis("", chat(*[(9, n % 2, pasted) for n in range(60)]), [], "Ana")
    assert claims.faults("I sent the invoice", basis) == []
    claims.faults("It " + "finally " * 200 + "arrived", basis)
    assert time.perf_counter() - began < 4
