"""End-to-end FastAPI & ReceiverService tests covering all critical safety scenarios."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.database import DatabaseService
from backend.pairing import PairingService
from backend.receiver import ReceiverService
from backend.server import create_app
from backend.settings import SettingsService
from backend.usb_devices import UsbDeviceService


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@pytest.fixture()
def env(tmp_path: Path):
    settings = SettingsService(data_dir=tmp_path / "config")
    dest = tmp_path / "SafeDE_Dest"
    settings.set_default_destination(dest)
    db = DatabaseService(settings.db_path)
    pairing = PairingService(db)
    usb = UsbDeviceService()
    receiver = ReceiverService(settings=settings, db=db, usb_devices=usb)
    app = create_app(settings, pairing, receiver, cert_fingerprint="f" * 64)
    client = TestClient(app)

    session = pairing.rotate_session()
    pair_res = client.post(
        "/api/pair",
        json={
            "pairing_secret": session.qr_secret,
            "device_name": "Test Android",
            "android_version": "15",
        },
    )
    assert pair_res.status_code == 200
    token = pair_res.json()["auth_token"]
    headers = {"Authorization": f"Bearer {token}"}
    yield client, headers, dest, settings, db
    db.close()


def test_successful_chunked_transfer_and_reverify(env):
    client, headers, dest, _settings, _db = env
    payload = b"SafeDE verified photo payload " * 100
    digest = _sha256(payload)

    create = client.post(
        "/api/transfers",
        headers=headers,
        json={
            "filename": "holiday.jpg",
            "file_size": len(payload),
            "expected_sha256": digest,
            "mime_type": "image/jpeg",
        },
    )
    assert create.status_code == 200
    tid = create.json()["transfer_id"]

    mid = len(payload) // 2
    c1 = client.put(
        f"/api/transfers/{tid}/chunks",
        headers={**headers, "X-Chunk-Offset": "0"},
        content=payload[:mid],
    )
    assert c1.status_code == 200
    c2 = client.put(
        f"/api/transfers/{tid}/chunks",
        headers={**headers, "X-Chunk-Offset": str(mid)},
        content=payload[mid:],
    )
    assert c2.status_code == 200

    done = client.post(f"/api/transfers/{tid}/complete", headers=headers)
    assert done.status_code == 200
    body = done.json()
    assert body["verified"] is True
    assert body["sha256_match"] is True
    assert body["size_match"] is True
    assert body["destination_readable"] is True
    saved_path = Path(body["destination_path"])
    assert saved_path.is_file()
    assert saved_path.read_bytes() == payload

    # Reverify before deletion succeeds while intact
    rev = client.post(f"/api/transfers/{tid}/reverify", headers=headers)
    assert rev.status_code == 200
    assert rev.json()["safe_to_delete"] is True

    # If destination file is tampered with, reverify MUST refuse deletion
    saved_path.write_bytes(b"corrupted data!")
    rev2 = client.post(f"/api/transfers/{tid}/reverify", headers=headers)
    assert rev2.status_code == 200
    assert rev2.json()["safe_to_delete"] is False
    assert rev2.json()["sha256_match"] is False


def test_hash_mismatch_rejected_and_not_saved(env):
    client, headers, dest, _settings, _db = env
    payload = b"original data"
    wrong_hash = _sha256(b"different data")

    tid = client.post(
        "/api/transfers",
        headers=headers,
        json={"filename": "notes.pdf", "file_size": len(payload), "expected_sha256": wrong_hash},
    ).json()["transfer_id"]

    client.put(
        f"/api/transfers/{tid}/chunks",
        headers={**headers, "X-Chunk-Offset": "0"},
        content=payload,
    )
    done = client.post(f"/api/transfers/{tid}/complete", headers=headers).json()
    assert done["verified"] is False
    assert done["status"] == "Failed"
    assert not (dest / "Documents" / "notes.pdf").exists()


def test_incomplete_transfer_never_verified(env):
    client, headers, dest, _settings, _db = env
    payload = b"abcdefghij"
    tid = client.post(
        "/api/transfers",
        headers=headers,
        json={"filename": "clip.mp4", "file_size": len(payload), "expected_sha256": _sha256(payload)},
    ).json()["transfer_id"]
    client.put(
        f"/api/transfers/{tid}/chunks",
        headers={**headers, "X-Chunk-Offset": "0"},
        content=payload[:4],
    )
    done = client.post(f"/api/transfers/{tid}/complete", headers=headers).json()
    assert done["verified"] is False
    assert done["status"] == "Interrupted"
    assert not (dest / "Videos" / "clip.mp4").exists()


def test_duplicate_detection_and_same_name_different_content(env):
    client, headers, dest, _settings, _db = env
    data1 = b"photo version 1"
    data2 = b"photo version 2"

    def upload(name: str, data: bytes) -> dict:
        r = client.post(
            "/api/transfers",
            headers=headers,
            json={"filename": name, "file_size": len(data), "expected_sha256": _sha256(data)},
        ).json()
        if not r["duplicate"]:
            client.put(
                f"/api/transfers/{r['transfer_id']}/chunks",
                headers={**headers, "X-Chunk-Offset": "0"},
                content=data,
            )
            return client.post(f"/api/transfers/{r['transfer_id']}/complete", headers=headers).json()
        return r

    first = upload("pic.jpg", data1)
    assert first["verified"] is True

    # Identical bytes -> detected as duplicate & verified
    dup = upload("pic_copy.jpg", data1)
    assert dup["duplicate"] is True
    assert dup["verified"] is True

    # Same filename, different bytes -> saved under unique name without overwriting
    second = upload("pic.jpg", data2)
    assert second["verified"] is True
    assert second["destination_path"] != first["destination_path"]
    assert Path(first["destination_path"]).read_bytes() == data1
    assert Path(second["destination_path"]).read_bytes() == data2


def test_unauthorized_device_and_traversal_blocked(env):
    client, headers, _dest, _settings, _db = env
    assert client.get("/api/status").status_code == 401
    assert client.get("/api/status", headers={"Authorization": "Bearer wrongtoken12345678"}).status_code == 401

    bad = client.post(
        "/api/transfers",
        headers=headers,
        json={"filename": "../../evil.exe", "file_size": 10, "expected_sha256": "a" * 64},
    )
    assert bad.status_code == 400


def test_destination_unavailable_refuses_without_switching(env):
    client, headers, dest, settings, _db = env
    missing_dir = dest.parent / "UnpluggedDrive"
    settings.update(default_destination=str(missing_dir))
    res = client.post(
        "/api/transfers",
        headers=headers,
        json={"filename": "safe.jpg", "file_size": 5, "expected_sha256": _sha256(b"hello")},
    )
    assert res.status_code == 503
    assert not missing_dir.exists()
