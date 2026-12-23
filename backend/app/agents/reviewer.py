"""Reviewer: independently try to reject a proposal before an engineer sees it."""

from __future__ import annotations

import re
from collections.abc import Collection, Mapping, Sequence

from app.confidence import PRIOR_MEAN
from app.models import Assessment, Change, Incident


def review(
    proposal: Assessment,
    incidents: Mapping[str, Incident],
    changes: Sequence[Change],
    others: Sequence[Assessment] = (),
) -> list[str]:
    """Reasons to veto. An empty list means the proposal stands."""
    attempts = [incidents[i] for i in proposal.incident_ids]
    failed = [a for a in attempts if a.outcome == "failure"]
    reasons = []
    component = proposal.mitigation.component
    relevant = [c for c in changes if component and c.component == component]
    if relevant:
        change = max(relevant, key=lambda c: (c.date, c.id))
        since = [a for a in attempts if a.date >= change.date]
        if proposal.successes and since and all(a.outcome == "failure" for a in since):
            reasons.append(
                f"It has failed every time since {change.id} on {change.date} ({_ids(since)})."
            )
    weak = not proposal.successes or proposal.confidence < round(100 * PRIOR_MEAN)
    if failed and weak and not reasons:
        reasons.append(
            f"Recent failures ({_ids(failed)}) leave it less likely to work than an untested fix."
            if proposal.successes
            else f"It has only ever failed here ({_ids(failed)})."
        )
    better = max(others, key=lambda a: a.confidence, default=None)
    if not reasons and better and better.confidence > proposal.confidence:
        reasons.append(
            f"“{better.mitigation.title}” has stronger evidence today: "
            f"{better.confidence}% against {proposal.confidence}%."
        )
    return reasons


def _ids(incidents: Sequence[Incident]) -> str:
    return ", ".join(i.id for i in incidents)


def uncited(text: str, allowed: Collection[str]) -> list[str]:
    """Incident ids in generated text that were never part of the evidence."""
    return sorted(set(re.findall(r"\bINC-\d+\b", text)) - set(allowed))
