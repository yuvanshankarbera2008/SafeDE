"""Tests for SQLite database transactions, restart recovery, and stats."""

from __future__ import annotations

from pathlib import Path

from backend.database import DatabaseService
from backend.models import DeletionStatus, TransferStatus


def test_restart_marks_incomplete_transfers_interrupted(tmp_path: Path):
    db = DatabaseService(tmp_path / "safede.db")
    db.create_transfer(
        {
            "transfer_id": "t1",
            "device_id": "d1",
            "source_device_name": "Phone",
            "original_filename": "video.mp4",
            "stored_filename": "video.mp4",
            "file_size": 1000,
            "bytes_received": 400,
            "expected_sha256": "a" * 64,
            "category": "Videos",
            "destination_id": "default",
            "destination_label": "SafeDE PC",
            "destination_root": str(tmp_path),
            "connection_method": "Wi-Fi",
            "status": TransferStatus.RECEIVING.value,
            "verified": 0,
            "duplicate": 0,
        }
    )
    count = db.mark_incomplete_as_interrupted()
    assert count == 1
    row = db.get_transfer("t1")
    assert row is not None
    assert row["status"] == TransferStatus.INTERRUPTED.value
    assert row["verified"] == 0
    db.close()


def test_dashboard_stats_count_only_confirmed_deletions_as_freed(tmp_path: Path):
    db = DatabaseService(tmp_path / "safede.db")
    for tid, size, del_status, freed in (
        ("a", 1000, DeletionStatus.DELETED.value, 1000),
        ("b", 2000, DeletionStatus.TRASHED.value, 0),
        ("c", 3000, DeletionStatus.KEPT.value, 0),
    ):
        db.create_transfer(
            {
                "transfer_id": tid,
                "device_id": "d1",
                "source_device_name": "Phone",
                "original_filename": f"{tid}.jpg",
                "stored_filename": f"{tid}.jpg",
                "file_size": size,
                "bytes_received": size,
                "expected_sha256": "b" * 64,
                "actual_sha256": "b" * 64,
                "category": "Photos",
                "destination_id": "default",
                "destination_label": "SafeDE PC",
                "destination_root": str(tmp_path),
                "connection_method": "Wi-Fi",
                "status": TransferStatus.COMPLETED.value,
                "verified": 1,
                "duplicate": 0,
                "deletion_status": del_status,
                "freed_bytes": freed,
            }
        )
    stats = db.get_dashboard_stats()
    assert stats["total_verified_files"] == 3
    assert stats["total_bytes_stored"] == 6000
    assert stats["total_bytes_freed"] == 1000
    db.close()
