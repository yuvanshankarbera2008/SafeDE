"""Security helpers for SafeDE PC.

Handles filename sanitization, path-traversal prevention, token hashing,
rate limiting, and self-signed TLS certificate generation with SHA-256
fingerprint pinning.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import ipaddress
import os
import re
import secrets
import socket
import threading
import time
import unicodedata
from collections import defaultdict, deque
from pathlib import Path
from typing import Iterable, Optional

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

WINDOWS_RESERVED_NAMES = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }
)

INVALID_FILENAME_CHARS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
SHA256_HEX_RE = re.compile(r"^[0-9a-fA-F]{64}$")
MAX_FILENAME_LENGTH = 180


class UnsafeFilenameError(ValueError):
    """Raised when a client supplies an unsafe filename or traversal attempt."""


def is_valid_sha256(value: str) -> bool:
    """Return True if value is a 64-character hexadecimal SHA-256 digest."""
    return bool(value and SHA256_HEX_RE.match(value.strip()))


def normalize_sha256(value: str) -> str:
    """Validate and return lowercase SHA-256 hex digest."""
    cleaned = (value or "").strip().lower()
    if not SHA256_HEX_RE.match(cleaned):
        raise ValueError("Invalid SHA-256 hex digest.")
    return cleaned


def sanitize_filename(raw_name: str, strict: bool = True) -> str:
    """Sanitize a filename and reject path traversal attempts.

    When strict=True (used for API input validation), any directory separator,
    null byte, or parent-directory traversal raises UnsafeFilenameError instead
    of silently rewriting the attack string.
    """
    if not raw_name or not isinstance(raw_name, str):
        raise UnsafeFilenameError("Filename is empty.")

    if "\x00" in raw_name:
        raise UnsafeFilenameError("Filename contains null byte.")

    if any(ch in raw_name for ch in ("/", "\\")):
        if strict:
            raise UnsafeFilenameError("Filename must not contain path separators.")
        raw_name = raw_name.replace("\\", "/").split("/")[-1]

    normalized = unicodedata.normalize("NFC", raw_name).strip()

    if normalized in ("", ".", "..") or ".." in Path(normalized).parts:
        raise UnsafeFilenameError("Filename contains unsafe path traversal.")

    # Reject drive prefixes such as "C:file.txt"
    if re.match(r"^[A-Za-z]:", normalized):
        raise UnsafeFilenameError("Filename must not contain a drive prefix.")

    # Reject control characters or Windows illegal characters
    if strict and INVALID_FILENAME_CHARS_RE.search(normalized):
        raise UnsafeFilenameError("Filename contains invalid characters.")
    cleaned = INVALID_FILENAME_CHARS_RE.sub("_", normalized)

    # Strip trailing dots and spaces (forbidden on Windows)
    cleaned = cleaned.rstrip(". ")
    if not cleaned or cleaned in (".", ".."):
        raise UnsafeFilenameError("Filename resolves to an empty name.")

    # Enforce length limit while preserving file extension
    if len(cleaned) > MAX_FILENAME_LENGTH:
        p = Path(cleaned)
        suffix = p.suffix[:24]
        stem = p.stem[: MAX_FILENAME_LENGTH - len(suffix)]
        cleaned = f"{stem}{suffix}".rstrip(". ")

    # Check Windows reserved device names
    stem_upper = Path(cleaned).stem.upper()
    if stem_upper in WINDOWS_RESERVED_NAMES:
        cleaned = f"_{cleaned}"

    return cleaned


def ensure_within_directory(base_dir: Path, candidate: Path) -> Path:
    """Resolve candidate path and verify it stays strictly inside base_dir."""
    base_resolved = base_dir.resolve()
    cand_resolved = candidate.resolve()
    try:
        cand_resolved.relative_to(base_resolved)
    except ValueError as exc:
        raise UnsafeFilenameError(
            f"Resolved path escapes destination directory: {cand_resolved}"
        ) from exc
    if cand_resolved == base_resolved:
        raise UnsafeFilenameError("Resolved path must point to a file inside destination.")
    return cand_resolved


def hash_secret(value: str) -> str:
    """Return SHA-256 hex hash of a token or secret (never store raw tokens)."""
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def constant_time_equals(a: str, b: str) -> bool:
    """Timing-safe string comparison."""
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def generate_token(num_bytes: int = 32) -> str:
    """Generate a cryptographically strong URL-safe random token."""
    return secrets.token_urlsafe(num_bytes)


class SlidingWindowRateLimiter:
    """Thread-safe in-memory rate limiter keyed by client IP or device ID."""

    def __init__(self, max_requests: int, window_seconds: float) -> None:
        self._max_requests = max_requests
        self._window = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        cutoff = now - self._window
        with self._lock:
            dq = self._hits[key]
            while dq and dq[0] <= cutoff:
                dq.popleft()
            if len(dq) >= self._max_requests:
                return False
            dq.append(now)
            return True

    def reset(self, key: str) -> None:
        with self._lock:
            self._hits.pop(key, None)


def get_local_ipv4_addresses() -> list[str]:
    """Return non-loopback local IPv4 addresses sorted with primary route first."""
    addresses: list[str] = []
    # Preferred outbound interface IP (does not send traffic)
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(0.5)
            s.connect(("10.255.255.255", 1))
            primary = s.getsockname()[0]
            if primary and not primary.startswith("127."):
                addresses.append(primary)
    except OSError:
        pass

    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            ip = info[4][0]
            if ip and not ip.startswith("127.") and ip not in addresses:
                addresses.append(ip)
    except OSError:
        pass

    return addresses


def compute_cert_fingerprint_hex(cert_path: Path) -> str:
    """Return lowercase SHA-256 fingerprint of the DER-encoded leaf certificate."""
    cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
    return cert.fingerprint(hashes.SHA256()).hex()


def ensure_tls_certificate(
    cert_dir: Path,
    extra_ips: Optional[Iterable[str]] = None,
    common_name: str = "SafeDE-PC",
) -> tuple[Path, Path, str]:
    """Ensure a valid self-signed TLS certificate exists with current LAN IP SANs.

    Returns (cert_path, key_path, sha256_fingerprint_hex).
    """
    cert_dir.mkdir(parents=True, exist_ok=True)
    cert_path = cert_dir / "safede_cert.pem"
    key_path = cert_dir / "safede_key.pem"

    target_ips = {"127.0.0.1"}
    for ip in get_local_ipv4_addresses():
        target_ips.add(ip)
    if extra_ips:
        for ip in extra_ips:
            if ip:
                target_ips.add(ip)

    if cert_path.exists() and key_path.exists():
        try:
            existing = x509.load_pem_x509_certificate(cert_path.read_bytes())
            now = dt.datetime.now(dt.timezone.utc)
            not_after = existing.not_valid_after_utc
            # Reuse if valid for at least 14 more days and contains current SANs
            if not_after - now > dt.timedelta(days=14):
                san = existing.extensions.get_extension_for_class(
                    x509.SubjectAlternativeName
                ).value
                existing_ips = {str(ip) for ip in san.get_values_for_type(x509.IPAddress)}
                if target_ips.issubset(existing_ips):
                    return cert_path, key_path, compute_cert_fingerprint_hex(cert_path)
        except Exception:
            pass

    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    subject = issuer = x509.Name(
        [
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "SafeDE"),
            x509.NameAttribute(NameOID.COMMON_NAME, common_name),
        ]
    )

    san_entries: list[x509.GeneralName] = [x509.DNSName("localhost")]
    for ip_str in sorted(target_ips):
        try:
            san_entries.append(x509.IPAddress(ipaddress.ip_address(ip_str)))
        except ValueError:
            continue

    now = dt.datetime.now(dt.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(private_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(minutes=5))
        .not_valid_after(now + dt.timedelta(days=365))
        .add_extension(x509.SubjectAlternativeName(san_entries), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .sign(private_key, hashes.SHA256())
    )

    key_bytes = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    cert_bytes = cert.public_bytes(serialization.Encoding.PEM)

    # Write atomically and restrict permissions where supported
    key_tmp = key_path.with_suffix(".tmp")
    cert_tmp = cert_path.with_suffix(".tmp")
    key_tmp.write_bytes(key_bytes)
    cert_tmp.write_bytes(cert_bytes)
    try:
        os.chmod(key_tmp, 0o600)
    except OSError:
        pass
    os.replace(key_tmp, key_path)
    os.replace(cert_tmp, cert_path)

    return cert_path, key_path, cert.fingerprint(hashes.SHA256()).hex()
