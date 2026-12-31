"""Diadi's one health model (core/health.py, docs/diadi-health-model.md)."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone

from core import health, keep_rules
from core.health import Evidence, Moment, Plan
from core.relationship_health import (
    HealthReason,
    HealthResult,
    HealthStatus,
    HealthTrend,
)

NOW = datetime(2026, 12, 19, 12, tzinfo=timezone.utc)


def _chat(days=60, every=2, until=1, mine_every=2):
    """A message from each of them on every `every`th day, ending `until`
    days ago. Each day one of them starts and the other answers."""
    times = []
    for n, back in enumerate(range(until + days, until - 1, -every)):
        day = NOW - timedelta(days=back)
        first = n % mine_every == 0
        times += [(day, first), (day + timedelta(minutes=20), not first)]
    return times


def _warm(back, you=True, them=True):
    return Moment(at=NOW - timedelta(days=back), cites=["w"], from_you=you, from_them=them)


def _tense(back, settled=False):
    return Moment(at=NOW - timedelta(days=back), cites=["t"], from_them=True, settled=settled)


def _plan(back, outcome):
    return Plan(made_at=NOW - timedelta(days=back), cites=["p"], outcome=outcome)


def _good(**changes):
    fields = dict(
        name="Ana",
        times=_chat(),
        current=True,
        read=True,
        warm=[_warm(5)],
        plans=[_plan(10, "kept")],
    )
    return Evidence(**{**fields, **changes})


def _status(evidence):
    return health.assess(evidence, NOW).status


def test_flourishing_is_warm_two_way_regular_with_plans_kept():
    found = health.assess(_good(), NOW)
    assert found.status == HealthStatus.FLOURISHING
    assert found.reason == "Warm both ways, in touch every few days, and the plan you made happened."
    assert found.signs == {
        "rhythm": "regular",
        "two_way": "two-way",
        "tone": "warm",
        "plans": "kept",
        "unresolved": "nothing open",
    }
    assert found.basis == "chat" and found.drifting is None


def test_each_thing_missing_leaves_it_steady():
    """Flourishing needs all four. Without any one it is steady, not a concern."""
    assert _status(_good(warm=[])) == HealthStatus.STEADY
    assert _status(_good(warm=[_warm(5, them=False)])) == HealthStatus.STEADY
    assert _status(_good(plans=[])) == HealthStatus.STEADY
    assert _status(_good(plans=[_plan(10, "kept"), _plan(4, "dropped")])) == HealthStatus.STEADY
    assert _status(_good(plans=[_plan(10, "unknown")])) == HealthStatus.STEADY
    assert _status(_good(open=[NOW - timedelta(days=3)])) == HealthStatus.STEADY
    # Warmth from long before "lately" doesn't count.
    assert _status(_good(times=_chat(days=200), warm=[_warm(150)])) == HealthStatus.STEADY


def test_steady_says_why_in_one_line():
    found = health.assess(_good(warm=[], plans=[]), NOW)
    assert found.reason == (
        "In touch every few days as usual, you both write and nothing is left hanging."
    )


def test_drifting_is_against_their_own_rhythm():
    # In touch every other day, then silent for three weeks.
    found = health.assess(_good(times=_chat(until=22)), NOW)
    assert found.status == HealthStatus.NEEDS_CARE
    assert found.reason == "It's been 3 weeks since you were in touch; you usually are every few days."
    assert found.drifting and found.drifting["usual_days"] == 2.0
    # The same three weeks are nothing between two who write monthly.
    monthly = _good(times=_chat(days=360, every=30, until=21), warm=[], plans=[])
    found = health.assess(monthly, NOW)
    assert found.status == HealthStatus.STEADY and found.drifting is None


def test_a_chat_not_kept_up_to_date_claims_nothing_about_now():
    found = health.assess(_good(times=_chat(until=200), current=False), NOW)
    assert found.status != HealthStatus.NEEDS_CARE and found.drifting is None
    assert any("isn't kept up to date" in r.message for r in found.reasons)


def test_a_call_counts_as_being_in_touch():
    silent = _good(times=_chat(until=21))
    assert health.assess(silent, NOW).drifting
    silent.also_in_touch = [NOW - timedelta(days=1)]
    assert health.assess(silent, NOW).drifting is None


def test_one_sided_writing_and_starting_need_care():
    mine = [(when, True) for when, _ in _chat()]
    mine[5] = (mine[5][0], False)
    found = health.assess(_good(times=mine), NOW)
    assert found.status == HealthStatus.NEEDS_CARE
    assert found.reason == "Lately most of the writing is yours."
    # They always answer, but never start.
    found = health.assess(_good(times=_chat(mine_every=1)), NOW)
    assert found.reason == "Lately you start nearly every conversation."


def test_their_message_left_waiting_needs_care_after_a_few_days():
    times = _chat(until=5) + [(NOW - timedelta(days=4), False)]
    waiting = NOW - timedelta(days=4)
    found = health.assess(_good(times=times, waiting_since=waiting), NOW)
    assert found.status == HealthStatus.NEEDS_CARE
    assert found.reason == "Ana's message from 15 Dec is still waiting for an answer."
    fresh = _chat(until=2) + [(NOW - timedelta(days=1), False)]
    fresh_wait = NOW - timedelta(days=1)
    assert _status(_good(times=fresh, waiting_since=fresh_wait)) != HealthStatus.NEEDS_CARE


def test_tension_one_unsettled_moment_needs_care_two_are_strained():
    one = health.assess(_good(tense=[_tense(6)]), NOW)
    assert one.status == HealthStatus.NEEDS_CARE
    assert one.reason == "A tense exchange on 13 Dec wasn't settled in the chat."
    assert one.reasons[0].cites == ["t"]
    two = health.assess(_good(tense=[_tense(9), _tense(6)]), NOW)
    assert two.status == HealthStatus.STRAINED
    assert two.reason == "2 tense exchanges since 10 Dec weren't settled in the chat."
    # Put right in the chat: not a concern. Neither is one long since passed.
    assert _status(_good(tense=[_tense(6, settled=True)])) == HealthStatus.FLOURISHING
    assert _status(_good(times=_chat(days=200), tense=[_tense(150)])) == HealthStatus.FLOURISHING


def test_tension_then_silence_is_strained():
    found = health.assess(_good(times=_chat(until=30), tense=[_tense(30)]), NOW)
    assert found.status == HealthStatus.STRAINED
    assert found.reason == (
        "A tense exchange on 19 Nov wasn't settled, and you haven't been in touch for 4 weeks."
    )


def test_an_argument_still_going_is_strained():
    found = health.assess(_good(heated=True, tense=[_tense(1)]), NOW)
    assert found.status == HealthStatus.STRAINED
    assert found.reason == "The latest exchange is an argument that's still going."
    assert found.reasons[0].cites == ["t"]


def test_the_models_word_for_an_argument_never_sets_the_status():
    """"heated" cites nothing. With no tense moment behind it, it is no
    concern; it only stops Diadi from saying that all is well."""
    found = health.assess(_good(heated=True), NOW)
    assert found.status == HealthStatus.STEADY
    assert "argument" not in found.reason and "left hanging" not in found.reason
    # An older tense moment isn't the argument said to be going on now.
    old = health.assess(_good(heated=True, tense=[_tense(9)]), NOW)
    assert old.status == HealthStatus.NEEDS_CARE
    # And "still going" isn't said a week later.
    late = _good(times=_chat(until=5), heated=True, tense=[_tense(5)])
    assert "still going" not in health.assess(late, NOW).reason


def test_one_argument_cited_twice_is_one_exchange():
    same = [_tense(6), Moment(at=NOW - timedelta(days=6, hours=-2), cites=["u"], from_you=True)]
    found = health.assess(_good(tense=same), NOW)
    assert found.status == HealthStatus.NEEDS_CARE
    assert found.reason == "A tense exchange on 13 Dec wasn't settled in the chat."
    assert found.reasons[0].cites == ["t", "u"]


def test_no_status_from_a_chat_nobody_has_read():
    """Only the read looks for someone at risk, so counting isn't enough."""
    for times in (_chat(), _chat(until=40)):
        found = health.assess(_good(read=False, warm=[], plans=[], times=times), NOW)
        assert found.status == HealthStatus.TOO_EARLY
        assert found.reason == "Diadi hasn't read this chat yet." and found.drifting is None


