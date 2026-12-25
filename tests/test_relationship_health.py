"""Relationship health: the status rules, one signal at a time."""


from core.relationship_health import (
    CheckInScores,
    HealthStatus,
    HealthTrend,
    TalkRecord,
    assess,
    partner_key,
)


def _talk(n, scores=(), balance="balanced", escalations=0, agreements=1):
    return TalkRecord(
        talk_id=f"t{n}",
        created_at=f"2026-12-{n:02d}T10:00:00",
        check_ins=[
            CheckInScores(role, s, s, s)
            for role, s in zip(("creator", "invitee"), scores)
        ],
        balance_status=balance,
        escalations=escalations,
        agreements=agreements,
    )


def _signals(result):
    return {r.signal for r in result.reasons}


def test_one_talk_is_too_early_to_tell():
    result = assess([_talk(1, (5, 5))])
    assert result.status == HealthStatus.TOO_EARLY
    assert result.trend == HealthTrend.NOT_ENOUGH_DATA


def test_good_check_ins_and_even_talks_are_steady():
    result = assess([_talk(1, (4, 5)), _talk(2, (5, 4))])
    assert result.status == HealthStatus.STEADY
    assert {"check_in", "balance", "agreements"} <= _signals(result)
    assert all(r.tone == "positive" for r in result.reasons)


def test_calls_alone_are_never_flourishing():
    """Flourishing comes from the one health model (core/health.py), which
    needs the messages: three calls that went well for both are steady."""
    result = assess([_talk(n, (5, 5)) for n in (1, 2, 3)])
    assert result.status == HealthStatus.STEADY


def test_steady_needs_someone_to_have_checked_in():
    result = assess([_talk(1), _talk(2), _talk(3)])
    assert result.status == HealthStatus.TOO_EARLY
    assert "check_in" in _signals(result)


def test_the_less_satisfied_partner_sets_the_check_in_score():
    record = _talk(1, (5, 2))
    assert record.check_in_score == 2


def test_check_ins_count_only_once_both_have_answered():
    """One person's answers alone would tell the other what they were."""

    def seen(**answers):
        records = [_talk(n) for n in (1, 2)]
        for record in records:
            record.check_ins = [CheckInScores(role, *a) for role, a in answers.items()]
        result = assess(records)
        return result.status, result.trend, result.reasons

    alone = seen()
    assert alone[0] == HealthStatus.TOO_EARLY
    assert seen(invitee=(1, 2, 1)) == seen(invitee=(5, 5, 5)) == alone
    assert seen(invitee=(1, 2, 1), creator=(5, 5, 5))[0] == HealthStatus.STRAINED


def test_reasons_carry_no_check_in_numbers():
    for scores in [(1, 5), (3, 3), (4, 5), (5, 5)]:
        result = assess([_talk(1, scores), _talk(2, scores)])
        about = [r.message for r in result.reasons if r.signal.startswith("check_in")]
        assert about and not any(c.isdigit() for message in about for c in message)


def test_low_check_ins_are_strained():
    result = assess([_talk(1, (2, 2)), _talk(2, (2, 1))])
    assert result.status == HealthStatus.STRAINED
    assert result.signals["check_in_average"] <= 2


def test_middling_check_ins_need_care():
    result = assess([_talk(1, (3, 3)), _talk(2, (3, 3))])
    assert result.status == HealthStatus.NEEDS_CARE


def test_seeing_the_same_talks_differently_needs_care():
    result = assess([_talk(1, (5, 3)), _talk(2, (5, 3))])
    assert result.status == HealthStatus.NEEDS_CARE
    assert "check_in_gap" in _signals(result)


def test_repeated_escalation_is_strained_even_with_good_check_ins():
    result = assess(
        [_talk(1, (5, 5), escalations=1), _talk(2, (5, 5), escalations=2)]
    )
    assert result.status == HealthStatus.STRAINED
    assert "escalation" in _signals(result)


def test_one_escalation_needs_care():
    result = assess([_talk(1, (5, 5)), _talk(2, (5, 5), escalations=1)])
    assert result.status == HealthStatus.NEEDS_CARE


def test_lopsided_talking_needs_care():
    talks = [_talk(n, (4, 4), balance="severe_imbalance") for n in (1, 2)]
    result = assess(talks)
    assert result.status == HealthStatus.NEEDS_CARE
    assert "balance" in _signals(result)


def test_two_talks_without_agreement_need_care():
    result = assess([_talk(1, (4, 4), agreements=0), _talk(2, (4, 4), agreements=0)])
    assert result.status == HealthStatus.NEEDS_CARE
    assert "agreements" in _signals(result)


def test_missing_summaries_are_not_counted_as_no_agreement():
    talks = [_talk(n, (4, 4), agreements=None) for n in (1, 2)]
    assert assess(talks).status == HealthStatus.STEADY


def test_only_the_last_three_talks_count():
    old_bad = [_talk(n, (1, 1), escalations=1) for n in (1, 2, 3)]
    recent_good = [_talk(n, (5, 5)) for n in (4, 5, 6)]
    result = assess(old_bad + recent_good)
    assert result.status == HealthStatus.STEADY
    assert result.trend == HealthTrend.IMPROVING


def test_falling_check_ins_show_a_declining_trend():
    talks = [_talk(n, (5, 5)) for n in (1, 2, 3)] + [
        _talk(n, (4, 3)) for n in (4, 5, 6)
    ]
    assert assess(talks).trend == HealthTrend.DECLINING


def test_order_of_records_does_not_matter():
    talks = [_talk(1, (1, 1)), _talk(2, (5, 5)), _talk(3, (5, 5)), _talk(4, (5, 5))]
    assert assess(list(reversed(talks))).status == assess(talks).status


def test_partner_key_ignores_case_and_spacing():
    assert partner_key("David  Miller") == partner_key(" david miller ")
    assert partner_key("David Miller") != partner_key("Dana Miller")


def test_without_both_agreeing_to_remember_there_is_no_pattern_to_read():
    from core.relationship_health import HealthStatus, not_remembered

    result = not_remembered()
    assert result.status == HealthStatus.TOO_EARLY
    assert result.talks_considered == 0
    assert result.reasons[0].signal == "memory"
