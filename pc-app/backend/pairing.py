"""Secure device pairing and authentication service for SafeDE PC.

Generates short-lived QR secrets (with IP, port, TLS cert fingerprint, expiry)
and 6-digit manual pairing PINs. Never logs raw pairing secrets or auth tokens.
"""

from __future__ import annotations

import json
import secrets
import threading
import time
import uuid
from dataclasses import dataclass
from typing import Optional

from .database import DatabaseService
from .models import TrustedDeviceRecord
from .security import (
    SlidingWindowRateLimiter,
    constant_time_equals,
    generate_token,
    hash_secret,
)

DEFAULT_PAIRING_TTL_SECONDS = 300  # 5 minutes


@dataclass
class PairingSession:
    qr_secret: str
    manual_pin: str
    expires_at: float

    def is_expired(self) -> bool:
        return time.time() >= self.expires_at

    def remaining_seconds(self) -> int:
        return max(0, int(self.expires_at - time.time()))


class PairingError(Exception):
    """Raised when pairing fails due to invalid/expired secret or rate limiting."""

    def __init__(self, message: str, status_code: int = 401) -> None:
        super().__init__(message)
        self.status_code = status_code


class PairingService:
    """Manages short-lived pairing sessions and persistent trusted devices."""

    def __init__(
        self,
        db: DatabaseService,
        ttl_seconds: int = DEFAULT_PAIRING_TTL_SECONDS,
    ) -> None:
        self._db = db
        self._ttl = ttl_seconds
        self._lock = threading.Lock()
        self._session: Optional[PairingSession] = None
        self._rate_limiter = SlidingWindowRateLimiter(max_requests=5, window_seconds=60.0)

    def rotate_session(self) -> PairingSession:
        """Create a fresh short-lived QR secret and 6-digit manual pairing PIN."""
        session = PairingSession(
            qr_secret=generate_token(24),
            manual_pin=f"{secrets.randbelow(1_000_000):06d}",
            expires_at=time.time() + self._ttl,
        )
        with self._lock:
            self._session = session
        return session

    def get_active_session(self) -> PairingSession:
        """Return the current valid session, rotating automatically if expired."""
        with self._lock:
            if self._session is None or self._session.is_expired():
                self._session = PairingSession(
                    qr_secret=generate_token(24),
                    manual_pin=f"{secrets.randbelow(1_000_000):06d}",
                    expires_at=time.time() + self._ttl,
                )
            return self._session

    def build_qr_payload(
        self,
        host: str,
        port: int,
        cert_fingerprint: str,
        pc_name: str,
    ) -> str:
        """Build the JSON string encoded inside the pairing QR code."""
        session = self.get_active_session()
        payload = {
            "v": 1,
            "app": "SafeDE",
            "host": host,
            "port": port,
            "fp": cert_fingerprint.lower(),
            "secret": session.qr_secret,
            "exp": int(session.expires_at),
            "name": pc_name,
        }
        return json.dumps(payload, separators=(",", ":"))

    def pair_device(
        self,
        provided_secret: str,
        device_name: str,
        android_version: str,
        client_ip: str,
    ) -> tuple[TrustedDeviceRecord, str]:
        """Validate pairing secret or manual PIN and issue a device auth token.

        Returns (TrustedDeviceRecord, raw_auth_token).
        Only the SHA-256 hash of raw_auth_token is persisted in SQLite.
        """
        if not self._rate_limiter.allow(client_ip):
            raise PairingError(
                "Too many pairing attempts. Please wait a minute and try again.",
                status_code=429,
            )

        cleaned = (provided_secret or "").strip()
        with self._lock:
            session = self._session
            if session is None or session.is_expired():
                raise PairingError(
                    "Pairing code expired. Generate a new QR code or PIN on SafeDE PC.",
                    status_code=401,
                )

            qr_match = constant_time_equals(cleaned, session.qr_secret)
            pin_match = constant_time_equals(cleaned.replace(" ", "").replace("-", ""), session.manual_pin)
            if not (qr_match or pin_match):
                raise PairingError("Invalid pairing code.", status_code=401)

            # Rotate session after successful pairing so the secret is single-use
            self._session = None

        safe_name = (device_name or "Android Device").strip()[:120] or "Android Device"
        safe_ver = (android_version or "Unknown").strip()[:40] or "Unknown"

        device_id = str(uuid.uuid4())
        raw_token = generate_token(32)
        token_hash = hash_secret(raw_token)
        record = self._db.add_trusted_device(
            device_id=device_id,
            device_name=safe_name,
            android_version=safe_ver,
            token_hash=token_hash,
        )
        self._rate_limiter.reset(client_ip)
        return record, raw_token

    def authenticate_token(self, raw_token: str) -> Optional[dict]:
        """Authenticate a bearer token against stored SHA-256 token hashes."""
        if not raw_token or len(raw_token) < 16:
            return None
        token_hash = hash_secret(raw_token.strip())
        device = self._db.get_device_by_token_hash(token_hash)
        if not device:
            return None
        self._db.touch_device(device["device_id"])
        return device

    def list_devices(self) -> list[TrustedDeviceRecord]:
        return self._db.list_trusted_devices()

    def revoke_device(self, device_id: str) -> bool:
        return self._db.remove_trusted_device(device_id)
