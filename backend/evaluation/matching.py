"""Does recall find the right pattern, and does it refuse when nothing fits?

Positives: hand-written new wordings of the five sample patterns.
Negatives: summaries of real public outages from github.com/danluu/post-mortems, downloaded at a
pinned commit and never stored in this repository. A few may truly resemble a sample pattern, so
the false-match rate is an upper bound.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

import httpx

from app.agents.recall import recall
from app.config import Settings
from app.retrieval import MATCH_THRESHOLD, Index
from app.store import Store

COMMIT = "630562e55281ff28961704e8042a7dc9569a96e7"
URL = f"https://raw.githubusercontent.com/danluu/post-mortems/{COMMIT}/README.md"
_QUERIES = json.loads((Path(__file__).parent / "queries.json").read_text(encoding="utf-8"))


def real_outages() -> list[str]:
    text = httpx.get(URL, timeout=30, follow_redirects=True).raise_for_status().text
    body = text[text.index("## Config Errors") : text.index("## Other lists of postmortems")]
    found = re.findall(r"^\[[^\]]+\]\([^\n]*?\)[.:]?\s+(.{40,})$", body, flags=re.MULTILINE)
    return [re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", t) for t in found]


def _half(text: str) -> str:
    return "dev" if hashlib.sha256(text.encode()).digest()[0] % 2 else "test"


def run(outages: list[str]) -> dict[str, Any]:
    store = Store()
    store.seed(Settings().seed_path)
    index = Index(store.incidents())
    result: dict[str, Any] = {"threshold": MATCH_THRESHOLD, "source": URL}
    for split in ("dev", "test"):
        found = [
            (expected, recall(index.search(service, symptom)).pattern)
            for expected, service, symptom in _QUERIES[split]
        ]
        negatives = [t for t in outages if _half(t) == split]
        scores = [index.search("", t)[0].similarity for t in negatives]
        result[split] = {
            "queries": len(found),
            "correct": sum(e == p for e, p in found),
            "wrong": sum(p is not None and e != p for e, p in found),
            "missed": sum(p is None for _, p in found),
            "real_outages": len(negatives),
            "false_matches": sum(s >= MATCH_THRESHOLD for s in scores),
        }
    return result
