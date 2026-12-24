"""Shared Pydantic models and constants for SafeDE PC."""

from __future__ import annotations

from enum import Enum
from typing import Literal, Optional

from pydantic import BaseModel, Field


class TransferStatus(str, Enum):
    WAITING = "Waiting"
    RECEIVING = "Receiving"
    VERIFYING = "Verifying"
    COMPLETED = "Completed"
    INTERRUPTED = "Interrupted"
    FAILED = "Failed"
    CANCELLED = "Cancelled"


class DeletionStatus(str, Enum):
    NOT_REQUESTED = "Not Requested"
    DELETED = "Deleted"
    TRASHED = "Moved to Trash"
    KEPT = "Kept on Phone"
    PERMISSION_DENIED = "Permission Denied"
    FAILED = "Delete Failed"
    UNSUPPORTED = "Unsupported"


class FileCategory(str, Enum):
    PHOTOS = "Photos"
    VIDEOS = "Videos"
    DOCUMENTS = "Documents"
    WHATSAPP_IMAGES = "WhatsApp/Images"
    WHATSAPP_VIDEOS = "WhatsApp/Videos"
    WHATSAPP_DOCUMENTS = "WhatsApp/Documents"
    WHATSAPP_AUDIO = "WhatsApp/Audio"
    AUDIO = "Audio"
    DOWNLOADS = "Downloads"
    OTHER = "Other"


class ConnectionMethod(str, Enum):
    WIFI = "Wi-Fi"
    USB = "USB"
    BLUETOOTH = "Bluetooth"


class PairRequest(BaseModel):
    pairing_secret: str = Field(min_length=4, max_length=128)
    device_name: str = Field(min_length=1, max_length=120)
    android_version: str = Field(default="Unknown", max_length=40)


class PairResponse(BaseModel):
    device_id: str
    auth_token: str
    pc_name: str
    cert_fingerprint: str
    default_destination_label: str
    chunk_size_bytes: int


class DestinationInfo(BaseModel):
    destination_id: str
    label: str
    kind: Literal["pc_default", "usb_removable"]
    available: bool
    free_bytes: int = 0
    total_bytes: int = 0
    filesystem: str = "Unknown"
    volume_identity: str = ""
    max_file_bytes: Optional[int] = None


class StatusResponse(BaseModel):
    app_name: str = "SafeDE"
    pc_name: str
    version: str = "1.0.0"
    device_id: str
    device_name: str
    default_destination_available: bool
    default_destination_label: str
    free_bytes: int
    total_bytes: int
    chunk_size_bytes: int
    max_file_bytes: int
    destinations: list[DestinationInfo] = Field(default_factory=list)


class CreateTransferRequest(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    file_size: int = Field(ge=0)
    expected_sha256: str = Field(min_length=64, max_length=64)
    category_hint: Optional[str] = Field(default=None, max_length=64)
    source_relative_path: Optional[str] = Field(default=None, max_length=512)
    source_uri_id: Optional[str] = Field(default=None, max_length=256)
    source_last_modified: Optional[int] = None
    mime_type: Optional[str] = Field(default=None, max_length=128)
    destination_id: str = Field(default="default", max_length=128)
    connection_method: ConnectionMethod = ConnectionMethod.WIFI


class TransferResponse(BaseModel):
    transfer_id: str
    status: TransferStatus
    verified: bool
    duplicate: bool = False
    filename: str
    original_filename: str
    file_size: int
    bytes_received: int
    expected_sha256: str
    actual_sha256: Optional[str] = None
    destination_id: str
    destination_label: str
    destination_path: Optional[str] = None
    category: str
    error_message: Optional[str] = None
    deletion_status: DeletionStatus = DeletionStatus.NOT_REQUESTED
    created_at: str
    updated_at: str


class ChunkUploadResponse(BaseModel):
    transfer_id: str
    status: TransferStatus
    bytes_received: int
    file_size: int
    next_offset: int


class CompleteTransferResponse(BaseModel):
    transfer_id: str
    status: TransferStatus
    verified: bool
    duplicate: bool = False
    sha256_match: bool
    size_match: bool
    destination_readable: bool
    actual_sha256: Optional[str] = None
    destination_path: Optional[str] = None
    destination_label: str
    error_message: Optional[str] = None


class ReverifyResponse(BaseModel):
    transfer_id: str
    safe_to_delete: bool
    verified: bool
    destination_exists: bool
    destination_readable: bool
    size_match: bool
    sha256_match: bool
    actual_sha256: Optional[str] = None
    expected_sha256: str
    destination_path: Optional[str] = None
    reason: str


class DeletionResultRequest(BaseModel):
    status: DeletionStatus
    freed_bytes: int = Field(default=0, ge=0)
    message: Optional[str] = Field(default=None, max_length=300)


class CancelResponse(BaseModel):
    transfer_id: str
    status: TransferStatus
    message: str


class TrustedDeviceRecord(BaseModel):
    device_id: str
    device_name: str
    android_version: str
    paired_at: str
    last_seen_at: str
