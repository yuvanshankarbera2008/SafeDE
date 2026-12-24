"""SQLite persistence service for SafeDE PC.

Stores transfer records, SHA-256 verification status, deletion outcomes, and
trusted paired devices (storing only SHA-256 hashes of auth tokens).
"""

from __future__ import annotations

import datetime as dt
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Optional

from .models import DeletionStatus, TransferStatus, TrustedDeviceRecord


def utc_now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


class DatabaseService:
    """Thread-safe SQLite database with WAL journaling and transactions."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            try:
                yield self._conn
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise

    def _init_schema(self) -> None:
        with self.transaction() as conn:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA foreign_keys=ON;")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS trusted_devices (
                    device_id TEXT PRIMARY KEY,
                    device_name TEXT NOT NULL,
                    android_version TEXT NOT NULL DEFAULT 'Unknown',
                    token_hash TEXT NOT NULL UNIQUE,
                    paired_at TEXT NOT NULL,
                    last_seen_at TEXT NOT NULL
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS transfers (
                    transfer_id TEXT PRIMARY KEY,
                    device_id TEXT NOT NULL,
                    source_device_name TEXT NOT NULL,
                    original_filename TEXT NOT NULL,
                    stored_filename TEXT NOT NULL,
                    file_size INTEGER NOT NULL,
                    bytes_received INTEGER NOT NULL DEFAULT 0,
                    expected_sha256 TEXT NOT NULL,
                    actual_sha256 TEXT,
                    category TEXT NOT NULL,
                    destination_id TEXT NOT NULL DEFAULT 'default',
                    destination_label TEXT NOT NULL,
                    destination_root TEXT NOT NULL,
                    destination_path TEXT,
                    staging_path TEXT,
                    volume_identity TEXT NOT NULL DEFAULT '',
                    connection_method TEXT NOT NULL,
                    status TEXT NOT NULL,
                    verified INTEGER NOT NULL DEFAULT 0,
                    duplicate INTEGER NOT NULL DEFAULT 0,
                    source_uri_id TEXT,
                    source_last_modified INTEGER,
                    mime_type TEXT,
                    error_message TEXT,
                    deletion_status TEXT NOT NULL DEFAULT 'Not Requested',
                    freed_bytes INTEGER NOT NULL DEFAULT 0,
                    deletion_message TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_transfers_sha256 ON transfers(actual_sha256);"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_transfers_status ON transfers(status);"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_transfers_created ON transfers(created_at DESC);"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_transfers_device ON transfers(device_id);"
            )

    # ── Trusted Devices ───────────────────────────────────────────────

    def add_trusted_device(
        self,
        device_id: str,
        device_name: str,
        android_version: str,
        token_hash: str,
    ) -> TrustedDeviceRecord:
        now = utc_now_iso()
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO trusted_devices
                    (device_id, device_name, android_version, token_hash, paired_at, last_seen_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (device_id, device_name, android_version, token_hash, now, now),
            )
        return TrustedDeviceRecord(
            device_id=device_id,
            device_name=device_name,
            android_version=android_version,
            paired_at=now,
            last_seen_at=now,
        )

    def get_device_by_token_hash(self, token_hash: str) -> Optional[dict[str, Any]]:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM trusted_devices WHERE token_hash = ?",
                (token_hash,),
            ).fetchone()
            return dict(row) if row else None

    def touch_device(self, device_id: str) -> None:
        with self.transaction() as conn:
            conn.execute(
                "UPDATE trusted_devices SET last_seen_at = ? WHERE device_id = ?",
                (utc_now_iso(), device_id),
            )

    def list_trusted_devices(self) -> list[TrustedDeviceRecord]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT device_id, device_name, android_version, paired_at, last_seen_at "
                "FROM trusted_devices ORDER BY last_seen_at DESC"
            ).fetchall()
            return [TrustedDeviceRecord(**dict(r)) for r in rows]

    def remove_trusted_device(self, device_id: str) -> bool:
        with self.transaction() as conn:
            cur = conn.execute(
                "DELETE FROM trusted_devices WHERE device_id = ?",
                (device_id,),
            )
            return cur.rowcount > 0

    # ── Transfers ─────────────────────────────────────────────────────

    def create_transfer(self, record: dict[str, Any]) -> dict[str, Any]:
        now = utc_now_iso()
        data = {
            **record,
            "created_at": record.get("created_at", now),
            "updated_at": record.get("updated_at", now),
        }
        cols = list(data.keys())
        placeholders = ", ".join("?" for _ in cols)
        col_sql = ", ".join(cols)
        with self.transaction() as conn:
            conn.execute(
                f"INSERT INTO transfers ({col_sql}) VALUES ({placeholders})",
                tuple(data[c] for c in cols),
            )
        return self.get_transfer(data["transfer_id"])  # type: ignore[return-value]

    def get_transfer(self, transfer_id: str) -> Optional[dict[str, Any]]:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM transfers WHERE transfer_id = ?",
                (transfer_id,),
            ).fetchone()
            return dict(row) if row else None

    def update_transfer(self, transfer_id: str, **fields: Any) -> Optional[dict[str, Any]]:
        if not fields:
            return self.get_transfer(transfer_id)
        fields["updated_at"] = utc_now_iso()
        set_clause = ", ".join(f"{k} = ?" for k in fields.keys())
        values = list(fields.values()) + [transfer_id]
        with self.transaction() as conn:
            conn.execute(
                f"UPDATE transfers SET {set_clause} WHERE transfer_id = ?",
                values,
            )
        return self.get_transfer(transfer_id)

    def find_verified_by_sha256(
        self, sha256_hex: str, destination_root: str
    ) -> Optional[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM transfers
                WHERE actual_sha256 = ?
                  AND verified = 1
                  AND status = ?
                  AND destination_root = ?
                  AND destination_path IS NOT NULL
                ORDER BY created_at DESC
                """,
                (sha256_hex.lower(), TransferStatus.COMPLETED.value, destination_root),
            ).fetchall()
            for row in rows:
                d = dict(row)
                p = d.get("destination_path")
                if p and Path(p).is_file():
                    return d
            return None

    def mark_incomplete_as_interrupted(self) -> int:
        """Recover cleanly after an app crash/restart: never leave active transfers ambiguous."""
        active_states = (
            TransferStatus.WAITING.value,
            TransferStatus.RECEIVING.value,
            TransferStatus.VERIFYING.value,
        )
        with self.transaction() as conn:
            cur = conn.execute(
                """
                UPDATE transfers
                SET status = ?,
                    verified = 0,
                    error_message = 'Application restarted before transfer completed. Original phone file preserved.',
                    updated_at = ?
                WHERE status IN (?, ?, ?)
                """,
                (TransferStatus.INTERRUPTED.value, utc_now_iso(), *active_states),
            )
            return cur.rowcount

    def list_transfers(
        self,
        search: str = "",
        status: Optional[str] = None,
        category: Optional[str] = None,
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if search.strip():
            like = f"%{search.strip()}%"
            clauses.append(
                "(original_filename LIKE ? OR source_device_name LIKE ? OR actual_sha256 LIKE ? OR expected_sha256 LIKE ?)"
            )
            params.extend([like, like, like, like])
        if status and status != "All":
            clauses.append("status = ?")
            params.append(status)
        if category and category != "All":
            if category == "WhatsApp":
                clauses.append("category LIKE 'WhatsApp/%'")
            else:
                clauses.append("category = ?")
                params.append(category)

        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"SELECT * FROM transfers {where} ORDER BY created_at DESC LIMIT ?"
        params.append(limit)
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
            return [dict(r) for r in rows]

    def get_dashboard_stats(self) -> dict[str, int]:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT
                    COUNT(CASE WHEN status = ? AND verified = 1 THEN 1 END) AS total_verified_files,
                    COALESCE(SUM(CASE WHEN status = ? AND verified = 1 AND duplicate = 0 THEN file_size ELSE 0 END), 0) AS total_bytes_stored,
                    COALESCE(SUM(CASE WHEN deletion_status = ? THEN freed_bytes ELSE 0 END), 0) AS total_bytes_freed,
                    COUNT(CASE WHEN status IN (?, ?) THEN 1 END) AS failed_or_interrupted
                FROM transfers
                """,
                (
                    TransferStatus.COMPLETED.value,
                    TransferStatus.COMPLETED.value,
                    DeletionStatus.DELETED.value,
                    TransferStatus.FAILED.value,
                    TransferStatus.INTERRUPTED.value,
                ),
            ).fetchone()
            return dict(row) if row else {
                "total_verified_files": 0,
                "total_bytes_stored": 0,
                "total_bytes_freed": 0,
                "failed_or_interrupted": 0,
            }
