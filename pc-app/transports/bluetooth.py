"""Bluetooth transport placeholder (intentionally disabled until verified on hardware).

Windows Python environments require native WinRT/OBEX Bluetooth bindings and
paired hardware to reliably run authenticated OBEX file transfers. Rather than
claiming Bluetooth transfer works without testing, SafeDE clearly marks it
disabled and documents the limitation.
"""

from __future__ import annotations

from .base import TransportBase


class BluetoothTransport(TransportBase):
    """Disabled Bluetooth transport with honest platform limitation notes."""

    name = "Bluetooth"
    implemented = False

    def status_summary(self) -> str:
        return "Disabled (Planned — use Wi-Fi for fast, encrypted, SHA-256 verified transfers)"

    def limitation_notes(self) -> list[str]:
        return [
            "Bluetooth OBEX transfer is much slower than Wi-Fi (typically under 2 MB/s) and unsuitable for large videos.",
            "Windows Python lacks a built-in cross-version authenticated OBEX server API without extra native WinRT packages.",
            "Per SafeDE safety rules, unverified transports remain disabled until tested end-to-end on real Bluetooth hardware.",
            "Recommended alternative: use Wi-Fi (same local network, TLS-encrypted, SHA-256 verified).",
        ]
