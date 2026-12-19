"""Defensive mapping checks for integration with the existing Patchbay source."""

import hashlib
import json
import re


def canonical(field):
    return re.sub(r"[^a-z0-9]", "", field.lower())


def map_required(source, required, aliases=None, explicit=None):
    """Map only verified field names. Report incomplete required fields as invalid."""
    aliases = aliases or {}
    explicit = explicit or {}
    normalized = {}
    for name in source:
        normalized.setdefault(canonical(name), []).append(name)
    mapped, problems = {}, {}
    used = set()
    for target in required:
        names = (
            [explicit[target]]
            if target in explicit
            else [target, *aliases.get(target, ())]
        )
        matches = {
            actual for name in names for actual in normalized.get(canonical(name), ())
        }
        if target not in explicit and target in source:
            matches = {target}
        match = next(iter(matches)) if len(matches) == 1 else None
        if match is None:
            problems[target] = "missing" if not matches else "ambiguous"
        elif match in used:
            problems[target] = "source already used"
        elif source[match] is None:
            problems[target] = "null"
        else:
            used.add(match)
            mapped[target] = source[match]
    return {"valid": not problems, "output": mapped, "errors": problems}


def protocol_fingerprint(protocols):
    return hashlib.sha256(
        json.dumps(sorted(set(protocols)), separators=(",", ":")).encode()
    ).hexdigest()


def transition(previous, status, protocols):
    """Describe a verified status or protocol change after baselining."""
    current = {"status": status, "protocols": protocol_fingerprint(protocols)}
    if previous is None or previous == current:
        return current, None
    if status != previous["status"]:
        label = "recovery" if status == "active" else "failure"
    else:
        label = "protocol schema changed"
    return current, label
