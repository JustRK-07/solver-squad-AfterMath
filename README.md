# AfterMath

[![CI](https://github.com/JustRK-07/solver-squad-AfterMath/actions/workflows/ci.yml/badge.svg)](https://github.com/JustRK-07/solver-squad-AfterMath/actions/workflows/ci.yml)

An incident-response agent team that learns from what actually worked.

Runbooks go stale: a fix that worked four times can quietly stop working after a migration.
AfterMath remembers the outcome of every fix, recommends one with its evidence, and vetoes fixes
that have started to fail. Each outcome you record changes the next diagnosis.

![Diagnosis screen: the usual login fix is vetoed because it failed after a migration](docs/images/diagnose.png)

## What it does

- **Seven agents with one job each.** A Diagnostician proposes a fix and an independent Reviewer
  tries to reject it. You can read every step.
- **Confidence comes from outcomes.** Old results, overtaken results and results from before a
  system change count for less. No language model sets the number.
- **It says when it does not know.** An unfamiliar incident is called new instead of being forced
  onto the closest match.
- **It keeps learning.** Outcomes are stored in SQLite and survive a restart.
- **It drafts the postmortem** from stored facts and marks what a person must add.

It runs offline with no API key. [How it works](docs/ARCHITECTURE.md)

## Run it

With Docker:

```bash
docker compose up --build
```

Then open <http://localhost:3000>. Without Docker (Python 3.11+, Node 20.9+):

```bash
cd backend && pip install -r requirements.txt && AFTERMATH_TODAY=2026-06-07 AFTERMATH_ALLOW_RESET=true uvicorn app.main:app
```

```bash
cd frontend && npm ci && npm run build && npm start
```

Try **Login 429s**, record that the suggested fix worked, and diagnose it again: confidence moves
from 33% to 60%. To use your own incidents, set `AFTERMATH_SEED` to a file shaped like
`data/aftermath-seed.json` and leave `AFTERMATH_TODAY` empty.

## Does memory help?

A simulation runs the real code through 32 worlds of 150 incidents each. Most good fixes stop
working partway through the year and only some of those changes are logged. Settings were tuned on
separate worlds.

| Approach | Fixes tried per incident | Right first time |
|---|---|---|
| No memory, random order | 2.51 | 33% |
| Copy the most similar past success | 2.01 | 56% |
| Copy the latest success of this kind | 1.76 | 68% |
| AfterMath without the Reviewer | 1.81 | 64% |
| **AfterMath** | **1.73** | **68%** |
| Perfect knowledge | 1.33 | 87% |

- **Against no memory, it tries 31% fewer fixes.**
- **Against copying the latest success, the gain is small:** 0.03 fixes per incident (95% interval
  0.02 to 0.05). That simple rule is hard to beat. AfterMath's other advantages are its
  warnings, its evidence and its record of failures.
- **The Reviewer matters, the change log barely does.** Removing the Reviewer costs 0.09 fixes per
  incident; removing the change log costs 0.004, which could be chance.

Matching was checked separately. Of 15 new wordings held back from tuning, 12 matched the right
pattern, 3 were called new and 0 matched wrongly. Of 118 real outages from
[danluu/post-mortems](https://github.com/danluu/post-mortems), 0 were wrongly matched to a sample pattern.

```bash
cd backend && pip install -r requirements-dev.txt && python -m evaluation.run
```

## Limits

- The 11 sample incidents are fictional and the benchmark is simulated. No real team has used it.
- The new wordings were written by the same author as the sample incidents, and there are few.
- Matching compares words, so a very different description of a known problem is treated as new.
- It recommends; it never touches your systems.
- There is no login. Ports are published on your own computer only; keep it that way.
- The OpenAI and Hindsight connections are optional and tested only against fakes.

## Tests

```bash
cd backend && python -m pytest
```

```bash
cd frontend && npx playwright install chromium && npm run test:e2e
```

CI also builds the Docker setup and runs a diagnosis through it.

## Background

Built by team Solver Squad at a hackathon in June 2026 and later rebuilt so that the learning loop,
the data on screen and the results are real. Original plans are in [docs/hackathon](docs/hackathon).
