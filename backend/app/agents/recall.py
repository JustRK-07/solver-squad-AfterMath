"""Recall: find the past pattern this incident belongs to, or say that it is new."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass

from app.retrieval import MATCH_THRESHOLD, Hit

_TOP_K = 5
_REMOTE_BONUS = 0.05  # at most; an outside memory can reorder close matches, not invent one


@dataclass(frozen=True)
class Recall:
    pattern: str | None
    strength: float
    hits: list[Hit]


def recall(hits: Sequence[Hit], remote_ids: Sequence[str] = ()) -> Recall:
    """Choose a pattern from the nearest incidents.

    A pattern scores its best hit plus a small amount for further hits, so one close match
    beats several vague ones.
    """
    bonus = {i: _REMOTE_BONUS / (rank + 1) for rank, i in enumerate(remote_ids)}
    ranked = sorted(
        (
            Hit(h.incident, min(1.0, h.similarity + bonus.get(h.incident.id, 0)), h.shared_terms)
            if h.similarity >= MATCH_THRESHOLD
            else h
            for h in hits
        ),
        key=lambda h: (-h.similarity, h.incident.id),
    )
    near = [h for h in ranked[:_TOP_K] if h.similarity >= MATCH_THRESHOLD]
    if not near:
        return Recall(None, ranked[0].similarity if ranked else 0.0, [])
    groups: dict[str, list[float]] = defaultdict(list)
    for h in near:
        groups[h.incident.pattern].append(h.similarity)
    best = max(groups, key=lambda p: (groups[p][0] + 0.1 * sum(groups[p][1:]), p))
    return Recall(best, groups[best][0], near)