def test_tension_that_is_kept_out_still_stops_the_claim_that_all_is_well():
    found = health.assess(_good(left_out=True), NOW)
    assert found.status == HealthStatus.STEADY
    assert "left hanging" not in found.reason
    assert found.signs["unresolved"] == "not known"


def test_a_call_from_them_answers_your_messages():
    times = _chat(until=8) + [(NOW - timedelta(days=d), True) for d in (6, 5, 4)]
    waiting = health.assess(_good(times=times), NOW)
    assert waiting.reason.startswith("Your messages since")
    called = health.assess(_good(times=times, also_in_touch=[NOW - timedelta(days=3)]), NOW)
    assert "haven't had a reply" not in " ".join(r.message for r in called.reasons)


def test_too_early_only_when_there_is_barely_any_chat():
    few = _good(times=_chat()[:6])
    found = health.assess(few, NOW)
    assert found.status == HealthStatus.TOO_EARLY
    assert found.reason == "Only 6 messages so far, which is too little to say."
    # Twelve messages over three days is enough for a status.
    assert _status(_good(times=_chat(days=12), warm=[], plans=[])) == HealthStatus.STEADY
    nobody = health.assess(Evidence(name="Ana"), NOW)
    assert nobody.status == HealthStatus.TOO_EARLY and nobody.basis == "none"


