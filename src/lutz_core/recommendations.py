"""Scoped advice history. A caller supplies evidence, never a timestamp or a verdict on its truth."""

from contextlib import closing
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from .db import utcnow_iso

CHANGES = ("evidence", "correction", "objective")
LIMITS = dict(subject=150, stance=500, confidence=40, evidence=500, counter_case=400, reconsider_if=300)


def text(value, field, limit):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit:
        raise ValueError(f"Provide {field} (1–{limit} characters).")
    return value.strip()


def normalize_topic(topic):
    if topic == "":
        return ""
    return text(topic, "topic", 64).lower()


def prepare(*, section, topic="", previous_id=None, change_kind=None, change_reason=None, labels=None, **fields):
    """Use the same contract for a standalone record and a domain-specific record."""
    if fields.keys() != LIMITS.keys():
        raise ValueError("Expected " + ", ".join(LIMITS))
    names = labels or {}
    data = {k: text(fields[k], names.get(k, k), limit) for k, limit in LIMITS.items()}
    if data["counter_case"].casefold() == data["stance"].casefold():
        raise ValueError("Give a distinct counter-case.")
    if previous_id is None:
        if change_kind is not None or change_reason is not None:
            raise ValueError("A change needs the previous_id.")
    else:
        previous_id = text(previous_id, "previous_id", 160)
        if change_kind not in CHANGES:
            raise ValueError("Identify new evidence, a correction or a changed objective.")
        change_reason = text(change_reason, "change_reason", 500)
    return dict(data, section=text(section, "section", 64), topic=normalize_topic(topic),
                previous_id=previous_id, change_kind=change_kind, change_reason=change_reason)


def check_revision(latest, data):
    """Call inside the write transaction. An exact retry returns the same current record."""
    if latest is None:
        if data["previous_id"] is not None:
            raise ValueError("No prior recommendation for this subject.")
        return
    if all(latest[key] == value for key, value in data.items()):
        return latest["id"]
    if data["previous_id"] != latest["id"]:
        raise ValueError("Reload this subject and reference its latest recommendation.")
    previous_evidence = (latest["evidence"] or "").casefold().split()
    if data["change_kind"] == "evidence" and data["evidence"].casefold().split() == previous_evidence:
        raise ValueError("Supply the new evidence that changed the recommendation.")


def record(db, **fields):
    data = prepare(**fields)
    with db.transaction() as conn:
        latest = conn.execute("""SELECT * FROM recommendations
            WHERE section=:section AND topic=:topic AND subject=:subject ORDER BY rowid DESC LIMIT 1""",
            data).fetchone()
        if check_revision(latest, data):
            return dict(latest)
        if data["change_kind"] == "objective" and data["evidence"] != latest["evidence"]:
            raise ValueError("Changing the objective cannot rewrite factual evidence.")
        data.update(id=uuid4().hex, created_at=utcnow_iso())
        conn.execute("""INSERT INTO recommendations
            (id,section,topic,subject,created_at,stance,confidence,evidence,counter_case,reconsider_if,
             previous_id,change_kind,change_reason)
            VALUES (:id,:section,:topic,:subject,:created_at,:stance,:confidence,:evidence,:counter_case,
                    :reconsider_if,:previous_id,:change_kind,:change_reason)""", data)
    return data


class History:
    """Subclasses can project existing domain rows without copying them into another store."""

    source = "SELECT rowid AS seq, * FROM recommendations"
    recent_days = 7

    @classmethod
    def recall(cls, db, section, topic="", subject=None, query=None):
        """Offer a small recent index, keyword search, or original+latest lookup for one subject."""
        if subject is not None and query is not None:
            raise ValueError("Specify either subject or query.")
        clean_topic = normalize_topic(topic)
        with closing(db.connect()) as conn:
            if subject is not None:
                rows = conn.execute(f"""WITH matches AS (
                    SELECT * FROM ({cls.source}) WHERE section=? AND topic=? AND subject=?
                ) SELECT * FROM matches WHERE seq=(SELECT min(seq) FROM matches)
                    OR seq=(SELECT max(seq) FROM matches) ORDER BY seq DESC""",
                    (section, clean_topic, text(subject, "subject", LIMITS["subject"])))
            elif query is not None:
                needle = text(query, "query", LIMITS["subject"])
                pattern = "%" + needle.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
                topic_sql = "AND topic=? " if clean_topic else ""
                params = (section, clean_topic, pattern, pattern) if clean_topic else (section, pattern, pattern)
                rows = conn.execute(f"""SELECT id,topic,subject,created_at,substr(stance,1,160) AS summary
                    FROM ({cls.source}) r WHERE section=? {topic_sql}
                    AND (subject LIKE ? ESCAPE '\\' OR stance LIKE ? ESCAPE '\\')
                    AND NOT EXISTS (SELECT 1 FROM ({cls.source}) n WHERE n.section=r.section
                        AND n.topic=r.topic AND n.subject=r.subject AND n.seq>r.seq)
                    ORDER BY created_at DESC, seq DESC LIMIT 5""", params)
            else:
                cutoff = (datetime.now(UTC) - timedelta(days=cls.recent_days)).isoformat(timespec="seconds")
                topic_sql = "AND topic=? " if clean_topic else ""
                params = (section, clean_topic, cutoff) if clean_topic else (section, cutoff)
                rows = conn.execute(f"""SELECT id,topic,subject,created_at,substr(stance,1,160) AS summary
                    FROM ({cls.source}) r WHERE section=? {topic_sql}AND created_at>=?
                    AND NOT EXISTS (SELECT 1 FROM ({cls.source}) n WHERE n.section=r.section
                        AND n.topic=r.topic AND n.subject=r.subject AND n.seq>r.seq)
                    ORDER BY created_at DESC, seq DESC LIMIT 3""", params)
            return [{key: row[key] for key in row.keys() if key != "seq"} for row in rows]
