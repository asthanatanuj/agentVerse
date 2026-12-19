"""Structured I/O shared by all agents: machine-readable JSON in, markdown + JSON out."""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field

PASS, FAIL, UNKNOWN = "pass", "fail", "unknown"


@dataclass
class CheckResult:
    id: str
    title: str
    status: str  # pass | fail | unknown
    evidence: str
    next_step: str = ""
    kind: str = "deterministic"  # deterministic | ai-interpreted
    official: bool = False  # True only if the rule is confirmed by organizers

    def to_dict(self) -> dict:
        return asdict(self)


def parse_json_request(text: str) -> dict | None:
    """Return a dict if the message is (or contains a fenced) JSON object."""
    s = text.strip()
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", s, re.S)
    if m:
        s = m.group(1)
    if s.startswith("{"):
        try:
            v = json.loads(s)
            return v if isinstance(v, dict) else None
        except json.JSONDecodeError:
            return None
    return None


def with_json(markdown: str, data: dict) -> str:
    """Human-readable report followed by a machine-readable block other agents can parse."""
    return f"{markdown}\n\n```json\n{json.dumps(data, indent=2, default=str)}\n```"


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def quote_in(quote: str, source: str) -> bool:
    """Deterministic evidence check: the quote must appear verbatim (whitespace/case-insensitive)."""
    q = norm(quote).strip("\"'“”")
    return len(q) >= 8 and q in norm(source)
