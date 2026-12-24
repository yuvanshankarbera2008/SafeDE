"""Streaming SHA-256 verification utilities for SafeDE PC."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .security import constant_time_equals

HASH_BUFFER_SIZE = 1024 * 1024  # 1 MiB bounded buffer


@dataclass(frozen=True)
class FileVerificationResult:
    exists: bool
    readable: bool
    size_bytes: int
    actual_sha256: Optional[str]
    size_match: bool
    sha256_match: bool
    error: Optional[str] = None

    @property
    def is_verified(self) -> bool:
        return (
            self.exists
            and self.readable
            and self.size_match
            and self.sha256_match
            and self.actual_sha256 is not None
        )


def compute_file_sha256(path: Path, buffer_size: int = HASH_BUFFER_SIZE) -> str:
    """Compute lowercase SHA-256 hex digest using a bounded streaming buffer."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(buffer_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def verify_file(
    path: Path,
    expected_size: int,
    expected_sha256: str,
) -> FileVerificationResult:
    """Independently verify that path exists, is readable, and matches size + SHA-256."""
    if not path.exists() or not path.is_file():
        return FileVerificationResult(
            exists=False,
            readable=False,
            size_bytes=0,
            actual_sha256=None,
            size_match=False,
            sha256_match=False,
            error="Destination file does not exist.",
        )

    try:
        actual_size = path.stat().st_size
    except OSError as exc:
        return FileVerificationResult(
            exists=True,
            readable=False,
            size_bytes=0,
            actual_sha256=None,
            size_match=False,
            sha256_match=False,
            error=f"Cannot read destination file metadata: {exc}",
        )

    size_match = actual_size == expected_size
    try:
        actual_hash = compute_file_sha256(path)
    except OSError as exc:
        return FileVerificationResult(
            exists=True,
            readable=False,
            size_bytes=actual_size,
            actual_sha256=None,
            size_match=size_match,
            sha256_match=False,
            error=f"Cannot read destination file contents: {exc}",
        )

    sha_match = constant_time_equals(actual_hash.lower(), expected_sha256.strip().lower())
    error = None
    if not size_match:
        error = f"File size mismatch (expected {expected_size} bytes, got {actual_size} bytes)."
    elif not sha_match:
        error = "SHA-256 hash mismatch. File may be corrupted or modified."

    return FileVerificationResult(
        exists=True,
        readable=True,
        size_bytes=actual_size,
        actual_sha256=actual_hash,
        size_match=size_match,
        sha256_match=sha_match,
        error=error,
    )
