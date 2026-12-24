"""USB transport manager for copying SafeDE archives to USB storage drives.

Also provides transparent documentation and optional ADB dev-mode probing for
Android phones connected by USB cable. MTP deletion is intentionally disabled
when safe SHA-256 verification cannot be guaranteed.
"""

from __future__ import annotations

import shutil
import threading
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from backend.database import DatabaseService
from backend.models import ConnectionMethod, TransferStatus
from backend.organizer import (
    build_unique_destination_path,
    categorize_file,
    ensure_safede_structure,
    get_staging_path,
)
from backend.usb_devices import UsbDeviceService, UsbVolume, get_storage_usage
from backend.verification import compute_file_sha256, verify_file
from .base import TransportBase

COPY_BUFFER_SIZE = 1024 * 1024  # 1 MiB bounded streaming copy buffer

ProgressCallback = Callable[[str, int, int, str], None]


@dataclass
class UsbCopyResult:
    source_path: Path
    destination_path: Optional[Path]
    verified: bool
    status: TransferStatus
    sha256: Optional[str]
    error: Optional[str] = None


class UsbTransport(TransportBase):
    """Handles verified PC-to-USB-drive archive copying with disconnect safety."""

    name = "USB"
    implemented = True

    def __init__(self, usb_devices: UsbDeviceService, db: DatabaseService) -> None:
        self._usb = usb_devices
        self._db = db

    def status_summary(self) -> str:
        vols = self._usb.refresh_volumes()
        if not vols:
            return "No USB storage drives detected"
        return f"{len(vols)} USB storage drive(s) ready"

    def copy_file_to_usb_verified(
        self,
        source_path: Path,
        target_volume: UsbVolume,
        cancel_event: Optional[threading.Event] = None,
        on_progress: Optional[ProgressCallback] = None,
    ) -> UsbCopyResult:
        """Copy an archived PC file to a USB drive, verify SHA-256, never overwrite."""
        if not source_path.is_file():
            return UsbCopyResult(
                source_path=source_path,
                destination_path=None,
                verified=False,
                status=TransferStatus.FAILED,
                sha256=None,
                error="Source file does not exist.",
            )

        if not self._usb.verify_volume_identity(
            target_volume.destination_id, target_volume.volume_identity
        ):
            return UsbCopyResult(
                source_path=source_path,
                destination_path=None,
                verified=False,
                status=TransferStatus.INTERRUPTED,
                sha256=None,
                error="Target USB drive is disconnected or changed identity. Source file preserved.",
            )

        file_size = source_path.stat().st_size
        if target_volume.max_file_bytes and file_size > target_volume.max_file_bytes:
            return UsbCopyResult(
                source_path=source_path,
                destination_path=None,
                verified=False,
                status=TransferStatus.FAILED,
                sha256=None,
                error=(
                    f"File exceeds {target_volume.filesystem} max file size limit "
                    f"({target_volume.max_file_bytes} bytes)."
                ),
            )

        dest_root = ensure_safede_structure(target_volume.root_path / "SafeDE")
        free_b, _ = get_storage_usage(dest_root)
        if free_b > 0 and free_b < file_size + (16 * 1024 * 1024):
            return UsbCopyResult(
                source_path=source_path,
                destination_path=None,
                verified=False,
                status=TransferStatus.FAILED,
                sha256=None,
                error="Insufficient free space on USB drive.",
            )

        transfer_id = str(uuid.uuid4())
        category = categorize_file(source_path.name, source_relative_path=str(source_path))
        source_hash = compute_file_sha256(source_path)
        staging_path = get_staging_path(dest_root, transfer_id)

        self._db.create_transfer(
            {
                "transfer_id": transfer_id,
                "device_id": "pc-local",
                "source_device_name": "SafeDE PC Archive",
                "original_filename": source_path.name,
                "stored_filename": source_path.name,
                "file_size": file_size,
                "bytes_received": 0,
                "expected_sha256": source_hash,
                "actual_sha256": None,
                "category": category.value,
                "destination_id": target_volume.destination_id,
                "destination_label": f"{target_volume.label} ({target_volume.drive_letter})\\SafeDE",
                "destination_root": str(dest_root),
                "destination_path": None,
                "staging_path": str(staging_path),
                "volume_identity": target_volume.volume_identity,
                "connection_method": ConnectionMethod.USB.value,
                "status": TransferStatus.RECEIVING.value,
                "verified": 0,
                "duplicate": 0,
                "error_message": None,
            }
        )

        copied = 0
        try:
            with source_path.open("rb") as src, staging_path.open("wb") as dst:
                while True:
                    if cancel_event and cancel_event.is_set():
                        raise InterruptedError("Cancelled by user.")
                    buf = src.read(COPY_BUFFER_SIZE)
                    if not buf:
                        break
                    dst.write(buf)
                    copied += len(buf)
                    if on_progress:
                        on_progress(source_path.name, copied, file_size, "Copying")
                dst.flush()
        except InterruptedError as exc:
            staging_path.unlink(missing_ok=True)
            self._db.update_transfer(
                transfer_id,
                status=TransferStatus.CANCELLED.value,
                verified=0,
                staging_path=None,
                error_message=str(exc),
            )
            return UsbCopyResult(
                source_path=source_path,
                destination_path=None,
                verified=False,
                status=TransferStatus.CANCELLED,
                sha256=None,
                error=str(exc),
            )
        except OSError as exc:
            try:
                staging_path.unlink(missing_ok=True)
            except OSError:
                pass
            msg = f"USB transfer interrupted (drive removed or full): {exc}. Source file preserved."
            self._db.update_transfer(
                transfer_id,
                status=TransferStatus.INTERRUPTED.value,
                verified=0,
                bytes_received=copied,
                staging_path=None,
                error_message=msg,
            )
            return UsbCopyResult(
                source_path=source_path,
                destination_path=None,
                verified=False,
                status=TransferStatus.INTERRUPTED,
                sha256=None,
                error=msg,
            )

        if on_progress:
            on_progress(source_path.name, file_size, file_size, "Verifying SHA-256")

        if not self._usb.verify_volume_identity(
            target_volume.destination_id, target_volume.volume_identity
        ):
            msg = "USB drive disconnected before verification finished. Source file preserved."
            self._db.update_transfer(
                transfer_id,
                status=TransferStatus.INTERRUPTED.value,
                verified=0,
                staging_path=None,
                error_message=msg,
            )
            return UsbCopyResult(
                source_path=source_path,
                destination_path=None,
                verified=False,
                status=TransferStatus.INTERRUPTED,
                sha256=None,
                error=msg,
            )

        check = verify_file(staging_path, file_size, source_hash)
        if not check.is_verified:
            staging_path.unlink(missing_ok=True)
            self._db.update_transfer(
                transfer_id,
                status=TransferStatus.FAILED.value,
                verified=0,
                actual_sha256=check.actual_sha256,
                staging_path=None,
                error_message=check.error,
            )
            return UsbCopyResult(
                source_path=source_path,
                destination_path=None,
                verified=False,
                status=TransferStatus.FAILED,
                sha256=check.actual_sha256,
                error=check.error,
            )

        final_path = build_unique_destination_path(dest_root, category, source_path.name)
        shutil.move(str(staging_path), str(final_path))
        final_check = verify_file(final_path, file_size, source_hash)
        if not final_check.is_verified:
            self._db.update_transfer(
                transfer_id,
                status=TransferStatus.FAILED.value,
                verified=0,
                actual_sha256=final_check.actual_sha256,
                staging_path=None,
                error_message=final_check.error,
            )
            return UsbCopyResult(
                source_path=source_path,
                destination_path=None,
                verified=False,
                status=TransferStatus.FAILED,
                sha256=final_check.actual_sha256,
                error=final_check.error,
            )

        self._db.update_transfer(
            transfer_id,
            stored_filename=final_path.name,
            destination_path=str(final_path),
            staging_path=None,
            bytes_received=file_size,
            actual_sha256=final_check.actual_sha256,
            status=TransferStatus.COMPLETED.value,
            verified=1,
            error_message=None,
        )
        return UsbCopyResult(
            source_path=source_path,
            destination_path=final_path,
            verified=True,
            status=TransferStatus.COMPLETED,
            sha256=final_check.actual_sha256,
        )
