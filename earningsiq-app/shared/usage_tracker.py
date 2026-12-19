"""Records Runware usage per project and enforces budget/call caps."""
from __future__ import annotations

import json
import threading
import time

from shared import config


class BudgetExceeded(RuntimeError):
    pass


class UsageTracker:
    def __init__(self, path=None):
        self.path = path or (config.CACHE_DIR / "usage.jsonl")
        self._lock = threading.Lock()
        self._totals: dict[str, dict] = {}
        self._load()

    def _load(self):
        try:
            for line in open(self.path):
                self._apply(json.loads(line))
        except FileNotFoundError:
            pass

    def _apply(self, e: dict):
        t = self._totals.setdefault(e["project"], {"calls": 0, "cost_usd": 0.0, "tokens": 0})
        t["calls"] += 1
        t["cost_usd"] += e.get("cost_usd") or 0.0
        t["tokens"] += e.get("tokens") or 0

    def check(self, project: str):
        t = self._totals.get(project, {"calls": 0, "cost_usd": 0.0})
        if t["cost_usd"] >= config.BUDGET_USD.get(project, 10):
            raise BudgetExceeded(f"{project}: Runware budget cap reached (${t['cost_usd']:.2f})")
        if t["calls"] >= config.MAX_CALLS.get(project, 400):
            raise BudgetExceeded(f"{project}: Runware call cap reached ({t['calls']})")

    def record(self, project: str, kind: str, cost_usd: float | None = None, tokens: int | None = None):
        e = {"ts": time.time(), "project": project, "kind": kind, "cost_usd": cost_usd, "tokens": tokens}
        with self._lock:
            self._apply(e)
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with open(self.path, "a") as f:
                    f.write(json.dumps(e) + "\n")
            except OSError:
                pass

    def summary(self) -> dict:
        return {k: dict(v) for k, v in self._totals.items()}
