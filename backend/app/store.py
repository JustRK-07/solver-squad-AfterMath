"""SQLite memory. Outcomes survive restarts and every later diagnosis reads them."""

from __future__ import annotations

import json
import re
import sqlite3
import threading
from datetime import date
from pathlib import Path
from typing import Any

from app.models import Change, Diagnosis, Incident, Mitigation

_SCHEMA = """
CREATE TABLE IF NOT EXISTS mitigations (
    id TEXT PRIMARY KEY, title TEXT NOT NULL, steps TEXT NOT NULL, component TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS incidents (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    id TEXT NOT NULL UNIQUE,
    service TEXT NOT NULL, symptom TEXT NOT NULL, pattern TEXT NOT NULL,
    root_cause TEXT NOT NULL,
    mitigation_id TEXT NOT NULL REFERENCES mitigations(id),
    outcome TEXT NOT NULL CHECK (outcome IN ('success', 'failure')),
    mttr_minutes INTEGER NOT NULL CHECK (mttr_minutes > 0),
    date TEXT NOT NULL, lesson TEXT NOT NULL,
    follow_up_id TEXT REFERENCES mitigations(id),
    diagnosis_id TEXT,
    UNIQUE (diagnosis_id, mitigation_id)
);
CREATE TABLE IF NOT EXISTS changes (
    id TEXT PRIMARY KEY, date TEXT NOT NULL, component TEXT NOT NULL, description TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS diagnoses (id TEXT PRIMARY KEY, body TEXT NOT NULL);
"""


class DuplicateOutcome(Exception):
    """This mitigation already has an outcome for this diagnosis."""


def slug(text: str, limit: int = 48) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:limit].strip("-") or "unnamed"


class Store:
    def __init__(self, path: str = ":memory:") -> None:
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._cache: dict[str, Any] = {}
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA foreign_keys = ON")
        self._db.executescript(_SCHEMA)

    def close(self) -> None:
        self._db.close()

    # ── seed ────────────────────────────────────────────────────────────────
    def seed(self, path: Path) -> None:
        raw = json.loads(path.read_text(encoding="utf-8"))
        with self.lock, self._db:
            for m in raw["mitigations"]:
                self._put_mitigation(Mitigation(**m))
            for c in raw["changes"]:
                self._put_change(Change(**c))
            for i in raw["incidents"]:
                self._put_incident(Incident(**i))

    def is_empty(self) -> bool:
        with self.lock:
            return self._db.execute("SELECT 1 FROM incidents LIMIT 1").fetchone() is None

    def clear(self) -> None:
        with self.lock, self._db:
            for table in ("incidents", "changes", "diagnoses", "mitigations"):
                self._db.execute(f"DELETE FROM {table}")
            self._cache.clear()

    # ── reads ───────────────────────────────────────────────────────────────
    def incidents(self) -> list[Incident]:
        with self.lock:
            if "incidents" not in self._cache:
                rows = self._db.execute("SELECT * FROM incidents ORDER BY date, seq").fetchall()
                self._cache["incidents"] = [
                    Incident(**{k: v for k, v in dict(r).items() if k != "seq"}) for r in rows
                ]
            return list(self._cache["incidents"])

    def incident(self, incident_id: str) -> Incident | None:
        return next((i for i in self.incidents() if i.id == incident_id), None)

    def mitigations(self) -> dict[str, Mitigation]:
        with self.lock:
            if "mitigations" not in self._cache:
                rows = self._db.execute("SELECT * FROM mitigations").fetchall()
                self._cache["mitigations"] = {
                    r["id"]: Mitigation(**{**dict(r), "steps": json.loads(r["steps"])})
                    for r in rows
                }
            return dict(self._cache["mitigations"])

    def changes(self) -> list[Change]:
        with self.lock:
            rows = self._db.execute("SELECT * FROM changes ORDER BY date, id").fetchall()
        return [Change(**dict(r)) for r in rows]

    def diagnosis(self, diagnosis_id: str) -> Diagnosis | None:
        with self.lock:
            row = self._db.execute(
                "SELECT body FROM diagnoses WHERE id = ?", (diagnosis_id,)
            ).fetchone()
        return Diagnosis.model_validate_json(row["body"]) if row else None

    # ── writes ──────────────────────────────────────────────────────────────
    def save_diagnosis(self, diagnosis: Diagnosis) -> None:
        with self.lock, self._db:
            self._db.execute(
                "INSERT INTO diagnoses VALUES (?, ?)", (diagnosis.id, diagnosis.model_dump_json())
            )

    def add_change(self, day: date, component: str, description: str) -> Change:
        with self.lock, self._db:
            change = Change(
                id=self._next_id("changes", "CHG"),
                date=day,
                component=component.strip().lower(),
                description=description,
            )
            self._put_change(change)
        return change

    def record(self, incident: Incident, new_mitigation: Mitigation | None = None) -> Incident:
        """Write one outcome, atomically with the mitigation it introduces."""
        with self.lock:
            try:
                with self._db:
                    if new_mitigation:
                        self._put_mitigation(new_mitigation)
                    saved = incident.model_copy(update={"id": self._next_id("incidents", "INC")})
                    self._put_incident(saved)
            except sqlite3.IntegrityError as error:
                if "diagnosis_id" in str(error):
                    raise DuplicateOutcome from error
                raise
        return saved

    def merge_pattern(self, old: str, new: str) -> int:
        with self.lock, self._db:
            self._cache.clear()
            return self._db.execute(
                "UPDATE incidents SET pattern = ? WHERE pattern = ?", (new, old)
            ).rowcount

    # ── helpers ─────────────────────────────────────────────────────────────
    def _next_id(self, table: str, prefix: str) -> str:
        rows = self._db.execute(f"SELECT id FROM {table}").fetchall()
        numbers = [int(r["id"].split("-")[1]) for r in rows]
        return f"{prefix}-{max(numbers, default=0) + 1:03d}"

    def _put_mitigation(self, m: Mitigation) -> None:
        self._cache.clear()
        self._db.execute(
            "INSERT INTO mitigations VALUES (?, ?, ?, ?)",
            (m.id, m.title, json.dumps(m.steps), m.component),
        )

    def _put_change(self, c: Change) -> None:
        self._db.execute(
            "INSERT INTO changes VALUES (?, ?, ?, ?)",
            (c.id, c.date.isoformat(), c.component, c.description),
        )

    def _put_incident(self, i: Incident) -> None:
        self._cache.clear()
        values = i.model_dump(mode="json")
        self._db.execute(
            f"INSERT INTO incidents ({', '.join(values)}) VALUES ({', '.join('?' * len(values))})",
            tuple(values.values()),
        )
