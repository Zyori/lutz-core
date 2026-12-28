"""SQLite collection ledger. Prices are totals for a lot, in exact cents."""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import sqlite3
from contextlib import closing, nullcontext
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from .db import Database, utcnow_iso
from .money import PolicyError, parse_decimal

VALID_TIERS = ("core", "other", "wishlist")
VALID_ITEM_STATUSES = ("owned", "sold", "traded", "gifted", "lost")
VALID_CONFIDENCES = ("market_api", "comp", "appraisal", "estimate")
VALID_WATCH_STATUSES = ("watching", "acquired", "paused", "archived")
VALID_WATCH_PRIORITIES = ("grail", "high", "normal", "low")

PRIORITY_ORDER_SQL = "CASE priority WHEN 'grail' THEN 0 WHEN 'high' THEN 1 WHEN 'normal' THEN 2 ELSE 3 END"
STALE_MANUAL_DAYS = 30
_UNSET: Any = object()

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,47}$")
_DATE_RE = re.compile(r"^(\d{4})(-\d{2})?(-\d{2})?$")


def dollars_to_cents(value: object, name: str, *, allow_none: bool = True) -> int | None:
    """Parse an exact dollar amount (string/int/Decimal, no float) into integer cents."""
    if value is None:
        if allow_none:
            return None
        raise PolicyError(f"{name} is required")
    if isinstance(value, str) and not value.strip():
        if allow_none:
            return None
        raise PolicyError(f"{name} is required")
    if isinstance(value, str):
        cleaned = value.strip().lstrip("$").replace(",", "")
    else:
        cleaned = value
    dec = parse_decimal(cleaned, name, allow_none=False, low=Decimal(0), max_scale=2)
    assert dec is not None
    return int((dec * Decimal(100)).to_integral_value(rounding=ROUND_HALF_UP))


def cents_to_dollars(cents: int | None) -> str | None:
    if cents is None:
        return None
    dec = (Decimal(cents) / Decimal(100)).quantize(Decimal("0.01"))
    return f"{dec:.2f}"


def compute_delta(cost_cents: int | None, est_value_cents: int | None) -> dict[str, Any]:
    """Compute exact unrealized gain/loss only when both cost and est value exist."""
    if cost_cents is None or est_value_cents is None:
        return {
            "delta_cents": None,
            "delta_dollars": None,
            "roi_pct": None,
        }
    delta = est_value_cents - cost_cents
    roi_pct: str | None = None
    if cost_cents > 0:
        pct = ((Decimal(delta) / Decimal(cost_cents)) * Decimal(100)).quantize(
            Decimal("0.1"), rounding=ROUND_HALF_UP
        )
        roi_pct = f"{pct:.1f}"
    return {
        "delta_cents": delta,
        "delta_dollars": cents_to_dollars(delta),
        "roi_pct": roi_pct,
    }


def _clean_date(raw: str | None, field: str = "date") -> str:
    val = (raw or "").strip()
    if not val:
        return ""
    if not _DATE_RE.fullmatch(val):
        raise PolicyError(f"{field} must be YYYY, YYYY-MM, or YYYY-MM-DD (got {val!r})")
    return val


def _clean_str_list(raw: Any) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, str):
        items = [part.strip() for part in raw.split(",")]
    elif isinstance(raw, (list, tuple)):
        items = [str(part).strip() for part in raw]
    else:
        raise PolicyError("list field must be a list of strings or comma-separated string")
    out: list[str] = []
    seen: set[str] = set()
    for s in items:
        if s and s.lower() not in seen:
            seen.add(s.lower())
            out.append(s[:64])
    return out


