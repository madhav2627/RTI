"""Durable idempotency and shared AI quotas, compatible with SQLite/PostgreSQL."""
from contextlib import closing
from dataclasses import dataclass
import hashlib
import json
import re
import secrets
import time

from database.db import create_analysis, get_connection, is_postgres
from limits import parse_many


def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Claim:
    owner_digest: str
    request_key: str
    payload_digest: str
    lease: str
    receipt_seconds: int
    status: str
    analysis_id: int | None = None


def claim_brief(path, owner, action, name, text, nonce=None, now=None):
    """Acquire an exclusive short-lived lease, or return the prior receipt."""
    now = int(time.time()) if now is None else int(now)
    payload = digest(json.dumps([action, name, text], ensure_ascii=False, separators=(",", ":")))
    if nonce is not None and (not isinstance(nonce, str) or not re.fullmatch(r"[A-Za-z0-9_-]{16,128}", nonce)):
        raise ValueError("Invalid submission identifier. Reload the workspace and try again.")
    key = digest("explicit:" + nonce) if nonce else digest("implicit:" + payload)
    scope = digest(owner)
    lease = secrets.token_urlsafe(24)
    receipt_seconds = 86400 if nonce else 30
    with closing(get_connection(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        # Never retain expired receipts or abandoned leases indefinitely.
        db.execute("DELETE FROM brief_creation_requests WHERE expires_at<=?", (now,))
        inserted = db.execute(
            """INSERT INTO brief_creation_requests(owner_digest,request_key,payload_digest,lease,expires_at)
               VALUES(?,?,?,?,?) ON CONFLICT DO NOTHING""",
            (scope, key, payload, lease, now + 90),
        )
        if inserted.rowcount:
            return Claim(scope, key, payload, lease, receipt_seconds, "new")
        row = db.execute(
            """SELECT payload_digest,lease,analysis_id FROM brief_creation_requests
               WHERE owner_digest=? AND request_key=?""", (scope, key)
        ).fetchone()
        if row is None:
            return Claim(scope, key, payload, lease, receipt_seconds, "pending")
        if row["payload_digest"] != payload:
            return Claim(scope, key, payload, lease, receipt_seconds, "conflict")
        return Claim(scope, key, payload, lease, receipt_seconds,
                     "replay" if row["analysis_id"] is not None else "pending", row["analysis_id"])


def abandon_brief(path, claim):
    """Allow a deliberate retry after a confirmed failure; never delete another lease."""
    if claim.status != "new":
        return
    with closing(get_connection(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""DELETE FROM brief_creation_requests
                     WHERE owner_digest=? AND request_key=? AND lease=? AND analysis_id IS NULL""",
                   (claim.owner_digest, claim.request_key, claim.lease))


def finish_brief(path, claim, owner, payload, now=None):
    """Commit the new brief and its receipt atomically; a stale lease cannot write."""
    now = int(time.time()) if now is None else int(now)
    with closing(get_connection(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        lock = " FOR UPDATE" if is_postgres(path) else ""
        row = db.execute(
            """SELECT lease,expires_at,analysis_id FROM brief_creation_requests
               WHERE owner_digest=? AND request_key=?""" + lock,
            (claim.owner_digest, claim.request_key),
        ).fetchone()
        if not row or row["lease"] != claim.lease or row["expires_at"] <= now or row["analysis_id"] is not None:
            return None
        saved = create_analysis(path, payload, owner, connection=db)
        db.execute("""UPDATE brief_creation_requests SET analysis_id=?,expires_at=?
                      WHERE owner_digest=? AND request_key=? AND lease=?""",
                   (saved["id"], now + claim.receipt_seconds, claim.owner_digest, claim.request_key, claim.lease))
        return saved


def shared_ai_quota(path, owner, client_ip, user_limits, global_limits="", *, now=None, include_global=True):
    """Atomically count requests in true rolling windows, shared across app instances."""
    now = int(time.time()) if now is None else int(now)
    personal = [(item.amount, item.get_expiry()) for item in parse_many(user_limits)]
    global_rules = [(item.amount, item.get_expiry()) for item in parse_many(global_limits)] if global_limits else []
    scopes = [(digest("rti-owner:" + owner), personal), (digest("rti-ip:" + client_ip), personal)]
    if include_global and global_rules:
        scopes.append((digest("rti-ai-global"), global_rules))
    longest = max([86400] + [seconds for rules in (personal, global_rules) for _, seconds in rules])
    # One short transaction serializes quota checks; the AI call is NEVER inside it.
    with closing(get_connection(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if is_postgres(path):
            db.execute("SELECT pg_advisory_xact_lock(74201932)")
        db.execute("DELETE FROM ai_request_events WHERE hit_at<=?", (now - longest,))
        retry_after = 0
        for scope, rules in scopes:
            for amount, seconds in rules:
                row = db.execute("""SELECT COUNT(*) AS count,MIN(hit_at) AS oldest FROM ai_request_events
                                  WHERE scope_digest=? AND hit_at>?""", (scope, now - seconds)).fetchone()
                if row["count"] >= amount:
                    retry_after = max(retry_after, int(row["oldest"]) + seconds - now, 1)
        if retry_after:
            return retry_after
        db.executemany("INSERT INTO ai_request_events(scope_digest,hit_at) VALUES(?,?)",
                       [(scope, now) for scope, _ in scopes])
        return 0
