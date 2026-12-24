"""Screen 6: SafeDE File Explorer (browse received files; open only on user click)."""

from __future__ import annotations

import datetime as dt
import os
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from backend.organizer import STAGING_DIR_NAME
from backend.settings import SettingsService
from .widgets import format_bytes, make_page_header

CATEGORIES = [
    ("All Files", ""),
    ("Photos", "Photos"),
    ("Videos", "Videos"),
    ("Documents", "Documents"),
    ("WhatsApp Media", "WhatsApp"),
    ("Audio", "Audio"),
    ("Downloads", "Downloads"),
    ("Other", "Other"),
]


class FileExplorerScreen(QWidget):
    """Browse files organized inside SafeDE destination. Never auto-executes files."""

    def __init__(self, settings: SettingsService, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._settings = settings
        self._files: list[tuple[Path, str, int, float]] = []
        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(14)

        top = QHBoxLayout()
        top.addWidget(
            make_page_header(
                "File Explorer",
                "Browse verified files organized inside your SafeDE folder. Files are never opened automatically.",
            )
        )
        top.addStretch(1)
        btn_open_folder = QPushButton("Open Folder")
        btn_open_folder.setObjectName("secondaryButton")
        btn_open_folder.clicked.connect(self._open_root_folder)
        btn_refresh = QPushButton("Refresh")
        btn_refresh.setObjectName("secondaryButton")
        btn_refresh.clicked.connect(self.refresh)
        top.addWidget(btn_open_folder)
        top.addWidget(btn_refresh)
        root.addLayout(top)

        # Filters
        bar = QHBoxLayout()
        self.cat_combo = QComboBox()
        for label, _val in CATEGORIES:
            self.cat_combo.addItem(label)
        self.cat_combo.currentIndexChanged.connect(self._apply_filter)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search file name...")
        self.search_input.textChanged.connect(self._apply_filter)

        self.sort_combo = QComboBox()
        self.sort_combo.addItems(["Newest First", "Oldest First", "Name (A–Z)", "Largest First"])
        self.sort_combo.currentIndexChanged.connect(self._apply_filter)

        bar.addWidget(QLabel("Category:"))
        bar.addWidget(self.cat_combo)
        bar.addWidget(self.search_input, 1)
        bar.addWidget(QLabel("Sort:"))
        bar.addWidget(self.sort_combo)
        root.addLayout(bar)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["File Name", "Category", "Size", "Date Saved"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col in (1, 2, 3):
            self.table.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        root.addWidget(self.table, 1)

        bottom = QHBoxLayout()
        self.lbl_count = QLabel("0 files")
        self.lbl_count.setObjectName("muted")
        bottom.addWidget(self.lbl_count)
        bottom.addStretch(1)
        btn_open_file = QPushButton("Open Selected File")
        btn_open_file.setObjectName("primaryButton")
        btn_open_file.clicked.connect(self._open_selected_file)
        btn_show_in_folder = QPushButton("Show in Folder")
        btn_show_in_folder.setObjectName("secondaryButton")
        btn_show_in_folder.clicked.connect(self._show_selected_in_folder)
        bottom.addWidget(btn_show_in_folder)
        bottom.addWidget(btn_open_file)
        root.addLayout(bottom)

    def _open_root_folder(self) -> None:
        dest = self._settings.get_default_destination()
        ok, msg = self._settings.check_destination_available(dest)
        if not ok or dest is None:
            QMessageBox.warning(self, "Folder Unavailable", msg)
            return
        if os.name == "nt":
            os.startfile(str(dest))  # type: ignore[attr-defined]

    def _selected_path(self) -> Path | None:
        row = self.table.currentRow()
        if row < 0:
            return None
        item = self.table.item(row, 0)
        if not item:
            return None
        return Path(item.data(Qt.ItemDataRole.UserRole))

    def _open_selected_file(self) -> None:
        p = self._selected_path()
        if not p or not p.is_file():
            QMessageBox.information(self, "Select File", "Select a file from the list first.")
            return
        if os.name == "nt":
            os.startfile(str(p))  # type: ignore[attr-defined]

    def _show_selected_in_folder(self) -> None:
        p = self._selected_path()
        if not p or not p.exists():
            return
        if os.name == "nt":
            os.startfile(str(p.parent))  # type: ignore[attr-defined]

    def refresh(self) -> None:
        self._files = []
        dest = self._settings.get_default_destination()
        ok, _ = self._settings.check_destination_available(dest)
        if ok and dest is not None:
            for p in dest.rglob("*"):
                if not p.is_file() or STAGING_DIR_NAME in p.parts:
                    continue
                if p.name.startswith(".safede_"):
                    continue
                rel = p.relative_to(dest)
                cat = str(rel.parent) if rel.parent != Path(".") else "Other"
                st = p.stat()
                self._files.append((p, cat, st.st_size, st.st_mtime))
        self._apply_filter()

    def _apply_filter(self) -> None:
        cat_filter = CATEGORIES[self.cat_combo.currentIndex()][1]
        query = self.search_input.text().strip().lower()
        filtered = []
        for entry in self._files:
            p, cat, size, mtime = entry
            if cat_filter and not cat.startswith(cat_filter):
                continue
            if query and query not in p.name.lower():
                continue
            filtered.append(entry)

        sort_idx = self.sort_combo.currentIndex()
        if sort_idx == 0:
            filtered.sort(key=lambda e: e[3], reverse=True)
        elif sort_idx == 1:
            filtered.sort(key=lambda e: e[3])
        elif sort_idx == 2:
            filtered.sort(key=lambda e: e[0].name.lower())
        else:
            filtered.sort(key=lambda e: e[2], reverse=True)

        self.table.setRowCount(len(filtered))
        for idx, (p, cat, size, mtime) in enumerate(filtered):
            name_item = QTableWidgetItem(p.name)
            name_item.setData(Qt.ItemDataRole.UserRole, str(p))
            date_str = dt.datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M")
            self.table.setItem(idx, 0, name_item)
            self.table.setItem(idx, 1, QTableWidgetItem(cat))
            self.table.setItem(idx, 2, QTableWidgetItem(format_bytes(size)))
            self.table.setItem(idx, 3, QTableWidgetItem(date_str))

        self.lbl_count.setText(f"{len(filtered)} file(s)")