def test_no_status_when_someone_may_be_at_risk():
    found = health.assess(_good(safety=True, tense=[_tense(3), _tense(2)]), NOW)
    assert found.status is None and found.label == "Needs a look"
    assert found.drifting is None and len(found.reasons) == 1


def _calls(status, message):
    tone = "positive" if status == HealthStatus.STEADY else "concern"
    return HealthResult(status, HealthTrend.STABLE, [HealthReason("check_in", tone, message)], 3, {})


def test_calls_add_evidence_and_are_never_needed():
    # Nothing off in the chat, but the calls went badly.
    hard = _calls(HealthStatus.STRAINED, "Check-ins after recent calls are low.")
    found = health.assess(_good(calls=hard), NOW)
    assert found.status == HealthStatus.STRAINED and found.basis == "chat_and_calls"
    assert found.reason == "Check-ins after recent calls are low."
    # Good calls don't make a chat with a concern steady.
    fine = _calls(HealthStatus.STEADY, "You both felt heard in recent calls.")
    assert _status(_good(calls=fine, tense=[_tense(6)])) == HealthStatus.NEEDS_CARE
    # With no chat, the calls alone give the status, and never Flourishing.
    alone = health.assess(Evidence(name="Ana", calls=fine), NOW)
    assert alone.status == HealthStatus.STEADY and alone.basis == "calls"
    early = HealthResult(HealthStatus.TOO_EARLY, HealthTrend.NOT_ENOUGH_DATA, [], 0, {})
    assert _status(_good(calls=early)) == HealthStatus.FLOURISHING


def test_no_reason_ever_carries_a_percentage_or_a_score():
    for evidence in (
        _good(),
        _good(times=_chat(until=40)),
        _good(tense=[_tense(9), _tense(6)]),
        _good(times=_chat()[:4]),
    ):
        found = health.assess(evidence, NOW)
        for text in [found.reason, *(r.message for r in found.reasons)]:
            assert "%" not in text and "/10" not in text and "score" not in text.lower()


# --- what the read may offer as evidence (core/keep_rules.py) -----------------


def _message(n, text, from_me=False):
    sent = (datetime(2026, 12, 1, tzinfo=timezone.utc) + timedelta(days=n)).isoformat()
    return {"message_id": f"m{n}", "from_me": from_me, "sent_at": sent, "text": text}


