"""Provider budgets, classified failures and manual read-only native balance lookups."""

from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass
from http.client import HTTPException, HTTPSConnection
from urllib.parse import urlsplit

BACKOFF_SCHEDULE_SEC: tuple[int, ...] = (15, 30, 60, 120, 300, 900, 3600)


class RpcError(RuntimeError):
    """Base error for chain/HTTP adapter failures."""


class TransientRpcError(RpcError):
    """Class 1: Timeout, HTTP 5xx, socket reset — persisted exponential backoff."""


class RateLimitRpcError(RpcError):
    """Class 2: HTTP 429 or JSON-RPC -32005 — trips shared provider cooldown."""

    def __init__(self, message: str, *, retry_after_sec: float = 60.0) -> None:
        super().__init__(message)
        self.retry_after_sec = retry_after_sec


class SchemaDriftError(RpcError):
    """Class 3: Poison pill or unexpected provider schema — quarantine, never hot-loop."""


class IntegrityHaltError(RpcError):
    """Class 4: Missing config, block/nonce regression, budget exceeded — halt cleanly."""


def compute_backoff_seconds(consecutive_errors: int) -> int:
    if consecutive_errors <= 0:
        return 0
    idx = min(consecutive_errors - 1, len(BACKOFF_SCHEDULE_SEC) - 1)
    return BACKOFF_SCHEDULE_SEC[idx]


@dataclass
class RpcBudget:
    max_rpc: int = 120
    max_rest: int = 15
    max_traces: int = 4
    max_public: int = 40
    max_cu: int = 15_000
    rpc_used: int = 0
    rest_used: int = 0
    traces_used: int = 0
    public_used: int = 0
    cu_used: int = 0
    budget_drops: int = 0

    def consume(self, kind: str, *, count: int = 1, est_cu: int = 0, is_trace: bool = False) -> None:
        if kind == "rpc":
            if self.rpc_used + count > self.max_rpc:
                self.budget_drops += 1
                raise IntegrityHaltError(f"RPC budget ceiling reached ({self.rpc_used}/{self.max_rpc})")
            if is_trace and self.traces_used + count > self.max_traces:
                self.budget_drops += 1
                raise IntegrityHaltError(
                    f"Trace budget ceiling reached ({self.traces_used}/{self.max_traces})"
                )
            if self.cu_used + est_cu > self.max_cu:
                self.budget_drops += 1
                raise IntegrityHaltError(f"CU budget ceiling reached ({self.cu_used}/{self.max_cu})")
            self.rpc_used += count
            if is_trace:
                self.traces_used += count
            self.cu_used += est_cu
        elif kind == "rest":
            if self.rest_used + count > self.max_rest:
                self.budget_drops += 1
                raise IntegrityHaltError(
                    f"NFT REST budget ceiling reached ({self.rest_used}/{self.max_rest})"
                )
            if self.cu_used + est_cu > self.max_cu:
                self.budget_drops += 1
                raise IntegrityHaltError(f"CU budget ceiling reached ({self.cu_used}/{self.max_cu})")
            self.rest_used += count
            self.cu_used += est_cu
        elif kind == "public":
            if self.public_used + count > self.max_public:
                self.budget_drops += 1
                raise IntegrityHaltError(
                    f"Public HTTP budget ceiling reached ({self.public_used}/{self.max_public})"
                )
            self.public_used += count


# Verify the endpoint before disclosing an address. Only these calls are allowed.
NETWORK_IDS = {
    "ethereum": "0x1",
    "base": "0x2105",
    "solana": "5eykt4UsFv8P8NJdTREpY1vzqKqZKvdpKuc147dw2N9d",
}


class NativeReader:
    """Two read calls per explicit refresh at most. No redirects or wire retries."""

    def __init__(self, chain: str, endpoint: str):
        self.chain = chain
        self.url = urlsplit(endpoint)
        if (
            self.url.scheme != "https"
            or not self.url.hostname
            or self.url.username is not None
            or self.url.fragment
            or self.url.port not in (None, 443)
        ):
            raise IntegrityHaltError("Invalid HTTPS provider configuration")
        self.budget = RpcBudget(max_rpc=2, max_cu=40)
        self.metrics = {}

    def _request(self, method: str, params: list):
        self.budget.consume("rpc", est_cu=20)
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
        path = self.url.path or "/"
        if self.url.query:
            path += "?" + self.url.query
        conn = HTTPSConnection(self.url.hostname, timeout=5)
        metric = self.metrics["wallet:" + method] = {
            "attempts": 1,
            "ok": 0,
            "rpcErrors": 0,
            "http429": 0,
            "timeouts": 0,
            "estCu": 20,
        }
        start = time.monotonic()
        try:
            conn.request("POST", path, body, {"Content-Type": "application/json"})
            response = conn.getresponse()
            if response.status == 429:
                delay = response.getheader("Retry-After", "")
                seconds = int(delay) if re.fullmatch(r"[0-9]{1,9}", delay) else 60
                raise RateLimitRpcError("Provider rate limited", retry_after_sec=max(60, seconds))
            if response.status >= 500:
                raise TransientRpcError("RPC unavailable")
            if response.status != 200:
                raise IntegrityHaltError("Check RPC provider settings")
            raw = response.read(8193)
            if len(raw) > 8192:
                raise SchemaDriftError("Oversized response")
            msg = json.loads(raw)
            if (
                not isinstance(msg, dict)
                or msg.get("jsonrpc") != "2.0"
                or type(msg.get("id")) is not int
                or msg["id"] != 1
            ):
                raise SchemaDriftError("Invalid RPC response")
            if isinstance(msg.get("error"), dict) and msg["error"].get("code") in (429, -32005):
                raise RateLimitRpcError("Provider rate limited")
            if "error" in msg or "result" not in msg:
                raise SchemaDriftError("Provider rejected request")
            metric["ok"] = 1
            return msg["result"]
        except RateLimitRpcError:
            metric["http429"] = 1
            raise
        except (OSError, HTTPException):
            metric["timeouts"] = 1
            raise TransientRpcError("RPC unavailable") from None
        except (ValueError, RecursionError):
            raise SchemaDriftError("Malformed response") from None
        finally:
            conn.close()
            metric["rpcErrors"] = 1 - metric["ok"]
            metric["p95Ms"] = round((time.monotonic() - start) * 1000)

    def read(self, address: str) -> int:
        started = time.monotonic()
        try:
            sol = self.chain == "solana"
            identity = self._request("getGenesisHash" if sol else "eth_chainId", [])
            if identity != NETWORK_IDS[self.chain]:
                raise IntegrityHaltError("Unexpected network")
            if sol:
                result = self._request("getBalance", [address, {"commitment": "finalized"}])
                if (
                    isinstance(result, dict)
                    and type(result.get("value")) is int
                    and 0 <= result["value"] < 2**64
                ):
                    return result["value"]
            else:
                result = self._request("eth_getBalance", [address, "latest"])
                if isinstance(result, str) and re.fullmatch("0x[0-9a-fA-F]{1,64}", result):
                    return int(result, 16)
            raise SchemaDriftError("Invalid native balance")
        finally:
            logging.getLogger(__name__).info(
                json.dumps(
                    {
                        "event": "rpc_summary",
                        "service": "lutz",
                        "chain": self.chain,
                        "windowMs": round((time.monotonic() - started) * 1000),
                        "byCallerMethod": self.metrics,
                        "cache": {"hits": 0, "misses": 1},
                        "budgetDrops": self.budget.budget_drops,
                    }
                )
            )
