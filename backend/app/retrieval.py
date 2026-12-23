"""Local hybrid retrieval: word TF-IDF plus character n-grams.

No model download and no API key. Words carry the meaning; character n-grams let
"OOMKilled" match "OOM killed". The score is a similarity from 0 to 1, not a rank,
so the system can also say "nothing here is similar enough".
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache

from app.models import Incident

# Chosen on the development half of evaluation/queries.json, reported on the other half.
MATCH_THRESHOLD = 0.20
SAME_SERVICE_BONUS = 0.06
_WORD_SHARE = 0.65

_STOP = frozenset(
    """a an and are as at be been being but by can do does for from has have in into is it its
    not of on or our out over so than that the their them there they this to up very was we
    were when where which while who will with you your all every just still again like users
    see seeing service services during after before right""".split()  # noqa: SIM905
)
# Different words that operators use for the same thing.
_SYNONYMS = {
    "ssl": "tls", "https": "tls", "certificate": "cert",
    "certificat": "cert", "certs": "cert",
    "connections": "connection", "conn": "connection", "conns": "connection",
    "database": "db", "postgres": "db", "ratelimit": "429", "throttled": "429",
    "throttling": "429", "oomkilled": "oom", "crashloopbackoff": "crashloop",
    "login": "auth", "logins": "auth", "signin": "auth", "authentication": "auth",
    "secondary": "replica", "outdated": "stale", "expired": "expire", "expiry": "expire",
    "spike": "surge", "burst": "surge", "pinned": "exhaust", "exhausted": "exhaust",
    "maxed": "exhaust", "memory": "oom", "backlog": "queue",
}  # fmt: skip


def _stem(word: str) -> str:
    for suffix in ("ing", "ed", "es", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            return word[: -len(suffix)]
    return word


@lru_cache(maxsize=8192)
def words(text: str) -> tuple[str, ...]:
    raw = re.findall(r"[a-z]+|\d+", text.lower())
    kept = (w for w in raw if w not in _STOP and (len(w) > 1))
    return tuple(_SYNONYMS.get(w) or _SYNONYMS.get(_stem(w)) or _stem(w) for w in kept)


@lru_cache(maxsize=8192)
def _grams(text: str) -> Counter[str]:
    flat = re.sub(r"[^a-z0-9]+", " ", text.lower())
    return Counter(
        token[i : i + 4]
        for w in flat.split()
        if w not in _STOP
        for token in [f" {w} "]
        for i in range(max(1, len(token) - 3))
    )


def service_key(name: str) -> str:
    """'Auth Service', 'auth-service' and 'auth-service-prod' are one service."""
    drop = {"service", "svc", "prod", "production", "the"}
    parts = re.findall(r"[a-z0-9]+", name.lower())
    return "-".join(p for p in parts if p not in drop) or "-".join(parts)


@dataclass(frozen=True)
class Hit:
    incident: Incident
    similarity: float
    shared_terms: list[str]


class _Vectors:
    """Unit-length TF-IDF vectors with cosine similarity."""

    def __init__(self, documents: Sequence[Counter[str]]) -> None:
        self._n = len(documents)
        self._df = Counter(term for d in documents for term in d)
        self._docs = [self._unit(d) for d in documents]

    def _unit(self, counts: Counter[str]) -> dict[str, float]:
        weights = {
            t: (1 + math.log(c)) * (1 + math.log((self._n + 1) / (self._df[t] + 1)))
            for t, c in counts.items()
        }
        norm = math.sqrt(sum(w * w for w in weights.values())) or 1.0
        return {t: w / norm for t, w in weights.items()}

    def similarities(self, query: Counter[str]) -> list[float]:
        q = self._unit(query)
        return [sum(w * d[t] for t, w in q.items() if t in d) for d in self._docs]


class Index:
    def __init__(self, incidents: Sequence[Incident]) -> None:
        self._incidents = list(incidents)
        self._words = [Counter(words(i.symptom)) for i in self._incidents]
        self._word_vectors = _Vectors(self._words)
        self._gram_vectors = _Vectors([_grams(i.symptom) for i in self._incidents])

    def search(self, service: str, symptom: str) -> list[Hit]:
        """Every incident with its similarity, best first."""
        query = Counter(words(symptom))
        by_word = self._word_vectors.similarities(query)
        by_gram = self._gram_vectors.similarities(_grams(symptom))
        key = service_key(service)
        hits = []
        for i, incident in enumerate(self._incidents):
            score = _WORD_SHARE * by_word[i] + (1 - _WORD_SHARE) * by_gram[i]
            # A matching service only strengthens a textual match; it never creates one.
            if score > 0.05 and service_key(incident.service) == key:
                score += SAME_SERVICE_BONUS
            shared = sorted(set(query) & set(self._words[i]))
            hits.append(Hit(incident, min(1.0, score), shared))
        return sorted(hits, key=lambda h: (-h.similarity, h.incident.id))
