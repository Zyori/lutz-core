import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from lutz_core.collection import CollectionStore
from lutz_core.db import Database
from lutz_core.money import PolicyError


class CollectionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "workspace.sqlite"
        self.store = CollectionStore(Database(self.file))
        self.assertEqual(self.store.list_groups(), [])
        self.store.upsert_group(group_key="vinyl", label="Records")

    def test_lot_cost_valuation_history_and_retry(self):
        args = {
            "group_key": "vinyl",
            "title": "Live sessions",
            "quantity": 2,
            "cost_dollars": "12.05",
            "est_value_dollars": "13.50",
            "request_id": "purchase-1",
        }
        first = self.store.save_item(**args)
        self.assertEqual(first["delta_dollars"], "1.45")
        self.assertEqual(first, self.store.save_item(**args))
        with self.assertRaises(PolicyError):
            self.store.save_item(**dict(args, cost_dollars="14.00"))
        with self.assertRaises(PolicyError):
            self.store.save_item(**dict(args, cost_dollars=12.05))
        price = {"item_id": first["item_id"], "est_value_dollars": "19.25", "request_id": "appraisal-1"}
        self.store.record_valuation(**price)
        reopened = CollectionStore(Database(self.file))
        updated = reopened.record_valuation(**price)
        self.assertEqual([v["est_value_cents"] for v in updated["valuations"]], [1925, 1350])
        self.assertEqual(updated["delta_dollars"], "7.20")
        (group,) = reopened.list_groups()
        self.assertEqual(
            (group["owned_units"], group["cost_cents"], group["est_value_cents"]), (2, 1205, 1925)
        )
        unpriced = reopened.save_item(group_key="vinyl", title="Unknown pressing", request_id="purchase-2")
        self.assertIsNone(unpriced["est_value_cents"])
        self.assertIsNone(unpriced["delta_dollars"])
        self.assertEqual(reopened.list_groups()[0]["priced_items"], 1)

    def test_edits_keep_omitted_fields_and_clear_explicit_values(self):
        args = dict(group_key="vinyl", title="Record")
        item = self.store.save_item(**args, quantity=3, subtitle="Blue pressing", tags=["jazz"],
            image_url="cover.jpg", status="sold", sold_dollars="45", sold_date="2025",
            cost_basis_verified=False, storage_location="Shelf", cost_dollars="0",
            est_value_dollars="50", est_value_source="appraisal")
        patch = dict(args, item_id=item["item_id"])
        with ThreadPoolExecutor(2) as pool:
            futures = [pool.submit(self.store.save_item, **patch, **edit)
                       for edit in ({"notes": "checked"}, {"condition": "good"})]
            for future in futures:
                future.result()
        edited = CollectionStore(Database(self.file)).save_item(**patch, est_value_dollars="50")
        self.assertEqual((edited["notes"], edited["condition"]), ("checked", "good"))
        for key in ("quantity", "subtitle", "tags", "image_url", "status", "sold_date", "sold_dollars",
                    "cost_basis_verified", "storage_location", "cost_dollars", "est_value_source", "valuations"):
            self.assertEqual(edited[key], item[key], key)
        cleared = self.store.save_item(**patch, tags=[], image_url="", sold_dollars=None)
        self.assertEqual((cleared["tags"], cleared["image_url"], cleared["sold_dollars"]), ([], "", None))
        self.assertEqual(cleared["est_value_cents"], 5000)
        cleared = self.store.save_item(**patch, est_value_dollars=None, request_id="clear")
        self.assertEqual(self.store.save_item(**patch, est_value_dollars=None, request_id="clear"), cleared)
        self.assertIsNone(cleared["est_value_cents"])
        self.assertEqual((cleared["est_value_source"], cleared["est_value_as_of"]), ("", ""))
        self.assertEqual(cleared["valuations"], item["valuations"])
        watch = self.store.save_watchlist(**args, status="paused", priority="high", sources=["local"],
            image_url="cover.jpg", check_cadence_days=21, target_max_dollars="15", last_seen_dollars="20")
        changed = self.store.save_watchlist(**args, watch_id=watch["watch_id"], notes="wait")
        for key in ("status", "priority", "sources", "image_url", "check_cadence_days",
                    "target_max_dollars", "last_seen_dollars"):
            self.assertEqual(changed[key], watch[key], key)

    def test_null_fields_cannot_overwrite_inventory_or_watches(self):
        args = dict(group_key="vinyl", title="Record")
        for save, fields in (
            (self.store.save_item, ("notes", "subtitle", "quantity", "cost_basis_verified", "est_value_source")),
            (self.store.save_watchlist, ("check_cadence_days", "notes", "target_condition")),
        ):
            for field in fields:
                with self.subTest(field=field), self.assertRaises(PolicyError):
                    save(**args, **{field: None})
        self.assertFalse(self.store.list_items())
        self.assertFalse(self.store.list_watchlist())

    def test_atomic_acquisition_and_duplicate_delivery(self):
        params = {
            "group_key": "vinyl",
            "title": "Limited pressing",
            "target_max_dollars": "20.00",
            "last_seen_dollars": "19.99",
            "request_id": "watch-1",
        }
        with ThreadPoolExecutor(max_workers=3) as pool:
            watches = list(pool.map(lambda _: self.store.save_watchlist(**params), range(3)))
        self.assertEqual(len({w["watch_id"] for w in watches}), 1)
        (watch,) = self.store.list_watchlist()
        self.assertTrue(watch["deal_hit"])
        purchase = {"watch_id": watch["watch_id"], "cost_dollars": "19.99", "est_value_dollars": "21"}
        with self.store.db.transaction() as conn:
            conn.execute("""CREATE TRIGGER fail BEFORE UPDATE ON collector_watchlist
                            BEGIN SELECT RAISE(ABORT,'interrupted'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.acquire_watchlist_item(**purchase)
        self.assertEqual(self.store.list_items(), [])
        self.assertEqual(self.store.list_watchlist(), [watch])
        with self.store.db.transaction() as conn:
            conn.execute("DROP TRIGGER fail")
        with ThreadPoolExecutor(max_workers=3) as pool:
            bought = list(pool.map(lambda _: self.store.acquire_watchlist_item(**purchase), range(3)))
        self.assertEqual(len({r["item"]["item_id"] for r in bought}), 1)
        reopened = CollectionStore(Database(self.file))
        self.assertEqual(reopened.acquire_watchlist_item(**purchase), bought[0])
        self.assertEqual(reopened.list_watchlist(), [])
        (only,) = reopened.list_items()
        self.assertEqual(only["cost_cents"], 1999)
