"""Read-only mainnet wallet tracking. Only explicit refreshes contact an RPC."""

from __future__ import annotations

import hashlib
import json
import os
import random
import re
import sqlite3
import time
from datetime import datetime
from typing import Any

from .db import Database, utcnow_iso
from .money import PolicyError
from .rpc import (
    IntegrityHaltError,
    NativeReader,
    RateLimitRpcError,
    SchemaDriftError,
    TransientRpcError,
    compute_backoff_seconds,
)

VALID_CHAINS = ("ethereum", "base", "robinhood", "solana")
DEFAULT_RPC = {
    "ethereum": "https://ethereum-rpc.publicnode.com",
    "base": "https://base-rpc.publicnode.com",
    "solana": "https://api.mainnet-beta.solana.com",
}

BASE58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def decode_base58(s: str) -> bytes:
    n = 0
    for ch in s:
        n = n * 58 + BASE58_ALPHABET.index(ch)
    raw = n.to_bytes((n.bit_length() + 7) // 8, "big") if n else b""
    return b"\x00" * (len(s) - len(s.lstrip("1"))) + raw


def normalize_address(chain: str, address: str) -> str:
    addr = (address or "").strip()
    if chain == "solana":
        return addr
    return addr.lower()


def compact_json(obj: Any) -> str:
    return json.dumps(obj, separators=(",", ":"), sort_keys=True, ensure_ascii=False)


class WalletStore:
    """Shared wallet registration and optional incremental sync cursors."""

    def __init__(self, db: Database) -> None:
        self.db = db

    # ── Wallets & Cursors ────────────────────────────────────────────────────

    def upsert_wallet(
        self,
        *,
        chain: str,
        address: str,
        label: str = "",
        kind: str | None = None,
        is_dormant: bool | None = None,
        last_block: int | None = None,
        last_block_ts: int | None = None,
        last_to_block: int | None = None,
        last_from_block: int | None = None,
        last_nonce: int | None = None,
        last_signature: str | None = None,
        last_native_raw: str | None = None,
        last_tx_at: str | None = None,
        last_checked_at: str | None = None,
        last_to_checked_at: str | None = None,
        last_full_reconcile_at: str | None = None,
        token_accounts: dict[str, Any] | None = None,
        notes: str | None = None,
        conn: sqlite3.Connection | None = None,
    ) -> None:
        if chain not in VALID_CHAINS:
            raise PolicyError(f"unsupported chain: {chain!r}")
        addr = normalize_address(chain, address)
        wkind = kind or ("solana" if chain == "solana" else "evm")
        now = utcnow_iso()

        def _apply(c: sqlite3.Connection) -> None:
            existing = c.execute(
                "SELECT * FROM crypto_wallets WHERE chain = ? AND address = ?",
                (chain, addr),
            ).fetchone()
            if existing is None:
                # A fresh import has already scanned both directions through
                # its cutoff. Never infer this on an existing wallet.
                cutoff = last_block if wkind == "evm" else None
                c.execute(
                    """
                    INSERT INTO crypto_wallets (
                        chain, address, label, kind, is_dormant, last_block, last_block_ts,
                        last_nonce, last_signature, last_native_raw, last_tx_at,
                        last_checked_at, last_to_checked_at, last_full_reconcile_at,
                        token_accounts_json, notes, created_at, updated_at, last_to_block, last_from_block
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        chain,
                        addr,
                        label,
                        wkind,
                        1 if is_dormant else 0,
                        last_block,
                        last_block_ts,
                        last_nonce,
                        last_signature or "",
                        last_native_raw or "",
                        last_tx_at or "",
                        last_checked_at or "",
                        last_to_checked_at or "",
                        last_full_reconcile_at or "",
                        compact_json(token_accounts or {}),
                        notes or "",
                        now,
                        now,
                        last_to_block if last_to_block is not None else cutoff,
                        last_from_block if last_from_block is not None else cutoff,
                    ),
                )
            else:
                c.execute(
                    """
                    UPDATE crypto_wallets SET
                        label = COALESCE(NULLIF(?, ''), label),
                        is_dormant = COALESCE(?, is_dormant),
                        last_block = COALESCE(?, last_block),
                        last_block_ts = COALESCE(?, last_block_ts),
                        last_to_block = COALESCE(?, last_to_block),
                        last_from_block = COALESCE(?, last_from_block),
                        last_nonce = COALESCE(?, last_nonce),
                        last_signature = CASE WHEN ? IS NOT NULL THEN ? ELSE last_signature END,
                        last_native_raw = CASE WHEN ? IS NOT NULL THEN ? ELSE last_native_raw END,
                        last_tx_at = CASE WHEN ? IS NOT NULL AND ? > last_tx_at THEN ? ELSE last_tx_at END,
                        last_checked_at = COALESCE(?, last_checked_at),
                        last_to_checked_at = COALESCE(?, last_to_checked_at),
                        last_full_reconcile_at = COALESCE(?, last_full_reconcile_at),
                        token_accounts_json = CASE WHEN ? IS NOT NULL THEN ? ELSE token_accounts_json END,
                        notes = CASE WHEN ? IS NOT NULL THEN ? ELSE notes END,
                        updated_at = ?
                    WHERE chain = ? AND address = ?
                    """,
                    (
                        label,
                        (1 if is_dormant else 0) if is_dormant is not None else None,
                        last_block,
                        last_block_ts,
                        last_to_block,
                        last_from_block,
                        last_nonce,
                        last_signature,
                        last_signature or "",
                        last_native_raw,
                        last_native_raw or "",
                        last_tx_at,
                        last_tx_at or "",
                        last_tx_at or "",
                        last_checked_at,
                        last_to_checked_at,
                        last_full_reconcile_at,
                        compact_json(token_accounts) if token_accounts is not None else None,
                        compact_json(token_accounts) if token_accounts is not None else "{}",
                        notes,
                        notes or "",
                        now,
                        chain,
                        addr,
                    ),
                )

        if conn is not None:
            _apply(conn)
        else:
            with self.db.transaction() as c:
                _apply(c)

    def list_wallets(self, *, chain: str | None = None) -> list[dict[str, Any]]:
        conn = self.db.connect()
        try:
            if chain:
                rows = conn.execute(
                    "SELECT * FROM crypto_wallets WHERE chain = ? ORDER BY label, address",
                    (chain,),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM crypto_wallets ORDER BY chain, label, address").fetchall()
            out: list[dict[str, Any]] = []
            for r in rows:
                d = dict(r)
                d["is_dormant"] = bool(d["is_dormant"])
                d["token_accounts"] = json.loads(d.pop("token_accounts_json") or "{}")
                out.append(d)
            return out
        finally:
            conn.close()

    def own_addresses(self) -> set[str]:
        return {w["address"] for w in self.list_wallets()}


def _validate(chain: str, address: str) -> str:
    if not isinstance(chain, str) or chain not in DEFAULT_RPC:
        raise PolicyError("Choose ethereum, base or solana.")
    if not isinstance(address, str) or len(address) > 64:
        raise PolicyError("Enter a public wallet address.")
    address = normalize_address(chain, address)
    if chain == "solana":
        if (
            not 32 <= len(address) <= 44
            or not all(ch in BASE58_ALPHABET for ch in address)
            or len(decode_base58(address)) != 32
        ):
            raise PolicyError("Enter a 32-byte Solana public address in base58.")
    elif not re.fullmatch(r"0x[a-f0-9]{40}", address):
        raise PolicyError("Enter a 20-byte public address starting with 0x.")
    return address


def _view(row) -> dict:
    sol = row["chain"] == "solana"
    raw = row["last_native_raw"]
    balance = None
    if raw:
        places = 9 if sol else 18
        whole, part = divmod(int(raw), 10**places)
        balance = f"{whole}.{part:0{places}d}".rstrip("0").rstrip(".")
    return {
        "chain": row["chain"],
        "address": row["address"],
        "label": row["label"],
        "symbol": "SOL" if sol else "ETH",
        "balance": balance,
        "observed_at": row["last_checked_at"] or None,
        "error": row["balance_error"],
    }


def _get(conn, chain, address):
    row = conn.execute(
        "SELECT * FROM crypto_wallets WHERE chain=? AND address=?", (chain, address)
    ).fetchone()
    if not row:
        raise PolicyError("Add this wallet first.")
    return _view(row)


def add(db: Database, chain: str, address: str, label: str = "") -> dict:
    address = _validate(chain, address)
    if not isinstance(label, str) or len(label) > 80:
        raise PolicyError("Wallet labels can contain up to 80 characters.")
    with db.transaction() as conn:
        WalletStore(db).upsert_wallet(chain=chain, address=address, label=label.strip(), conn=conn)
        return _get(conn, chain, address)


def holdings(db: Database) -> list[dict]:
    """Read only cached native balances. A missing observation is never zero."""
    return [_view(row) for row in WalletStore(db).list_wallets()]


def refresh(db: Database, chain: str, address: str) -> dict:
    """Refresh one registered address. Reserve cost before I/O, keep old values on failure."""
    address = _validate(chain, address)
    endpoint = os.environ.get(f"LUTZ_{chain.upper()}_RPC_URL", DEFAULT_RPC[chain])
    try:
        reader = NativeReader(chain, endpoint)
    except (ValueError, IntegrityHaltError):
        raise PolicyError("Invalid HTTPS provider configuration.") from None
    provider = hashlib.sha256(reader.url.hostname.encode()).hexdigest()
    now = time.time()
    with db.transaction() as conn:
        item = _get(conn, chain, address)
        if item["observed_at"] and now - datetime.fromisoformat(item["observed_at"]).timestamp() < 120:
            return item
        gate = conn.execute("SELECT * FROM wallet_rpc_gates WHERE provider=?", (provider,)).fetchone()
        if gate and gate["until"] > now:
            return dict(item, error=item["error"] or "Provider busy or cooling down. Try later.")
        conn.execute("DELETE FROM wallet_refreshes WHERE started <= ?", (now - 86400,))
        day, hour = conn.execute(
            "SELECT count(*),count(*) FILTER(WHERE started>?) FROM wallet_refreshes", (now - 3600,)
        ).fetchone()
        if day >= 500 or hour >= 100:
            return dict(item, error="Workspace refresh budget reached. Try later.")
        lease = conn.execute("INSERT INTO wallet_refreshes(started) VALUES(?)", (now,)).lastrowid
        conn.execute(
            """INSERT INTO wallet_rpc_gates(provider,lease,until) VALUES(?,?,?)
                        ON CONFLICT(provider) DO UPDATE SET lease=excluded.lease,until=excluded.until""",
            (provider, lease, now + 30),
        )

    failures = (gate["failures"] if gate else 0) + 1
    raw = error = None
    try:
        raw = str(reader.read(address))
        failures = delay = 0
    except RateLimitRpcError as exc:
        error, delay = "Provider rate limit reached.", exc.retry_after_sec
    except TransientRpcError:
        error, delay = "Provider unavailable.", compute_backoff_seconds(failures) + random.random() * 5
    except (IntegrityHaltError, SchemaDriftError):
        error, delay = "Check the provider network and response format.", 3600

    with db.transaction() as conn:
        won = conn.execute(
            "UPDATE wallet_rpc_gates SET failures=?,until=? WHERE provider=? AND lease=?",
            (failures, time.time() + delay, provider, lease),
        ).rowcount
        if won:
            conn.execute(
                """UPDATE crypto_wallets SET balance_error=?,last_native_raw=coalesce(?,last_native_raw),
                            last_checked_at=coalesce(?,last_checked_at) WHERE chain=? AND address=?""",
                (error, raw, utcnow_iso() if raw is not None else None, chain, address),
            )
        return _get(conn, chain, address)
