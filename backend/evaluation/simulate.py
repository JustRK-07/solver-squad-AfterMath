"""Does the memory reduce failed fixes when systems change underneath it?

Each simulated world has 12 kinds of incident with five possible fixes each. The hidden chance
that a fix works is set per world. For most kinds, the good fix dies partway through the year and
another takes over. Only some of those changes are written in the change log, and the log also
holds harmless changes. Every policy sees the same incidents and the same luck.
"""

from __future__ import annotations

import random
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

import numpy as np

from app.agents.recall import recall
from app.coordinator import Coordinator
from app.models import Incident, Mitigation, OutcomeRequest
from app.retrieval import Index
from app.store import Store

INCIDENTS = 150
FIXES = 5
START = date(2025, 1, 1)
_KINDS: list[tuple[str, list[str]]] = [
    ("Payments", ["503s with database connections at max", "Charge calls time out waiting for a DB connection", "Connection pool exhausted, latency over 8s"]),
    ("Gateway", ["TLS handshake errors for every client", "Browsers report an expired certificate", "HTTPS calls fail with certificate date invalid"]),
    ("Recommender", ["Worker pods OOMKilled in a loop", "Container memory climbs until it is killed", "CrashLoopBackOff with exit code 137 out of memory"]),
    ("Auth", ["Login 429 cascade in a traffic surge", "Sign-in throttled with too many requests 429", "Token endpoint rate limited, clients retrying 429"]),
    ("Orders", ["Stale order status, read replica lag 12s", "Replica lag makes new orders invisible", "Reads return outdated rows from the lagging replica"]),
    ("Events", ["Kafka consumer group lag growing on partitions", "Consumer rebalancing constantly, partitions stuck", "Event topic offset not advancing for the consumer"]),
    ("Edge", ["DNS lookups return NXDOMAIN", "Resolver timeouts, hostnames do not resolve", "DNS resolution failing in one region"]),
    ("Storage", ["Disk full on the node, writes rejected", "No space left on device while writing logs", "Disk usage 100 percent, volume read only"]),
    ("Cache", ["Redis evictions high and hit rate collapsed", "Cache stampede after redis flush, hit rate zero", "Redis hit rate dropped, evictions climbing"]),
    ("Search", ["Elasticsearch cluster red with unassigned shards", "Search shards unassigned, index health red", "Index shard allocation failing on the search cluster"]),
    ("Email", ["SMTP provider bouncing outbound mail", "Outbound mail deferred by the SMTP relay", "Password mails bounce at the mail relay"]),
    ("Scheduler", ["Nightly cron job ran twice", "Cron lock lost so the nightly job duplicated", "Scheduled cron run overlapped with itself"]),
]  # fmt: skip


@dataclass
class Event:
    kind: int
    day: date
    symptom: str
    # Shared luck: fix k works if luck[k] < its chance, whichever policy tries it.
    luck: list[float]
    order: list[int]


class World:
    def __init__(self, seed: int) -> None:
        rng = random.Random(seed)
        self.before: list[list[float]] = []
        self.after: list[list[float]] = []
        self.change_day: list[date | None] = []
        self.changes: list[tuple[date, str]] = []
        for k in range(len(_KINDS)):
            chance = [rng.uniform(0.0, 0.2) for _ in range(FIXES)]
            good, middling, successor = rng.sample(range(FIXES), 3)
            chance[good] = rng.uniform(0.8, 0.95)
            chance[middling] = rng.uniform(0.3, 0.6)
            later = list(chance)
            day = None
            if rng.random() < 0.6:
                later[good] = 0.05
                later[successor] = rng.uniform(0.8, 0.95)
                day = START + timedelta(days=rng.randint(110, 255))
                if rng.random() < 0.5:
                    self.changes.append((day, _component(k, good)))
            if rng.random() < 0.5:
                harmless = START + timedelta(days=rng.randint(30, 335))
                self.changes.append((harmless, _component(k, rng.randrange(FIXES))))
            self.before.append(chance)
            self.after.append(later)
            self.change_day.append(day)
        weights = [1 / (1 + 0.25 * i) for i in rng.sample(range(len(_KINDS)), len(_KINDS))]
        days = sorted(rng.randint(0, 364) for _ in range(INCIDENTS))
        self.events = [
            Event(
                kind := rng.choices(range(len(_KINDS)), weights)[0],
                START + timedelta(days=d),
                rng.choice(_KINDS[kind][1]) + f", noticed at {rng.randint(0, 23):02d} hours",
                [rng.random() for _ in range(FIXES)],
                rng.sample(range(FIXES), FIXES),
            )
            for d in days
        ]

    def chances(self, event: Event) -> list[float]:
        day = self.change_day[event.kind]
        return self.after[event.kind] if day and event.day >= day else self.before[event.kind]


def _component(kind: int, fix: int) -> str:
    return f"part-{kind}-{fix}"


def _title(kind: int, fix: int) -> str:
    return f"{_KINDS[kind][0]} fix {'ABCDE'[fix]}"


Policy = Callable[[World], Callable[[Event, list[int]], int | None]]


class _Memory:
    """A real Store and Coordinator, driven the way the API drives them."""

    def __init__(self, world: World, **switches: bool) -> None:
        self.today = START
        self.store = Store()
        self.team = Coordinator(self.store, lambda: self.today, **switches)
        with self.store._db:
            for k in range(len(_KINDS)):
                for f in range(FIXES):
                    self.store._put_mitigation(
                        Mitigation(id=f"{k}-{f}", title=_title(k, f), component=_component(k, f))
                    )
        self._pending = sorted(world.changes)

    def advance(self, day: date) -> None:
        self.today = day
        while self._pending and self._pending[0][0] <= day:
            when, component = self._pending.pop(0)
            self.store.add_change(when, component, "logged change")