WINDOW = [
    _message(1, "Thank you for the lift, you saved my day"),
    _message(2, "Dinner Friday at 7?", from_me=True),
    _message(3, "Yes! Booked"),
    _message(4, "The results came back from the hospital"),
    _message(5, "You never listen to me"),
    _message(6, "Sorry about yesterday, I was short with you", from_me=True),
    _message(7, "Friday was lovely, thank you"),
]


def test_health_never_becomes_evidence():
    result = {
        "standing": {
            "warm": [
                {"text": "Ana thanked you for the lift.", "cites": ["m1"]},
                {"text": "You asked after the results.", "cites": ["m4"]},
            ],
            "tense": [],
            "plans": [
                {"what": "Hospital visit", "cites": ["m3"], "outcome": "ahead", "after": []},
            ],
        }
    }
    keep_rules.standing(result, WINDOW)
    assert [p["cites"] for p in result["standing"]["warm"]] == [["m1"]]
    assert result["standing"]["plans"] == []


def test_a_plan_is_kept_only_when_a_later_message_shows_it():
    result = {
        "standing": {
            "warm": [],
            "tense": [
                # Settled, citing the later apology.
                {"text": "x", "cites": ["m5"], "settled": True, "after": ["m6"]},
                # "Settled" by a message from before it: not settled.
                {"text": "x", "cites": ["m5"], "settled": True, "after": ["m3"]},
            ],
            "plans": [
                {"what": "Dinner on Friday", "cites": ["m2", "m3"], "outcome": "kept", "after": ["m7"]},
                {"what": "Dinner on Friday", "cites": ["m2", "m3"], "outcome": "kept", "after": ["m1"]},
                {"what": "Dinner on Friday", "cites": ["m2", "m3"], "outcome": "dropped", "after": []},
            ],
        }
    }
    keep_rules.standing(result, WINDOW)
    assert [t["settled"] for t in result["standing"]["tense"]] == [True, False]
    assert [p["outcome"] for p in result["standing"]["plans"]] == ["kept", "unknown", "unknown"]


def test_a_sentence_that_labels_someone_is_dropped_but_the_moment_counts():
    result = {
        "standing": {
            "warm": [],
            "tense": [
                {"text": "Ana was controlling about it.", "cites": ["m5"], "settled": False, "after": []},
                {"text": "Ana felt hurt.", "cites": ["m5"], "settled": False, "after": []},
                {"text": "Ana said you never listen.", "cites": ["m5"], "settled": False, "after": []},
            ],
            "plans": [],
        }
    }
    keep_rules.standing(result, WINDOW)
    assert [t["text"] for t in result["standing"]["tense"]] == [
        None,
        None,
        "Ana said you never listen.",
    ]


def _tense_read(window, cites, **more):
    point = {"text": "x", "cites": cites, "settled": False, "after": []}
    result = {"standing": {"warm": [], "tense": [point], "plans": []}, **more}
    keep_rules.standing(result, window)
    return result["standing"]


def test_teasing_is_not_tension():
    def chat(*texts):
        start = datetime(2026, 12, 1, 10, tzinfo=timezone.utc)
        return [
            {
                "message_id": f"b{n}",
                "from_me": n % 2 == 1,
                "sent_at": (start + timedelta(minutes=n)).isoformat(),
                "text": text,
            }
            for n, text in enumerate(texts)
        ]

    fun = chat("You're the worst, I hate you", "hahaha you love it", "true")
    assert _tense_read(fun, ["b0"])["tense"] == []
    assert _tense_read(chat("You idiot \U0001F602", "guilty"), ["b0"])["tense"] == []
    # Nobody laughed, or an argument is still going: it counts.
    hard = chat("You're the worst, I hate you", "fine. bye")
    assert len(_tense_read(hard, ["b0"])["tense"]) == 1
    assert len(_tense_read(fun, ["b0"], heated=True)["tense"]) == 1
    # Left out as teasing isn't left out as sensitive.
    assert _tense_read(fun, ["b0"])["left_out"] is False


def test_tension_about_health_is_left_out_but_not_forgotten():
    found = _tense_read([_message(1, "You never came to the hospital")], ["m1"])
    assert found["tense"] == [] and found["left_out"] is True


# --- who sees it (app/diadi_routes.py) ----------------------------------------

