"""Confidence that a mitigation works *today*, computed from recorded outcomes.

It is the mean of a Beta posterior over weighted outcomes. Three things shrink what an
old outcome is worth:

* age: its weight halves every HALF_LIFE_DAYS
* newer attempts: each later attempt with the same fix multiplies it by OVERTAKEN_WEIGHT
* a recorded change to the component the mitigation acts on: it keeps CHANGE_WEIGHT

An untested mitigation therefore starts at the prior (33%), never at 0 or 100, and one
success is not enough to be called proven. A language model never sets this number.
"""

from __future__ import annotations

import statistics
from collections.abc import Sequence
from datetime import date

from app.models import Assessment, Band, Change, Incident, Mitigation, Trend

PRIOR_SUCCESS = 0.5
PRIOR_FAILURE = 1.0
PRIOR_MEAN = PRIOR_SUCCESS / (PRIOR_SUCCESS + PRIOR_FAILURE)
HALF_LIFE_DAYS = 90
CHANGE_WEIGHT = 0.25
OVERTAKEN_WEIGHT = 0.7


def band(confidence: int) -> Band:
    return "high" if confidence >= 70 else "medium" if confidence >= 50 else "low"


def _trend(attempts: Sequence[Incident]) -> Trend:
    if not attempts:
        return "untested"
    results = [a.outcome for a in attempts]
    if "success" not in results:
        return "failing"
    if results[-1] == "failure":
        return "weakening"
    if len(attempts) >= 3 and attempts[-1].mttr_minutes < attempts[0].mttr_minutes:
        return "improving"
    return "steady"


def assess(
    mitigation: Mitigation,
    attempts: Sequence[Incident],
    changes: Sequence[Change],
    today: date,
    *,
    proposed_by: Sequence[str] = (),
) -> Assessment:
    attempts = sorted(attempts, key=lambda a: (a.date, a.id))
    relevant = [c for c in changes if c.component and c.component == mitigation.component]
    good = bad = 0.0
    applied: set[str] = set()
    for newer, a in enumerate(reversed(attempts)):
        weight = 0.5 ** (max(0, (today - a.date).days) / HALF_LIFE_DAYS)
        weight *= OVERTAKEN_WEIGHT**newer
        # A same-day change is treated as earlier: the attempt already met the new system.
        later = [c for c in relevant if a.date < c.date <= today]
        if later:
            weight *= CHANGE_WEIGHT
            applied.update(c.id for c in later)
        if a.outcome == "success":
            good += weight
        else:
            bad += weight
    mean = (PRIOR_SUCCESS + good) / (PRIOR_SUCCESS + PRIOR_FAILURE + good + bad)
    confidence = round(100 * mean)
    minutes = [a.mttr_minutes for a in attempts if a.outcome == "success"]
    return Assessment(
        mitigation=mitigation,
        successes=len(minutes),
        failures=len(attempts) - len(minutes),
        confidence=confidence,
        band=band(confidence),
        trend=_trend(attempts),
        evidence_weight=round(good + bad, 2),
        incident_ids=[a.id for a in attempts],
        last_used=attempts[-1].date if attempts else None,
        median_success_minutes=round(statistics.median(minutes)) if minutes else None,
        change_ids=sorted(applied),
        proposed_by=list(proposed_by),
    )
