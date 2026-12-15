"""Turn recurring evidence into weekly proposals. Only the owner promotes lessons."""

import hashlib
import json
from datetime import datetime, timedelta

from .db import Database, utcnow_iso

_FIELDS = ("id", "vertical", "title", "evidence", "counter", "lesson", "status")


def canonical_digest(payload: object) -> str:
    encoded = json.dumps(
        payload,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _candidate(conn, vertical, now, week, rules):
    instant = datetime.fromisoformat(now)
    data = rules[vertical](conn, (instant - timedelta(days=28)).isoformat(), now, instant - timedelta(days=7))
    if not data:
        return
    data["vertical"] = vertical
    data["week"] = week
    data["id"] = canonical_digest(data)
    data["sources_json"] = json.dumps(data.pop("sources"), sort_keys=True, separators=(",", ":"))
    data["created_at"] = now
    return data


def _public(row):
    return {k: row[k] for k in _FIELDS}


def review(db: Database, rules: dict, clock=utcnow_iso) -> dict:
    """Refresh undecided proposals only. Changed evidence gets a new decision ID."""
    with db.transaction() as conn:
        now = clock()
        week = datetime.fromisoformat(now).strftime("%G-W%V")
        for vertical in rules:
            if conn.execute(
                """SELECT 1 FROM weekly_review
                WHERE vertical=? AND week=? AND status!='pending'""",
                (vertical, week),
            ).fetchone():
                continue
            candidate = _candidate(conn, vertical, now, week, rules)
            if candidate:
                previous = conn.execute(
                    """SELECT status,sources_json FROM weekly_review
                    WHERE vertical=? AND lesson=? AND status!='pending' ORDER BY week DESC LIMIT 1""",
                    (vertical, candidate["lesson"]),
                ).fetchone()
                if previous and (
                    previous["status"] == "accepted" or previous["sources_json"] == candidate["sources_json"]
                ):
                    candidate = None
            if not candidate:
                conn.execute(
                    "DELETE FROM weekly_review WHERE week=? AND vertical=? AND status='pending'",
                    (week, vertical),
                )
                continue
            conn.execute(
                """INSERT INTO weekly_review
                (id,week,vertical,title,evidence,counter,lesson,sources_json,created_at)
                VALUES (:id,:week,:vertical,:title,:evidence,:counter,:lesson,:sources_json,:created_at)
                ON CONFLICT(week,vertical) DO UPDATE SET
                    id=excluded.id,title=excluded.title,evidence=excluded.evidence,counter=excluded.counter,
                    lesson=excluded.lesson,sources_json=excluded.sources_json,created_at=excluded.created_at
                WHERE weekly_review.status='pending' AND weekly_review.id != excluded.id""",
                candidate,
            )
        rows = conn.execute(
            """SELECT * FROM weekly_review WHERE week=? OR status='accepted'
                               ORDER BY week DESC, vertical LIMIT 8""",
            (week,),
        )
        return {"week": week, "proposals": [_public(row) for row in rows]}


def decide(db: Database, body: dict, rules: dict, clock=utcnow_iso) -> dict:
    if not isinstance(body, dict) or not isinstance(body.get("id"), str) or len(body["id"]) != 64:
        raise ValueError("Choose an existing review proposal.")
    status = body.get("status")
    if status not in ("accepted", "dismissed", "revoked"):
        raise ValueError("Choose accepted, dismissed or revoked.")
    with db.transaction() as conn:
        now = clock()
        week = datetime.fromisoformat(now).strftime("%G-W%V")
        row = conn.execute("SELECT * FROM weekly_review WHERE id=?", (body["id"],)).fetchone()
        if not row:
            raise ValueError("Proposal unavailable. Refresh the review.")
        if status == row["status"]:
            return _public(row)
        if status == "revoked":
            if row["status"] != "accepted":
                raise ValueError("Only accepted proposals can be revoked.")
            conn.execute(
                "UPDATE weekly_review SET status='revoked', revoked_at=? WHERE id=?", (now, row["id"])
            )
        else:
            if row["status"] != "pending" or week != row["week"]:
                raise ValueError("That decision is out of date. Refresh the review.")
            candidate = _candidate(conn, row["vertical"], now, week, rules)
            if not candidate or candidate["id"] != row["id"]:
                raise ValueError("Evidence changed. Refresh the review.")
            conn.execute(
                "UPDATE weekly_review SET status=?, decided_at=? WHERE id=?", (status, now, row["id"])
            )
        return {**_public(row), "status": status}


def lessons(db: Database, vertical: str, rules: dict) -> str:
    """Only owner-approved, vertical-specific hints. Never return raw source text."""
    if vertical not in rules:
        return ""
    conn = db.connect()
    try:
        rows = conn.execute(
            """SELECT week,lesson FROM weekly_review WHERE vertical=? AND status='accepted'
                               ORDER BY decided_at DESC LIMIT 4""",
            (vertical,),
        )
        return "\n".join(f"- {r['week']} · {r['lesson'][:300]}" for r in rows)
    finally:
        conn.close()