from tests.test_chat_analysis import _ana, _ready, model  # noqa: E402, F401
from tests.test_diadi_flow import _another_browser, client  # noqa: E402, F401
from tests.test_whatsapp_import import phone  # noqa: E402, F401


def test_the_person_who_added_someone_sees_a_private_status(
    client, phone, model, monkeypatch  # noqa: F811
):
    # `model` lowers the bar for tests about the read; this one is about the bar.
    monkeypatch.setattr(health, "MIN_MESSAGES", 12)
    ana = _ana(client)
    _ready(client, ana)
    one = client.get(f"/partners/{ana}").json()["health"]
    # Three messages: barely any chat.
    assert one["status"] == "too_early" and one["label"] == "Too early to tell"
    assert one["reason"] == "Only 3 messages so far, which is too little to say."
    assert one["private"] is True
    listed = next(p for p in client.get("/partners").json()["partners"] if p["id"] == ana)
    assert listed["health"]["status"] == "too_early" and listed["health"]["quotes"] == {}
    # Nobody else can ask.
    assert _another_browser(client).get(f"/partners/{ana}").status_code == 404


def test_switching_the_read_off_takes_the_chat_out_of_the_status(
    client, phone, model, monkeypatch  # noqa: F811
):
    ana = _ana(client)
    _ready(client, ana)
    monkeypatch.setenv("DIADI_CHAT_ANALYSIS", "off")
    health_ = client.get(f"/partners/{ana}").json()["health"]
    assert health_["status"] == "too_early" and health_["basis"] == "none"
    assert "messages so far" not in health_["reason"]


def test_slowing_down_is_a_note_not_a_concern():
    quick = _chat(days=60, every=1, until=30)
    slower = _chat(days=24, every=6, until=1)
    found = health.assess(_good(times=quick + slower), NOW)
    assert found.signs["rhythm"] == "slowing"
    assert found.status == HealthStatus.STEADY
    assert found.reason.startswith("In touch a little less often than before")


def test_a_message_weeks_later_does_not_show_a_plan_happened():
    late = _message(60, "Just arrived, at the bar", from_me=True)
    result = {
        "standing": {
            "warm": [],
            "tense": [],
            "plans": [
                {"what": "Dinner on Friday", "cites": ["m2", "m3"], "outcome": "kept", "after": ["m60"]},
            ],
        }
    }
    keep_rules.standing(result, [*WINDOW, late])
    assert result["standing"]["plans"][0]["outcome"] == "unknown"


# --- How things stood on an earlier day --------------------------------------


def _then(evidence, back):
    """As of the last message on the day `back` days ago."""
    day = (NOW - timedelta(days=back)).date()
    return health.as_of(evidence, max(at for at, _ in evidence.times if at.date() == day))


def test_an_earlier_day_knows_only_what_had_happened_by_then():
    e = _good()
    # The plan was made on day 11 and kept on day 5; warm words on day 7.
    e.plans = [_plan(11, "kept")]
    e.plans[0].outcome_at = NOW - timedelta(days=5)
    e.warm = [_warm(7)]
    assert _then(e, 1) == HealthStatus.FLOURISHING
    assert _then(e, 5) == HealthStatus.FLOURISHING
    assert _then(e, 7) == HealthStatus.STEADY  # not kept yet
    # An argument on day 15, settled on day 9.
    e.tense = [_tense(15, settled=True)]
    e.tense[0].settled_at = NOW - timedelta(days=9)
    assert _then(e, 17) == HealthStatus.STEADY
    assert _then(e, 15) == HealthStatus.NEEDS_CARE
    assert _then(e, 11) == HealthStatus.NEEDS_CARE
    assert _then(e, 9) == HealthStatus.STEADY


def test_an_earlier_day_has_no_status_where_nobody_looked():
    e = _good(read_from=NOW - timedelta(days=20))
    assert _then(e, 21) is None
    assert _then(e, 19) == HealthStatus.STEADY
    # Barely any chat yet, someone who may be at risk, and an unread chat.
    assert _then(_good(), 61) is None
    assert _then(_good(safety=True), 1) is None
    assert _then(_good(read=False), 1) is None


