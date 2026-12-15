"""Study journal and spaced recall. Answers are always text, never executable."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from contextlib import closing
from datetime import date, datetime, timedelta

from .db import Database, utcnow_iso


def load_sessions(conn: sqlite3.Connection):
    rows = conn.execute("SELECT * FROM study_sessions ORDER BY lesson").fetchall()
    pending = rows.pop() if rows and not rows[-1]["completed_at"] else None
    return rows, pending


def progress(days: set[date], today: date) -> dict:
    cursor = today if today in days else today - timedelta(days=1)
    streak = 0
    while cursor in days:
        streak += 1
        cursor -= timedelta(days=1)
    return {"done_today": today in days, "streak": streak, "study_day": today.isoformat()}


def review_interval(correct: bool) -> int:
    """Measure intervals in days for flashcards, or in sessions for a course."""
    return 14 if correct else 1


def _correct(answer: str, expected: str) -> bool:
    return answer.casefold() == expected.casefold() or (answer == expected + ".0" and expected.isdigit())


def _record(conn, number, now, work, checks):
    conn.execute(
        "INSERT INTO study_sessions(lesson,attempted_at,work,checks_json) VALUES(?,?,?,?)",
        (number, now, work, json.dumps(checks)),
    )


def _finish(conn, number, now, day, rating, takeaway):
    changed = conn.execute(
        "UPDATE study_sessions SET completed_at=?,study_day=?,rating=?,takeaway=? "
        "WHERE lesson=? AND completed_at IS NULL",
        (now, day.isoformat(), rating, takeaway, number),
    )
    if changed.rowcount != 1:
        raise ValueError("No pending attempt.")


def _text(value, minimum: int, maximum: int) -> str:
    if not isinstance(value, str) or not minimum <= len(value.strip()) <= maximum:
        raise ValueError(f"Enter between {minimum} and {maximum} characters.")
    return value.strip()


def submit_session(
    db: Database,
    body: dict,
    *,
    total: int,
    clock: Callable[[], str],
    day: Callable[[str], date],
    checks_for: Callable[[list, int], list[dict]],
    expected_for: Callable[[dict], str],
) -> None:
    """Save an immutable first attempt, then a self-assessment. Replays cannot skip a lesson."""
    if not isinstance(body, dict) or type(body.get("lesson")) is not int:
        raise ValueError("A lesson number is required.")
    number = body["lesson"]
    action = body.get("action")
    if not 1 <= number <= total or action not in ("attempt", "complete"):
        raise ValueError("Unknown study action or lesson.")
    with db.transaction() as conn:
        history, pending = load_sessions(conn)
        now = clock()
        if number > len(history) + 1:
            raise ValueError("Finish the current lesson first.")
        if number <= len(history):
            saved = history[number - 1]
            if action == "attempt":
                matches = saved["work"] == body.get("work") and body.get("answers") == [
                    c["response"] for c in json.loads(saved["checks_json"])
                ]
            else:
                matches = saved["rating"] == body.get("rating") and saved["takeaway"] == body.get("takeaway")
            if not matches:
                raise ValueError("This session is already saved. Refresh to see the latest work.")
        elif action == "attempt":
            work = _text(body.get("work"), 8, 6000)
            checks = checks_for(history, number)
            answers = body.get("answers")
            if not isinstance(answers, list) or len(answers) != len(checks):
                raise ValueError(
                    "The questions have changed. Copy your work and refresh to see the current lesson."
                )
            for check, raw in zip(checks, answers):
                answer = _text(raw, 1, 80)
                check.update(response=answer, correct=_correct(answer, expected_for(check)))
            if pending:
                if pending["work"] != work or json.loads(pending["checks_json"]) != checks:
                    raise ValueError("Another attempt is already saved. Refresh to review it.")
            else:
                _record(conn, number, now, work, checks)
        else:
            rating = body.get("rating")
            if not pending or rating not in ("repeat", "guided", "solo"):
                raise ValueError("Submit your attempt and choose how much help you needed.")
            takeaway = _text(body.get("takeaway"), 4, 1000)
            _finish(conn, number, now, day(now), rating, takeaway)


def add_card(db: Database, topic: str, prompt: str, answer: str, hint: str = "", feedback: str = "") -> dict:
    """A topic and question identify one immutable flashcard."""
    values = (
        _text(topic, 1, 100),
        _text(prompt, 1, 1000),
        _text(answer, 1, 200),
        _text(hint, 0, 500),
        _text(feedback, 0, 1000),
    )
    with db.transaction() as conn:
        conn.execute(
            """INSERT INTO study_cards(topic,prompt,answer,hint,feedback) VALUES (?,?,?,?,?)
                        ON CONFLICT(topic,prompt) DO NOTHING""",
            values,
        )
        row = conn.execute(
            "SELECT card_id,answer,hint,feedback FROM study_cards WHERE topic=? AND prompt=?", values[:2]
        ).fetchone()
        if tuple(row)[1:] != values[2:]:
            raise ValueError("This question already exists with different content.")
        return {"card_id": row["card_id"]}


def sample_deck(db: Database) -> None:
    for prompt, answer, hint, feedback in (
        (
            "How many beats does a quarter note get in 4/4 time?",
            "1",
            "The lower 4 names the beat.",
            "A quarter note is the unit of one beat in 4/4 time.",
        ),
        (
            "How many quarter notes fill one bar of 3/4 time?",
            "3",
            "Read the upper number.",
            "Each bar contains three beats and each beat lasts a quarter note.",
        ),
        (
            "How many eighth notes equal one quarter note?",
            "2",
            "How many eighths make a quarter?",
            "Two eighth notes fit inside the same beat as one quarter note.",
        ),
    ):
        add_card(db, "Music theory", prompt, answer, hint, feedback)


def _next(conn, today: date) -> sqlite3.Row | None:
    return conn.execute(
        """
        SELECT card_id,topic,prompt,hint FROM study_cards
        WHERE next_review IS NULL OR next_review <= ?
        ORDER BY next_review IS NULL, next_review, card_id LIMIT 1
    """,
        (today.isoformat(),),
    ).fetchone()


def summary(db: Database) -> dict:
    """Return the next due flashcard, keeping the answer hidden until submission."""
    today = datetime.fromisoformat(utcnow_iso()).date()
    with closing(db.connect()) as conn:
        conn.execute("BEGIN")
        total, due = conn.execute(
            """
            SELECT count(*),count(*) FILTER (WHERE next_review IS NULL OR next_review<=?) FROM study_cards
        """,
            (today.isoformat(),),
        ).fetchone()
        days = {
            date.fromisoformat(r[0])
            for r in conn.execute("SELECT DISTINCT study_day FROM study_sessions WHERE study_day IS NOT NULL")
        }
        completed = conn.execute(
            "SELECT count(*) FROM study_sessions WHERE completed_at IS NOT NULL"
        ).fetchone()[0]
        card = _next(conn, today)
        lesson = dict(card, number=completed + 1) if card else None
    return {**progress(days, today), "completed": completed, "total": total, "due": due, "lesson": lesson}


def answer(db: Database, lesson: int, card_id: int, answer: str) -> dict:
    """Grade one card and advance its review date atomically with the journal."""
    if any(type(n) is not int or not 1 <= n < 2**63 for n in (lesson, card_id)):
        raise ValueError("A lesson and card number are required.")
    response = _text(answer, 1, 200)
    with db.transaction() as conn:
        saved = conn.execute("SELECT checks_json FROM study_sessions WHERE lesson=?", (lesson,)).fetchone()
        if saved:
            check = json.loads(saved[0])[0]
            if check["card_id"] != card_id or check["response"] != response:
                raise ValueError("This lesson already has a different answer.")
            return check["result"]
        now = utcnow_iso()
        today = datetime.fromisoformat(now).date()
        card = _next(conn, today)
        number = conn.execute("SELECT coalesce(max(lesson),0)+1 FROM study_sessions").fetchone()[0]
        if not card or card["card_id"] != card_id or number != lesson:
            raise ValueError("Refresh to see the current lesson.")
        expected, feedback = conn.execute(
            "SELECT answer,feedback FROM study_cards WHERE card_id=?", (card_id,)
        ).fetchone()
        correct = _correct(response, expected)
        next_review = (today + timedelta(days=review_interval(correct))).isoformat()
        result = {"correct": correct, "expected": expected, "feedback": feedback, "next_review": next_review}
        _record(conn, lesson, now, response, [{"card_id": card_id, "response": response, "result": result}])
        _finish(conn, lesson, now, today, "solo" if correct else "repeat", feedback)
        conn.execute("UPDATE study_cards SET next_review=? WHERE card_id=?", (next_review, card_id))
        return result
