"""Triage: turn a free-text alert into signals and a severity."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

_SIGNALS: list[tuple[str, str]] = [
    ("HTTP {0}", r"\b([45]\d\d)s?\b"),
    ("HTTP {0}", r"\b([45]xx)\b"),
    ("Out of memory", r"\boom|out of memory|memory leak"),
    ("Crash loop", r"crash ?loop"),
    ("Latency", r"\blatency|\bp9[59]\b|\bslow\b|time(?:d )?-?outs?\b"),
    ("Certificate or TLS", r"\b(?:tls|ssl|certs?|certificate)\b"),
    (
        "Connection limit",
        r"connections? .{0,30}(?:max|pinned|exhaust)|pool .{0,20}exhaust|\b\d+/\d+\b",
    ),
    ("Queue backlog", r"queue .{0,30}(?:back|grow|depth)|backlog"),
    ("Replication lag", r"replica.{0,20}lag|\blag\b"),
    ("Traffic surge", r"\bsurge|traffic spike|peak traffic"),
]
_CRITICAL = re.compile(
    r"\ball\b.{0,30}\b(fail|down)|every service|across services|total outage|data loss"
)
_HIGH = re.compile(r"5\d\ds?\b|5xx|crash ?loop|oom|cascade|down\b|fail")

Severity = Literal["critical", "high", "medium"]


@dataclass(frozen=True)
class Triage:
    signals: list[str]
    severity: Severity


def triage(symptom: str) -> Triage:
    text = symptom.lower()
    signals: list[str] = []
    for label, pattern in _SIGNALS:
        for match in re.finditer(pattern, text):
            name = label.format(*match.groups()) if match.groups() else label
            if name not in signals:
                signals.append(name)
    severity: Severity = (
        "critical" if _CRITICAL.search(text) else "high" if _HIGH.search(text) else "medium"
    )
    return Triage(signals, severity)