def test_an_argument_still_going_is_only_about_the_latest_exchange():
    e = _good(heated=True, tense=[_tense(1)])
    assert _then(e, 1) == HealthStatus.STRAINED
    assert _then(e, 3) == HealthStatus.FLOURISHING


def test_looking_only_at_the_latest_messages_changes_no_status(monkeypatch):
    """as_of leaves out old messages for speed; the answer must be the same."""
    chats = [
        _chat(days=700, every=1),
        _chat(days=700, every=3, mine_every=9),
        _chat(days=700, every=20),
        [*_chat(days=700, every=30, until=60), *_chat(days=55, every=1)],
    ]
    cases = [_good(times=times, tense=[_tense(back)]) for times in chats for back in (40, 110)]
    days = [sorted({at for at, _ in e.times if at > NOW - timedelta(days=90)}) for e in cases]
    quick = [[health.as_of(e, at) for at in on] for e, on in zip(cases, days)]
    assert any(len(health._enough(e.times)) < len(e.times) for e in cases)
    monkeypatch.setattr(health, "_enough", lambda times: times)
    assert quick == [[health.as_of(e, at) for at in on] for e, on in zip(cases, days)]
    assert len({status for found in quick for status in found}) > 1


def test_a_reason_is_named_by_the_messages_it_cites():
    found = health.assess(_good(current=False, tense=[_tense(3)]), NOW)
    tense = next(r for r in found.reasons if r.signal == "tone")
    assert (tense.evidence, tense.id[0]) == ("tense", "c")
    rhythm_ = next(r for r in found.reasons if r.signal == "rhythm")
    assert (rhythm_.evidence, rhythm_.id[0]) == (None, "n")



# --- what's going well, beside what's off --------------------------------------

SORTED = "You disagreed, then sorted it out."
WARM = "Warm words both ways lately."


def _settled(back, cites=("s",)):
    return Moment(at=NOW - timedelta(days=back), cites=list(cites), from_them=True, settled=True)


def test_a_disagreement_settled_is_a_good_sign():
    found = health.assess(_good(tense=[_settled(6)]), NOW)
    assert found.status == HealthStatus.FLOURISHING
    sign = next(r for r in found.reasons if r.message == SORTED)
    assert (sign.signal, sign.tone, sign.cites) == ("settled", "positive", ["s"])
    # Marking it as not right stops the tense moment it rests on counting.
    assert (sign.evidence, sign.id[0]) == ("tense", "c")


def test_a_settled_disagreement_is_never_needed_for_flourishing():
    assert _status(_good()) == HealthStatus.FLOURISHING
    assert SORTED not in [r.message for r in health.assess(_good(), NOW).reasons]
    # Nor does it lift a status: without warm words it stays steady.
    assert _status(_good(warm=[], tense=[_settled(6)])) == HealthStatus.STEADY


def test_a_settled_disagreement_counts_only_lately_and_only_once_settled():
    old = _good(times=_chat(days=200), tense=[_settled(150)])
    assert SORTED not in [r.message for r in health.assess(old, NOW).reasons]
    unsettled = health.assess(_good(tense=[_tense(6)]), NOW)
    assert SORTED not in [r.message for r in unsettled.reasons]
    # On a day before it was put right, it wasn't sorted out yet.
    e = _good(tense=[_settled(15)])
    e.tense[0].settled_at = NOW - timedelta(days=9)
    then = replace(e, tense=[replace(e.tense[0], settled=False)])
    assert SORTED not in [r.message for r in health.assess(then, NOW).reasons]


def test_an_exchange_not_fully_settled_is_not_called_sorted_out():
    """One argument the read cites twice is one argument: it can't be both
    left unsettled and sorted out."""
    later = Moment(at=NOW - timedelta(days=5, hours=20), cites=["s"], from_you=True, settled=True)
    found = health.assess(_good(tense=[_tense(6), later]), NOW)
    assert found.status == HealthStatus.NEEDS_CARE
    assert SORTED not in [r.message for r in found.reasons]
    # The read says the latest exchange is still an argument.
    going = health.assess(_good(heated=True, tense=[_settled(1)]), NOW)
    assert SORTED not in [r.message for r in going.reasons]
    # An earlier one that was sorted out still shows beside either.
    for e in (_good(tense=[_tense(6), _settled(20)]), _good(heated=True, tense=[_settled(20)])):
        assert SORTED in [r.message for r in health.assess(e, NOW).reasons]


