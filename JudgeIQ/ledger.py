"""Immutable opening balance and conservative reservations in integer nano-USD."""

import os
import sqlite3
import time
from contextlib import closing, contextmanager
from decimal import ROUND_CEILING, Decimal, InvalidOperation
from pathlib import Path
from uuid import uuid4

from scoring import MODEL, VOICE_MODEL

DB = Path(__file__).resolve().parent / ".private" / "usage.sqlite"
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


def mode():
    test = os.getenv("JUDGEIQ_LIVE_TESTS") == "1"
    production = os.getenv("JUDGEIQ_PRODUCTION") == "1"
    if test and production:
        raise Blocked("Select a single billing mode.")
    return "test" if test else "production" if production else "offline"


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


@contextmanager
def transaction():
    try:
        DB.parent.mkdir(mode=0o700, exist_ok=True)
        with closing(sqlite3.connect(DB, timeout=4)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS opening(prior INTEGER NOT NULL)")
            db.execute("""CREATE TABLE IF NOT EXISTS tasks(
                uid TEXT PRIMARY KEY, fingerprint TEXT UNIQUE, mode TEXT, reserved INTEGER,
                actual INTEGER, status TEXT, created REAL, updated REAL)""")
            yield db
    except (sqlite3.Error, OSError):
        raise Blocked("Usage ledger unavailable. Paid calls locked.") from None


def reserve(fingerprint, task):
    scope = mode()
    if (
        scope == "offline"
        or os.getenv("JUDGEIQ_PRICES_VERIFIED") != "1"
        or not os.getenv("RUNWARE_API_KEY", "").strip()
    ):
        raise Blocked("Live setup incomplete. Check enablement, prices and server key.")
    if not os.getenv("JUDGEIQ_PRIOR_SPEND_USD", "").strip():
        raise Blocked("Confirm prior JudgeIQ spending first.")
    prior = amount(os.getenv("JUDGEIQ_PRIOR_SPEND_USD"))
    hold = bound(task)
    if not 0 < hold <= amount(os.getenv("JUDGEIQ_REQUEST_LIMIT_USD", "0.63")):
        raise Blocked("Per-request limit exceeded.")
    uid = str(uuid4())
    now = time.time()
    with transaction() as db:
        opening = db.execute("SELECT prior FROM opening").fetchone()
        if not opening:
            db.execute("INSERT INTO opening VALUES(?)", (prior,))
        elif prior != opening[0]:
            raise Blocked("Opening balance changed. Reconcile the ledger.")
        if db.execute(
            "SELECT 1 FROM tasks WHERE fingerprint=?", (fingerprint,)
        ).fetchone():
            raise Blocked("Already dispatched. Check task status before retrying.")
        if db.execute("SELECT 1 FROM tasks WHERE status!='settled'").fetchone():
            raise Blocked("Pending or unknown cost. Reconcile the ledger first.")
        if (
            db.execute(
                "SELECT COUNT(*) FROM tasks WHERE created>?", (now - 60,)
            ).fetchone()[0]
            >= 10
        ):
            raise Blocked("Paid request rate limit reached. Wait a minute.")
        total, tests = db.execute(
            "SELECT COALESCE(SUM(actual),0), COALESCE(SUM(CASE WHEN mode='test' THEN actual ELSE 0 END),0) FROM tasks"
        ).fetchone()
        if prior + total + hold > 20 * UNIT or (
            scope == "test" and tests + hold > UNIT
        ):
            raise Blocked("Insufficient remaining JudgeIQ budget.")
        db.execute(
            "INSERT INTO tasks VALUES(?,?,?,?,NULL,'pending',?,?)",
            (uid, fingerprint, scope, hold, now, now),
        )
    return uid


def settle(uid, cost, *, reconcile=False):
    try:
        actual = amount(cost)
    except Blocked:
        actual = None
    with transaction() as db:
        row = db.execute(
            "SELECT reserved FROM tasks WHERE uid=? AND (status='pending' OR (status='unknown' AND ?))",
            (uid, reconcile),
        ).fetchone()
        if not row:
            raise Blocked("Unknown or closed task.")
        status = (
            "unknown" if actual is None else "overrun" if actual > row[0] else "settled"
        )
        db.execute(
            "UPDATE tasks SET actual=?,status=?,updated=? WHERE uid=?",
            (actual, status, time.time(), uid),
        )
    if status != "settled":
        raise Blocked("Cost unavailable or outside reservation. Paid calls locked.")


def report():
    with transaction() as db:
        opening = db.execute("SELECT prior FROM opening").fetchone()
        total = tests = 0
        for uid, scope, reserved, actual, status in db.execute(
            "SELECT uid,mode,reserved,actual,status FROM tasks ORDER BY created"
        ):
            print(
                uid,
                scope,
                status,
                "reserved",
                reserved / UNIT,
                "actual",
                actual / UNIT if actual is not None else "unknown",
            )
            charge = actual if actual is not None else reserved
            total += charge
            if scope == "test":
                tests += charge
        print(
            "Available after holds (USD)",
            (20 * UNIT - opening[0] - total) / UNIT
            if opening
            else "unknown opening balance",
        )
        print("Development charges including holds (USD)", tests / UNIT)


if __name__ == "__main__":
    report()
