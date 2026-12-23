"""Coordinator: runs the agents in order and keeps a trace of what each one did."""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import date
from typing import Any

from app.agents.consolidator import consolidate, root_cause, same_problem, services
from app.agents.diagnostician import propose
from app.agents.recall import Recall, recall
from app.agents.reviewer import review, uncited
from app.agents.triage import triage
from app.confidence import assess
from app.integrations import HindsightMirror, IntegrationError, SummaryWriter
from app.models import (
    Assessment,
    Change,
    Diagnosis,
    Incident,
    Mitigation,
    Option,
    OutcomeRequest,
    OutcomeResult,
    PatternMemory,
    Recalled,
    TraceStep,
)
from app.retrieval import Index
from app.store import Store, slug

_CHECKLIST = [
    "Check what changed in the last 24 hours: deploys, config, certificates, traffic.",
    "Compare error rate, latency and saturation with a normal hour.",
    "Decide whether a rollback is safe before trying anything new.",
    "Page the service owner and write down each step you try.",
]


class NotFound(Exception):
    pass


class InvalidOutcome(Exception):
    pass


class _Trace:
    def __init__(self) -> None:
        self.steps: list[TraceStep] = []

    @contextmanager
    def step(self, agent: str, action: str) -> Iterator[dict[str, Any]]:
        started = time.perf_counter()
        note: dict[str, Any] = {"detail": ""}
        yield note
        self.steps.append(
            TraceStep(
                agent=agent,
                action=action,
                detail=note.pop("detail"),
                duration_ms=round((time.perf_counter() - started) * 1000, 2),
                data=note,
            )
        )


