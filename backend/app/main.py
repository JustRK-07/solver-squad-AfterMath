"""HTTP API. Run with: uvicorn app.main:app --port 8000"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse

from app.agents.scribe import postmortem
from app.config import REPO_ROOT, Settings
from app.coordinator import Coordinator, InvalidOutcome, NotFound
from app.integrations import HindsightMirror, SummaryWriter
from app.models import (
    Change,
    ChangeRequest,
    DiagnoseRequest,
    Diagnosis,
    OutcomeRequest,
    OutcomeResult,
    PatternMemory,
)
from app.store import DuplicateOutcome, Store

_RESULTS = REPO_ROOT / "backend" / "evaluation" / "results.json"


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings or Settings.from_env()
    store = Store(config.db_path)
    if store.is_empty():
        store.seed(config.seed_path)
    team = Coordinator(
        store,
        config.today,
        SummaryWriter(config) if config.openai_api_key else None,
        HindsightMirror(config) if config.hindsight_base_url else None,
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        store.close()

    app = FastAPI(title="AfterMath API", version="1.0.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=config.cors_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["content-type"],
    )

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "today": config.today().isoformat(),
            "demoClock": config.fixed_today is not None,
            "incidents": len(store.incidents()),
            "languageModel": bool(config.openai_api_key),
            "hindsight": bool(config.hindsight_base_url),
            "canReset": config.allow_reset,
        }

    @app.post("/api/diagnose")
    def diagnose(request: DiagnoseRequest) -> Diagnosis:
        try:
            return team.diagnose(
                request.service, request.symptom, request.use_memory, request.continues
            )
        except NotFound as error:
            raise HTTPException(404, str(error)) from error

    @app.post("/api/outcomes", status_code=201)
    def record(request: OutcomeRequest) -> OutcomeResult:
        try:
            return team.record(request)
        except NotFound as error:
            raise HTTPException(404, str(error)) from error
        except InvalidOutcome as error:
            raise HTTPException(422, str(error)) from error
        except DuplicateOutcome as error:
            raise HTTPException(409, "This fix already has an outcome here.") from error

    @app.get("/api/memory")
    def memory() -> list[PatternMemory]:
        return team.memory()

    @app.get("/api/incidents/{incident_id}/postmortem", response_class=PlainTextResponse)
    def draft(incident_id: str) -> str:
        incident = store.incident(incident_id)
        if incident is None:
            raise HTTPException(404, "Unknown incident.")
        diagnosis = store.diagnosis(incident.diagnosis_id) if incident.diagnosis_id else None
        return postmortem(incident, store.mitigations()[incident.mitigation_id], diagnosis)

    @app.get("/api/changes")
    def changes() -> list[Change]:
        return store.changes()

    @app.post("/api/changes", status_code=201)
    def add_change(request: ChangeRequest) -> Change:
        return store.add_change(config.today(), request.component, request.description)

    @app.get("/api/evaluation")
    def evaluation() -> dict[str, Any]:
        if not _RESULTS.exists():
            raise HTTPException(404, "Run python -m evaluation.run first.")
        return json.loads(_RESULTS.read_text(encoding="utf-8"))

    @app.post("/api/reset")
    def reset() -> dict[str, int]:
        if not config.allow_reset:
            raise HTTPException(403, "Reset is off. Set AFTERMATH_ALLOW_RESET=true to allow it.")
        with store.lock:
            store.clear()
            store.seed(config.seed_path)
        return {"incidents": len(store.incidents())}

    return app


def __getattr__(name: str) -> FastAPI:
    """Build `app` when a server asks for it, so importing this module opens no database."""
    if name == "app":
        globals()["app"] = instance = create_app()
        return instance
    raise AttributeError(name)
