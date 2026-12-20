"""Relationship health for a pair: a status, not a score.

Diadi shows how a pair is doing as one of five plain statuses with a trend
and the reasons behind it, instead of a percentage. A number like "92%"
claims a precision no behavioural signal has, invites comparison, and hides
why. A status with reasons can be checked by the two people it describes.
See docs/diadi-relationship-health.md for the research behind each signal
and why the thresholds are where they are.

Signals, per ended talk:
- Check-in: each person answers three 1-5 questions after the talk (felt
  heard, felt understood, made progress), modelled on perceived partner
  responsiveness (Reis). Self-report is the most direct measure of how a
  relationship is going, so it carries the most weight.
- Gap between the two check-ins: the pair seeing the same talk differently.
- Talk balance: equal turn-taking predicts how well two or more people think
  together (Woolley et al., 2010).
- Escalation: the facilitator stepped in because the talk heated up, a rough
  proxy for the negative exchanges Gottman's work links to poor outcomes.
- Agreements: whether talks end with something both people agreed on.

The rules are deliberately simple and visible so the pair can see exactly
why they got a status. The thresholds are reasoned defaults, not validated
cut-offs; calibrate them against check-ins once there is real data.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from enum import Enum
from statistics import mean
from typing import Dict, List, Optional

# How many recent talks the status looks at.
WINDOW = 3
# Fewer ended talks than this and the status is "too early to tell".
MIN_TALKS = 2
# Check-in averages (1-5, the less satisfied partner's view) at or below these.
STRAINED_CHECK_IN = 2.0
NEEDS_CARE_CHECK_IN = 3.0
STEADY_CHECK_IN = 3.5
# Flourishing: the less satisfied partner's check-in after every recent talk.
FLOURISHING_CHECK_IN = 4.0
# Average difference between the two partners' check-ins at or above this.
GAP_LIMIT = 1.5
# Change in the check-in average that counts as a trend.
TREND_STEP = 0.5


class HealthStatus(str, Enum):
    FLOURISHING = "flourishing"
    STEADY = "steady"
    NEEDS_CARE = "needs_care"
    STRAINED = "strained"
    TOO_EARLY = "too_early"


class HealthTrend(str, Enum):
    IMPROVING = "improving"
    STABLE = "stable"
    DECLINING = "declining"
    NOT_ENOUGH_DATA = "not_enough_data"


STATUS_LABELS = {
    HealthStatus.FLOURISHING: "Flourishing",
    HealthStatus.STEADY: "Steady",
    HealthStatus.NEEDS_CARE: "Needs care",
    HealthStatus.STRAINED: "Strained",
    HealthStatus.TOO_EARLY: "Too early to tell",
}


@dataclass
class CheckInScores:
    role: str
    felt_heard: int
    understood: int
    progress: int

    @property
    def score(self) -> float:
        return (self.felt_heard + self.understood + self.progress) / 3


@dataclass
class TalkRecord:
    """What one ended talk contributes to a pair's health."""

    talk_id: str
    created_at: str
    check_ins: List[CheckInScores] = field(default_factory=list)
    balance_status: Optional[str] = None  # balanced | mild_imbalance | severe_imbalance
    escalations: int = 0
    agreements: Optional[int] = None  # None when no summary was made

    @property
    def check_in_score(self) -> Optional[float]:
        """The less satisfied partner's view: a pair is only as steady as
        whoever is having the harder time."""
        if not self.check_ins:
            return None
        return min(c.score for c in self.check_ins)

    @property
    def check_in_gap(self) -> Optional[float]:
        if len(self.check_ins) < 2:
            return None
        scores = [c.score for c in self.check_ins]
        return max(scores) - min(scores)


@dataclass
class HealthReason:
    signal: str
    tone: str  # concern | positive | info
    message: str


@dataclass
class HealthResult:
    status: HealthStatus
    trend: HealthTrend
    reasons: List[HealthReason]
    talks_considered: int
    signals: Dict[str, Optional[float]]

    @property
    def label(self) -> str:
        return STATUS_LABELS[self.status]


def partner_key(partner_name: str) -> str:
    """Stable id for a partner, from their name as the creator typed it."""
    normalized = " ".join(partner_name.lower().split())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:16]


def _fmt(value: float) -> str:
    return f"{value:.1f}"


def _trend(records: List[TalkRecord]) -> HealthTrend:
    scored = [r.check_in_score for r in records if r.check_in_score is not None]
    if len(scored) < WINDOW + 1:
        return HealthTrend.NOT_ENOUGH_DATA
    recent = mean(scored[-WINDOW:])
    earlier = mean(scored[-2 * WINDOW : -WINDOW])
    if recent - earlier >= TREND_STEP:
        return HealthTrend.IMPROVING
    if earlier - recent >= TREND_STEP:
        return HealthTrend.DECLINING
    return HealthTrend.STABLE


def _flourishing(window: List[TalkRecord], trend: HealthTrend) -> bool:
    """Whether a pair with no concerns is doing more than steady.

    Steady can rest on two talks and one person's check-in. Flourishing asks
    for both people, every time: a full window of talks, both checked in after
    each, the less satisfied of the two still scoring 4 of 5 or more each time
    (not on average), no one-sided talk, and check-ins that aren't falling.
    """
    return (
        len(window) == WINDOW
        and trend != HealthTrend.DECLINING
        and all(
            {c.role for c in r.check_ins} >= {"creator", "invitee"}
            and (r.check_in_score or 0) >= FLOURISHING_CHECK_IN
            and r.balance_status != "severe_imbalance"
            for r in window
        )
    )


