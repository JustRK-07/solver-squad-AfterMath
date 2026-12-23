from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

ALERT = {"service": "Auth Service", "symptom": "Login 429 cascade during a traffic surge"}


def test_whole_loop(client: TestClient) -> None:
    d = client.post("/api/diagnose", json=ALERT).json()
    assert d["verdict"] == "untested"
    body = {
        "diagnosisId": d["id"], "mitigationId": "shed-envoy", "outcome": "success",
        "mttrMinutes": 12, "notes": "Held at three times normal traffic.",
    }  # fmt: skip
    r = client.post("/api/outcomes", json=body)
    assert r.status_code == 201
    saved = r.json()
    assert saved["after"]["confidence"] > saved["before"]["confidence"]
    assert client.post("/api/outcomes", json=body).status_code == 409

    text = client.get(f"/api/incidents/{saved['incident']['id']}/postmortem").text
    assert "Shed load at Envoy" in text and "**Reviewer:** Vetoed" in text
    assert "Held at three times" in text and "To complete by hand" in text
    memory = client.get("/api/memory").json()
    assert memory[0]["pattern"] == "auth-429-surge" and len(memory[0]["incidents"]) == 7


def test_new_change_lowers_trust(client: TestClient) -> None:
    alert = {"service": "API Gateway", "symptom": "SSL handshake errors, certificate expired"}
    before = client.post("/api/diagnose", json=alert).json()["options"][0]["assessment"]
    change = {"component": "TLS", "description": "Moved to a new certificate authority"}
    assert client.post("/api/changes", json=change).status_code == 201
    after = client.post("/api/diagnose", json=alert).json()["options"][0]["assessment"]
    # The change is logged today, and evidence from before today is discounted.
    assert after["confidence"] < before["confidence"]
    assert len(client.get("/api/changes").json()) == 2


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/api/diagnose", {"service": "", "symptom": "x"}),
        ("/api/diagnose", {"service": "a", "symptom": "x" * 2001}),
        ("/api/outcomes", {"diagnosisId": "x", "outcome": "maybe", "mttrMinutes": 1}),
        ("/api/outcomes", {"diagnosisId": "x", "outcome": "success", "mttrMinutes": 0}),
        ("/api/changes", {"component": "ingress"}),
    ],
)
def test_invalid_input_is_refused(client: TestClient, path: str, body: dict) -> None:
    assert client.post(path, json=body).status_code == 422


def test_unknown_things_are_404(client: TestClient) -> None:
    assert client.get("/api/incidents/INC-999/postmortem").status_code == 404
    assert client.post("/api/diagnose", json={**ALERT, "continues": "x"}).status_code == 404


def test_reset_is_opt_in(client: TestClient, tmp_path) -> None:
    d = client.post("/api/diagnose", json=ALERT).json()
    client.post(
        "/api/outcomes",
        json={"diagnosisId": d["id"], "newFix": "Other", "outcome": "failure", "mttrMinutes": 5},
    )
    assert client.get("/health").json()["incidents"] == 12
    assert client.post("/api/reset").json() == {"incidents": 11}
    with TestClient(create_app(Settings(db_path=str(tmp_path / "other.db")))) as locked:
        assert locked.post("/api/reset").status_code == 403


def test_parallel_outcomes_get_their_own_ids(client: TestClient) -> None:
    def one(n: int) -> str:
        d = client.post("/api/diagnose", json=ALERT).json()
        body = {"diagnosisId": d["id"], "newFix": f"Fix {n}", "outcome": "failure"}
        r = client.post("/api/outcomes", json={**body, "mttrMinutes": 5})
        assert r.status_code == 201, r.text
        return r.json()["incident"]["id"]

    with ThreadPoolExecutor(8) as pool:
        assert len(set(pool.map(one, range(24)))) == 24


def test_published_results_are_served(client: TestClient) -> None:
    r = client.get("/api/evaluation")
    assert r.status_code == 200
    assert {"simulation", "matching"} <= r.json().keys()
