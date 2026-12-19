"""Private browser capabilities and persistent results for the Agentverse bridge."""

import hashlib
import json
import sqlite3
import time
from contextlib import closing, contextmanager
from pathlib import Path
from secrets import token_urlsafe
from uuid import uuid4

from billing import Blocked

COOKIE = "__Host-judgeiq"
SESSION_TTL = 24 * 60 * 60
LINK_TTL = 15 * 60


def fingerprint(value):
    return hashlib.sha256(value.encode()).hexdigest()


class Results:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(mode=0o700, exist_ok=True)
        with self.transaction() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS practice(
                id TEXT PRIMARY KEY, owner TEXT NOT NULL, code TEXT NOT NULL UNIQUE,
                link TEXT UNIQUE, link_until INTEGER NOT NULL, expires INTEGER NOT NULL,
                cookie TEXT UNIQUE, config TEXT NOT NULL DEFAULT '', goal INTEGER NOT NULL DEFAULT 85, paused INTEGER NOT NULL DEFAULT 0, attempts TEXT NOT NULL DEFAULT '{}',
                narration TEXT NOT NULL DEFAULT '{}')""")

    @contextmanager
    def transaction(self):
        with closing(sqlite3.connect(self.path, timeout=4)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN IMMEDIATE")
            yield db

    def sweep(self):
        with self.transaction() as db:
            db.execute("DELETE FROM practice WHERE expires <= ?", (int(time.time()),))

    def create(self, owner):
        now = int(time.time())
        session_id, link, code = str(uuid4()), token_urlsafe(32), token_urlsafe(12)
        owner = fingerprint(owner)
        with self.transaction() as db:
            db.execute("DELETE FROM practice WHERE expires <= ?", (now,))
            total, owned = db.execute(
                "SELECT COUNT(*), COUNT(CASE WHEN owner=? THEN 1 END) FROM practice",
                (owner,),
            ).fetchone()
            if total >= 100 or owned >= 5:
                raise Blocked(
                    "Too many active practice sessions. Delete an old one or try later."
                )
            db.execute(
                "INSERT INTO practice(id,owner,code,link,link_until,expires) VALUES(?,?,?,?,?,?)",
                (
                    session_id,
                    owner,
                    fingerprint(code),
                    fingerprint(link),
                    now + LINK_TTL,
                    now + SESSION_TTL,
                ),
            )
        return link, code

    def redeem(self, link):
        now = int(time.time())
        cookie = token_urlsafe(32)
        with self.transaction() as db:
            count = db.execute(
                "UPDATE practice SET link=NULL,cookie=? WHERE link=? AND link_until>? AND expires>?",
                (fingerprint(cookie), fingerprint(link), now, now),
            ).rowcount
        return cookie if count else None

    def browser(self, cookie):
        if not cookie:
            return None
        with self.transaction() as db:
            return db.execute(
                "SELECT * FROM practice WHERE cookie=? AND expires>?",
                (fingerprint(cookie), int(time.time())),
            ).fetchone()

    def chat(self, owner, code):
        with self.transaction() as db:
            row = db.execute(
                "SELECT attempts,narration,goal,paused FROM practice WHERE owner=? AND code=? AND expires>?",
                (fingerprint(owner), fingerprint(code), int(time.time())),
            ).fetchone()
        if row is None:
            return None
        return {
            "attempts": list(json.loads(row["attempts"]).values()),
            "narration_ready": bool(json.loads(row["narration"])),
            "goal": row["goal"],
            "paused": bool(row["paused"]),
        }

    def save(self, sid, session):
        with self.transaction() as db:
            db.execute(
                "UPDATE practice SET config=?,goal=?,paused=?,attempts=?,narration=? WHERE id=? AND expires>?",
                (
                    session.config,
                    session.goal,
                    int(session.paused),
                    json.dumps(session.attempts),
                    json.dumps(session.audio),
                    sid,
                    int(time.time()),
                ),
            )

    def delete(self, sid):
        with self.transaction() as db:
            db.execute("DELETE FROM practice WHERE id=?", (sid,))
