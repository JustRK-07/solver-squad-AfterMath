from __future__ import annotations

from datetime import date

import httpx
import pytest

from app.agents.triage import triage
from app.config import Settings
from app.coordinator import Coordinator, InvalidOutcome, NotFound
from app.integrations import HindsightMirror, IntegrationError, SummaryWriter
from app.models import Diagnosis, OutcomeRequest
from app.store import DuplicateOutcome, Store

AUTH = ("Auth Service", "Login 429 cascade during a traffic surge")
OOM = ("rec-worker", "Worker pods OOMKilled in a loop; job queue backing up")


def outcome(diagnosis: Diagnosis, **values) -> OutcomeRequest:
    return OutcomeRequest(
        **{"diagnosis_id": diagnosis.id, "outcome": "success", "mttr_minutes": 12, **values}
    )


def status(diagnosis: Diagnosis) -> dict[str, str]:
    return {o.assessment.mitigation.id: o.status for o in diagnosis.options}


def test_reviewer_overrules_a_fix_that_a_change_broke(team: Coordinator) -> None:
    d = team.diagnose(*AUTH)
    assert status(d) == {"shed-envoy": "recommended", "shed-legacy-gateway": "vetoed"}
    assert d.verdict == "untested"
    speakers = [t.agent for t in d.trace]
    assert speakers.count("Diagnostician") == speakers.count("Reviewer") == 2
    assert "CHG-001" in d.summary and "INC-009" in d.summary


def test_a_fix_that_only_failed_is_never_recommended(team: Coordinator) -> None:
    d = team.diagnose(*OOM)
    assert d.recommended.mitigation.id == "bound-cache-lru"
    assert status(d)["restart-pods"] != "recommended"


def test_recorded_outcomes_change_the_next_diagnosis(team: Coordinator) -> None:
    scores = []
    for _ in range(3):
        d = team.diagnose(*AUTH)
        scores.append(d.recommended.confidence)
        team.record(outcome(d, mitigation_id="shed-envoy"))
    final = team.diagnose(*AUTH)
    assert scores == sorted(set(scores))
    assert final.verdict == "proven"


def test_repeated_failures_leave_no_safe_fix(team: Coordinator) -> None:
    for _ in range(3):
        d = team.diagnose(*AUTH)
        team.record(outcome(d, mitigation_id="shed-envoy", outcome="failure"))
    d = team.diagnose(*AUTH)
    assert d.verdict == "no_safe_fix"
    assert d.recommended is None and d.checklist
    assert set(status(d).values()) == {"vetoed"}


def test_continuing_does_not_repeat_a_failed_fix(team: Coordinator) -> None:
    for _ in range(4):
        team.record(outcome(team.diagnose(*OOM), mitigation_id="bound-cache-lru"))
    first = team.diagnose(*OOM)
    team.record(outcome(first, mitigation_id="bound-cache-lru", outcome="failure"))
    second = team.diagnose(*OOM, continues=first.id)
    assert status(second)["bound-cache-lru"] == "vetoed"
    third = team.diagnose(*OOM, continues=second.id)
    assert third.tried == ["bound-cache-lru"]
    assert status(team.diagnose(*OOM))["bound-cache-lru"] == "recommended"


def test_new_incident_is_learned(team: Coordinator) -> None:
    alert = ("Events", "Kafka partitions offline after a broker upgrade")
    d = team.diagnose(*alert)
    assert d.verdict == "novel" and not d.options and d.checklist
    team.record(outcome(d, new_fix="Reassign partitions", outcome="failure"))
    team.record(outcome(d, new_fix="Roll back the broker", root_cause="Bad broker version"))
    again = team.diagnose("events-prod", "Kafka partitions went offline")
    assert again.recommended.mitigation.title == "Roll back the broker"
    assert again.root_cause == "Bad broker version"
    assert len({i.pattern for i in team.store.incidents()}) == 6


def test_a_shared_cure_merges_two_wordings(team: Coordinator) -> None:
    d = team.diagnose("Auth Service", "Mobile app cannot open sessions at noon")
    assert d.verdict == "novel"
    result = team.record(outcome(d, mitigation_id="shed-legacy-gateway"))
    assert result.incident.pattern == "auth-429-surge"
    assert "merge patterns" in [t.action for t in result.trace]
    assert team.diagnose("Auth Service", "Mobile app cannot open sessions").pattern == (
        "auth-429-surge"
    )


def test_no_merge_across_services(team: Coordinator) -> None:
    d = team.diagnose("Email", "Outbound messages bounce")
    result = team.record(outcome(d, mitigation_id="shed-legacy-gateway"))
    assert result.incident.pattern != "auth-429-surge"


def test_memory_off_offers_no_fix(team: Coordinator) -> None:
    d = team.diagnose(*AUTH, use_memory=False)
    assert d.verdict == "no_memory" and not d.options and not d.citations


