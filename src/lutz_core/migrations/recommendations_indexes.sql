CREATE INDEX IF NOT EXISTS recommendation_recent
    ON recommendations(section, topic, created_at);
CREATE INDEX IF NOT EXISTS recommendation_section_recent
    ON recommendations(section, created_at);
