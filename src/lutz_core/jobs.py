"""Read published job postings and retain one daily snapshot per board."""

from __future__ import annotations

import json
import os
import re
import sqlite3
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime
from functools import partial
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request

from .transport import read_url

MAX_BYTES = 24_000_000


def fetch(board: str) -> list[dict]:
    """A board is a Greenhouse slug or ashby/<slug>. Never accept arbitrary URLs."""
    if not re.fullmatch(r"(ashby/)?[A-Za-z0-9_][A-Za-z0-9_.-]{0,99}", board):
        raise ValueError("Invalid employer board")
    url = (
        "https://api.ashbyhq.com/posting-api/job-board/" + board.split("/")[1]
        if board.startswith("ashby/")
        else f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs"
    )
    req = Request(
        url, headers={"User-Agent": "Lutz/1.0 (personal job feed reader)", "Accept": "application/json"}
    )
    raw = read_url(req, timeout=10, limit=MAX_BYTES)
    rows = json.loads(raw)["jobs"]
    if not isinstance(rows, list):
        raise TypeError("Invalid jobs")
    return [row for row in rows if isinstance(row, dict) and row.get("isListed") is not False]


def _scan(company: str, *, reader: Callable) -> tuple[str, int | None, dict, str | None]:
    try:
        count, items = reader(company)
        return company, count, items, None
    except HTTPError as exc:
        return company, None, {}, f"HTTP {exc.code}"
    except (OSError, HTTPException, ValueError, TypeError, KeyError, AttributeError, RecursionError) as exc:
        return company, None, {}, type(exc).__name__


def scan(path: Path, boards: dict, reader: Callable, now: datetime) -> bool:
    """One daily snapshot, retry only failed boards twice at 30-minute intervals."""
    import fcntl

    day = now.date().isoformat()
    path = Path(path)
    path.parent.mkdir(mode=0o700, exist_ok=True, parents=True)
    with os.fdopen(os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600), "r+b") as lock:
        try:
            # Kernel releases this lock on crash. No DB transaction spans network I/O.
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        if os.fstat(lock.fileno()).st_mode & 0o077:
            os.fchmod(lock.fileno(), 0o600)
        with closing(sqlite3.connect(path, timeout=5)) as db:
            db.executescript("""
                BEGIN;
                CREATE TABLE IF NOT EXISTS scans (
                    day TEXT, company TEXT, checked REAL NOT NULL, attempts INTEGER NOT NULL,
                    listings INTEGER, error TEXT, PRIMARY KEY(day, company));
                CREATE TABLE IF NOT EXISTS jobs (
                    company TEXT, job_id TEXT, first_seen TEXT NOT NULL, last_seen TEXT NOT NULL,
                    details TEXT NOT NULL, PRIMARY KEY(company, job_id));
                COMMIT;
            """)
            skip = {
                row[0]
                for row in db.execute(
                    "SELECT company FROM scans WHERE day=? AND (error IS NULL OR attempts>=3 OR checked>?)",
                    (day, now.timestamp() - 1800),
                )
            }
            due = [company for company in boards if company not in skip]
            if not due:
                return False
            with ThreadPoolExecutor(max_workers=4) as pool:
                results = list(pool.map(partial(_scan, reader=reader), due))
            with db:
                for company, count, items, error in results:
                    db.execute(
                        """INSERT INTO scans VALUES (?,?,?,1,?,?)
                        ON CONFLICT(day,company) DO UPDATE SET checked=excluded.checked,attempts=attempts+1,
                        listings=excluded.listings,error=excluded.error""",
                        (day, company, now.timestamp(), count, error),
                    )
                    db.executemany(
                        """INSERT INTO jobs VALUES (?,?,?,?,?)
                        ON CONFLICT(company,job_id) DO UPDATE SET last_seen=excluded.last_seen,details=excluded.details""",
                        ((company, key, day, day, json.dumps(item)) for key, item in items.items()),
                    )
            return True


