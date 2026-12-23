from __future__ import annotations

from datetime import date, timedelta

import pytest

from app.agents.recall import recall
from app.confidence import PRIOR_MEAN, assess
from app.models import Change, Incident, Mitigation
from app.retrieval import Index, service_key, words

TODAY = date(2026, 6, 7)
FIX = Mitigation(id="fix", title="Fix", component="ingress")


def attempt(n: int, outcome: str, days_ago: int) -> Incident:
    return Incident(
        id=f"INC-{n:03d}", service="S", symptom="s", pattern="p", root_cause="r",
        mitigation_id="fix", outcome=outcome, mttr_minutes=10,
        date=TODAY - timedelta(days=days_ago),
    )  # fmt: skip


def score(*attempts: Incident, changes: tuple[Change, ...] = ()) -> int:
    return assess(FIX, attempts, changes, TODAY).confidence


def test_untested_fix_sits_at_the_prior() -> None:
    result = assess(FIX, [], [], TODAY)
    assert result.confidence == round(100 * PRIOR_MEAN)
    assert result.trend == "untested"


def test_one_success_is_not_proof_but_several_are() -> None:
    assert assess(FIX, [attempt(1, "success", 0)], [], TODAY).band == "medium"
    assert score(*[attempt(n, "success", 0) for n in range(5)]) >= 70


def test_newer_outcomes_count_more_than_older_ones() -> None:
    declined = score(attempt(1, "success", 10), attempt(2, "failure", 1))
    recovered = score(attempt(1, "failure", 10), attempt(2, "success", 1))
    assert declined < recovered


def test_evidence_fades_towards_the_prior() -> None:
    fresh, old = score(attempt(1, "success", 0)), score(attempt(1, "success", 900))
    assert fresh > old == round(100 * PRIOR_MEAN)


@pytest.mark.parametrize(
    ("component", "days_ago", "discounted"),
    [("ingress", 5, True), ("database", 5, False), ("ingress", 20, False), ("ingress", -3, False)],
)
def test_only_a_later_change_to_the_same_component_discounts(
    component: str, days_ago: int, discounted: bool
) -> None:
    change = Change(
        id="CHG-001", date=TODAY - timedelta(days=days_ago), component=component, description="d"
    )
    result = assess(FIX, [attempt(1, "success", 10)], [change], TODAY)
    assert bool(result.change_ids) is discounted
    assert (result.confidence < score(attempt(1, "success", 10))) is discounted


def test_service_names_are_normalised() -> None:
    assert service_key("Auth Service") == service_key("auth-service-prod") == "auth"
    assert service_key("Service") == "service"


def test_different_words_for_one_thing_match() -> None:
    assert set(words("SSL certificates")) == set(words("tls certs"))


@pytest.mark.parametrize(
    ("symptom", "pattern"),
    [
        ("Worker pods OOMKilled in a loop", "worker-memory-leak"),
        ("Login returns 429 during a surge", "auth-429-surge"),
        ("TLS handshake errors for all clients", "cert-expiry"),
        ("Kafka partitions offline after a broker upgrade", None),
        ("", None),
    ],
)
def test_recall_matches_or_abstains(store, symptom: str, pattern: str | None) -> None:
    assert recall(Index(store.incidents()).search("Any", symptom)).pattern == pattern


def test_matching_service_alone_is_not_a_match(store) -> None:
    hits = Index(store.incidents()).search("Auth Service", "quarterly report has a typo")
    assert recall(hits).pattern is None


def test_empty_memory_recalls_nothing() -> None:
    assert recall(Index([]).search("Any", "Login 429")).pattern is None


def test_remote_ids_cannot_invent_a_match(store) -> None:
    hits = Index(store.incidents()).search("Any", "Kafka partitions offline")
    assert recall(hits, ["INC-001", "INC-999"]).pattern is None
