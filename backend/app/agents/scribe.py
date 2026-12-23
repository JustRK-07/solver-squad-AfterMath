"""Scribe: draft a postmortem from stored facts only. Gaps are marked, not filled in."""

from __future__ import annotations

from app.models import Diagnosis, Incident, Mitigation


def postmortem(incident: Incident, mitigation: Mitigation, diagnosis: Diagnosis | None) -> str:
    worked = incident.outcome == "success"
    lines = [
        f"# Postmortem: {incident.id} · {incident.service}",
        "",
        f"- **Date:** {incident.date}",
        f"- **Result:** {'resolved' if worked else 'not resolved by this fix'}",
        f"- **Time {'to resolve' if worked else 'spent'}:** {incident.mttr_minutes} minutes",
        f"- **Pattern:** {incident.pattern}",
        "",
        "## What happened",
        incident.symptom,
        "",
        "## Root cause",
        incident.root_cause,
        "",
        f"## {'What fixed it' if worked else 'What was tried'}",
        f"{mitigation.title}.",
        *[f"{n}. {step}" for n, step in enumerate(mitigation.steps, 1)],
        "",
        "## Lesson",
        incident.lesson or "_Not recorded._",
    ]
    if diagnosis:
        lines += ["", "## How the recommendation was reached"]
        lines += [f"- **{t.agent}:** {t.detail}" for t in diagnosis.trace]
        lines += ["", f"Evidence: {', '.join(diagnosis.citations) or 'none'}"]
    lines += [
        "",
        "## To complete by hand",
        "- Customer impact",
        "- Timeline",
        "- Action owners",
        "",
    ]
    return "\n".join(lines)