def summary(path: Path, boards: dict, *, zone=UTC, limit: int = 12) -> dict:
    """Read the last committed snapshot only. No network or write access."""
    path = Path(path)
    empty = {"status": "not_scanned", "boards": len(boards), "jobs": [], "baseline": False}
    if not path.exists() or path.stat().st_size == 0:
        return empty
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)) as db:
        db.execute("BEGIN")
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='scans'").fetchone():
            return empty
        day = db.execute("SELECT max(day) FROM scans").fetchone()[0]
        if not day:
            return empty
        scans = [
            r
            for r in db.execute("SELECT company,checked,listings,error FROM scans WHERE day=?", (day,))
            if r[0] in boards
        ]
        if not scans:
            return empty
        inaugural = {
            r[0]
            for r in db.execute(
                "SELECT company FROM scans WHERE error IS NULL GROUP BY company HAVING min(day)=?", (day,)
            )
            if r[0] in boards
        }
        jobs = [
            dict(json.loads(details), first_seen=first, baseline=company in inaugural)
            for company, details, first in db.execute(
                "SELECT company,details,first_seen FROM jobs WHERE last_seen=?", (day,)
            )
            if company in boards
        ]
    errors = {company: error for company, _, _, error in scans if error}
    good = len(scans) - len(errors)
    errors.update({name: "Not scanned" for name in boards.keys() - {r[0] for r in scans}})
    jobs.sort(
        key=lambda j: (j["first_seen"] == day and not j["baseline"], j["score"], j["published"] or ""),
        reverse=True,
    )
    # Keep distinct requisitions on disk but avoid repeated titles in the short brief.
    distinct = {}
    for job in jobs:
        distinct.setdefault((job["company"], job["title"].casefold(), job["location"]), job)
    return {
        "day": day,
        "checked_at": datetime.fromtimestamp(max(r[1] for r in scans), zone).isoformat(),
        "status": "failed" if not good else "partial" if errors else "ok",
        "boards": len(boards),
        "succeeded": good,
        "errors": errors,
        "baseline": bool(inaugural),
        "listings": sum(row[2] or 0 for row in scans) if good else None,
        "matches": len(jobs) if good else None,
        "baseline_matches": sum(j["baseline"] for j in jobs) if good else None,
        "new_matches": sum(j["first_seen"] == day and not j["baseline"] for j in jobs) if good else None,
        "jobs": list(distinct.values())[:limit],
    }


def details(row: dict) -> tuple[str, str, str | None]:
    """Validate the public fields used by every matching policy."""
    title = row["title"].strip()
    link = row.get("jobUrl") or row["absolute_url"]
    parsed = urlsplit(link)
    if (
        not row["id"]
        or not title
        or len(title) > 500
        or len(link) > 4096
        or parsed.scheme != "https"
        or not parsed.hostname
    ):
        raise ValueError("Invalid job listing")
    published = row.get("publishedAt") or row.get("first_published")
    if published is not None and not isinstance(published, str):
        raise ValueError("Invalid job metadata")
    return title, link, published


def listings(rows):
    """Skip malformed postings but report a board with no readable listings."""
    invalid = valid = False
    for row in rows:
        if isinstance(row, dict) and row.get("isListed") is False:
            continue
        try:
            title, link, published = details(row)
        except (KeyError, TypeError, ValueError, AttributeError):
            invalid = True
            continue
        valid = True
        yield row, title, link, published
    if invalid and not valid:
        raise ValueError("No valid job listings")


def locations(row):
    primary = row.get("location")
    names = [primary.get("name") if isinstance(primary, dict) else primary]
    secondary = row.get("secondaryLocations")
    if isinstance(secondary, list):
        names.extend(item.get("location") for item in secondary if isinstance(item, dict))
    return [name.strip() for name in names if isinstance(name, str) and name.strip() and len(name) <= 1000]


def search(board: str, keyword: str, location: str = "") -> dict:
    """Search one public employer feed locally. Search terms stay on this machine."""
    rows = fetch(board)
    matches = []
    for row, title, link, published in listings(rows):
        places = locations(row)
        if row.get("isRemote") is True:
            places.append("Remote")
        if keyword.casefold() in title.casefold() and (
            not location or any(location.casefold() in p.casefold() for p in places)
        ):
            matches.append(
                {"title": title, "url": link, "location": " · ".join(places), "published": published}
            )
    return {"listings": len(rows), "matches": len(matches), "jobs": matches[:50]}
