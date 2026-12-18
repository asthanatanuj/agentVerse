"""Shared Runware pricing and exact usage units."""

from decimal import ROUND_CEILING, Decimal, InvalidOperation

from scoring import MODEL, VOICE_MODEL

UNIT = 10**9


class Blocked(Exception):
    """Safe operator-facing failure."""


def amount(value):
    try:
        n = Decimal(str(value))
        if not n.is_finite() or not 0 <= n <= 10000:
            raise ValueError
        return int((n * UNIT).to_integral_value(rounding=ROUND_CEILING))
    except (InvalidOperation, ValueError, TypeError):
        raise Blocked(
            "Missing or invalid cost. Verify the ledger before continuing."
        ) from None


def bound(task):
    # Reserve the entire model window at the most expensive input rate,
    # plus the entire output window including any reasoning. No tools.
    if (
        task["model"] == MODEL
        and task["taskType"] == "textInference"
        and not task.get("tools")
    ):
        return 1048576 * 500 + 65536 * 1500
    if task["model"] == VOICE_MODEL and task["taskType"] == "audioInference":
        exact = len(task["speech"]["text"].encode()) * 16050
        # Runware reports USD rounded to microdollars.
        return ((exact + 999) // 1000) * 1000
    raise Blocked("Unknown model price.")
