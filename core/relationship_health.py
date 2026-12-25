"""What a pair's finished calls show: a status, not a score.

This is the calls' part of Diadi's one health model (core/health.py,
docs/diadi-health-model.md). The person who added someone sees that model's
status, which rests on their messages first and takes what is here as more
evidence. The invited person sees only what is here, on their invite link:
it rests on nothing but what the two share.

Diadi shows how a pair is doing as one of four plain statuses with a trend
and the reasons behind it, instead of a percentage. A number like "92%"
claims a precision no behavioural signal has, invites comparison, and hides
why. A status with reasons can be checked by the two people it describes.
See docs/diadi-relationship-health.md for the research behind each signal
and why the thresholds are where they are.

Signals, per ended talk:
- Check-in: each person answers three 1-5 questions after the talk (felt
  heard, felt understood, made progress). They count once both have, and
  can't change after that. Modelled on perceived partner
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
# Average difference between the two partners' check-ins at or above this.
GAP_LIMIT = 1.5
# Change in the check-in average that counts as a trend.
TREND_STEP = 0.5


class HealthStatus(str, Enum):
    # Never given by the calls alone: core/health.py gives it, from the chat.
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
    unheard: bool = False  # its summary was written without hearing the call

    @property
    def check_in_score(self) -> Optional[float]:
        """The less satisfied partner's view: a pair is only as steady as
        whoever is having the harder time. None until both have checked in: one
        person's answers alone would tell the other what they were."""
        if len(self.check_ins) < 2:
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
    # Never shown: with your own answers known, these give away the other's.
    signals: Dict[str, Optional[float]]

    @property
    def label(self) -> str:
        return STATUS_LABELS[self.status]


def partner_key(partner_name: str) -> str:
    """Stable id for a partner, from their name as the creator typed it."""
    normalized = " ".join(partner_name.lower().split())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:16]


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
    # Not across a call whose summary never heard it: what was agreed there is
    # unknown, so the calls before it aren't "your last".
    after = max(
        (i for i, r in enumerate(window) if r.unheard and r.agreements is None),
        default=-1,
    )
    last_two_summaries = [r for r in window[after + 1 :] if r.agreements is not None][-2:]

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
                    "Check-ins after recent calls are low: at least one of you hasn't felt heard.",
                )
            )
        elif avg <= NEEDS_CARE_CHECK_IN:
            care.append(
                HealthReason(
                    "check_in",
                    "concern",
                    "Check-ins after recent calls are middling.",
                )
            )
        elif avg >= STEADY_CHECK_IN:
            good.append(
                HealthReason(
                    "check_in",
                    "positive",
                    "You both felt heard in recent calls.",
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
                "Nothing worrying showed in your calls, but you haven't both "
                "checked in on one yet, so Diadi can't call it steady.",
            )
        ]
        return HealthResult(
            status=status,
            trend=_trend(records),
            reasons=reasons,
            talks_considered=len(window),
            signals=signals,
        )
    else:
        status, reasons = HealthStatus.STEADY, good

    if not scores:
        reasons.append(
            HealthReason(
                "check_in",
                "info",
                "No check-ins from both of you yet, so this rests only on what "
                "Diadi saw in the calls.",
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
