"""Tests for persistent settings and USB verified archive copying."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

from backend.database import DatabaseService
from backend.models import TransferStatus
from backend.settings import SettingsService
from backend.usb_devices import UsbVolume
from transports.usb import UsbTransport


def test_settings_persist_across_reloads(tmp_path: Path):
    cfg_dir = tmp_path / "cfg"
    target = tmp_path / "MySafeDE"
    s1 = SettingsService(data_dir=cfg_dir)
    s1.set_default_destination(target)
    s1.update(theme="light", low_space_warning_gb=12)

    s2 = SettingsService(data_dir=cfg_dir)
    assert s2.get_default_destination() == target.resolve()
    assert s2.settings.theme == "light"
    assert s2.settings.low_space_warning_gb == 12


def test_usb_copy_verifies_and_handles_disconnect(tmp_path: Path):
    db = DatabaseService(tmp_path / "safede.db")
    usb_dir = tmp_path / "fake_usb"
    usb_dir.mkdir()
    src = tmp_path / "photo.jpg"
    src.write_bytes(b"real photo bytes for usb")

    vol = UsbVolume(
        destination_id="usb_test123",
        drive_letter="E:",
        label="TESTUSB",
        root_path=usb_dir,
        volume_identity="vol-guid-123",
        device_type="USB Pen Drive",
        filesystem="NTFS",
        total_bytes=10_000_000,
        free_bytes=9_000_000,
        is_removable=True,
    )

    mock_service = MagicMock()
    mock_service.verify_volume_identity.return_value = True
    transport = UsbTransport(mock_service, db)

    ok_res = transport.copy_file_to_usb_verified(src, vol)
    assert ok_res.verified is True
    assert ok_res.status == TransferStatus.COMPLETED
    assert ok_res.destination_path is not None
    assert ok_res.destination_path.read_bytes() == src.read_bytes()
    assert src.exists()  # source file preserved

    # Simulate USB disconnect / changed volume identity
    mock_service.verify_volume_identity.return_value = False
    fail_res = transport.copy_file_to_usb_verified(src, vol)
    assert fail_res.verified is False
    assert fail_res.status == TransferStatus.INTERRUPTED
    assert src.exists()
    db.close()
