"""Tension scoring that lets the facilitator offer a cool-down break."""

from core.tension import TensionMeter, utterance_cues, utterance_score


def test_calm_talk_scores_zero():
    assert utterance_score("I'd like us to plan the weekend together.") == 0.0
    assert utterance_score("Thanks, that helps me understand.") == 0.0


def test_each_of_the_four_horsemen_is_picked_up():
    assert "criticism" in utterance_cues("You never listen to me")
    assert "contempt" in utterance_cues("That's ridiculous")
    assert "defensiveness" in utterance_cues("It's not my fault the bill was late")
    assert "stonewalling" in utterance_cues("Forget it, I'm done")


def test_a_heated_line_scores_high_but_capped():
    score = utterance_score("You always do this, it's pathetic, I'm done")
    assert 0.9 <= score <= 1.0


def test_one_sharp_line_does_not_make_a_tense_talk():
    clock = [0.0]
    meter = TensionMeter(clock=lambda: clock[0])
    assert meter.add("That's ridiculous") < 0.3


def test_a_run_of_hostile_lines_crosses_the_threshold_and_calm_brings_it_down():
    clock = [0.0]
    meter = TensionMeter(clock=lambda: clock[0])
    hostile = "You never listen, it's pathetic"
    level = 0.0
    for _ in range(5):
        clock[0] += 5
        level = meter.add(hostile)
    assert level > 0.7
    for _ in range(3):
        clock[0] += 5
        level = meter.add("Okay. I hear you. Let's slow down.")
    assert level < 0.4


def test_tension_fades_when_nobody_speaks():
    clock = [0.0]
    meter = TensionMeter(clock=lambda: clock[0])
    for _ in range(5):
        meter.add("You never listen, it's pathetic")
    high = meter.level()
    clock[0] += TensionMeter.HALF_LIFE
    assert abs(meter.level() - high / 2) < 1e-9


def test_bot_tension_reaches_the_server_and_fades():
    import asyncio
    import json
    from datetime import datetime, timedelta

    from app.diadi_websockets import _handle_pipecat_event_payload
    from core.talk_store import TALK_TENSION, get_tension

    payload = {"type": "tension", "data": {"level": 0.9}, "session_id": "talk-tense"}
    try:
        handled = asyncio.run(_handle_pipecat_event_payload(json.dumps(payload), "client"))
        assert handled is True
        now = datetime.utcnow()
        assert abs(get_tension("talk-tense", now) - 0.9) < 0.01
        later = now + timedelta(seconds=TensionMeter.HALF_LIFE)
        assert abs(get_tension("talk-tense", later) - 0.45) < 0.01
        assert get_tension("no-such-talk") == 0.0
    finally:
        TALK_TENSION.pop("talk-tense", None)


def test_sustained_tension_makes_the_facilitator_offer_a_break():
    from datetime import datetime, timedelta

    from core.intervention_engine import InterventionEngine, InterventionType

    # Ten minutes in, past the quiet opening minutes.
    engine = InterventionEngine("talk-tense", datetime.utcnow() - timedelta(minutes=10))

    def check():
        return engine.evaluate(
            balance_status="balanced",
            balance_result=None,
            silence_duration=None,
            tension_score=0.85,
            is_on_goal=True,
            session_goal="",
        )

    first = check()
    assert first is None or first.type != InterventionType.ESCALATION
    engine.tension_start -= timedelta(seconds=31)
    second = check()
    assert second is not None and second.type == InterventionType.ESCALATION
