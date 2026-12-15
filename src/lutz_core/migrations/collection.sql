CREATE TABLE IF NOT EXISTS collector_groups (
    group_key TEXT PRIMARY KEY,
    label TEXT NOT NULL,
    tier TEXT NOT NULL DEFAULT 'other'
        CHECK (tier IN ('core', 'other', 'wishlist')),
    sort_order INTEGER NOT NULL DEFAULT 50,
    description TEXT NOT NULL DEFAULT '',
    accent_color TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS collector_items (
    item_id TEXT PRIMARY KEY,
    group_key TEXT NOT NULL REFERENCES collector_groups(group_key),
    catalog_id TEXT,
    title TEXT NOT NULL,
    subtitle TEXT NOT NULL DEFAULT '',
    finish TEXT NOT NULL DEFAULT 'standard',
    quantity INTEGER NOT NULL DEFAULT 1 CHECK (quantity >= 1),
    status TEXT NOT NULL DEFAULT 'owned'
        CHECK (status IN ('owned', 'sold', 'traded', 'gifted', 'lost')),
    acquired_date TEXT NOT NULL DEFAULT '',
    acquired_from TEXT NOT NULL DEFAULT '',
    cost_cents INTEGER CHECK (cost_cents IS NULL OR cost_cents >= 0),
    cost_basis_verified INTEGER NOT NULL DEFAULT 1 CHECK (cost_basis_verified IN (0, 1)),
    est_value_cents INTEGER CHECK (est_value_cents IS NULL OR est_value_cents >= 0),
    valuation_mode TEXT NOT NULL DEFAULT 'manual'
        CHECK (valuation_mode = 'manual'),
    est_value_source TEXT NOT NULL DEFAULT '',
    est_value_as_of TEXT NOT NULL DEFAULT '',
    sold_date TEXT NOT NULL DEFAULT '',
    sold_cents INTEGER CHECK (sold_cents IS NULL OR sold_cents >= 0),
    condition TEXT NOT NULL DEFAULT '',
    grader TEXT NOT NULL DEFAULT '',
    grade TEXT NOT NULL DEFAULT '',
    cert_number TEXT NOT NULL DEFAULT '',
    storage_location TEXT NOT NULL DEFAULT '',
    image_url TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    tags_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_collector_items_group_status
    ON collector_items (group_key, status, acquired_date DESC);

CREATE TABLE IF NOT EXISTS collector_valuations (
    val_id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id TEXT NOT NULL REFERENCES collector_items(item_id) ON DELETE CASCADE,
    observed_at TEXT NOT NULL,
    est_value_cents INTEGER NOT NULL CHECK (est_value_cents >= 0),
    source TEXT NOT NULL DEFAULT 'manual',
    confidence TEXT NOT NULL DEFAULT 'estimate'
        CHECK (confidence IN ('market_api', 'comp', 'appraisal', 'estimate')),
    notes TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_collector_valuations_item_time
    ON collector_valuations (item_id, observed_at DESC);

CREATE TABLE IF NOT EXISTS collector_watchlist (
    watch_id TEXT PRIMARY KEY,
    group_key TEXT NOT NULL REFERENCES collector_groups(group_key),
    catalog_id TEXT,
    title TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'watching'
        CHECK (status IN ('watching', 'acquired', 'paused', 'archived')),
    priority TEXT NOT NULL DEFAULT 'normal'
        CHECK (priority IN ('grail', 'high', 'normal', 'low')),
    target_max_cents INTEGER CHECK (target_max_cents IS NULL OR target_max_cents >= 0),
    last_seen_cents INTEGER CHECK (last_seen_cents IS NULL OR last_seen_cents >= 0),
    target_condition TEXT NOT NULL DEFAULT '',
    search_query TEXT NOT NULL DEFAULT '',
    sources_json TEXT NOT NULL DEFAULT '[]',
    check_cadence_days INTEGER NOT NULL DEFAULT 7 CHECK (check_cadence_days >= 1),
    last_checked_at TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    image_url TEXT NOT NULL DEFAULT '',
    price_tiers_json TEXT NOT NULL DEFAULT '[]',
    acquired_item_id TEXT REFERENCES collector_items(item_id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_collector_watchlist_group_status
    ON collector_watchlist (group_key, status, priority);

CREATE TABLE collector_requests (
    request_id TEXT PRIMARY KEY,
    digest TEXT NOT NULL,
    record TEXT NOT NULL
);
