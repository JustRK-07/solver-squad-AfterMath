"""Diagnostician: propose the mitigation with the best overall track record.

It deliberately looks only at what has worked, as an engineer reading the runbook would.
Whether that record still holds is the Reviewer's question.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence

from app.models import Assessment


def track_record(a: Assessment) -> float:
    return (a.successes + 0.5) / (a.successes + a.failures + 1.5)


def propose(options: Sequence[Assessment], rejected: Collection[str]) -> Assessment | None:
    remaining = [a for a in options if a.mitigation.id not in rejected]
    if not remaining:
        return None
    return max(
        remaining,
        key=lambda a: (track_record(a), a.confidence, len(a.proposed_by), a.mitigation.id),
    )