def test_good_signs_show_after_the_concerns():
    # One sign off: Needs care, and what's going well still shows, after it.
    found = health.assess(_good(tense=[_tense(6)]), NOW)
    assert found.status == HealthStatus.NEEDS_CARE
    tones = [r.tone for r in found.reasons]
    assert tones[0] == "concern" and "positive" in tones
    assert tones.index("positive") > max(i for i, t in enumerate(tones) if t == "concern")
    messages = [r.message for r in found.reasons]
    assert WARM in messages and "The plan you made happened." in messages
    # Strained too.
    strained = health.assess(_good(tense=[_tense(9), _tense(6)]), NOW)
    assert strained.status == HealthStatus.STRAINED
    assert WARM in [r.message for r in strained.reasons]
    assert strained.reasons[0].tone == "concern"


def test_an_unsettled_exchange_no_longer_hides_the_warm_words():
    found = health.assess(_good(tense=[_tense(6)]), NOW)
    warm = next(r for r in found.reasons if r.message == WARM)
    assert warm.cites == ["w"] and warm.evidence == "warm"
    # The sign still says tense, and the status is what it was.
    assert found.signs["tone"] == "tense"
    assert found.reason == "A tense exchange on 13 Dec wasn't settled in the chat."


def test_showing_good_signs_changes_no_status():
    """The rules that decide the status are as they were: only the list grows."""
    cases = [
        _good(tense=[_tense(6)]),
        _good(tense=[_tense(9), _tense(6)]),
        _good(tense=[_tense(6), _settled(20, cites=("s",))]),
        _good(times=_chat(until=30), tense=[_tense(30)]),
        _good(heated=True, tense=[_tense(1)]),
        _good(tense=[_settled(6)], plans=[]),
        _good(tense=[_settled(6)], open=[NOW - timedelta(days=3)]),
    ]
    expected = [
        HealthStatus.NEEDS_CARE,
        HealthStatus.STRAINED,
        HealthStatus.NEEDS_CARE,
        HealthStatus.STRAINED,
        HealthStatus.STRAINED,
        HealthStatus.STEADY,
        HealthStatus.STEADY,
    ]
    assert [_status(e) for e in cases] == expected


def test_no_good_signs_where_someone_may_be_at_risk():
    found = health.assess(_good(safety=True, tense=[_settled(6)]), NOW)
    assert found.status is None
    assert [r.tone for r in found.reasons] == ["info"]



# --- when a phone call is worth suggesting (Write) -----------------------------


def test_a_ring_is_suggested_when_quiet_or_after_a_tense_exchange():
    assert health.ring(health.assess(_good(), NOW)) is None
    assert health.ring(health.assess(_good(times=_chat(until=22)), NOW)) == "quiet"
    assert health.ring(health.assess(_good(tense=[_tense(6)]), NOW)) == "tense"
    # Tense and quiet: the tense exchange is the reason given.
    both = _good(times=_chat(until=30), tense=[_tense(30)])
    assert health.ring(health.assess(both, NOW)) == "tense"
    # Settled is nothing to ring about.
    assert health.ring(health.assess(_good(tense=[_settled(6)]), NOW)) is None


def test_no_ring_where_there_is_no_status_to_go_on():
    risky = _good(safety=True, times=_chat(until=22), tense=[_tense(6)])
    assert health.ring(health.assess(risky, NOW)) is None
    assert health.ring(health.assess(_good(uncovered=True), NOW)) is None
    assert health.ring(health.assess(_good(read=False, times=_chat(until=22)), NOW)) is None
    # A chat not kept up to date can't say it's been quiet.
    assert health.ring(health.assess(_good(times=_chat(until=40), current=False), NOW)) is None
