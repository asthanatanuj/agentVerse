"""Optional Glasser supplementary data. Disabled unless configured.

No Glasser API documentation was available while building this, so endpoints/paths are NOT assumed.
Set GLASSER_BASE_URL and GLASSER_API_KEY, then call `get(path, params)` with a path from their docs.
EarningsIQ never depends on this: SEC EDGAR is the authoritative source.
"""
from __future__ import annotations

import os

import requests


def configured() -> bool:
    return bool(os.getenv("GLASSER_BASE_URL") and os.getenv("GLASSER_API_KEY"))


def get(path: str, params: dict | None = None) -> dict | None:
    if not configured():
        return None
    try:
        r = requests.get(os.environ["GLASSER_BASE_URL"].rstrip("/") + "/" + path.lstrip("/"),
                         params=params, headers={"Authorization": f"Bearer {os.environ['GLASSER_API_KEY']}"},
                         timeout=20)
        r.raise_for_status()
        return r.json()
    except Exception:
        return None
