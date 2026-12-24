"""Whose talk time is whose, and when Diadi says a talk is one-sided."""

import json
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

import app.diadi_websockets as diadi_websockets
import core.balance_tracker as balance_tracker
import core.talk_store as store
from core.balance_tracker import BalanceTracker

BOT = "Neutral Mediator"


@pytest.fixture
def clock(monkeypatch):
    """A clock the test moves by hand, for the tracker."""
    now = SimpleNamespace(at=datetime(2026, 1, 1))
    monkeypatch.setattr(
        balance_tracker, "datetime", SimpleNamespace(utcnow=lambda: now.at)
    )
    return now


@pytest.fixture
def talk(monkeypatch, clock):
    people = [
        SimpleNamespace(id="a", name="Ann Lee"),
        SimpleNamespace(id="b", name="Bob"),
    ]
    talk = SimpleNamespace(id="t-balance", participants=people)
    monkeypatch.setattr(store, "get_talk", lambda talk_id: talk)
    monkeypatch.setattr(diadi_websockets, "get_talk_by_client_id", lambda c: talk)
    store.start_balance_tracker(talk)
    yield talk
    store.stop_balance_tracker(talk.id)


def hear(clock, seconds, *speaking, there=("Ann Lee", "Bob", BOT)):
    """The meeting's list says these people speak for this long."""
    people = [
        {"name": n, "id": i, "timestamp": 0, "isSpeaking": n in speaking}
        for i, n in enumerate(there)
    ]
    diadi_websockets.handle_speaker_state(json.dumps(people), "client", BOT)
    clock.at += timedelta(seconds=seconds)


def seconds(talk):
    tracker = store.TALK_BALANCE_TRACKERS[talk.id]
    return {p: tracker.get_current_speaking_time(p) // 1000 for p in ("a", "b")}


def test_talk_time_follows_the_meetings_names_and_leaves_the_bot_out(talk, clock):
    hear(clock, 10, BOT)
    hear(clock, 60, "Bob")
    hear(clock, 50, "Ann Lee")
    hear(clock, 5, "Ann Lee", "Bob")
    hear(clock, 30)
    assert seconds(talk) == {"a": 55, "b": 65}


def test_the_transcribers_labels_stop_counting_once_the_names_are_known(talk, clock):
    store.record_speaker_durations(talk.id, {"0": 90_000, "1": 1_000})
    assert seconds(talk) == {"a": 90, "b": 1}
    hear(clock, 20, "Bob")
    store.record_speaker_durations(talk.id, {"0": 90_000})
    hear(clock, 0)
    assert seconds(talk) == {"a": 0, "b": 20}


def test_a_third_voice_or_person_is_nobodys_talk_time(talk, clock):
    store.record_speaker_durations(
        talk.id, {"0": 10_000, "1": 10_000, "2": 80_000, "3": 80_000}
    )
    assert seconds(talk) == {"a": 10, "b": 10}

    everyone = ("Ann Lee", "Bob", "Zed", BOT)
    hear(clock, 10, "Bob")
    hear(clock, 40, "Zed", there=everyone)
    hear(clock, 10, "Ann Lee", there=everyone)
    hear(clock, 0)
    assert seconds(talk) == {"a": 10, "b": 10}


def test_a_dropped_socket_stops_the_clock(talk, clock):
    hear(clock, 10, "Bob")
    diadi_websockets.handle_speaker_state("[]", "client", None)
    clock.at += timedelta(minutes=5)
    assert seconds(talk) == {"a": 0, "b": 10}


@pytest.mark.parametrize("text", ["not json", "{}", '["x", null, {"name": null}]'])
def test_an_odd_message_is_ignored(talk, text):
    diadi_websockets.handle_speaker_state(text, "client", BOT)
    assert talk.id not in store.TALK_MEETING_NAMES


@pytest.mark.parametrize(
    ("names", "expected"),
    [
        (["Bob, Head of X", "ann"], {"Bob, Head of X": "b", "ann": "a"}),
        (["Bobby", "Ann Lee"], {"Bobby": "b", "Ann Lee": "a"}),
        (["Ann", "Ann iPad", "Bob"], {"Ann": "a", "Ann iPad": "a", "Bob": "b"}),
        (["iPhone", "Laptop"], {"iPhone": "a", "Laptop": "b"}),
        (["iPhone"], {"iPhone": None}),
        (["Ann", "Bob", "Zed"], {"Ann": "a", "Bob": "b", "Zed": None}),
    ],
)
def test_which_person_a_meeting_name_is(talk, names, expected):
    assert store.match_meeting_names(talk.participants, names) == expected


def test_people_who_share_a_surname_are_told_apart():
    people = [
        SimpleNamespace(id="a", name="Ann Lee"),
        SimpleNamespace(id="b", name="Bob Lee"),
    ]
    assert store.match_meeting_names(people, ["Bob Lee", "Ann Lee"]) == {
        "Bob Lee": "b",
        "Ann Lee": "a",
    }


def test_the_nudge_on_screen_does_not_put_off_the_spoken_one(clock):
    tracker = BalanceTracker("t")
    tracker.add_speaking_duration("a", 95_000)
    tracker.add_speaking_duration("b", 5_000)
    seen = []
    for second in range(15 * 60):
        trigger = tracker.check_intervention_trigger()
        if trigger:
            seen.append((trigger, second // 60))
            tracker.reset_intervention_timers(spoken=trigger == "severe_balance")
        clock.at += timedelta(seconds=1)
    assert seen[:2] == [("balance", 3), ("severe_balance", 5)]