def test_bad_outcomes_are_refused(team: Coordinator) -> None:
    d = team.diagnose(*AUTH)
    with pytest.raises(InvalidOutcome):
        team.record(outcome(d))
    with pytest.raises(InvalidOutcome):
        team.record(outcome(d, mitigation_id="nope"))
    with pytest.raises(NotFound):
        team.record(
            OutcomeRequest(diagnosis_id="x", new_fix="y", outcome="success", mttr_minutes=1)
        )
    team.record(outcome(d, mitigation_id="shed-envoy"))
    with pytest.raises(DuplicateOutcome):
        team.record(outcome(d, mitigation_id="shed-envoy"))


def test_failed_write_leaves_nothing_behind(team: Coordinator) -> None:
    d = team.diagnose(*AUTH)
    team.record(outcome(d, new_fix="Brand new fix"))
    count = len(team.store.incidents())
    with pytest.raises(DuplicateOutcome):
        team.record(outcome(d, new_fix="brand NEW fix"))
    assert len(team.store.incidents()) == count


def test_memory_survives_a_restart(tmp_path) -> None:
    path = str(tmp_path / "m.db")
    first = Store(path)
    first.seed(Settings().seed_path)
    team = Coordinator(first, lambda: date(2026, 6, 7))
    team.record(outcome(team.diagnose(*AUTH), mitigation_id="shed-envoy"))
    first.close()
    second = Store(path)
    d = Coordinator(second, lambda: date(2026, 6, 7)).diagnose(*AUTH)
    assert d.recommended.successes == 1
    second.close()


@pytest.mark.parametrize(
    ("text", "severity"),
    [
        ("All requests failing across every service", "critical"),
        ("API returns 503s", "high"),
        ("Order page looks odd", "medium"),
    ],
)
def test_triage_severity(text: str, severity: str) -> None:
    assert triage(text).severity == severity


# ── optional outside services ────────────────────────────────────────────────
def writer(reply: httpx.Response) -> SummaryWriter:
    return SummaryWriter(
        Settings(openai_api_key="test"),
        httpx.Client(transport=httpx.MockTransport(lambda _: reply)),
    )


def said(text: str) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": text}}]})


@pytest.mark.parametrize(
    ("reply", "source"),
    [
        (said("Shed load at Envoy (INC-009)."), "llm"),
        (said("Restart it, as in INC-777."), "rules"),
        (said(""), "rules"),
        (httpx.Response(500), "rules"),
        (httpx.Response(200, json={}), "rules"),
    ],
)
def test_language_model_can_phrase_but_not_decide(store, reply, source: str) -> None:
    plain = Coordinator(store, lambda: date(2026, 6, 7)).diagnose(*AUTH)
    d = Coordinator(store, lambda: date(2026, 6, 7), writer(reply)).diagnose(*AUTH)
    assert d.summary_source == source
    assert status(d) == status(plain)
    assert "INC-777" not in d.summary


class FakeBank:
    def __init__(self, texts: list[str], broken: bool = False) -> None:
        self.texts, self.broken, self.kept, self.closed = texts, broken, [], 0

    def recall(self, **_):
        if self.broken:
            raise ConnectionError
        return type("R", (), {"results": [type("T", (), {"text": t}) for t in self.texts]})

    def retain(self, **values):
        if self.broken:
            raise ConnectionError
        self.kept.append(values)

    def close(self) -> None:
        self.closed += 1


def test_hindsight_receives_outcomes_and_failures_are_visible(store) -> None:
    config = Settings(hindsight_bank_id="b")
    bank = FakeBank(["INC-009 then INC-010", "INC-009"])
    mirror = HindsightMirror(config, lambda: bank)
    assert mirror.recall("x") == ["INC-009", "INC-010"]
    team = Coordinator(store, lambda: date(2026, 6, 7), mirror=mirror)
    team.record(outcome(team.diagnose(*AUTH), mitigation_id="shed-envoy"))
    assert bank.kept[0]["metadata"] == {"incident_id": "INC-012"} and bank.closed == 3

    down = HindsightMirror(config, lambda: FakeBank([], broken=True))
    team = Coordinator(store, lambda: date(2026, 6, 7), mirror=down)
    d = team.diagnose(*AUTH)
    assert "Only local memory was searched" in d.warnings[0]
    result = team.record(outcome(d, mitigation_id="shed-envoy"))
    assert "local copy is safe" in result.trace[-1].detail


def test_hindsight_without_its_package_says_so(monkeypatch) -> None:
    monkeypatch.setitem(__import__("sys").modules, "hindsight_client", None)
    with pytest.raises(IntegrationError, match="not installed"):
        HindsightMirror(Settings(hindsight_base_url="https://bank.invalid"))
