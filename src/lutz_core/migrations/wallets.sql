CREATE TABLE IF NOT EXISTS crypto_wallets (
    chain TEXT NOT NULL CHECK (chain IN ('ethereum', 'base', 'robinhood', 'solana')),
    address TEXT NOT NULL,
    label TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL CHECK (kind IN ('evm', 'solana')),
    is_dormant INTEGER NOT NULL DEFAULT 0 CHECK (is_dormant IN (0, 1)),
    last_block INTEGER,
    last_block_ts INTEGER,
    last_to_block INTEGER CHECK(last_to_block >= 0),
    last_from_block INTEGER CHECK(last_from_block >= 0),
    last_nonce INTEGER,
    last_signature TEXT NOT NULL DEFAULT '',
    last_native_raw TEXT NOT NULL DEFAULT '',
    last_tx_at TEXT NOT NULL DEFAULT '',
    last_checked_at TEXT NOT NULL DEFAULT '',
    last_to_checked_at TEXT NOT NULL DEFAULT '',
    last_full_reconcile_at TEXT NOT NULL DEFAULT '',
    token_accounts_json TEXT NOT NULL DEFAULT '{}',
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    balance_error TEXT,
    PRIMARY KEY (chain, address)
);

-- Cross-process reservations. Do not persist provider URLs or credentials.
CREATE TABLE wallet_rpc_gates (
    provider TEXT PRIMARY KEY,
    lease INTEGER NOT NULL,
    until REAL NOT NULL,
    failures INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE wallet_refreshes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started REAL NOT NULL
);