def play(world: World, name: str) -> dict[str, float]:
    switches = {
        "aftermath": {},
        "no_change_log": {"use_changes": False},
        "no_merging": {"use_merging": False},
        "no_reviewer": {"use_reviewer": False},
    }
    baseline = {"use_merging": name == "copy_latest_merged"}
    memory = _Memory(world, **switches.get(name, baseline))
    attempts = wasted = first = 0
    late_attempts: list[int] = []
    seen_after: dict[int, int] = {}
    failed_before: dict[tuple[int, int], int] = {}
    for event in world.events:
        memory.advance(event.day)
        chances = world.chances(event)
        service = f"{_KINDS[event.kind // 2 * 2][0]} API"  # two kinds of incident per service
        tried: list[int] = []
        previous: str | None = None
        solved = False
        while not solved and len(tried) < FIXES:
            diagnosis = memory.team.diagnose(service, event.symptom, continues=previous)
            pick = _choose(name, memory, diagnosis, event, tried, chances)
            if pick is None:  # nothing remembered is trusted, so explore as an engineer would
                left = [f for f in event.order if f not in tried]
                shown = (
                    {o.assessment.mitigation.id: o.assessment.confidence for o in diagnosis.options}
                    if name in switches
                    else {}
                )
                # AfterMath lists what already failed: try something new first, then the least bad.
                pick = max(left, key=lambda f: shown.get(f"{event.kind}-{f}", 100))
            tried.append(pick)
            solved = event.luck[pick] < chances[pick]
            key = (event.kind, pick)
            if chances[pick] < 0.25 and failed_before.get(key):
                wasted += 1
            if not solved:
                failed_before[key] = failed_before.get(key, 0) + 1
            memory.team.record(
                OutcomeRequest(
                    diagnosis_id=diagnosis.id,
                    mitigation_id=f"{event.kind}-{pick}",
                    outcome="success" if solved else "failure",
                    mttr_minutes=30,
                )
            )
            previous = diagnosis.id
        attempts += len(tried)
        first += solved and len(tried) == 1
        day = world.change_day[event.kind]
        if day and event.day >= day and seen_after.get(event.kind, 0) < 5:
            seen_after[event.kind] = seen_after.get(event.kind, 0) + 1
            late_attempts.append(len(tried))
    memory.store.close()
    return {
        "attempts": attempts / INCIDENTS,
        "first_try": first / INCIDENTS,
        "repeated_bad": wasted / INCIDENTS,
        "after_change": float(np.mean(late_attempts)) if late_attempts else float("nan"),
    }


def _choose(
    name: str, memory: _Memory, diagnosis: Any, event: Event, tried: list[int], chances: list[float]
) -> int | None:
    if name == "no_memory":
        return None
    if name == "oracle":
        return max((f for f in range(FIXES) if f not in tried), key=lambda f: chances[f])
    if name.startswith("copy_"):
        incidents = memory.store.incidents()
        if not incidents:
            return None
        found = recall(Index(incidents).search(diagnosis.service, diagnosis.symptom))
        usable = [
            (h.similarity, h.incident) for h in found.hits if _usable(h.incident, event, tried)
        ]
        if name.startswith("copy_latest"):
            same = [i for i in incidents if i.pattern == found.pattern and _usable(i, event, tried)]
            return int(same[-1].mitigation_id.split("-")[1]) if same else None
        return int(usable[0][1].mitigation_id.split("-")[1]) if usable else None
    chosen = diagnosis.recommended
    if chosen is None or not chosen.mitigation.id.startswith(f"{event.kind}-"):
        return None
    return int(chosen.mitigation.id.split("-")[1])


def _usable(incident: Incident, event: Event, tried: Iterable[int]) -> bool:
    kind, fix = map(int, incident.mitigation_id.split("-"))
    return incident.outcome == "success" and kind == event.kind and fix not in tried


POLICIES = {
    "no_memory": "No memory: try fixes in random order",
    "copy_similar": "Copy the fix from the most similar past success",
    "copy_latest": "Copy the latest success for this kind of incident",
    "copy_latest_merged": "Copy the latest success, using AfterMath's merged patterns",
    "no_reviewer": "AfterMath without the Reviewer",
    "no_merging": "AfterMath without merging patterns",
    "no_change_log": "AfterMath without the change log",
    "aftermath": "AfterMath, full team",
    "oracle": "Perfect knowledge (upper limit)",
}


def play_all(seed: int) -> dict[str, dict[str, float]]:
    world = World(seed)
    return {name: play(world, name) for name in POLICIES}


def summarise(worlds: list[dict[str, dict[str, float]]]) -> dict[str, Any]:
    rng = np.random.default_rng(0)
    table: dict[str, Any] = {}
    full = np.array([w["aftermath"]["attempts"] for w in worlds])
    for name, label in POLICIES.items():
        row: dict[str, Any] = {"label": label}
        for metric in ("attempts", "first_try", "repeated_bad", "after_change"):
            row[metric] = round(float(np.nanmean([w[name][metric] for w in worlds])), 3)
        gap = np.array([w[name]["attempts"] for w in worlds]) - full
        means = rng.choice(gap, (5000, len(gap))).mean(axis=1)
        row["extra_attempts_vs_full"] = round(float(gap.mean()), 3)
        row["extra_attempts_ci95"] = [round(float(x), 3) for x in np.percentile(means, [2.5, 97.5])]
        table[name] = row
    return {"worlds": len(worlds), "incidents_per_world": INCIDENTS, "policies": table}
