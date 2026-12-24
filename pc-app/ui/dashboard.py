"""Screen 1: SafeDE PC Dashboard."""

from __future__ import annotations

import os
from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from backend.database import DatabaseService
from backend.settings import SettingsService
from backend.usb_devices import get_storage_usage
from transports.wifi import WifiTransport
from .widgets import (
    CardFrame,
    SafeDELogoWidget,
    StatCard,
    StatusBadge,
    format_bytes,
    make_page_header,
)


class DashboardScreen(QWidget):
    """Primary overview screen showing status, stats, quick actions, and recent transfers."""

    def __init__(
        self,
        settings: SettingsService,
        db: DatabaseService,
        wifi: WifiTransport,
        navigate_to: Callable[[str], None],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._settings = settings
        self._db = db
        self._wifi = wifi
        self._navigate_to = navigate_to
        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(18)

        # Header
        header_row = QHBoxLayout()
        header_row.addWidget(
            make_page_header(
                "Welcome to SafeDE",
                "Transfer. Receive. Delete Safely. — Copy first, verify second, confirm third, delete last.",
            )
        )
        header_row.addStretch(1)
        self.conn_badge = StatusBadge("Active" if self._wifi.is_running else "Disconnected")
        header_row.addWidget(self.conn_badge, alignment=Qt.AlignmentFlag.AlignTop)
        root.addLayout(header_row)

        # Connection hero card / empty state
        self.hero_card = CardFrame(accent=True)
        hero_layout = QHBoxLayout(self.hero_card)
        hero_layout.setContentsMargins(20, 18, 20, 18)
        hero_layout.setSpacing(16)
        hero_layout.addWidget(SafeDELogoWidget(48))
        hero_text = QVBoxLayout()
        self.lbl_conn_title = QLabel("No phone connected yet")
        self.lbl_conn_title.setObjectName("sectionTitle")
        self.lbl_conn_desc = QLabel(
            "Open Connection Center to scan the pairing QR code from SafeDE Mobile on the same Wi-Fi network."
        )
        self.lbl_conn_desc.setObjectName("muted")
        self.lbl_conn_desc.setWordWrap(True)
        hero_text.addWidget(self.lbl_conn_title)
        hero_text.addWidget(self.lbl_conn_desc)
        hero_layout.addLayout(hero_text, 1)

        btn_connect = QPushButton("Connect Phone")
        btn_connect.setObjectName("primaryButton")
        btn_connect.clicked.connect(lambda: self._navigate_to("connections"))
        hero_layout.addWidget(btn_connect)
        root.addWidget(self.hero_card)

        # Warning banner when default folder isn't chosen or disconnected
        self.dest_warning = CardFrame()
        warn_layout = QHBoxLayout(self.dest_warning)
        warn_layout.setContentsMargins(16, 12, 16, 12)
        self.lbl_dest_warning = QLabel("")
        self.lbl_dest_warning.setWordWrap(True)
        self.lbl_dest_warning.setStyleSheet("color: #F59E0B; font-weight: 600;")
        btn_fix_dest = QPushButton("Choose Folder")
        btn_fix_dest.setObjectName("secondaryButton")
        btn_fix_dest.clicked.connect(lambda: self._navigate_to("settings"))
        warn_layout.addWidget(self.lbl_dest_warning, 1)
        warn_layout.addWidget(btn_fix_dest)
        self.dest_warning.hide()
        root.addWidget(self.dest_warning)

        # KPI stat cards
        grid = QGridLayout()
        grid.setSpacing(14)
        self.card_files = StatCard("Files Received", "0", "SHA-256 verified")
        self.card_stored = StatCard("Storage Used by SafeDE", "0 B", "Unique verified files")
        self.card_available = StatCard("Destination Free Space", "—", "Choose storage folder")
        self.card_freed = StatCard("Phone Storage Freed", "0 B", "Confirmed deletions only")
        grid.addWidget(self.card_files, 0, 0)
        grid.addWidget(self.card_stored, 0, 1)
        grid.addWidget(self.card_available, 0, 2)
        grid.addWidget(self.card_freed, 0, 3)
        root.addLayout(grid)

        # Quick actions
        actions_row = QHBoxLayout()
        actions_row.setSpacing(10)
        for text, target in (
            ("Receive Files", "progress"),
            ("USB Transfer", "usb"),
            ("Transfer History", "history"),
            ("Settings", "settings"),
        ):
            btn = QPushButton(text)
            btn.setObjectName("secondaryButton")
            btn.clicked.connect(lambda _checked=False, t=target: self._navigate_to(t))
            actions_row.addWidget(btn)

        btn_open_folder = QPushButton("Open SafeDE Folder")
        btn_open_folder.setObjectName("secondaryButton")
        btn_open_folder.clicked.connect(self._open_safede_folder)
        actions_row.addWidget(btn_open_folder)
        actions_row.addStretch(1)
        root.addLayout(actions_row)

        # Current transfer progress bar card
        prog_card = CardFrame()
        prog_layout = QVBoxLayout(prog_card)
        prog_layout.setContentsMargins(18, 14, 18, 14)
        prog_layout.setSpacing(8)
        prog_top = QHBoxLayout()
        lbl_prog = QLabel("Current Transfer Activity")
        lbl_prog.setObjectName("sectionTitle")
        self.lbl_active_transfer = QLabel("Idle — waiting for files")
        self.lbl_active_transfer.setObjectName("muted")
        prog_top.addWidget(lbl_prog)
        prog_top.addStretch(1)
        prog_top.addWidget(self.lbl_active_transfer)
        prog_layout.addLayout(prog_top)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        prog_layout.addWidget(self.progress_bar)
        root.addWidget(prog_card)

        # Recent transfers table
        recent_header = QHBoxLayout()
        lbl_recent = QLabel("Recent Transfers")
        lbl_recent.setObjectName("sectionTitle")
        recent_header.addWidget(lbl_recent)
        recent_header.addStretch(1)
        btn_view_all = QPushButton("View All History")
        btn_view_all.setObjectName("secondaryButton")
        btn_view_all.clicked.connect(lambda: self._navigate_to("history"))
        recent_header.addWidget(btn_view_all)
        root.addLayout(recent_header)

        self.recent_table = QTableWidget(0, 5)
        self.recent_table.setHorizontalHeaderLabels(
            ["File Name", "Size", "Source Device", "Status", "Phone Original"]
        )
        self.recent_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.recent_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.recent_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.recent_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.recent_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self.recent_table.verticalHeader().setVisible(False)
        self.recent_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.recent_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        root.addWidget(self.recent_table, 1)

    def _open_safede_folder(self) -> None:
        dest = self._settings.get_default_destination()
        ok, msg = self._settings.check_destination_available(dest)
        if not ok or dest is None:
            QMessageBox.warning(self, "SafeDE Folder Unavailable", msg)
            return
        if os.name == "nt":
            os.startfile(str(dest))  # type: ignore[attr-defined]

    def refresh(self) -> None:
        # Connection status & trusted devices
        devices = self._db.list_trusted_devices()
        if self._wifi.is_running:
            self.conn_badge.set_status("Active")
            if devices:
                latest = devices[0]
                self.lbl_conn_title.setText(f"Paired Phone: {latest.device_name}")
                self.lbl_conn_desc.setText(
                    f"Wi-Fi (TLS Encrypted) • Ready at https://{self._wifi.get_primary_ip()}:{self._wifi.port} • "
                    f"{len(devices)} trusted device(s)"
                )
            else:
                self.lbl_conn_title.setText("Ready to pair your Android phone")
                self.lbl_conn_desc.setText(
                    f"Wi-Fi TLS receiver running at https://{self._wifi.get_primary_ip()}:{self._wifi.port}. "
                    "Scan the QR code in Connection Center."
                )
        else:
            self.conn_badge.set_status("Disconnected")
            self.lbl_conn_title.setText("Receiver is stopped")
            self.lbl_conn_desc.setText(
                self._wifi.last_error
                or "Go to Connection Center to start the encrypted Wi-Fi receiver."
            )

        # Destination availability check
        dest = self._settings.get_default_destination()
        ok, msg = self._settings.check_destination_available(dest)
        if not ok or dest is None:
            self.dest_warning.show()
            self.lbl_dest_warning.setText(f"⚠ {msg}")
            self.card_available.set_value("Unavailable", "Select folder in Settings")
        else:
            self.dest_warning.hide()
            free_b, total_b = get_storage_usage(dest)
            hint = f"of {format_bytes(total_b)} • {dest.name}"
            self.card_available.set_value(format_bytes(free_b), hint)

        # DB KPI stats
        stats = self._db.get_dashboard_stats()
        self.card_files.set_value(
            str(stats["total_verified_files"]),
            f"{stats['failed_or_interrupted']} failed/interrupted",
        )
        self.card_stored.set_value(format_bytes(stats["total_bytes_stored"]), "Unique verified copies")
        self.card_freed.set_value(format_bytes(stats["total_bytes_freed"]), "Confirmed deleted from phone")

        # Active transfer progress
        rows = self._db.list_transfers(limit=25)
        active = next(
            (r for r in rows if r["status"] in ("Receiving", "Verifying", "Waiting")),
            None,
        )
        if active:
            total = max(1, int(active["file_size"]))
            pct = int(min(100, (int(active["bytes_received"]) / total) * 100))
            self.progress_bar.setValue(pct)
            self.lbl_active_transfer.setText(
                f"{active['original_filename']} — {active['status']} ({pct}%)"
            )
        else:
            self.progress_bar.setValue(0)
            self.lbl_active_transfer.setText("Idle — waiting for files")

        # Recent table (top 8)
        recent = rows[:8]
        self.recent_table.setRowCount(len(recent))
        for idx, r in enumerate(recent):
            self.recent_table.setItem(idx, 0, QTableWidgetItem(r["original_filename"]))
            self.recent_table.setItem(idx, 1, QTableWidgetItem(format_bytes(r["file_size"])))
            self.recent_table.setItem(idx, 2, QTableWidgetItem(r["source_device_name"]))
            self.recent_table.setItem(idx, 3, QTableWidgetItem(r["status"]))
            self.recent_table.setItem(idx, 4, QTableWidgetItem(r["deletion_status"]))
