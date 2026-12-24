"""Abstract base contract for SafeDE transport modules."""

from __future__ import annotations

from abc import ABC, abstractmethod


class TransportBase(ABC):
    """Common interface implemented by Wi-Fi, USB, and Bluetooth transports."""

    name: str
    implemented: bool = False

    @abstractmethod
    def status_summary(self) -> str:
        """Return a user-friendly status description."""
