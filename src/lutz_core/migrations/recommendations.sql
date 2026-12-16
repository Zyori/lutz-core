-- Historical advice stays separate from owner decisions and approved lessons.
CREATE TABLE recommendations (
    id TEXT PRIMARY KEY,
    section TEXT NOT NULL,
    topic TEXT NOT NULL,
    subject TEXT COLLATE NOCASE NOT NULL,
    created_at TEXT NOT NULL,
    stance TEXT NOT NULL,
    confidence TEXT NOT NULL,
    evidence TEXT NOT NULL,
    counter_case TEXT NOT NULL,
    reconsider_if TEXT NOT NULL,
    previous_id TEXT UNIQUE REFERENCES recommendations(id),
    change_kind TEXT,
    change_reason TEXT,
    CHECK ((previous_id IS NULL AND change_kind IS NULL AND change_reason IS NULL)
        OR (previous_id IS NOT NULL AND change_kind IN ('evidence','correction','objective')
            AND change_kind IS NOT NULL AND length(trim(change_reason)) > 0 AND change_reason IS NOT NULL))
);
CREATE UNIQUE INDEX recommendation_origin ON recommendations(section, topic, subject)
    WHERE previous_id IS NULL;
CREATE INDEX recommendation_lookup ON recommendations(section, topic, subject);
CREATE TRIGGER recommendation_no_update BEFORE UPDATE ON recommendations
BEGIN
    SELECT RAISE(ABORT, 'append a revision instead');
END;
CREATE TRIGGER recommendation_no_delete BEFORE DELETE ON recommendations
BEGIN
    SELECT RAISE(ABORT, 'recommendation history is immutable');
END;
