-- A pending suggestion can change with new evidence. Decisions retain their exact source set.
CREATE TABLE weekly_review (
    id TEXT PRIMARY KEY,
    week TEXT NOT NULL,
    vertical TEXT NOT NULL,
    title TEXT NOT NULL,
    evidence TEXT NOT NULL,
    counter TEXT NOT NULL,
    lesson TEXT NOT NULL,
    sources_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','accepted','dismissed','revoked')),
    created_at TEXT NOT NULL,
    decided_at TEXT,
    revoked_at TEXT,
    UNIQUE(week, vertical)
);
CREATE UNIQUE INDEX weekly_review_active ON weekly_review(vertical, lesson) WHERE status = 'accepted';