def _days_since_iso(iso_ts: str | None, *, now: datetime | None = None) -> int | None:
    if not iso_ts:
        return None
    try:
        dt = datetime.fromisoformat(iso_ts)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        ref = now or datetime.now(UTC)
        return max(0, int((ref - dt).total_seconds() // 86400))
    except ValueError:
        return None


def _item_row_to_dict(row: Any, *, now: datetime | None = None) -> dict[str, Any]:
    d = dict(row)
    cost_cents = d.get("cost_cents")
    est_cents = d.get("est_value_cents")
    sold_cents = d.get("sold_cents")
    delta = compute_delta(cost_cents, est_cents)
    age_days = _days_since_iso(d.get("est_value_as_of"), now=now)
    effective_vmode = d.pop("effective_valuation_mode", d.get("valuation_mode", "manual"))
    stale_manual = bool(
        d.get("status") == "owned"
        and effective_vmode == "manual"
        and est_cents is not None
        and age_days is not None
        and age_days >= STALE_MANUAL_DAYS
    )
    tags = json.loads(d.pop("tags_json", "[]") or "[]")
    cat_market_cents = d.pop("catalog_market_price_cents", None)
    cat_image = d.pop("catalog_image_url", "") or ""
    return {
        **d,
        "valuation_mode": effective_vmode,
        "cost_basis_verified": bool(d.get("cost_basis_verified", 1)),
        "cost_dollars": cents_to_dollars(cost_cents),
        "est_value_dollars": cents_to_dollars(est_cents),
        "sold_dollars": cents_to_dollars(sold_cents),
        "delta_cents": delta["delta_cents"],
        "delta_dollars": delta["delta_dollars"],
        "roi_pct": delta["roi_pct"],
        "valuation_age_days": age_days,
        "valuation_stale": stale_manual,
        "image_url": d.get("image_url") or cat_image,
        "catalog_market_price_cents": cat_market_cents,
        "catalog_market_price_dollars": cents_to_dollars(cat_market_cents),
        "tags": tags,
    }


def _watch_row_to_dict(row: Any) -> dict[str, Any]:
    d = dict(row)
    sources = json.loads(d.pop("sources_json", "[]") or "[]")
    price_tiers = json.loads(d.pop("price_tiers_json", "[]") or "[]")
    cat_market_cents = d.pop("catalog_market_price_cents", None)
    cat_image = d.pop("catalog_image_url", "") or ""
    last_seen = d.get("last_seen_cents")
    effective_seen = last_seen if last_seen is not None else cat_market_cents
    target_max = d.get("target_max_cents")
    deal_hit = bool(
        d.get("status") == "watching"
        and target_max is not None
        and effective_seen is not None
        and effective_seen <= target_max
    )
    return {
        **d,
        "sources": sources,
        "price_tiers": price_tiers,
        "target_max_dollars": cents_to_dollars(target_max),
        "last_seen_dollars": cents_to_dollars(effective_seen),
        "catalog_market_price_cents": cat_market_cents,
        "catalog_market_price_dollars": cents_to_dollars(cat_market_cents),
        "image_url": d.get("image_url") or cat_image,
        "deal_hit": deal_hit,
    }


def _field(previous, name, value, default=""):
    if value is None and name not in {"catalog_id", "acquired_date", "sold_date", "finish"}:
        raise PolicyError(f"{name} cannot be null")
    return previous.get(name, default) if value is _UNSET else value


def _amount(previous, name, dollars):
    if dollars is _UNSET:
        return previous.get(f"{name}_cents")
    return dollars_to_cents(dollars, f"{name}_dollars")


def _request(conn: sqlite3.Connection, key: str | None, record: str, values: dict) -> str | None:
    """Remember public client writes in the same transaction as the underlying mutation."""
    if key is None:
        return None
    if not isinstance(key, str) or not 1 <= len(key.strip()) <= 128:
        raise PolicyError("request_id must be 1 to 128 characters")
    digest = hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()
    previous = conn.execute(
        "SELECT digest, record FROM collector_requests WHERE request_id=?", (key,)
    ).fetchone()
    if previous:
        if previous["digest"] != digest:
            raise PolicyError("request_id was already used for a different change")
        return previous["record"]
    conn.execute("INSERT INTO collector_requests VALUES (?,?,?)", (key, digest, record))
    return None


class CollectionStore:
    """Groups, inventory, valuation history and atomic watchlist acquisition."""

    _items = "SELECT i.* FROM collector_items i"
    _watches = "SELECT w.* FROM collector_watchlist w"

    def __init__(self, db: Database) -> None:
        self.db = db

    # ------------------------------------------------------------------ Groups
    def list_groups(self) -> list[dict[str, Any]]:
        conn = self.db.connect()
        try:
            rows = conn.execute(
                """
                SELECT g.*,
                    (SELECT COUNT(*) FROM collector_items i
                     WHERE i.group_key = g.group_key AND i.status = 'owned') AS owned_items,
                    (SELECT COALESCE(SUM(i.quantity), 0) FROM collector_items i
                     WHERE i.group_key = g.group_key AND i.status = 'owned') AS owned_units,
                    (SELECT COALESCE(SUM(i.cost_cents), 0) FROM collector_items i
                     WHERE i.group_key = g.group_key AND i.status = 'owned' AND i.cost_cents IS NOT NULL) AS cost_cents,
                    (SELECT COALESCE(SUM(i.est_value_cents), 0) FROM collector_items i
                     WHERE i.group_key = g.group_key AND i.status = 'owned' AND i.est_value_cents IS NOT NULL) AS est_value_cents,
                    (SELECT COUNT(*) FROM collector_items i
                     WHERE i.group_key = g.group_key AND i.status = 'owned' AND i.est_value_cents IS NOT NULL) AS priced_items,
                    (SELECT COUNT(*) FROM collector_watchlist w
                     WHERE w.group_key = g.group_key AND w.status = 'watching') AS watching_count
                FROM collector_groups g
                ORDER BY g.sort_order ASC, g.label ASC
                """
            ).fetchall()
            out: list[dict[str, Any]] = []
            for r in rows:
                d = dict(r)
                d["cost_dollars"] = cents_to_dollars(d["cost_cents"])
                d["est_value_dollars"] = cents_to_dollars(d["est_value_cents"])
                out.append(d)
            return out
        finally:
            conn.close()

    def upsert_group(
        self,
        *,
        group_key: str,
        label: str,
        tier: str = "other",
        sort_order: int = 50,
        description: str = "",
        accent_color: str = "",
    ) -> dict[str, Any]:
        key = group_key.strip().lower()
        if not _SLUG_RE.fullmatch(key):
            raise PolicyError(f"invalid group_key: {group_key!r}")
        clean_label = label.strip()
        if not clean_label:
            raise PolicyError("group label is required")
        if tier not in VALID_TIERS:
            raise PolicyError(f"tier must be one of {VALID_TIERS}")
        now = utcnow_iso()
        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO collector_groups (group_key, label, tier, sort_order, description, accent_color, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(group_key) DO UPDATE SET
                    label = excluded.label,
                    tier = excluded.tier,
                    sort_order = excluded.sort_order,
                    description = excluded.description,
                    accent_color = excluded.accent_color
                """,
                (key, clean_label, tier, int(sort_order), description.strip(), accent_color.strip(), now),
            )
            row = conn.execute("SELECT * FROM collector_groups WHERE group_key = ?", (key,)).fetchone()
            return dict(row)

    def _require_group(self, conn: Any, group_key: str) -> str:
        key = (group_key or "").strip().lower()
        row = conn.execute("SELECT group_key FROM collector_groups WHERE group_key = ?", (key,)).fetchone()
        if row is None:
            raise PolicyError(f"unknown collector group: {group_key!r}")
        return key

    def _catalog(self, conn, catalog_id):
        if catalog_id:
            raise PolicyError("A linked catalog is required for catalog_id")

    def _pricing(self, catalog, finish, grader, mode, *, previous):
        if mode not in (None, "manual"):
            raise PolicyError("Use manual valuation for unlinked items")
        return "manual", None, {}

    # ------------------------------------------------------------------ Items
    def save_item(
        self,
        *,
        item_id: str | None = None,
        group_key: str,
        title: str,
        subtitle: str = _UNSET,
        catalog_id: str | None = _UNSET,
        finish: str = _UNSET,
        quantity: int = _UNSET,
        status: str = _UNSET,
        acquired_date: str = _UNSET,
        acquired_from: str = _UNSET,
        cost_dollars: object = _UNSET,
        cost_basis_verified: bool = _UNSET,
        est_value_dollars: object = _UNSET,
        valuation_mode: str | None = None,
        est_value_source: str = "",
        sold_date: str = _UNSET,
        sold_dollars: object = _UNSET,
        condition: str = _UNSET,
        grader: str = _UNSET,
        grade: str = _UNSET,
        cert_number: str = _UNSET,
        storage_location: str = _UNSET,
        image_url: str = _UNSET,
        request_id: str | None = None,
        notes: str = _UNSET,
        tags: Any = _UNSET,
        _conn: sqlite3.Connection | None = None,
        **pricing_options,
    ) -> dict[str, Any]:
        clean_title = (title or "").strip()
        if not clean_title:
            raise PolicyError("item title is required")
        if not isinstance(est_value_source, str):
            raise PolicyError("est_value_source must be text")
        now = utcnow_iso()
        with self.db.transaction() if _conn is None else nullcontext(_conn) as conn:
            gkey = self._require_group(conn, group_key)
            previous = {}
            if item_id:
                row = conn.execute("SELECT * FROM collector_items WHERE item_id=?", (item_id.strip(),)).fetchone()
                if row is None:
                    raise KeyError(f"item not found: {item_id}")
                previous = dict(row)
            iid = previous.get("item_id") or f"col_{secrets.token_hex(6)}"
            qty = int(_field(previous, "quantity", quantity, 1))
            if qty < 1 or qty > 10000:
                raise PolicyError("quantity must be between 1 and 10000")
            status = _field(previous, "status", status, "owned")
            if status not in VALID_ITEM_STATUSES:
                raise PolicyError(f"status must be one of {VALID_ITEM_STATUSES}")
            clean_finish = (_field(previous, "finish", finish) or "standard").strip().lower()
            clean_grader = _field(previous, "grader", grader).strip().upper()
            clean_cat = (_field(previous, "catalog_id", catalog_id) or "").strip() or None
            mode, quote, extensions = self._pricing(
                self._catalog(conn, clean_cat), clean_finish, clean_grader, valuation_mode,
                previous=previous, **pricing_options,
            )
            clearing = bool(previous) and est_value_dollars is None
            est_cents = None if est_value_dollars is _UNSET else dollars_to_cents(
                est_value_dollars, "est_value_dollars"
            )
            val_source = est_value_source.strip()
            val_as_of = ""
            val_confidence = "estimate"
            if clearing:
                val_source = ""
            elif est_cents is not None:
                val_source = val_source or "manual"
                val_as_of = now
            elif quote and (not previous or qty != previous["quantity"]
                            or clean_cat != previous["catalog_id"] or clean_finish != previous["finish"]
                            or mode != previous["valuation_mode"] or previous["est_value_cents"] is None):
                unit_cents, val_source, val_as_of = quote
                est_cents = int(unit_cents) * qty
                val_as_of = val_as_of or now
                val_confidence = "market_api"
            elif previous:
                est_cents = previous["est_value_cents"]
            log_valuation = est_cents is not None and est_cents != previous.get("est_value_cents")
            if previous and not log_valuation and not clearing:
                val_source = est_value_source.strip() or previous["est_value_source"]
                val_as_of = previous["est_value_as_of"]

            # Column names come only from these fields and the store's pricing adapter.
            fields = dict(
                group_key=gkey,
                catalog_id=clean_cat,
                finish=clean_finish,
                title=clean_title,
                subtitle=_field(previous, "subtitle", subtitle).strip(),
                quantity=qty,
                status=status,
                acquired_date=_clean_date(_field(previous, "acquired_date", acquired_date), "acquired_date"),
                acquired_from=_field(previous, "acquired_from", acquired_from).strip(),
                cost_cents=_amount(previous, "cost", cost_dollars),
                cost_basis_verified=int(_field(previous, "cost_basis_verified", cost_basis_verified, True)),
                est_value_cents=est_cents,
                valuation_mode=mode,
                est_value_source=val_source,
                sold_date=_clean_date(_field(previous, "sold_date", sold_date), "sold_date"),
                sold_cents=_amount(previous, "sold", sold_dollars),
                condition=_field(previous, "condition", condition).strip(),
                grader=clean_grader,
                grade=_field(previous, "grade", grade).strip(),
                cert_number=_field(previous, "cert_number", cert_number).strip(),
                storage_location=_field(previous, "storage_location", storage_location).strip(),
                image_url=_field(previous, "image_url", image_url).strip(),
                notes=_field(previous, "notes", notes).strip(),
                tags_json=(previous.get("tags_json", "[]") if tags is _UNSET else json.dumps(_clean_str_list(tags))),
                **extensions,
            )
            prior = _request(conn, request_id, iid, {"item": item_id, **fields})
            if prior:
                return self.get_item(prior, _conn=conn)
            fields.update(est_value_as_of=val_as_of, updated_at=now)
            if item_id:
                updates = ", ".join(f"{column}=?" for column in fields)
                conn.execute(f"UPDATE collector_items SET {updates} WHERE item_id=?", (*fields.values(), iid))
            else:
                fields.update(item_id=iid, created_at=now)
                marks = ", ".join("?" for _ in fields)
                conn.execute(
                    f"INSERT INTO collector_items ({', '.join(fields)}) VALUES ({marks})",
                    tuple(fields.values()),
                )

            if log_valuation:
                conn.execute(
                    """
                    INSERT INTO collector_valuations (item_id, observed_at, est_value_cents, source, confidence, notes)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        iid,
                        val_as_of or now,
                        est_cents,
                        val_source or "manual",
                        val_confidence,
                        "Initial/updated entry",
                    ),
                )

            return self.get_item(iid, _conn=conn)

    def get_item(self, item_id: str, *, _conn: sqlite3.Connection | None = None) -> dict[str, Any]:
        with closing(self.db.connect()) if _conn is None else nullcontext(_conn) as conn:
            row = conn.execute(
                self._items + " WHERE i.item_id = ?",
                (item_id.strip(),),
            ).fetchone()
            if row is None:
                raise KeyError(f"item not found: {item_id}")
            item = _item_row_to_dict(row)
            val_rows = conn.execute(
                """
                SELECT val_id, observed_at, est_value_cents, source, confidence, notes
                FROM collector_valuations
                WHERE item_id = ?
                ORDER BY observed_at DESC, val_id DESC
                LIMIT 30
                """,
                (item["item_id"],),
            ).fetchall()
            item["valuations"] = [
                {
                    **dict(v),
                    "est_value_dollars": cents_to_dollars(v["est_value_cents"]),
                }
                for v in val_rows
            ]
            return item

    def list_items(
        self,
        *,
        group_key: str | None = None,
        status: str | None = "owned",
        query: str = "",
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        conn = self.db.connect()
        try:
            where = []
            params: list[Any] = []
            if group_key and group_key.strip().lower() != "all":
                where.append("i.group_key = ?")
                params.append(group_key.strip().lower())
            if status and status.strip().lower() != "all":
                where.append("i.status = ?")
                params.append(status.strip().lower())
            if query and query.strip():
                like = f"%{query.strip()}%"
                where.append(
                    "(i.title LIKE ? OR i.subtitle LIKE ? OR i.notes LIKE ? OR i.cert_number LIKE ?)"
                )
                params.extend([like, like, like, like])
            clause = f"WHERE {' AND '.join(where)}" if where else ""
            params.append(max(1, min(int(limit), 2000)))
            rows = conn.execute(
                f"""{self._items}
                {clause}
                ORDER BY
                    CASE WHEN i.acquired_date = '' THEN '0000-00-00' ELSE i.acquired_date END DESC,
                    i.updated_at DESC
                LIMIT ?
                """,
                params,
            ).fetchall()
            now = datetime.now(UTC)
            return [_item_row_to_dict(r, now=now) for r in rows]
        finally:
            conn.close()

    def delete_item(self, item_id: str) -> dict[str, Any]:
        with self.db.transaction() as conn:
            row = conn.execute(
                "SELECT item_id, title FROM collector_items WHERE item_id = ?", (item_id.strip(),)
            ).fetchone()
            if row is None:
                raise KeyError(f"item not found: {item_id}")
            conn.execute(
                "UPDATE collector_watchlist SET acquired_item_id = NULL WHERE acquired_item_id = ?",
                (row["item_id"],),
            )
            conn.execute("DELETE FROM collector_items WHERE item_id = ?", (row["item_id"],))
            return {"deleted": True, "item_id": row["item_id"], "title": row["title"]}

    # -------------------------------------------------------------- Valuations
    def record_valuation(
        self,
        *,
        item_id: str,
        est_value_dollars: object,
        source: str = "manual",
        confidence: str = "comp",
        notes: str = "",
        observed_at: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        if confidence not in VALID_CONFIDENCES:
            raise PolicyError(f"confidence must be one of {VALID_CONFIDENCES}")
        est_cents = dollars_to_cents(est_value_dollars, "est_value_dollars", allow_none=False)
        assert est_cents is not None
        ts = observed_at or utcnow_iso()
        clean_src = source.strip() or "manual"
        with self.db.transaction() as conn:
            row = conn.execute(
                "SELECT item_id FROM collector_items WHERE item_id = ?", (item_id.strip(),)
            ).fetchone()
            if row is None:
                raise KeyError(f"item not found: {item_id}")
            if _request(
                conn,
                request_id,
                row["item_id"],
                {
                    "valuation": row["item_id"],
                    "cents": est_cents,
                    "source": clean_src,
                    "confidence": confidence,
                    "notes": notes.strip(),
                    "date": observed_at,
                },
            ):
                return self.get_item(row["item_id"], _conn=conn)
            conn.execute(
                """
                INSERT INTO collector_valuations (item_id, observed_at, est_value_cents, source, confidence, notes)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (row["item_id"], ts, est_cents, clean_src, confidence, notes.strip()),
            )
            conn.execute(
                """
                UPDATE collector_items
                SET est_value_cents = ?, est_value_source = ?, est_value_as_of = ?, updated_at = ?
                WHERE item_id = ?
                """,
                (est_cents, clean_src, ts, ts, row["item_id"]),
            )
        return self.get_item(item_id)

    # --------------------------------------------------------------- Watchlist
    def save_watchlist(
        self,
        *,
        watch_id: str | None = None,
        request_id: str | None = None,
        group_key: str,
        title: str,
        catalog_id: str | None = _UNSET,
        status: str = _UNSET,
        priority: str = _UNSET,
        target_max_dollars: object = _UNSET,
        last_seen_dollars: object = _UNSET,
        target_condition: str = _UNSET,
        search_query: str = _UNSET,
        sources: Any = _UNSET,
        check_cadence_days: int = _UNSET,
        image_url: str = _UNSET,
        price_tiers: list[dict[str, str]] | None = None,
        notes: str = _UNSET,
    ) -> dict[str, Any]:
        clean_title = (title or "").strip()
        if not clean_title:
            raise PolicyError("watchlist title is required")
        now = utcnow_iso()
        with self.db.transaction() as conn:
            gkey = self._require_group(conn, group_key)
            previous = {}
            if watch_id:
                row = conn.execute("SELECT * FROM collector_watchlist WHERE watch_id=?", (watch_id.strip(),)).fetchone()
                if row is None:
                    raise KeyError(f"watchlist item not found: {watch_id}")
                previous = dict(row)
            wid = previous.get("watch_id") or f"wl_{secrets.token_hex(6)}"
            status = _field(previous, "status", status, "watching")
            priority = _field(previous, "priority", priority, "normal")
            if status not in VALID_WATCH_STATUSES:
                raise PolicyError(f"status must be one of {VALID_WATCH_STATUSES}")
            if priority not in VALID_WATCH_PRIORITIES:
                raise PolicyError(f"priority must be one of {VALID_WATCH_PRIORITIES}")
            cadence = int(_field(previous, "check_cadence_days", check_cadence_days, 7))
            if cadence < 1 or cadence > 365:
                raise PolicyError("check_cadence_days must be between 1 and 365")
            clean_tiers: list[dict[str, str]] = []
            if price_tiers is None:
                clean_tiers = json.loads(previous.get("price_tiers_json") or "[]")
            elif isinstance(price_tiers, list):
                for t in price_tiers[:6]:
                    if isinstance(t, dict):
                        lbl = str(t.get("label") or "").strip()[:20]
                        prc = str(t.get("price") or "").strip()[:20]
                        if lbl and prc:
                            clean_tiers.append({"label": lbl, "price": prc})
            else:
                raise PolicyError("price_tiers must be a list")
            clean_cat = (_field(previous, "catalog_id", catalog_id) or "").strip() or None
            self._catalog(conn, clean_cat)
            fields = {
                "group_key": gkey,
                "catalog_id": clean_cat,
                "title": clean_title,
                "status": status,
                "priority": priority,
                "target_max_cents": _amount(previous, "target_max", target_max_dollars),
                "last_seen_cents": _amount(previous, "last_seen", last_seen_dollars),
                "target_condition": _field(previous, "target_condition", target_condition).strip(),
                "search_query": _field(previous, "search_query", search_query).strip(),
                "sources_json": (
                    previous.get("sources_json", "[]") if sources is _UNSET else json.dumps(_clean_str_list(sources))
                ),
                "check_cadence_days": cadence,
                "image_url": _field(previous, "image_url", image_url).strip(),
                "price_tiers_json": json.dumps(clean_tiers),
                "notes": _field(previous, "notes", notes).strip(),
            }
            prior = _request(conn, request_id, wid, {"watch": watch_id, **fields})
            if prior:
                wid = prior
            elif watch_id:
                fields.update(updated_at=now)
                updates = ", ".join(f"{column}=?" for column in fields)
                conn.execute(
                    f"UPDATE collector_watchlist SET {updates} WHERE watch_id=?", (*fields.values(), wid)
                )
            else:
                fields.update(watch_id=wid, updated_at=now, created_at=now)
                marks = ", ".join("?" for _ in fields)
                conn.execute(
                    f"INSERT INTO collector_watchlist ({', '.join(fields)}) VALUES ({marks})",
                    tuple(fields.values()),
                )
            row = conn.execute(self._watches + " WHERE w.watch_id = ?", (wid,)).fetchone()
            if row is None:
                raise KeyError(f"watchlist item not found: {wid}")
            return _watch_row_to_dict(row)

    def list_watchlist(
        self,
        *,
        group_key: str | None = None,
        status: str | None = "watching",
        priority: str | None = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        conn = self.db.connect()
        try:
            where = []
            params: list[Any] = []
            if group_key and group_key.strip().lower() != "all":
                where.append("w.group_key = ?")
                params.append(group_key.strip().lower())
            if status and status.strip().lower() != "all":
                where.append("w.status = ?")
                params.append(status.strip().lower())
            if priority and priority.strip().lower() != "all":
                where.append("w.priority = ?")
                params.append(priority.strip().lower())
            clause = f"WHERE {' AND '.join(where)}" if where else ""
            params.append(max(1, min(int(limit), 1000)))
            rows = conn.execute(
                f"""{self._watches}
                {clause}
                ORDER BY {PRIORITY_ORDER_SQL} ASC, w.updated_at DESC
                LIMIT ?
                """,
                params,
            ).fetchall()
            return [_watch_row_to_dict(r) for r in rows]
        finally:
            conn.close()

    def delete_watchlist(self, watch_id: str) -> dict[str, Any]:
        with self.db.transaction() as conn:
            row = conn.execute(
                "SELECT watch_id, title FROM collector_watchlist WHERE watch_id = ?",
                (watch_id.strip(),),
            ).fetchone()
            if row is None:
                raise KeyError(f"watchlist item not found: {watch_id}")
            conn.execute("DELETE FROM collector_watchlist WHERE watch_id = ?", (row["watch_id"],))
            return {"deleted": True, "watch_id": row["watch_id"], "title": row["title"]}

    def acquire_watchlist_item(
        self,
        *,
        watch_id: str,
        acquired_date: str = "",
        cost_dollars: object = None,
        est_value_dollars: object = None,
        acquired_from: str = "",
        condition: str = "",
        grader: str = "",
        grade: str = "",
        notes: str = "",
    ) -> dict[str, Any]:
        """Promote once per watch ID, including retries after a lost response."""
        with self.db.transaction() as conn:
            w = conn.execute(
                "SELECT * FROM collector_watchlist WHERE watch_id = ?", (watch_id.strip(),)
            ).fetchone()
            if w is None:
                raise KeyError(f"watchlist item not found: {watch_id}")
            if w["acquired_item_id"]:
                item = self.get_item(w["acquired_item_id"], _conn=conn)
            else:
                if w["status"] == "acquired":
                    raise PolicyError("acquired watch has no linked ledger item, review before acquiring")
                item = self.save_item(
                    group_key=w["group_key"],
                    title=w["title"],
                    catalog_id=w["catalog_id"],
                    acquired_date=acquired_date or datetime.now(UTC).strftime("%Y-%m-%d"),
                    acquired_from=acquired_from,
                    cost_dollars=cost_dollars,
                    est_value_dollars=est_value_dollars,
                    condition=condition or w["target_condition"],
                    grader=grader,
                    grade=grade,
                    notes=notes.strip() or w["notes"],
                    _conn=conn,
                )
                conn.execute(
                    """
                    UPDATE collector_watchlist
                    SET status = 'acquired', acquired_item_id = ?, updated_at = ?
                    WHERE watch_id = ?
                    """,
                    (item["item_id"], utcnow_iso(), w["watch_id"]),
                )
            return {"watch_id": w["watch_id"], "item": item}
