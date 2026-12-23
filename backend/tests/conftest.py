from __future__ import annotations

from collections.abc import Iterator
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.coordinator import Coordinator
from app.main import create_app
from app.store import Store

TODAY = date(2026, 6, 7)


@pytest.fixture
def store() -> Iterator[Store]:
    s = Store()
    s.seed(Settings().seed_path)
    yield s
    s.close()


@pytest.fixture
def team(store: Store) -> Coordinator:
    return Coordinator(store, lambda: TODAY)


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(db_path=str(tmp_path / "memory.db"), fixed_today=TODAY, allow_reset=True)


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as c:
        yield c
