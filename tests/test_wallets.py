"""Synthetic addresses and RPC responses. No outbound calls."""

import json
import os
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock, patch

from lutz_core.db import Database
from lutz_core.money import PolicyError
from lutz_core.rpc import NETWORK_IDS
from lutz_core.wallets import add, holdings, refresh

ETH = "0x" + "aB" * 20
SOL = "1" * 32


def reply(result):
    return Mock(
        status=200, read=Mock(return_value=json.dumps({"id": 1, "jsonrpc": "2.0", "result": result}).encode())
    )


class WalletTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db = Database(Path(directory.name) / "wallet.sqlite")
        self.http = self.enterContext(patch("lutz_core.rpc.HTTPSConnection")).return_value

    def test_validation_registration_and_restart(self):
        for key in ("0x" + "0" * 64, "wrong", "seed " * 12):
            with self.assertRaises(PolicyError):
                add(self.db, "ethereum", key)
        for key in ("1" * 33, "0" * 32, "1" * 44):
            with self.assertRaises(PolicyError):
                add(self.db, "solana", key)
        with self.assertRaises(PolicyError):
            refresh(self.db, "base", ETH)
        item = add(self.db, "ethereum", ETH, "Cold")
        self.assertIsNone(item["balance"])
        self.assertEqual(add(self.db, "ethereum", ETH.lower()), item)
        self.assertEqual(holdings(Database(self.db.path)), [item])
        self.http.request.assert_not_called()

    def test_exact_native_balances_and_read_only_methods(self):
        for chain, address, amount, expected in (
            ("ethereum", ETH, hex(10**18 + 1), "1.000000000000000001"),
            ("base", ETH, "0x0", "0"),
            ("solana", SOL, {"value": 1}, "0.000000001"),
        ):
            add(self.db, chain, address)
            self.http.getresponse.side_effect = [reply(NETWORK_IDS[chain]), reply(amount)]
            item = refresh(self.db, chain, address)
            self.assertEqual(item["balance"], expected)
            self.assertEqual(refresh(self.db, chain, address), item)
        self.assertEqual(
            [json.loads(call.args[2])["method"] for call in self.http.request.call_args_list],
            ["eth_chainId", "eth_getBalance"] * 2 + ["getGenesisHash", "getBalance"],
        )

    def test_invalid_network_and_malformed_result(self):
        add(self.db, "base", ETH)
        self.http.getresponse.return_value = reply("0x1")
        self.assertTrue(refresh(self.db, "base", ETH)["error"])
        self.assertNotIn(ETH.lower(), str(self.http.request.call_args_list))
        add(self.db, "solana", SOL)
        self.http.getresponse.side_effect = [reply(NETWORK_IDS["solana"]), reply({"value": True})]
        self.assertIsNone(refresh(self.db, "solana", SOL)["balance"])
        self.assertTrue(refresh(self.db, "solana", SOL)["error"])
        self.assertEqual(self.http.request.call_count, 3)

    def test_rate_limit_shares_persistent_cooldown_and_retains_observation(self):
        other = "0x" + "0" * 40
        for address in (ETH, other):
            add(self.db, "ethereum", address)
        self.http.getresponse.side_effect = [
            reply("0x1"),
            reply("0x1"),
            Mock(status=429, getheader=Mock(return_value="600")),
        ]
        original = refresh(self.db, "ethereum", ETH)
        with self.db.transaction() as conn:
            conn.execute("UPDATE crypto_wallets SET last_checked_at='2000-01-01T00:00:00+00:00'")
        stale = refresh(self.db, "ethereum", ETH)
        self.assertEqual(stale["balance"], original["balance"])
        self.assertIn("rate limit", stale["error"])
        self.assertTrue(refresh(Database(self.db.path), "ethereum", other)["error"])
        self.assertEqual(self.http.request.call_count, 3)

    def test_concurrent_reads_and_timeout_recovery(self):
        add(self.db, "ethereum", ETH)
        start, end = threading.Event(), threading.Event()

        def slow_request():
            start.set()
            self.assertTrue(end.wait(4))
            raise TimeoutError()

        self.http.getresponse.side_effect = slow_request
        with ThreadPoolExecutor(1) as pool:
            job = pool.submit(refresh, self.db, "ethereum", ETH)
            try:
                self.assertTrue(start.wait(4))
                self.assertTrue(refresh(self.db, "ethereum", ETH)["error"])
                self.assertIsNone(holdings(self.db)[0]["balance"])
            finally:
                end.set()
            self.assertTrue(job.result()["error"])
        self.assertTrue(refresh(Database(self.db.path), "ethereum", ETH)["error"])
        self.http.request.assert_called_once()
        with self.db.transaction() as conn:
            conn.execute("UPDATE wallet_rpc_gates SET until=0")
        self.http.getresponse.side_effect = [reply("0x1"), reply("0x0")]
        self.assertIsNone(refresh(self.db, "ethereum", ETH)["error"])

    def test_idle_budget_and_hourly_limit(self):
        add(self.db, "base", ETH)
        for _ in range(24 * 60):
            holdings(self.db)
        with self.db.transaction() as conn:
            conn.executemany("INSERT INTO wallet_refreshes(started) VALUES(unixepoch())", [()] * 100)
        self.assertIn("budget", refresh(self.db, "base", ETH)["error"])
        self.http.request.assert_not_called()
