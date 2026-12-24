"""Main application window for SafeDE PC with sidebar navigation and live event bridge."""

from __future__ import annotations

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from backend.database import DatabaseService
from backend.pairing import PairingService
from backend.settings import SettingsService
from backend.usb_devices import UsbDeviceService
from transports.bluetooth import BluetoothTransport
from transports.usb import UsbTransport
from transports.wifi import WifiTransport
from .connections import ConnectionsScreen
from .dashboard import DashboardScreen
from .file_explorer import FileExplorerScreen
from .history import HistoryScreen
from .settings import SettingsScreen
from .theme import get_stylesheet
from .transfer_progress import TransferProgressScreen
from .usb_transfer import UsbTransferScreen
from .widgets import SafeDELogoWidget


class ServerEventBridge(QObject):
    """Safely marshals background FastAPI thread events onto the Qt GUI thread."""

    transfer_event = Signal(str, dict)


class MainWindow(QMainWindow):
    """Primary SafeDE PC desktop shell."""

    NAV_ITEMS = [
        ("dashboard", "Dashboard"),
        ("connections", "Connection Center"),
        ("usb", "USB Transfer"),
        ("progress", "Transfer Progress"),
        ("explorer", "File Explorer"),
        ("history", "Transfer History"),
        ("settings", "Storage Settings"),
    ]

    def __init__(
        self,
        settings: SettingsService,
        db: DatabaseService,
        pairing: PairingService,
        wifi: WifiTransport,
        usb_devices: UsbDeviceService,
        usb_transport: UsbTransport,
        bluetooth: BluetoothTransport,
        bridge: ServerEventBridge,
    ) -> None:
        super().__init__()
        self._settings = settings
        self._db = db
        self._pairing = pairing
        self._wifi = wifi
        self._usb = usb_devices
        self._usb_transport = usb_transport
        self._bt = bluetooth
        self._bridge = bridge

        self.setWindowTitle("SafeDE — Transfer. Receive. Delete Safely.")
        self.resize(1220, 780)
        self.setMinimumSize(940, 620)

        self._nav_buttons: dict[str, QPushButton] = {}
        self._screens: dict[str, QWidget] = {}
        self._build_ui()
        self.apply_theme(self._settings.settings.theme)

        self._bridge.transfer_event.connect(self._on_server_event)

        # Gentle periodic refresh for live status, QR countdown, and drive space
        self._timer = QTimer(self)
        self._timer.setInterval(2500)
        self._timer.timeout.connect(self._refresh_current_screen)
        self._timer.start()

        # Start Wi-Fi TLS receiver automatically if configured
        if self._settings.settings.auto_start_receiver:
            self._wifi.start()
        self.navigate_to("dashboard")

    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("rootWidget")
        self.setCentralWidget(root)

        outer = QHBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Sidebar
        sidebar = QWidget()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(238)
        s_layout = QVBoxLayout(sidebar)
        s_layout.setContentsMargins(16, 20, 16, 18)
        s_layout.setSpacing(6)

        brand_row = QHBoxLayout()
        brand_row.setSpacing(10)
        brand_row.addWidget(SafeDELogoWidget(38))
        brand_text = QVBoxLayout()
        brand_text.setSpacing(1)
        lbl_name = QLabel("SafeDE")
        lbl_name.setObjectName("brandTitle")
        lbl_tag = QLabel("Transfer. Receive. Delete Safely.")
        lbl_tag.setObjectName("brandTagline")
        brand_text.addWidget(lbl_name)
        brand_text.addWidget(lbl_tag)
        brand_row.addLayout(brand_text)
        s_layout.addLayout(brand_row)
        s_layout.addSpacing(20)

        for key, label in self.NAV_ITEMS:
            btn = QPushButton(label)
            btn.setObjectName("navButton")
            btn.setProperty("active", False)
            btn.clicked.connect(lambda _c=False, k=key: self.navigate_to(k))
            self._nav_buttons[key] = btn
            s_layout.addWidget(btn)

        s_layout.addStretch(1)

        self.btn_theme = QPushButton("Switch to Light Theme")
        self.btn_theme.setObjectName("secondaryButton")
        self.btn_theme.clicked.connect(self._toggle_theme)
        s_layout.addWidget(self.btn_theme)

        safety_lbl = QLabel("Copy → Verify → Confirm → Delete")
        safety_lbl.setObjectName("muted")
        safety_lbl.setStyleSheet("font-size: 11px; padding-top: 6px;")
        s_layout.addWidget(safety_lbl)

        outer.addWidget(sidebar)

        # Stacked pages
        self.stack = QStackedWidget()
        self._screens["dashboard"] = DashboardScreen(
            self._settings, self._db, self._wifi, self.navigate_to
        )
        self._screens["connections"] = ConnectionsScreen(
            self._settings, self._pairing, self._wifi, self._usb, self._bt
        )
        self._screens["usb"] = UsbTransferScreen(
            self._settings, self._usb, self._usb_transport
        )
        self._screens["progress"] = TransferProgressScreen(self._settings, self._db)
        self._screens["explorer"] = FileExplorerScreen(self._settings)
        self._screens["history"] = HistoryScreen(self._db)
        self._screens["settings"] = SettingsScreen(
            self._settings,
            on_theme_changed=self.apply_theme,
            on_settings_changed=self._refresh_all_screens,
        )

        for key, _label in self.NAV_ITEMS:
            self.stack.addWidget(self._screens[key])

        outer.addWidget(self.stack, 1)

    def navigate_to(self, key: str) -> None:
        if key not in self._screens:
            return
        self.stack.setCurrentWidget(self._screens[key])
        for k, btn in self._nav_buttons.items():
            is_active = k == key
            btn.setProperty("active", is_active)
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        self._refresh_current_screen()

    def apply_theme(self, theme: str) -> None:
        norm = "light" if theme == "light" else "dark"
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(get_stylesheet(norm))
        self._settings.update(theme=norm)
        self.btn_theme.setText(
            "Switch to Dark Theme" if norm == "light" else "Switch to Light Theme"
        )

    def _toggle_theme(self) -> None:
        next_theme = "light" if self._settings.settings.theme == "dark" else "dark"
        self.apply_theme(next_theme)
        settings_screen = self._screens.get("settings")
        if hasattr(settings_screen, "refresh"):
            settings_screen.refresh()  # type: ignore[attr-defined]

    def _on_server_event(self, _event_type: str, _payload: dict) -> None:
        self._refresh_current_screen()

    def _refresh_current_screen(self) -> None:
        current = self.stack.currentWidget()
        if hasattr(current, "refresh"):
            current.refresh()  # type: ignore[attr-defined]

    def _refresh_all_screens(self) -> None:
        for screen in self._screens.values():
            if hasattr(screen, "refresh"):
                screen.refresh()  # type: ignore[attr-defined]

    def closeEvent(self, event) -> None:
        self._timer.stop()
        self._wifi.stop()
        self._db.close()
        super().closeEvent(event)
