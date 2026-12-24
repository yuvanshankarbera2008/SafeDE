"""Chunked, streaming, integrity-verified file receiver service for SafeDE PC.

Guarantees:
1. Never trusts client-supplied filesystem paths (only destination_id).
2. Validates filenames against traversal and illegal Windows characters.
3. Streams chunks straight to a staging .part file with bounded memory.
4. Independently computes SHA-256 on the complete staged file.
5. Moves atomically into the organized SafeDE folder only after size + hash match.
6. Re-reads/verifies the final destination file before reporting verified=True.
7. Supports safe re-verification before phone deletion and crash recovery.
"""

from __future__ import annotations

import os
import shutil
import threading
import uuid
from pathlib import Path
from typing import Callable, Optional

from .database import DatabaseService
from .models import (
    CancelResponse,
    ChunkUploadResponse,
    CompleteTransferResponse,
    CreateTransferRequest,
    DeletionResultRequest,
    DestinationInfo,
    ReverifyResponse,
    TransferResponse,
    TransferStatus,
)
from .organizer import (
    build_unique_destination_path,
    categorize_file,
    ensure_safede_structure,
    get_staging_path,
)
from .security import (
    UnsafeFilenameError,
    normalize_sha256,
    sanitize_filename,
)
from .settings import SettingsService
from .usb_devices import UsbDeviceService, get_storage_usage
from .verification import verify_file

EventCallback = Callable[[str, dict], None]