class Coordinator:
    def __init__(
        self,
        store: Store,
        today: Callable[[], date],
        writer: SummaryWriter | None = None,
        mirror: HindsightMirror | None = None,
        *,
        use_reviewer: bool = True,
        use_changes: bool = True,
        use_merging: bool = True,
    ) -> None:
        self.store = store
        self._today = today
        self._writer = writer
        self._mirror = mirror
        # The switches exist for the ablations in evaluation/simulate.py.
        self._use_reviewer = use_reviewer
        self._use_changes = use_changes
        self._use_merging = use_merging

    # ── diagnose ────────────────────────────────────────────────────────────
    def diagnose(
        self,
        service: str,
        symptom: str,
        use_memory: bool = True,
        continues: str | None = None,
    ) -> Diagnosis:
        tried = self._tried(continues) if continues else []
        trace = _Trace()
        with trace.step("Triage", "read the alert") as note:
            facts = triage(symptom)
            note["detail"] = f"Severity {facts.severity}. " + (
                f"Signals: {', '.join(facts.signals)}." if facts.signals else "No known signals."
            )
        base = {
            "id": f"DGN-{uuid.uuid4().hex[:10]}",
            "service": service,
            "symptom": symptom,
            "use_memory": use_memory,
            "severity": facts.severity,
            "signals": facts.signals,
            "tried": tried,
        }
        diagnosis = (
            self._with_memory(base, trace) if use_memory else self._without_memory(base, trace)
        )
        self.store.save_diagnosis(diagnosis)
        return diagnosis

    def _without_memory(self, base: dict[str, Any], trace: _Trace) -> Diagnosis:
        return self._empty(
            base, trace, "no_memory", 0.0, "Memory is off, so this is only a general checklist."
        )

    @staticmethod
    def _empty(
        base: dict[str, Any], trace: _Trace, verdict: str, strength: float, summary: str
    ) -> Diagnosis:
        return Diagnosis(
            **base,
            verdict=verdict,
            pattern=None,
            match_strength=round(strength, 3),
            root_cause=None,
            options=[],
            recalled=[],
            citations=[],
            warnings=[],
            summary=summary,
            summary_source="rules",
            checklist=_CHECKLIST,
            trace=trace.steps,
        )

    def _with_memory(self, base: dict[str, Any], trace: _Trace) -> Diagnosis:
        incidents = self.store.incidents()
        changes = self._changes()
        warnings: list[str] = []

        found = self._recall(base, incidents, trace, warnings)
        if found.pattern is None:
            summary = "Nothing in memory is similar enough. Treat this as a new kind of incident."
            result = self._empty(base, trace, "novel", found.strength, summary)
            return result.model_copy(update={"warnings": warnings})

        with trace.step("Consolidator", "weigh past outcomes") as note:
            options = consolidate(
                found.pattern, incidents, self.store.mitigations(), changes, self._today()
            )
            note["detail"] = "; ".join(
                f"{a.mitigation.title}: {a.successes} worked, {a.failures} failed, "
                f"{a.confidence}% today"
                for a in options
            )

        chosen, vetoes = self._debate(options, incidents, changes, trace, base["tried"])
        cause = root_cause(found.pattern, incidents)
        verdict = _verdict(chosen)
        if chosen and chosen.change_ids:
            warnings.append(
                f"{', '.join(chosen.change_ids)} changed what this fix acts on, "
                "so older successes count for less."
            )
        if verdict == "untested":
            warnings.append("This fix has never been tried here. Test it on one instance first.")

        cited = sorted({i for a in options for i in (*a.incident_ids, *a.proposed_by)})
        summary = _summary(verdict, chosen, vetoes, options, cause)
        summary, source = self._phrase(base, summary, cited, trace, warnings)
        ordered = sorted(
            options,
            key=lambda a: (a is not chosen, a.mitigation.id in vetoes, -a.confidence),
        )
        return Diagnosis(
            **base,
            verdict=verdict,
            pattern=found.pattern,
            match_strength=round(found.strength, 3),
            root_cause=cause,
            options=[
                Option(
                    assessment=a,
                    status="recommended"
                    if a is chosen
                    else "vetoed"
                    if a.mitigation.id in vetoes
                    else "alternative",
                    reasons=vetoes.get(a.mitigation.id, []),
                )
                for a in ordered
            ],
            recalled=[
                Recalled(
                    incident_id=h.incident.id,
                    service=h.incident.service,
                    symptom=h.incident.symptom,
                    pattern=h.incident.pattern,
                    outcome=h.incident.outcome,
                    date=h.incident.date,
                    mttr_minutes=h.incident.mttr_minutes,
                    similarity=round(h.similarity, 3),
                    shared_terms=h.shared_terms,
                )
                for h in found.hits
            ],
            citations=cited,
            warnings=warnings,
            summary=summary,
            summary_source=source,
            checklist=_CHECKLIST if chosen is None else [],
            trace=trace.steps,
        )

    def _recall(
        self,
        base: dict[str, Any],
        incidents: list[Incident],
        trace: _Trace,
        warnings: list[str],
    ) -> Recall:
        with trace.step("Recall", "search memory") as note:
            remote: list[str] = []
            source = "local memory"
            if self._mirror:
                try:
                    remote = self._mirror.recall(base["symptom"])
                    source = "local memory and Hindsight"
                except IntegrationError as error:
                    warnings.append(f"{error}. Only local memory was searched.")
            found = recall(Index(incidents).search(base["service"], base["symptom"]), remote)
            note["detail"] = f"Searched {len(incidents)} incidents in {source}. " + (
                f"Best match: {found.pattern} ({found.strength:.0%} similar)."
                if found.pattern
                else f"Closest was only {found.strength:.0%} similar, so this counts as new."
            )
        return found

    def _debate(
        self,
        options: list[Assessment],
        incidents: list[Incident],
        changes: list[Change],
        trace: _Trace,
        tried: list[str],
    ) -> tuple[Assessment | None, dict[str, list[str]]]:
        """Diagnostician proposes, Reviewer objects, until a proposal survives or none is left."""
        by_id = {i.id: i for i in incidents}
        offered = {a.mitigation.id for a in options}
        vetoes = {m: ["It already failed during this incident."] for m in tried if m in offered}
        while True:
            with trace.step("Diagnostician", "propose a fix") as note:
                proposal = propose(options, vetoes)
                if proposal is None:
                    note["detail"] = "No fix is left to propose."
                    return None, vetoes
                note["detail"] = (
                    f"{proposal.mitigation.title}: "
                    f"{proposal.successes} of {proposal.successes + proposal.failures} worked."
                    if proposal.incident_ids
                    else f"{proposal.mitigation.title}: never tried, "
                    f"suggested after {', '.join(proposal.proposed_by)}."
                )
            if not self._use_reviewer:
                return proposal, vetoes
            with trace.step("Reviewer", "challenge the proposal") as note:
                reasons = review(
                    proposal,
                    by_id,
                    changes,
                    [a for a in options if a is not proposal and a.mitigation.id not in vetoes],
                )
                note["vetoed"] = bool(reasons)
                note["detail"] = "Vetoed. " + " ".join(reasons) if reasons else "No objection."
            if not reasons:
                return proposal, vetoes
            vetoes[proposal.mitigation.id] = reasons

    def _phrase(
        self,
        base: dict[str, Any],
        summary: str,
        cited: list[str],
        trace: _Trace,
        warnings: list[str],
    ) -> tuple[str, str]:
        if not self._writer:
            return summary, "rules"
        with trace.step("Writer", "phrase the summary") as note:
            try:
                text = self._writer.write(
                    f"Service: {base['service']}\nSymptom: {base['symptom']}\nDecision: {summary}\n"
                    f"Evidence: {', '.join(cited)}"
                )
            except IntegrationError as error:
                note["detail"] = f"{error}. Using the rule-based summary."
                warnings.append(note["detail"])
                return summary, "rules"
            invented = uncited(text, cited)
            if invented:
                note["detail"] = f"Rejected: cited {', '.join(invented)}, which is not evidence."
                return summary, "rules"
            note["detail"] = "Accepted. The decision itself was not up for change."
        return text, "llm"

    def _tried(self, diagnosis_id: str) -> list[str]:
        previous = self.store.diagnosis(diagnosis_id)
        if previous is None:
            raise NotFound("Unknown diagnosis.")
        failed = [
            i.mitigation_id
            for i in self.store.incidents()
            if i.diagnosis_id == diagnosis_id and i.outcome == "failure"
        ]
        return list(dict.fromkeys([*previous.tried, *failed]))

    # ── learn ───────────────────────────────────────────────────────────────
    def record(self, request: OutcomeRequest) -> OutcomeResult:
        diagnosis = self.store.diagnosis(request.diagnosis_id)
        if diagnosis is None:
            raise NotFound("Unknown diagnosis.")
        if bool(request.mitigation_id) == bool(request.new_fix):
            raise InvalidOutcome("Give either mitigationId or newFix.")
        trace = _Trace()
        known = self.store.mitigations()
        added: Mitigation | None = None
        if request.new_fix:
            mitigation = next(
                (m for m in known.values() if slug(m.title) == slug(request.new_fix)), None
            )
            if mitigation is None:
                mitigation = added = Mitigation(
                    id=_unused(slug(request.new_fix), known),
                    title=request.new_fix,
                    steps=[request.new_fix],
                )
        else:
            found = known.get(request.mitigation_id or "")
            if found is None:
                raise InvalidOutcome("Unknown mitigationId.")
            mitigation = found

        pattern = diagnosis.pattern or self._new_pattern(diagnosis)
        before = self._assess(pattern, mitigation) if not added else None
        with trace.step("Recorder", "store the outcome") as note:
            saved = self.store.record(
                Incident(
                    id="",
                    service=diagnosis.service,
                    symptom=diagnosis.symptom,
                    pattern=pattern,
                    root_cause=request.root_cause or diagnosis.root_cause or "Not yet known.",
                    mitigation_id=mitigation.id,
                    outcome=request.outcome,
                    mttr_minutes=request.mttr_minutes,
                    date=self._today(),
                    lesson=request.notes,
                    diagnosis_id=diagnosis.id,
                ),
                added,
            )
            note["detail"] = f"Saved {saved.id} under {pattern}."
        pattern = self._merge(saved, trace)
        saved = saved.model_copy(update={"pattern": pattern})
        with trace.step("Consolidator", "update the assessment") as note:
            after = self._assess(pattern, mitigation)
            note["detail"] = (
                f"{mitigation.title}: "
                + (f"{before.confidence}% → " if before else "new, now ")
                + f"{after.confidence}%."
            )
        if self._mirror:
            with trace.step("Recorder", "copy to Hindsight") as note:
                try:
                    self._mirror.retain(saved, mitigation.title)
                    note["detail"] = "Copied."
                except IntegrationError as error:
                    note["detail"] = f"{error}. The local copy is safe."
        return OutcomeResult(incident=saved, before=before, after=after, trace=trace.steps)

    def _merge(self, saved: Incident, trace: _Trace) -> str:
        if not self._use_merging or saved.outcome != "success":
            return saved.pattern
        target = same_problem(
            saved.pattern, saved.mitigation_id, saved.service, self.store.incidents()
        )
        if target is None:
            return saved.pattern
        with trace.step("Consolidator", "merge patterns") as note:
            moved = self.store.merge_pattern(saved.pattern, target)
            note["detail"] = (
                f"The same fix resolved both, so {saved.pattern} joined {target} "
                f"({moved} incident{'s' if moved != 1 else ''} moved)."
            )
        return target

    def _new_pattern(self, diagnosis: Diagnosis) -> str:
        """A second attempt on the same new incident joins the pattern the first one created."""
        incidents = self.store.incidents()
        for i in incidents:
            if i.diagnosis_id == diagnosis.id:
                return i.pattern
        return _unused(slug(diagnosis.symptom), {i.pattern for i in incidents})

    def _assess(self, pattern: str, mitigation: Mitigation) -> Assessment:
        members = [i for i in self.store.incidents() if i.pattern == pattern]
        return assess(
            mitigation,
            [i for i in members if i.mitigation_id == mitigation.id],
            self._changes(),
            self._today(),
            proposed_by=[i.id for i in members if i.follow_up_id == mitigation.id],
        )

    def _changes(self) -> list[Change]:
        return self.store.changes() if self._use_changes else []

    # ── browse ──────────────────────────────────────────────────────────────
    def memory(self) -> list[PatternMemory]:
        incidents = self.store.incidents()
        mitigations = self.store.mitigations()
        changes = self._changes()
        patterns = dict.fromkeys(i.pattern for i in reversed(incidents))
        return [
            PatternMemory(
                pattern=p,
                root_cause=root_cause(p, incidents),
                services=services(p, incidents),
                incidents=[i for i in incidents if i.pattern == p],
                assessments=sorted(
                    consolidate(p, incidents, mitigations, changes, self._today()),
                    key=lambda a: -a.confidence,
                ),
            )
            for p in patterns
        ]


