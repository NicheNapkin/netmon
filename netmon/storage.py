"""Persist check results and outages in a SQLite database file.

SQLite is a full SQL database stored in one file, and it ships with Python
(the `sqlite3` module), so there is no server to install.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime

SCHEMA = """
CREATE TABLE IF NOT EXISTS checks (
    id          INTEGER PRIMARY KEY,
    checked_at  TEXT    NOT NULL,      -- ISO 8601 timestamp, UTC
    device      TEXT    NOT NULL,
    host        TEXT    NOT NULL,
    reachable   INTEGER NOT NULL,      -- 1 = reply, 0 = no reply
    response_ms REAL                   -- NULL when there was no reply
);
CREATE TABLE IF NOT EXISTS outages (
    id               INTEGER PRIMARY KEY,
    device           TEXT NOT NULL,
    host             TEXT NOT NULL,
    started_at       TEXT NOT NULL,
    ended_at         TEXT,              -- NULL while the device is still down
    duration_seconds REAL,
    reason           TEXT
);
CREATE INDEX IF NOT EXISTS idx_checks_host_time ON checks (host, checked_at);
"""


@dataclass
class Outage:
    id: int
    device: str
    host: str
    started_at: datetime
    ended_at: datetime | None
    duration_seconds: float | None
    reason: str | None


class Storage:
    def __init__(self, path: str = "netmon.db"):
        # check_same_thread=False lets the pinger threads hand results back safely;
        # we still only write from the main loop.
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.executescript(SCHEMA)

    def record_check(self, when: datetime, device: str, host: str,
                    reachable: bool, response_ms: float | None) -> None:
        # The "?" placeholders let sqlite3 insert values safely.
        # Never build SQL with f-strings: that is how SQL injection happens.
        self.conn.execute(
            "INSERT INTO checks (checked_at, device, host, reachable, response_ms) VALUES (?, ?, ?, ?, ?)",
            (when.isoformat(), device, host, int(reachable), response_ms),
        )
        self.conn.commit()

    def open_outage(self, device: str, host: str, started_at: datetime, reason: str | None) -> int:
        cur = self.conn.execute(
            "INSERT INTO outages (device, host, started_at, reason) VALUES (?, ?, ?, ?)",
            (device, host, started_at.isoformat(), reason),
        )
        self.conn.commit()
        return cur.lastrowid

    def close_outage(self, outage_id: int, ended_at: datetime) -> float:
        (started,) = self.conn.execute(
            "SELECT started_at FROM outages WHERE id = ?", (outage_id,)
        ).fetchone()
        duration = (ended_at - datetime.fromisoformat(started)).total_seconds()
        self.conn.execute(
            "UPDATE outages SET ended_at = ?, duration_seconds = ? WHERE id = ?",
            (ended_at.isoformat(), duration, outage_id),
        )
        self.conn.commit()
        return duration

    def open_outages(self) -> list[Outage]:
        """Outages with no end time: the app was stopped while a device was down."""
        rows = self.conn.execute("SELECT * FROM outages WHERE ended_at IS NULL").fetchall()
        return [self._to_outage(r) for r in rows]

    def recent_outages(self, limit: int = 10) -> list[Outage]:
        rows = self.conn.execute(
            "SELECT * FROM outages ORDER BY started_at DESC LIMIT ?", (limit,)
        ).fetchall()
        return [self._to_outage(r) for r in rows]

    def close(self) -> None:
        self.conn.close()

    @staticmethod
    def _to_outage(row) -> Outage:
        oid, device, host, started, ended, duration, reason = row
        return Outage(oid, device, host, datetime.fromisoformat(started),
                    datetime.fromisoformat(ended) if ended else None, duration, reason)
