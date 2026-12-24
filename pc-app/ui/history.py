"""Screen 7: Transfer History (searchable, sortable, filterable audit table)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from backend.database import DatabaseService
from .widgets import format_bytes, make_page_header


class HistoryScreen(QWidget):
    """Searchable and sortable log of every transfer, hash, and deletion status."""

    def __init__(self, db: DatabaseService, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._db = db
        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(14)

        top = QHBoxLayout()
        top.addWidget(
            make_page_header(
                "Transfer History",
                "Complete verification log with SHA-256 hashes, connection method, and phone deletion status.",
            )
        )
        top.addStretch(1)
        btn_refresh = QPushButton("Refresh")
        btn_refresh.setObjectName("secondaryButton")
        btn_refresh.clicked.connect(self.refresh)
        top.addWidget(btn_refresh, alignment=Qt.AlignmentFlag.AlignTop)
        root.addLayout(top)

        # Filters
        bar = QHBoxLayout()
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search filename, device, or SHA-256 hash...")
        self.search_input.textChanged.connect(self.refresh)

        self.cat_combo = QComboBox()
        self.cat_combo.addItems(["All", "Photos", "Videos", "Documents", "WhatsApp", "Audio", "Downloads", "Other"])
        self.cat_combo.currentTextChanged.connect(self.refresh)

        self.status_combo = QComboBox()
        self.status_combo.addItems(["All", "Completed", "Receiving", "Verifying", "Interrupted", "Failed", "Cancelled"])
        self.status_combo.currentTextChanged.connect(self.refresh)

        bar.addWidget(self.search_input, 1)
        bar.addWidget(QLabel("Type:"))
        bar.addWidget(self.cat_combo)
        bar.addWidget(QLabel("Status:"))
        bar.addWidget(self.status_combo)
        root.addLayout(bar)

        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels(
            ["File Name", "Date", "Size", "Source Device", "Method", "Destination", "Status", "SHA-256 Hash"]
        )
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(7, QHeaderView.ResizeMode.ResizeToContents)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSortingEnabled(True)
        root.addWidget(self.table, 1)

        self.lbl_count = QLabel("0 records")
        self.lbl_count.setObjectName("muted")
        root.addWidget(self.lbl_count)

    def refresh(self) -> None:
        rows = self._db.list_transfers(
            search=self.search_input.text(),
            status=self.status_combo.currentText(),
            category=self.cat_combo.currentText(),
            limit=500,
        )
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(rows))
        for idx, r in enumerate(rows):
            digest = r.get("actual_sha256") or r.get("expected_sha256") or ""
            short_hash = f"{digest[:16]}…" if len(digest) > 16 else digest
            hash_item = QTableWidgetItem(short_hash)
            hash_item.setToolTip(digest)
            status_str = (
                f"{r['status']} (Verified)" if r["verified"] else r["status"]
            )
            self.table.setItem(idx, 0, QTableWidgetItem(r["original_filename"]))
            self.table.setItem(idx, 1, QTableWidgetItem(r["created_at"].replace("T", " ").replace("+00:00", "")))
            self.table.setItem(idx, 2, QTableWidgetItem(format_bytes(r["file_size"])))
            self.table.setItem(idx, 3, QTableWidgetItem(r["source_device_name"]))
            self.table.setItem(idx, 4, QTableWidgetItem(r["connection_method"]))
            self.table.setItem(idx, 5, QTableWidgetItem(r.get("destination_path") or r["destination_label"]))
            self.table.setItem(idx, 6, QTableWidgetItem(status_str))
            self.table.setItem(idx, 7, hash_item)
        self.table.setSortingEnabled(True)
        self.lbl_count.setText(f"{len(rows)} record(s)")