def assess(records: List[TalkRecord]) -> HealthResult:
    """Status for a pair from its ended talks, oldest first."""
    records = sorted(records, key=lambda r: r.created_at)
    window = records[-WINDOW:]

    scores = [r.check_in_score for r in window if r.check_in_score is not None]
    gaps = [r.check_in_gap for r in window if r.check_in_gap is not None]
    severe = sum(1 for r in window if r.balance_status == "severe_imbalance")
    balanced = sum(1 for r in window if r.balance_status == "balanced")
    escalated = sum(1 for r in window if r.escalations > 0)
    with_summary = [r for r in window if r.agreements is not None]
    last_two_summaries = with_summary[-2:]

    signals: Dict[str, Optional[float]] = {
        "check_in_average": round(mean(scores), 2) if scores else None,
        "check_in_gap": round(mean(gaps), 2) if gaps else None,
        "talks_with_severe_imbalance": float(severe),
        "talks_with_escalation": float(escalated),
        "talks_with_agreements": float(
            sum(1 for r in with_summary if (r.agreements or 0) > 0)
        ),
    }

    if len(records) < MIN_TALKS:
        return HealthResult(
            status=HealthStatus.TOO_EARLY,
            trend=HealthTrend.NOT_ENOUGH_DATA,
            reasons=[
                HealthReason(
                    "talks",
                    "info",
                    f"Diadi needs at least {MIN_TALKS} finished calls to see a pattern.",
                )
            ],
            talks_considered=len(records),
            signals=signals,
        )

    strained: List[HealthReason] = []
    care: List[HealthReason] = []
    good: List[HealthReason] = []

    if scores:
        avg = mean(scores)
        if avg <= STRAINED_CHECK_IN:
            strained.append(
                HealthReason(
                    "check_in",
                    "concern",
                    f"Check-ins after recent calls are low ({_fmt(avg)} of 5): "
                    "at least one of you hasn't felt heard.",
                )
            )
        elif avg <= NEEDS_CARE_CHECK_IN:
            care.append(
                HealthReason(
                    "check_in",
                    "concern",
                    f"Check-ins after recent calls are middling ({_fmt(avg)} of 5).",
                )
            )
        elif avg >= STEADY_CHECK_IN:
            good.append(
                HealthReason(
                    "check_in",
                    "positive",
                    f"You both felt heard in recent calls ({_fmt(avg)} of 5).",
                )
            )
    if gaps and mean(gaps) >= GAP_LIMIT:
        care.append(
            HealthReason(
                "check_in_gap",
                "concern",
                "You two rated the same calls quite differently, so one of you "
                "may be finding them harder than the other.",
            )
        )

    if escalated >= 2:
        strained.append(
            HealthReason(
                "escalation",
                "concern",
                f"Diadi stepped in to cool things down in {escalated} of your "
                f"last {len(window)} calls.",
            )
        )
    elif escalated == 1:
        care.append(
            HealthReason(
                "escalation",
                "concern",
                "Diadi stepped in to cool things down in one recent call.",
            )
        )

    if severe >= 2:
        care.append(
            HealthReason(
                "balance",
                "concern",
                f"One of you did most of the talking in {severe} of your last "
                f"{len(window)} calls.",
            )
        )
    elif balanced == len(window):
        good.append(
            HealthReason("balance", "positive", "You shared the talking evenly.")
        )

    if len(last_two_summaries) == 2 and all(
        (r.agreements or 0) == 0 for r in last_two_summaries
    ):
        care.append(
            HealthReason(
                "agreements",
                "concern",
                "Your last two calls ended without an agreement.",
            )
        )
    elif last_two_summaries and (last_two_summaries[-1].agreements or 0) > 0:
        good.append(
            HealthReason(
                "agreements", "positive", "Your last call ended with an agreement."
            )
        )

    if strained:
        status, reasons = HealthStatus.STRAINED, strained + care
    elif care:
        status, reasons = HealthStatus.NEEDS_CARE, care
    elif not scores:
        # Concerns can show in behaviour alone, but only the two people can
        # say a relationship is going well, so "steady" needs their check-ins.
        status = HealthStatus.TOO_EARLY
        reasons = good + [
            HealthReason(
                "check_in",
                "info",
                "Nothing worrying showed in your calls, but neither of you has "
                "checked in yet, so Diadi can't call it steady.",
            )
        ]
        return HealthResult(
            status=status,
            trend=_trend(records),
            reasons=reasons,
            talks_considered=len(window),
            signals=signals,
        )
    elif _flourishing(window, _trend(records)):
        status = HealthStatus.FLOURISHING
        reasons = [
            HealthReason(
                "check_in",
                "positive",
                f"You both checked in after each of your last {len(window)} calls, "
                "and every one went well for both of you.",
            )
        ] + [r for r in good if r.signal != "check_in"]
    else:
        status, reasons = HealthStatus.STEADY, good

    if not scores:
        reasons.append(
            HealthReason(
                "check_in",
                "info",
                "No check-ins yet, so this rests only on what Diadi saw in the calls.",
            )
        )

    return HealthResult(
        status=status,
        trend=_trend(records),
        reasons=reasons,
        talks_considered=len(window),
        signals=signals,
    )


def not_remembered() -> HealthResult:
    """Status when the pair hasn't agreed to let Diadi link their talks.

    Cross-session memory is opt-in for both people (PRD: session-only data by
    default), so without both agreeing there is no pattern to read."""
    return HealthResult(
        status=HealthStatus.TOO_EARLY,
        trend=HealthTrend.NOT_ENOUGH_DATA,
        reasons=[
            HealthReason(
                "memory",
                "info",
                "Diadi only looks across calls you've both agreed it can remember. "
                "Turn on \"Remember our calls\" to see how things are going over time.",
            )
        ],
        talks_considered=0,
        signals={},
    )