def _unused(name: str, taken: Any) -> str:
    candidate, n = name, 2
    while candidate in taken:
        candidate, n = f"{name}-{n}", n + 1
    return candidate


def _verdict(chosen: Assessment | None) -> str:
    if chosen is None:
        return "no_safe_fix"
    if not chosen.incident_ids:
        return "untested"
    return "proven" if chosen.band == "high" else "tentative"


def _summary(
    verdict: str,
    chosen: Assessment | None,
    vetoes: dict[str, list[str]],
    options: list[Assessment],
    cause: str,
) -> str:
    parts = [f"Likely cause: {cause}"]
    titles = {a.mitigation.id: a.mitigation.title for a in options}
    parts += [f"Do not use “{titles[m]}”. {' '.join(r)}" for m, r in vetoes.items()]
    if chosen is None:
        parts.append("No remembered fix is safe to repeat, so escalate.")
    elif verdict == "untested":
        parts.append(
            f"Try “{chosen.mitigation.title}”, suggested after {', '.join(chosen.proposed_by)} "
            "but not yet proven."
        )
    else:
        parts.append(
            f"Use “{chosen.mitigation.title}”: {chosen.successes} of "
            f"{chosen.successes + chosen.failures} worked, {chosen.confidence}% confidence today."
        )
    return " ".join(parts)
