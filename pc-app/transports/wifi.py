"""Wi-Fi transport manager (primary implemented transport for SafeDE)."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Optional

import qrcode
from PIL import Image

from backend.database import DatabaseService
from backend.pairing import PairingService
from backend.receiver import ReceiverService
from backend.security import ensure_tls_certificate, get_local_ipv4_addresses
from backend.server import create_app
from backend.server_runner import ServerRunner
from backend.settings import SettingsService
from .base import TransportBase


class WifiTransport(TransportBase):
    """Manages local TLS receiver, LAN IP detection, and pairing QR generation."""

    name = "Wi-Fi"
    implemented = True

    def __init__(
        self,
        settings: SettingsService,
        db: DatabaseService,
        pairing: PairingService,
        receiver: ReceiverService,
    ) -> None:
        self._settings = settings
        self._db = db
        self._pairing = pairing
        self._receiver = receiver
        self._runner: Optional[ServerRunner] = None
        self.cert_path: Optional[Path] = None
        self.key_path: Optional[Path] = None
        self.cert_fingerprint: str = ""

    def get_primary_ip(self) -> str:
        ips = get_local_ipv4_addresses()
        return ips[0] if ips else "127.0.0.1"

    def get_all_ips(self) -> list[str]:
        return get_local_ipv4_addresses() or ["127.0.0.1"]

    @property
    def port(self) -> int:
        return int(self._settings.settings.server_port)

    @property
    def is_running(self) -> bool:
        return bool(self._runner and self._runner.is_running)

    @property
    def last_error(self) -> Optional[str]:
        return self._runner.last_error if self._runner else None

    def start(self) -> tuple[bool, str]:
        if self.is_running:
            return True, f"Wi-Fi receiver active on {self.get_primary_ip()}:{self.port}"
        try:
            cert_path, key_path, fingerprint = ensure_tls_certificate(
                cert_dir=self._settings.certs_dir,
                extra_ips=self.get_all_ips(),
                common_name=self._settings.settings.pc_name,
            )
            self.cert_path = cert_path
            self.key_path = key_path
            self.cert_fingerprint = fingerprint
            app = create_app(
                settings=self._settings,
                pairing=self._pairing,
                receiver=self._receiver,
                cert_fingerprint=fingerprint,
            )
            self._runner = ServerRunner(
                app=app,
                host="0.0.0.0",
                port=self.port,
                cert_path=cert_path,
                key_path=key_path,
            )
            self._runner.start()
            return True, f"Listening over TLS on {self.get_primary_ip()}:{self.port}"
        except Exception as exc:
            return False, f"Failed to start Wi-Fi receiver: {exc}"

    def stop(self) -> None:
        if self._runner:
            self._runner.stop()
            self._runner = None

    def generate_qr_png_bytes(self, selected_ip: Optional[str] = None) -> bytes:
        """Return PNG bytes for the pairing QR code containing IP, port, cert FP & secret."""
        host = selected_ip or self.get_primary_ip()
        payload = self._pairing.build_qr_payload(
            host=host,
            port=self.port,
            cert_fingerprint=self.cert_fingerprint,
            pc_name=self._settings.settings.pc_name,
        )
        qr = qrcode.QRCode(
            version=None,
            error_correction=qrcode.constants.ERROR_CORRECT_M,
            box_size=8,
            border=2,
        )
        qr.add_data(payload)
        qr.make(fit=True)
        img: Image.Image = qr.make_image(fill_color="#0F172A", back_color="#FFFFFF").convert("RGB")
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()

    def status_summary(self) -> str:
        if self.is_running:
            return f"Active (TLS) at https://{self.get_primary_ip()}:{self.port}"
        if self.last_error:
            return f"Error: {self.last_error}"
        return "Stopped"
