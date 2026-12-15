-- Private practice. Attempts are text and are never evaluated as code.
CREATE TABLE study_sessions (
    lesson INTEGER PRIMARY KEY CHECK (lesson > 0),
    attempted_at TEXT NOT NULL,
    work TEXT NOT NULL,
    checks_json TEXT NOT NULL,
    completed_at TEXT,
    study_day TEXT,
    rating TEXT CHECK (rating IN ('repeat', 'guided', 'solo')),
    takeaway TEXT,
    CHECK ((completed_at IS NULL AND study_day IS NULL AND rating IS NULL AND takeaway IS NULL)
        OR (completed_at IS NOT NULL AND study_day IS NOT NULL AND rating IS NOT NULL AND takeaway IS NOT NULL))
);

CREATE TABLE study_cards (
    card_id INTEGER PRIMARY KEY,
    topic TEXT NOT NULL,
    prompt TEXT NOT NULL,
    answer TEXT NOT NULL,
    hint TEXT NOT NULL,
    feedback TEXT NOT NULL,
    next_review TEXT,
    UNIQUE(topic, prompt)
);
CREATE INDEX study_due ON study_cards(next_review,card_id);
