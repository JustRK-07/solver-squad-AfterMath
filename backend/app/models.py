"""Domain records and the camelCase API contract."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from pydantic.alias_generators import to_camel

Outcome = Literal["success", "failure"]
Band = Literal["high", "medium", "low"]
Trend = Literal["untested", "improving", "steady", "weakening", "failing"]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class Camel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


# ── stored records ───────────────────────────────────────────────────────────
class Mitigation(Camel):
    id: str
    title: str
    steps: list[str] = Field(default_factory=list)
    component: str = ""


class Incident(Camel):
    """One attempt to fix one incident, and how it went."""

    id: str
    service: str
    symptom: str
    pattern: str
    root_cause: str
    mitigation_id: str
    outcome: Outcome
    mttr_minutes: int
    date: date
    lesson: str = ""
    follow_up_id: str | None = None
    diagnosis_id: str | None = None


class Change(Camel):
    id: str
    date: date
    component: str
    description: str


# ── requests ─────────────────────────────────────────────────────────────────
class DiagnoseRequest(Camel):
    service: ShortText
    symptom: Text
    use_memory: bool = True
    # The previous diagnosis of the same ongoing incident, so failed fixes are not repeated.
    continues: ShortText | None = None


class OutcomeRequest(Camel):
    diagnosis_id: ShortText
    mitigation_id: ShortText | None = None
    new_fix: Text | None = None
    root_cause: Text | None = None
    outcome: Outcome
    mttr_minutes: int = Field(ge=1, le=7 * 24 * 60)
    notes: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] = ""


class ChangeRequest(Camel):
    component: ShortText
    description: Text


# ── responses ────────────────────────────────────────────────────────────────
class Recalled(Camel):
    incident_id: str
    service: str
    symptom: str
    pattern: str
    outcome: Outcome
    date: date
    mttr_minutes: int
    similarity: float
    shared_terms: list[str]


class Assessment(Camel):
    """What memory says about one mitigation, today."""

    mitigation: Mitigation
    successes: int
    failures: int
    confidence: int
    band: Band
    trend: Trend
    evidence_weight: float
    incident_ids: list[str]
    last_used: date | None
    median_success_minutes: int | None
    change_ids: list[str] = Field(default_factory=list)
    proposed_by: list[str] = Field(default_factory=list)


class Option(Camel):
    assessment: Assessment
    status: Literal["recommended", "vetoed", "alternative"]
    reasons: list[str] = Field(default_factory=list)


class TraceStep(Camel):
    agent: str
    action: str
    detail: str
    duration_ms: float
    data: dict[str, Any] = Field(default_factory=dict)


class Diagnosis(Camel):
    id: str
    service: str
    symptom: str
    use_memory: bool
    severity: Literal["critical", "high", "medium"]
    signals: list[str]
    verdict: Literal["proven", "tentative", "untested", "no_safe_fix", "novel", "no_memory"]
    pattern: str | None
    match_strength: float
    root_cause: str | None
    options: list[Option]
    recalled: list[Recalled]
    citations: list[str]
    warnings: list[str]
    summary: str
    summary_source: Literal["rules", "llm"]
    checklist: list[str]
    tried: list[str] = Field(default_factory=list)
    trace: list[TraceStep]

    @property
    def recommended(self) -> Assessment | None:
        return next((o.assessment for o in self.options if o.status == "recommended"), None)


class OutcomeResult(Camel):
    incident: Incident
    before: Assessment | None
    after: Assessment
    trace: list[TraceStep]


class PatternMemory(Camel):
    pattern: str
    root_cause: str
    services: list[str]
    incidents: list[Incident]
    assessments: list[Assessment]
