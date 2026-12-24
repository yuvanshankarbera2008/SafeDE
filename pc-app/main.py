"""Entrypoint for SafeDE PC (Windows desktop application).

Starts the persistent settings store, SQLite database, secure pairing service,
chunked SHA-256 receiver, background FastAPI/Uvicorn TLS server, and PySide6 UI.
"""

from __future__ import annotations

import sys
from pathlib import Path

# Ensure local modules resolve cleanly both from source and PyInstaller bundles
APP_DIR = Path(__file__).resolve().parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from PySide6.QtWidgets import QApplication

from backend.database import DatabaseService
from backend.pairing import PairingService
from backend.receiver import ReceiverService
from backend.settings import SettingsService
from backend.usb_devices import UsbDeviceService
from transports.bluetooth import BluetoothTransport
from transports.usb import UsbTransport
from transports.wifi import WifiTransport
from ui.main_window import MainWindow, ServerEventBridge


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("SafeDE")
    app.setOrganizationName("SafeDE")

    settings = SettingsService()
    db = DatabaseService(settings.db_path)
    pairing = PairingService(db)
    usb_devices = UsbDeviceService()
    bridge = ServerEventBridge()

    receiver = ReceiverService(
        settings=settings,
        db=db,
        usb_devices=usb_devices,
        on_event=lambda evt, payload: bridge.transfer_event.emit(evt, payload),
    )

    wifi = WifiTransport(settings=settings, db=db, pairing=pairing, receiver=receiver)
    usb_transport = UsbTransport(usb_devices=usb_devices, db=db)
    bluetooth = BluetoothTransport()

    window = MainWindow(
        settings=settings,
        db=db,
        pairing=pairing,
        wifi=wifi,
        usb_devices=usb_devices,
        usb_transport=usb_transport,
        bluetooth=bluetooth,
        bridge=bridge,
    )
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
