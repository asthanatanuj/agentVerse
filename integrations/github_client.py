"""GitHub + Agentverse lookups used by SubmitReady. All functions take an injectable `get` for tests.

`get(url) -> (status_code:int|None, json|None)`; None status means a network error.
"""
from __future__ import annotations

import os
import re

import requests

GH_RE = re.compile(r"github\.com/([\w.-]+)/([\w.-]+?)(?:\.git)?(?:[/\s?#]|$)")
ADDR_RE = re.compile(r"\bagent1[a-z0-9]{50,}\b")


def default_get(url: str):
    h = {"Accept": "application/json", "User-Agent": "submitready-agent"}
    if os.getenv("GITHUB_TOKEN") and "api.github.com" in url:
        h["Authorization"] = f"Bearer {os.getenv('GITHUB_TOKEN')}"
    try:
        r = requests.get(url, headers=h, timeout=15)
        try:
            return r.status_code, r.json()
        except ValueError:
            return r.status_code, None
    except requests.RequestException:
        return None, None


def parse_repo(url: str) -> tuple[str, str] | None:
    m = GH_RE.search(url + " ")
    return (m.group(1), m.group(2)) if m else None


def repo_meta(owner: str, name: str, get=default_get):
    return get(f"https://api.github.com/repos/{owner}/{name}")


def repo_tree(owner: str, name: str, branch: str, get=default_get) -> list[str] | None:
    st, js = get(f"https://api.github.com/repos/{owner}/{name}/git/trees/{branch}?recursive=1")
    if st == 200 and isinstance(js, dict):
        return [t["path"] for t in js.get("tree", [])]
    return None


def agentverse_agent(address: str, get=default_get):
    """Almanac lookup. Endpoint is from memory of Fetch.ai docs and is UNVERIFIED; failures map to 'unknown'."""
    return get(f"https://agentverse.ai/v1/almanac/agents/{address}")
