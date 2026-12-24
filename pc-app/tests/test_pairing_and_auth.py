"""Tests for secure pairing, invalid secrets, expiry, unauthorized access, and revocation."""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from backend.database import DatabaseService
from backend.pairing import PairingError, PairingService


def test_qr_pairing_and_single_use_secret(tmp_path: Path):
    db = DatabaseService(tmp_path / "safede.db")
    pairing = PairingService(db, ttl_seconds=60)
    qr_json = pairing.build_qr_payload("192.168.1.5", 8443, "a" * 64, "LAPTOP")
    payload = json.loads(qr_json)
    assert payload["app"] == "SafeDE"
    assert payload["host"] == "192.168.1.5"
    assert payload["fp"] == "a" * 64

    record, token = pairing.pair_device(
        provided_secret=payload["secret"],
        device_name="Pixel 9",
        android_version="15",
        client_ip="192.168.1.20",
    )
    assert record.device_name == "Pixel 9"
    assert pairing.authenticate_token(token) is not None

    # Reusing the same single-use pairing secret must fail
    with pytest.raises(PairingError):
        pairing.pair_device(payload["secret"], "Evil Phone", "14", "192.168.1.99")

    # Revoking device invalidates token immediately
    assert pairing.revoke_device(record.device_id) is True
    assert pairing.authenticate_token(token) is None
    db.close()


def test_manual_pin_and_expiry(tmp_path: Path):
    db = DatabaseService(tmp_path / "safede.db")
    pairing = PairingService(db, ttl_seconds=1)
    session = pairing.rotate_session()
    time.sleep(1.1)
    with pytest.raises(PairingError):
        pairing.pair_device(session.manual_pin, "Phone", "14", "10.0.0.5")
    db.close()


def test_invalid_pairing_rate_limit(tmp_path: Path):
    db = DatabaseService(tmp_path / "safede.db")
    pairing = PairingService(db, ttl_seconds=60)
    pairing.rotate_session()
    for _ in range(5):
        with pytest.raises(PairingError) as exc_info:
            pairing.pair_device("000000", "Phone", "14", "10.0.0.8")
        assert exc_info.value.status_code == 401
    with pytest.raises(PairingError) as exc_info:
        pairing.pair_device("000000", "Phone", "14", "10.0.0.8")
    assert exc_info.value.status_code == 429
    db.close()
