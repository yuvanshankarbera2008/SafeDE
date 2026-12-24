"""Screen 5: Transfer Progress (live per-file status, speed, ETA, open destination)."""

from __future__ import annotations

import os
import time
from pathlib import Path

from PySide6.QtWidgets import (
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
from .widgets import CardFrame, format_bytes, make_page_header


class TransferProgressScreen(QWidget):
    """Shows live incoming/recent transfer progress, speeds, ETAs, and verification status."""

    def __init__(
        self,
        settings: SettingsService,
        db: DatabaseService,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._settings = settings
        self._db = db
        self._speed_tracker: dict[str, tuple[float, int, float]] = {}  # id -> (ts, bytes, bps)
        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(14)

        top = QHBoxLayout()
        top.addWidget(
            make_page_header(
                "Transfer Progress",
                "Track every file through Receiving → Verifying → Completed. Incomplete files are never marked verified.",
            )
        )
        top.addStretch(1)
        btn_open = QPushButton("Open Destination")
        btn_open.setObjectName("secondaryButton")
        btn_open.clicked.connect(self._open_destination)
        btn_refresh = QPushButton("Refresh")
        btn_refresh.setObjectName("secondaryButton")
        btn_refresh.clicked.connect(self.refresh)
        top.addWidget(btn_open)
        top.addWidget(btn_refresh)
        root.addLayout(top)

        summary_card = CardFrame(accent=True)
        s_layout = QVBoxLayout(summary_card)
        s_layout.setContentsMargins(18, 14, 18, 14)
        s_layout.setSpacing(6)
        self.lbl_summary = QLabel("No active transfers right now.")
        self.lbl_summary.setObjectName("sectionTitle")
        self.overall_bar = QProgressBar()
        self.overall_bar.setRange(0, 100)
        self.overall_bar.setValue(0)
        self.lbl_note = QLabel(
            "Note: Transfers are initiated and controlled safely from SafeDE Mobile so original files remain untouched on your phone."
        )
        self.lbl_note.setObjectName("muted")
        self.lbl_note.setWordWrap(True)
        s_layout.addWidget(self.lbl_summary)
        s_layout.addWidget(self.overall_bar)
        s_layout.addWidget(self.lbl_note)
        root.addWidget(summary_card)

        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels(
            ["File Name", "Size", "Destination", "Transferred", "Progress", "Speed / ETA", "Status", "Verified"]
        )
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col in (1, 2, 3, 4, 5, 6, 7):
            self.table.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        root.addWidget(self.table, 1)

    def _open_destination(self) -> None:
        dest = self._settings.get_default_destination()
        ok, msg = self._settings.check_destination_available(dest)
        if not ok or dest is None:
            QMessageBox.warning(self, "Destination Unavailable", msg)
            return
        if os.name == "nt":
            os.startfile(str(dest))  # type: ignore[attr-defined]

    def _estimate_speed_eta(self, tid: str, received: int, total: int, status: str) -> str:
        if status != "Receiving":
            return "—"
        now = time.monotonic()
        prev = self._speed_tracker.get(tid)
        bps = 0.0
        if prev:
            dt = now - prev[0]
            if dt >= 0.4:
                bps = max(0.0, (received - prev[1]) / dt)
                self._speed_tracker[tid] = (now, received, bps)
            else:
                bps = prev[2]
        else:
            self._speed_tracker[tid] = (now, received, 0.0)
        if bps <= 1.0:
            return "Calculating..."
        remaining = max(0, total - received)
        eta_s = int(remaining / bps)
        return f"{format_bytes(bps)}/s • {eta_s}s left"

    def refresh(self) -> None:
        rows = self._db.list_transfers(limit=100)
        active = [r for r in rows if r["status"] in ("Waiting", "Receiving", "Verifying")]
        if active:
            tot_bytes = sum(int(r["file_size"]) for r in active)
            got_bytes = sum(int(r["bytes_received"]) for r in active)
            pct = int(min(100, (got_bytes / max(1, tot_bytes)) * 100))
            self.overall_bar.setValue(pct)
            self.lbl_summary.setText(
                f"{len(active)} active transfer(s) — {format_bytes(got_bytes)} / {format_bytes(tot_bytes)} ({pct}%)"
            )
        else:
            self.overall_bar.setValue(0)
            self.lbl_summary.setText("Idle — no active transfers in progress.")

        self.table.setRowCount(len(rows))
        for idx, r in enumerate(rows):
            size = int(r["file_size"])
            got = int(r["bytes_received"])
            pct = int(min(100, (got / max(1, size)) * 100)) if size > 0 else (100 if r["verified"] else 0)
            verified_txt = "Yes (SHA-256)" if r["verified"] else "No"
            speed_eta = self._estimate_speed_eta(r["transfer_id"], got, size, r["status"])
            self.table.setItem(idx, 0, QTableWidgetItem(r["original_filename"]))
            self.table.setItem(idx, 1, QTableWidgetItem(format_bytes(size)))
            self.table.setItem(idx, 2, QTableWidgetItem(r["destination_label"]))
            self.table.setItem(idx, 3, QTableWidgetItem(format_bytes(got)))
            self.table.setItem(idx, 4, QTableWidgetItem(f"{pct}%"))
            self.table.setItem(idx, 5, QTableWidgetItem(speed_eta))
            self.table.setItem(idx, 6, QTableWidgetItem(r["status"]))
            self.table.setItem(idx, 7, QTableWidgetItem(verified_txt))