class TransferError(Exception):
    """Domain error with an appropriate HTTP status code."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


class ReceiverService:
    """Core file receiver coordinating security checks, staging, hashing, and DB."""

    def __init__(
        self,
        settings: SettingsService,
        db: DatabaseService,
        usb_devices: UsbDeviceService,
        on_event: Optional[EventCallback] = None,
    ) -> None:
        self._settings = settings
        self._db = db
        self._usb = usb_devices
        self._on_event = on_event
        self._transfer_locks: dict[str, threading.Lock] = {}
        self._locks_guard = threading.Lock()
        # Crash/restart safety: mark previously active transfers Interrupted
        self._db.mark_incomplete_as_interrupted()

    def _get_lock(self, transfer_id: str) -> threading.Lock:
        with self._locks_guard:
            lock = self._transfer_locks.get(transfer_id)
            if lock is None:
                lock = threading.Lock()
                self._transfer_locks[transfer_id] = lock
            return lock

    def _emit(self, event_type: str, payload: dict) -> None:
        if self._on_event:
            try:
                self._on_event(event_type, payload)
            except Exception:
                pass

    def list_destinations(self) -> list[DestinationInfo]:
        destinations: list[DestinationInfo] = []
        default_path = self._settings.get_default_destination()
        available, _ = self._settings.check_destination_available(default_path)
        free_b, total_b = get_storage_usage(default_path) if (default_path and available) else (0, 0)
        label = (
            f"SafeDE PC ({default_path.name or str(default_path)})"
            if default_path
            else "SafeDE PC (Not configured)"
        )
        destinations.append(
            DestinationInfo(
                destination_id="default",
                label=label,
                kind="pc_default",
                available=available,
                free_bytes=free_b,
                total_bytes=total_b,
                filesystem="Local Storage",
                volume_identity="default",
            )
        )
        for vol in self._usb.refresh_volumes():
            destinations.append(vol.to_destination_info())
        return destinations

    def _resolve_destination(
        self, destination_id: str
    ) -> tuple[Path, str, str, Optional[int]]:
        """Resolve destination_id strictly on the server (never trust client paths).

        Returns (root_path, label, volume_identity, max_file_bytes_override).
        """
        if destination_id == "default" or not destination_id:
            default_path = self._settings.get_default_destination()
            ok, msg = self._settings.check_destination_available(default_path)
            if not ok or default_path is None:
                raise TransferError(msg, status_code=503)
            root = ensure_safede_structure(default_path)
            return root, f"SafeDE PC ({default_path})", "default", None

        vol = self._usb.get_volume(destination_id)
        if vol is None:
            raise TransferError(
                "Selected USB destination is not connected. Reconnect it or choose another destination.",
                status_code=503,
            )
        ok, msg = self._settings.check_destination_available(vol.root_path / "SafeDE")
        # Try creating SafeDE folder on USB if root exists
        if not vol.root_path.exists():
            raise TransferError(
                f"USB destination {vol.label} ({vol.drive_letter}) is unavailable.",
                status_code=503,
            )
        safede_root = ensure_safede_structure(vol.root_path / "SafeDE")
        ok, msg = self._settings.check_destination_available(safede_root)
        if not ok:
            raise TransferError(msg, status_code=503)
        return (
            safede_root,
            f"{vol.label} ({vol.drive_letter})\\SafeDE",
            vol.volume_identity,
            vol.max_file_bytes,
        )

    def _to_response(self, row: dict) -> TransferResponse:
        return TransferResponse(
            transfer_id=row["transfer_id"],
            status=TransferStatus(row["status"]),
            verified=bool(row["verified"]),
            duplicate=bool(row["duplicate"]),
            filename=row["stored_filename"],
            original_filename=row["original_filename"],
            file_size=int(row["file_size"]),
            bytes_received=int(row["bytes_received"]),
            expected_sha256=row["expected_sha256"],
            actual_sha256=row.get("actual_sha256"),
            destination_id=row["destination_id"],
            destination_label=row["destination_label"],
            destination_path=row.get("destination_path"),
            category=row["category"],
            error_message=row.get("error_message"),
            deletion_status=row["deletion_status"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def create_transfer(
        self, req: CreateTransferRequest, device: dict
    ) -> TransferResponse:
        # 1. Validate filename & hash format
        try:
            safe_filename = sanitize_filename(req.filename, strict=True)
        except UnsafeFilenameError as exc:
            raise TransferError(f"Unsafe filename rejected: {exc}", status_code=400) from exc

        try:
            expected_hash = normalize_sha256(req.expected_sha256)
        except ValueError as exc:
            raise TransferError(str(exc), status_code=400) from exc

        # 2. Enforce configured max file size
        max_bytes = self._settings.settings.max_file_bytes()
        if req.file_size > max_bytes:
            raise TransferError(
                f"File exceeds configured maximum size limit ({max_bytes} bytes).",
                status_code=413,
            )

        # 3. Resolve & check destination availability (never silently switch folders!)
        dest_root, dest_label, volume_identity, fs_max_file = self._resolve_destination(
            req.destination_id
        )
        if fs_max_file is not None and req.file_size > fs_max_file:
            raise TransferError(
                f"File is too large for the destination drive's filesystem (limit: {fs_max_file} bytes). "
                "FAT32 drives cannot store files 4 GiB or larger.",
                status_code=507,
            )

        # 4. Check available free space (add 32 MiB safety buffer)
        free_bytes, _ = get_storage_usage(dest_root)
        safety_buffer = 32 * 1024 * 1024
        if free_bytes > 0 and free_bytes < req.file_size + safety_buffer:
            raise TransferError(
                "Insufficient storage space at the selected destination. Free up space and retry.",
                status_code=507,
            )

        # 5. Classify into SafeDE folder hierarchy
        category = categorize_file(
            filename=safe_filename,
            mime_type=req.mime_type,
            category_hint=req.category_hint,
            source_relative_path=req.source_relative_path,
            organize_whatsapp=self._settings.settings.organize_whatsapp,
        )

        # 6. Duplicate detection using SHA-256 (only trust if existing copy STILL verifies!)
        existing = self._db.find_verified_by_sha256(expected_hash, str(dest_root))
        transfer_id = str(uuid.uuid4())
        if existing is not None:
            existing_path = Path(existing["destination_path"])
            check = verify_file(existing_path, req.file_size, expected_hash)
            if check.is_verified:
                row = self._db.create_transfer(
                    {
                        "transfer_id": transfer_id,
                        "device_id": device["device_id"],
                        "source_device_name": device["device_name"],
                        "original_filename": safe_filename,
                        "stored_filename": existing_path.name,
                        "file_size": req.file_size,
                        "bytes_received": req.file_size,
                        "expected_sha256": expected_hash,
                        "actual_sha256": check.actual_sha256,
                        "category": existing["category"],
                        "destination_id": req.destination_id,
                        "destination_label": dest_label,
                        "destination_root": str(dest_root),
                        "destination_path": str(existing_path),
                        "staging_path": None,
                        "volume_identity": volume_identity,
                        "connection_method": req.connection_method.value,
                        "status": TransferStatus.COMPLETED.value,
                        "verified": 1,
                        "duplicate": 1,
                        "source_uri_id": req.source_uri_id,
                        "source_last_modified": req.source_last_modified,
                        "mime_type": req.mime_type,
                        "error_message": None,
                    }
                )
                self._emit("transfer_updated", row)
                return self._to_response(row)

        staging_path = get_staging_path(dest_root, transfer_id)
        # Ensure clean staging file
        if staging_path.exists():
            staging_path.unlink(missing_ok=True)
        staging_path.touch()

        row = self._db.create_transfer(
            {
                "transfer_id": transfer_id,
                "device_id": device["device_id"],
                "source_device_name": device["device_name"],
                "original_filename": safe_filename,
                "stored_filename": safe_filename,
                "file_size": req.file_size,
                "bytes_received": 0,
                "expected_sha256": expected_hash,
                "actual_sha256": None,
                "category": category.value,
                "destination_id": req.destination_id,
                "destination_label": dest_label,
                "destination_root": str(dest_root),
                "destination_path": None,
                "staging_path": str(staging_path),
                "volume_identity": volume_identity,
                "connection_method": req.connection_method.value,
                "status": TransferStatus.WAITING.value,
                "verified": 0,
                "duplicate": 0,
                "source_uri_id": req.source_uri_id,
                "source_last_modified": req.source_last_modified,
                "mime_type": req.mime_type,
                "error_message": None,
            }
        )
        self._emit("transfer_updated", row)
        return self._to_response(row)

    def _require_owned_transfer(self, transfer_id: str, device: dict) -> dict:
        row = self._db.get_transfer(transfer_id)
        if not row:
            raise TransferError("Transfer not found.", status_code=404)
        if row["device_id"] != device["device_id"]:
            raise TransferError("Not authorized to access this transfer.", status_code=403)
        return row

    def write_chunk(
        self,
        transfer_id: str,
        device: dict,
        offset: int,
        data: bytes,
    ) -> ChunkUploadResponse:
        lock = self._get_lock(transfer_id)
        with lock:
            row = self._require_owned_transfer(transfer_id, device)
            status = TransferStatus(row["status"])
            if status in (
                TransferStatus.COMPLETED,
                TransferStatus.CANCELLED,
                TransferStatus.FAILED,
                TransferStatus.INTERRUPTED,
            ):
                raise TransferError(
                    f"Cannot upload chunk while transfer status is {status.value}.",
                    status_code=409,
                )

            if row["duplicate"]:
                return ChunkUploadResponse(
                    transfer_id=transfer_id,
                    status=TransferStatus.COMPLETED,
                    bytes_received=int(row["file_size"]),
                    file_size=int(row["file_size"]),
                    next_offset=int(row["file_size"]),
                )

            staging_str = row.get("staging_path")
            if not staging_str:
                raise TransferError("Staging path missing for transfer.", status_code=500)
            staging_path = Path(staging_str)
            if not staging_path.parent.exists():
                self._db.update_transfer(
                    transfer_id,
                    status=TransferStatus.INTERRUPTED.value,
                    verified=0,
                    error_message="Destination drive disconnected during transfer. Original phone file preserved.",
                )
                updated = self._db.get_transfer(transfer_id)
                if updated:
                    self._emit("transfer_updated", updated)
                raise TransferError(
                    "Destination drive disconnected during transfer.",
                    status_code=503,
                )

            expected_offset = int(row["bytes_received"])
            total_size = int(row["file_size"])
            # Safe idempotent handling of duplicate chunk retransmission
            if offset < expected_offset:
                end_pos = offset + len(data)
                if end_pos <= expected_offset:
                    return ChunkUploadResponse(
                        transfer_id=transfer_id,
                        status=TransferStatus.RECEIVING,
                        bytes_received=expected_offset,
                        file_size=total_size,
                        next_offset=expected_offset,
                    )
                raise TransferError(
                    f"Invalid overlapping chunk offset {offset} (expected {expected_offset}).",
                    status_code=409,
                )
            if offset != expected_offset:
                raise TransferError(
                    f"Unexpected chunk offset {offset} (expected {expected_offset}).",
                    status_code=409,
                )
            if expected_offset + len(data) > total_size:
                raise TransferError(
                    "Uploaded bytes exceed declared file size.",
                    status_code=400,
                )

            try:
                with staging_path.open("r+b") as fh:
                    fh.seek(expected_offset)
                    fh.write(data)
            except OSError as exc:
                self._db.update_transfer(
                    transfer_id,
                    status=TransferStatus.INTERRUPTED.value,
                    verified=0,
                    error_message=f"Write error (destination may be full or removed): {exc}",
                )
                updated = self._db.get_transfer(transfer_id)
                if updated:
                    self._emit("transfer_updated", updated)
                raise TransferError(
                    f"Failed writing to destination: {exc}",
                    status_code=507,
                ) from exc

            new_received = expected_offset + len(data)
            updated = self._db.update_transfer(
                transfer_id,
                bytes_received=new_received,
                status=TransferStatus.RECEIVING.value,
            )
            if updated:
                self._emit("transfer_updated", updated)
            return ChunkUploadResponse(
                transfer_id=transfer_id,
                status=TransferStatus.RECEIVING,
                bytes_received=new_received,
                file_size=total_size,
                next_offset=new_received,
            )

    def complete_transfer(
        self, transfer_id: str, device: dict
    ) -> CompleteTransferResponse:
        lock = self._get_lock(transfer_id)
        with lock:
            row = self._require_owned_transfer(transfer_id, device)
            # Idempotent completion for already-verified duplicates or retries
            if row["status"] == TransferStatus.COMPLETED.value and row["verified"]:
                dest_path = Path(row["destination_path"]) if row.get("destination_path") else None
                readable = bool(dest_path and dest_path.is_file())
                return CompleteTransferResponse(
                    transfer_id=transfer_id,
                    status=TransferStatus.COMPLETED,
                    verified=readable,
                    duplicate=bool(row["duplicate"]),
                    sha256_match=readable,
                    size_match=readable,
                    destination_readable=readable,
                    actual_sha256=row.get("actual_sha256"),
                    destination_path=row.get("destination_path"),
                    destination_label=row["destination_label"],
                    error_message=None if readable else "Verified destination file is no longer accessible.",
                )

            if row["status"] in (TransferStatus.CANCELLED.value,):
                raise TransferError("Transfer was cancelled.", status_code=409)

            staging_str = row.get("staging_path")
            dest_root = Path(row["destination_root"])
            expected_size = int(row["file_size"])
            expected_hash = row["expected_sha256"]

            # Ensure USB drive hasn't vanished or swapped
            if row["destination_id"] != "default":
                if not self._usb.verify_volume_identity(
                    row["destination_id"], row.get("volume_identity", "")
                ):
                    msg = "Target USB destination disconnected or changed identity. Original phone file preserved."
                    updated = self._db.update_transfer(
                        transfer_id,
                        status=TransferStatus.INTERRUPTED.value,
                        verified=0,
                        error_message=msg,
                    )
                    if updated:
                        self._emit("transfer_updated", updated)
                    return CompleteTransferResponse(
                        transfer_id=transfer_id,
                        status=TransferStatus.INTERRUPTED,
                        verified=False,
                        sha256_match=False,
                        size_match=False,
                        destination_readable=False,
                        destination_label=row["destination_label"],
                        error_message=msg,
                    )

            if not staging_str or not Path(staging_str).is_file():
                msg = "Staging file missing or incomplete. Original phone file preserved."
                updated = self._db.update_transfer(
                    transfer_id,
                    status=TransferStatus.INTERRUPTED.value,
                    verified=0,
                    error_message=msg,
                )
                if updated:
                    self._emit("transfer_updated", updated)
                return CompleteTransferResponse(
                    transfer_id=transfer_id,
                    status=TransferStatus.INTERRUPTED,
                    verified=False,
                    sha256_match=False,
                    size_match=False,
                    destination_readable=False,
                    destination_label=row["destination_label"],
                    error_message=msg,
                )

            staging_path = Path(staging_str)
            self._db.update_transfer(transfer_id, status=TransferStatus.VERIFYING.value)
            # Flush OS buffers before verifying
            try:
                with staging_path.open("rb+") as fh:
                    fh.flush()
                    os.fsync(fh.fileno())
            except OSError:
                pass

            # Verify staged file independently BEFORE moving into SafeDE library
            staged_check = verify_file(staging_path, expected_size, expected_hash)
            if not staged_check.is_verified:
                # Preserve staging separation: never move failed/incomplete file into verified folders
                status_out = (
                    TransferStatus.INTERRUPTED
                    if not staged_check.size_match
                    else TransferStatus.FAILED
                )
                updated = self._db.update_transfer(
                    transfer_id,
                    status=status_out.value,
                    verified=0,
                    actual_sha256=staged_check.actual_sha256,
                    error_message=staged_check.error,
                )
                if updated:
                    self._emit("transfer_updated", updated)
                # Clean up corrupt staged file safely
                staging_path.unlink(missing_ok=True)
                return CompleteTransferResponse(
                    transfer_id=transfer_id,
                    status=status_out,
                    verified=False,
                    sha256_match=staged_check.sha256_match,
                    size_match=staged_check.size_match,
                    destination_readable=staged_check.readable,
                    actual_sha256=staged_check.actual_sha256,
                    destination_label=row["destination_label"],
                    error_message=staged_check.error,
                )

            # Finalize safely with unique filename (never overwrite existing files!)
            from .models import FileCategory

            category = FileCategory(row["category"])
            try:
                final_path = build_unique_destination_path(
                    dest_root, category, row["original_filename"], strict=True
                )
                shutil.move(str(staging_path), str(final_path))
            except OSError as exc:
                msg = f"Failed to finalize file at destination: {exc}"
                updated = self._db.update_transfer(
                    transfer_id,
                    status=TransferStatus.FAILED.value,
                    verified=0,
                    error_message=msg,
                )
                if updated:
                    self._emit("transfer_updated", updated)
                return CompleteTransferResponse(
                    transfer_id=transfer_id,
                    status=TransferStatus.FAILED,
                    verified=False,
                    sha256_match=True,
                    size_match=True,
                    destination_readable=False,
                    actual_sha256=staged_check.actual_sha256,
                    destination_label=row["destination_label"],
                    error_message=msg,
                )

            # Re-verify the finalized destination file directly
            final_check = verify_file(final_path, expected_size, expected_hash)
            if not final_check.is_verified:
                updated = self._db.update_transfer(
                    transfer_id,
                    status=TransferStatus.FAILED.value,
                    verified=0,
                    actual_sha256=final_check.actual_sha256,
                    error_message=final_check.error,
                )
                if updated:
                    self._emit("transfer_updated", updated)
                return CompleteTransferResponse(
                    transfer_id=transfer_id,
                    status=TransferStatus.FAILED,
                    verified=False,
                    sha256_match=final_check.sha256_match,
                    size_match=final_check.size_match,
                    destination_readable=final_check.readable,
                    actual_sha256=final_check.actual_sha256,
                    destination_label=row["destination_label"],
                    error_message=final_check.error,
                )

            updated = self._db.update_transfer(
                transfer_id,
                stored_filename=final_path.name,
                destination_path=str(final_path),
                staging_path=None,
                bytes_received=expected_size,
                actual_sha256=final_check.actual_sha256,
                status=TransferStatus.COMPLETED.value,
                verified=1,
                error_message=None,
            )
            if updated:
                self._emit("transfer_updated", updated)

            return CompleteTransferResponse(
                transfer_id=transfer_id,
                status=TransferStatus.COMPLETED,
                verified=True,
                duplicate=False,
                sha256_match=True,
                size_match=True,
                destination_readable=True,
                actual_sha256=final_check.actual_sha256,
                destination_path=str(final_path),
                destination_label=row["destination_label"],
            )

    def get_transfer(self, transfer_id: str, device: dict) -> TransferResponse:
        row = self._require_owned_transfer(transfer_id, device)
        return self._to_response(row)

    def cancel_transfer(self, transfer_id: str, device: dict) -> CancelResponse:
        lock = self._get_lock(transfer_id)
        with lock:
            row = self._require_owned_transfer(transfer_id, device)
            if row["status"] == TransferStatus.COMPLETED.value and row["verified"]:
                return CancelResponse(
                    transfer_id=transfer_id,
                    status=TransferStatus.COMPLETED,
                    message="Transfer already completed and verified; saved file was preserved.",
                )
            staging_str = row.get("staging_path")
            if staging_str:
                try:
                    Path(staging_str).unlink(missing_ok=True)
                except OSError:
                    pass
            updated = self._db.update_transfer(
                transfer_id,
                status=TransferStatus.CANCELLED.value,
                verified=0,
                staging_path=None,
                error_message="Cancelled by user. Original phone file preserved.",
            )
            if updated:
                self._emit("transfer_updated", updated)
            return CancelResponse(
                transfer_id=transfer_id,
                status=TransferStatus.CANCELLED,
                message="Transfer cancelled. Original phone file preserved.",
            )

    def reverify_transfer(self, transfer_id: str, device: dict) -> ReverifyResponse:
        """Independently re-check destination file hash right before phone deletion."""
        row = self._require_owned_transfer(transfer_id, device)
        expected_hash = row["expected_sha256"]
        expected_size = int(row["file_size"])
        dest_path_str = row.get("destination_path")

        if row["status"] != TransferStatus.COMPLETED.value or not row["verified"] or not dest_path_str:
            return ReverifyResponse(
                transfer_id=transfer_id,
                safe_to_delete=False,
                verified=False,
                destination_exists=False,
                destination_readable=False,
                size_match=False,
                sha256_match=False,
                expected_sha256=expected_hash,
                destination_path=dest_path_str,
                reason="Transfer is not completed and verified. Do NOT delete the original file.",
            )

        if row["destination_id"] != "default":
            if not self._usb.verify_volume_identity(
                row["destination_id"], row.get("volume_identity", "")
            ):
                return ReverifyResponse(
                    transfer_id=transfer_id,
                    safe_to_delete=False,
                    verified=False,
                    destination_exists=False,
                    destination_readable=False,
                    size_match=False,
                    sha256_match=False,
                    expected_sha256=expected_hash,
                    destination_path=dest_path_str,
                    reason="USB destination drive is disconnected or changed identity. Keep original file on phone.",
                )

        check = verify_file(Path(dest_path_str), expected_size, expected_hash)
        safe = check.is_verified
        reason = (
            "Destination file exists, is readable, and SHA-256 matches."
            if safe
            else (check.error or "Destination verification failed. Keep original file on phone.")
        )
        return ReverifyResponse(
            transfer_id=transfer_id,
            safe_to_delete=safe,
            verified=safe,
            destination_exists=check.exists,
            destination_readable=check.readable,
            size_match=check.size_match,
            sha256_match=check.sha256_match,
            actual_sha256=check.actual_sha256,
            expected_sha256=expected_hash,
            destination_path=dest_path_str,
            reason=reason,
        )

    def record_deletion_result(
        self, transfer_id: str, device: dict, req: DeletionResultRequest
    ) -> TransferResponse:
        row = self._require_owned_transfer(transfer_id, device)
        # Only count freed bytes when genuinely deleted (not Trash or Kept or Failed!)
        actual_freed = req.freed_bytes if req.status.value == "Deleted" else 0
        updated = self._db.update_transfer(
            transfer_id,
            deletion_status=req.status.value,
            freed_bytes=actual_freed,
            deletion_message=req.message,
        )
        if updated:
            self._emit("transfer_updated", updated)
            return self._to_response(updated)
        return self._to_response(row)
