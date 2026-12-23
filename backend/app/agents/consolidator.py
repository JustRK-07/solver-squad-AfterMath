"""Consolidator: turn a pattern's incidents into one assessment per mitigation."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from datetime import date

from app.confidence import assess
from app.models import Assessment, Change, Incident, Mitigation
from app.retrieval import service_key


def consolidate(
    pattern: str,
    incidents: Sequence[Incident],
    mitigations: Mapping[str, Mitigation],
    changes: Sequence[Change],
    today: date,
) -> list[Assessment]:
    members = [i for i in incidents if i.pattern == pattern]
    attempts: dict[str, list[Incident]] = defaultdict(list)
    proposed: dict[str, list[str]] = defaultdict(list)
    for i in members:
        attempts[i.mitigation_id].append(i)
        if i.follow_up_id:
            proposed[i.follow_up_id].append(i.id)
    return [
        assess(mitigations[m], attempts[m], changes, today, proposed_by=proposed[m])
        for m in dict.fromkeys([*attempts, *proposed])
    ]


def same_problem(
    pattern: str, mitigation_id: str, service: str, incidents: Sequence[Incident]
) -> str | None:
    """Another pattern of this service that the same fix also resolved, if there is one.

    Two wordings of one problem start as two patterns. A shared cure on a shared service is
    the evidence that they are one.
    """
    key = service_key(service)
    others = Counter(
        i.pattern
        for i in incidents
        if i.pattern != pattern
        and i.outcome == "success"
        and i.mitigation_id == mitigation_id
        and service_key(i.service) == key
    )
    return others.most_common(1)[0][0] if others else None


def root_cause(pattern: str, incidents: Sequence[Incident]) -> str:
    """The newest root cause confirmed by a fix that worked, else the newest one written."""
    members = [i for i in incidents if i.pattern == pattern]
    worked = [i for i in members if i.outcome == "success"]
    newest = members[-1]
    # Failures after the last success mean the old explanation no longer covers the facts.
    return newest.root_cause if not worked or newest.outcome == "failure" else worked[-1].root_cause


def services(pattern: str, incidents: Sequence[Incident]) -> list[str]:
    return [
        s for s, _ in Counter(i.service for i in incidents if i.pattern == pattern).most_common()
    ]
