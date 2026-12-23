# Architecture

```mermaid
flowchart TD
    A[Alert] --> T[Triage] --> R[Recall]
    R -- nothing similar --> N[Say it is new]
    R -- pattern found --> C[Consolidator]
    C --> D[Diagnostician]
    D -- proposal --> V[Reviewer]
    V -- veto --> D
    V -- no objection --> P[Recommendation]
    P --> E[Engineer applies a fix]
    E -- outcome --> W[Recorder]
    W --> M[(SQLite memory)]
    M --> R
    M --> S[Scribe: postmortem draft]
```

## The agents

| Agent | Job | Code |
|---|---|---|
| Triage | Read signals and severity from the alert text | `backend/app/agents/triage.py` |
| Recall | Find the matching pattern, or say there is none | `agents/recall.py`, `retrieval.py` |
| Consolidator | Weigh every past outcome per fix; merge patterns that share a cure | `agents/consolidator.py`, `confidence.py` |
| Diagnostician | Propose the fix with the best overall record | `agents/diagnostician.py` |
| Reviewer | Try to reject it: failures since a change, weak record, better option | `agents/reviewer.py` |
| Recorder | Store the outcome and show how confidence moved | `coordinator.py` |
| Scribe | Draft a postmortem from stored facts | `agents/scribe.py` |

The agents are rules and statistics, not language models. The Diagnostician and Reviewer use
different information on purpose: one sees the overall record, the other sees time and change.
If the Reviewer vetoes, the Diagnostician proposes again until one survives or none is left.

## Confidence

The mean of a Beta posterior, starting at 33% for an untested fix. Each outcome's weight is

    0.5 ^ (age in days / 90) × 0.7 ^ (later attempts with this fix) × 0.25 if its component changed since

70% and above is high, 50% and above is medium. The three weights were chosen on development
worlds, not derived from real incident data.

## Matching

Word TF-IDF (65%) plus character 4-grams (35%), with a small bonus for the same service.
Below 0.20 the incident counts as new. The threshold was chosen on the development half of the
queries and outages.

## Merging

Two wordings of one problem can start as two patterns. When a fix that already cured one pattern
also cures the other on the same service, the patterns become one.

## Optional services

- **OpenAI-compatible API:** words the summary. It cannot change the fix or the confidence, and a
  summary that cites an incident outside the evidence is discarded.
- **Hindsight:** gives a second opinion on similar incidents and receives a copy of each outcome.
  It can reorder close matches but not create one.

If either fails, the trace says so and local results are used. Both are tested against fakes only,
not against the live services.

## API

| Method and path | Purpose |
|---|---|
| `POST /api/diagnose` | `service`, `symptom`, optional `useMemory` and `continues` |
| `POST /api/outcomes` | `diagnosisId`, `mitigationId` or `newFix`, `outcome`, `mttrMinutes` |
| `GET /api/memory` | Patterns, attempts and confidence |
| `GET`, `POST /api/changes` | System changes |
| `GET /api/incidents/{id}/postmortem` | Postmortem draft in Markdown |
| `GET /api/evaluation` | Saved evaluation results |
| `POST /api/reset` | Reload sample data, if `AFTERMATH_ALLOW_RESET=true` |
