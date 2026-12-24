"""Screen 4: Storage Settings (one-time persistent destination folder, warnings, theme)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Callable

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from backend.organizer import ensure_safede_structure
from backend.settings import SettingsService
from backend.usb_devices import get_storage_usage
from .widgets import CardFrame, format_bytes, make_page_header


class SettingsScreen(QWidget):
    """Persistent storage folder selection and application preferences."""

    def __init__(
        self,
        settings: SettingsService,
        on_theme_changed: Callable[[str], None],
        on_settings_changed: Callable[[], None],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._settings = settings
        self._on_theme_changed = on_theme_changed
        self._on_settings_changed = on_settings_changed
        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(16)
        root.addWidget(
            make_page_header(
                "Storage Settings",
                "Choose your default SafeDE folder once. Every future transfer uses this folder automatically.",
            )
        )

        # Storage destination card
        dest_card = CardFrame(accent=True)
        d_layout = QVBoxLayout(dest_card)
        d_layout.setContentsMargins(20, 18, 20, 18)
        d_layout.setSpacing(12)

        lbl_d = QLabel("Default Destination Folder")
        lbl_d.setObjectName("sectionTitle")
        d_layout.addWidget(lbl_d)

        path_row = QHBoxLayout()
        self.path_input = QLineEdit()
        self.path_input.setReadOnly(True)
        self.path_input.setPlaceholderText("Example: D:\\SafeDE\\  (Not configured yet)")
        path_row.addWidget(self.path_input, 1)

        btn_choose = QPushButton("Choose / Change Folder")
        btn_choose.setObjectName("primaryButton")
        btn_choose.clicked.connect(self._choose_folder)
        path_row.addWidget(btn_choose)

        btn_open = QPushButton("Open Folder")
        btn_open.setObjectName("secondaryButton")
        btn_open.clicked.connect(self._open_folder)
        path_row.addWidget(btn_open)
        d_layout.addLayout(path_row)

        self.lbl_space = QLabel("Available Space: —")
        self.lbl_space.setObjectName("muted")
        self.lbl_warning = QLabel("")
        self.lbl_warning.setWordWrap(True)
        self.lbl_warning.setStyleSheet("color: #F59E0B; font-weight: 600;")
        d_layout.addWidget(self.lbl_space)
        d_layout.addWidget(self.lbl_warning)

        note = QLabel(
            "Safety rule: If your saved folder or drive is unplugged or unavailable, SafeDE will STOP receiving files "
            "and ask you to reconnect it. SafeDE never silently switches to another folder."
        )
        note.setObjectName("muted")
        note.setWordWrap(True)
        d_layout.addWidget(note)
        root.addWidget(dest_card)

        # General & Receiver Preferences Card
        prefs_card = CardFrame()
        p_layout = QVBoxLayout(prefs_card)
        p_layout.setContentsMargins(20, 18, 20, 18)
        p_layout.setSpacing(12)

        lbl_p = QLabel("Preferences")
        lbl_p.setObjectName("sectionTitle")
        p_layout.addWidget(lbl_p)

        # PC display name
        name_row = QHBoxLayout()
        name_row.addWidget(QLabel("PC Display Name:"))
        self.pc_name_input = QLineEdit()
        name_row.addWidget(self.pc_name_input, 1)
        p_layout.addLayout(name_row)

        # Theme
        theme_row = QHBoxLayout()
        theme_row.addWidget(QLabel("Appearance Theme:"))
        self.theme_combo = QComboBox()
        self.theme_combo.addItems(["Dark", "Light"])
        self.theme_combo.currentTextChanged.connect(
            lambda t: self._on_theme_changed(t.lower())
        )
        theme_row.addWidget(self.theme_combo)
        theme_row.addStretch(1)
        p_layout.addLayout(theme_row)

        # Server port & low space warning
        nums_row = QHBoxLayout()
        nums_row.addWidget(QLabel("Wi-Fi Receiver Port:"))
        self.port_spin = QSpinBox()
        self.port_spin.setRange(1024, 65535)
        nums_row.addWidget(self.port_spin)
        nums_row.addSpacing(24)
        nums_row.addWidget(QLabel("Low Space Warning (GB):"))
        self.warn_spin = QSpinBox()
        self.warn_spin.setRange(1, 500)
        nums_row.addWidget(self.warn_spin)
        nums_row.addStretch(1)
        p_layout.addLayout(nums_row)

        self.chk_whatsapp = QCheckBox("Automatically organize verified WhatsApp media into WhatsApp/ subfolders")
        self.chk_autostart = QCheckBox("Start encrypted Wi-Fi receiver automatically when SafeDE opens")
        self.chk_adb = QCheckBox("Enable optional ADB developer-mode detection (for testing USB-connected phones)")
        p_layout.addWidget(self.chk_whatsapp)
        p_layout.addWidget(self.chk_autostart)
        p_layout.addWidget(self.chk_adb)

        save_row = QHBoxLayout()
        save_row.addStretch(1)
        btn_save = QPushButton("Save Preferences")
        btn_save.setObjectName("primaryButton")
        btn_save.clicked.connect(self._save_preferences)
        save_row.addWidget(btn_save)
        p_layout.addLayout(save_row)

        root.addWidget(prefs_card)
        root.addStretch(1)

    def _choose_folder(self) -> None:
        current = self._settings.settings.default_destination or str(Path.home())
        chosen = QFileDialog.getExistingDirectory(
            self,
            "Choose Default SafeDE Storage Folder",
            current,
        )
        if not chosen:
            return
        try:
            saved = self._settings.set_default_destination(chosen)
            ensure_safede_structure(saved)
            self.refresh()
            self._on_settings_changed()
            QMessageBox.information(
                self,
                "Storage Folder Saved",
                f"SafeDE will permanently save received files to:\n{saved}\n\n"
                "Subfolders for Photos, Videos, Documents, WhatsApp, Audio, Downloads, and Other are ready.",
            )
        except OSError as exc:
            QMessageBox.critical(self, "Folder Error", f"Could not use folder:\n{exc}")

    def _open_folder(self) -> None:
        dest = self._settings.get_default_destination()
        ok, msg = self._settings.check_destination_available(dest)
        if not ok or dest is None:
            QMessageBox.warning(self, "Folder Unavailable", msg)
            return
        if os.name == "nt":
            os.startfile(str(dest))  # type: ignore[attr-defined]

    def _save_preferences(self) -> None:
        self._settings.update(
            pc_name=self.pc_name_input.text().strip() or "SafeDE-PC",
            theme=self.theme_combo.currentText().lower(),
            server_port=self.port_spin.value(),
            low_space_warning_gb=self.warn_spin.value(),
            organize_whatsapp=self.chk_whatsapp.isChecked(),
            auto_start_receiver=self.chk_autostart.isChecked(),
            adb_dev_mode_enabled=self.chk_adb.isChecked(),
        )
        self._on_settings_changed()
        QMessageBox.information(
            self,
            "Preferences Saved",
            "Settings have been saved. Restart the Wi-Fi receiver in Connection Center if you changed the port.",
        )

    def refresh(self) -> None:
        s = self._settings.settings
        self.path_input.setText(s.default_destination)
        self.pc_name_input.setText(s.pc_name)
        self.theme_combo.blockSignals(True)
        self.theme_combo.setCurrentText("Light" if s.theme == "light" else "Dark")
        self.theme_combo.blockSignals(False)
        self.port_spin.setValue(s.server_port)
        self.warn_spin.setValue(s.low_space_warning_gb)
        self.chk_whatsapp.setChecked(s.organize_whatsapp)
        self.chk_autostart.setChecked(s.auto_start_receiver)
        self.chk_adb.setChecked(s.adb_dev_mode_enabled)

        dest = self._settings.get_default_destination()
        ok, msg = self._settings.check_destination_available(dest)
        if not ok or dest is None:
            self.lbl_space.setText("Available Space: Unavailable")
            self.lbl_warning.setText(f"⚠ {msg}")
            self.lbl_warning.show()
        else:
            free_b, total_b = get_storage_usage(dest)
            self.lbl_space.setText(
                f"Available Space: {format_bytes(free_b)} free of {format_bytes(total_b)}"
            )
            if free_b < s.low_space_warning_bytes():
                self.lbl_warning.setText(
                    f"⚠ Low storage warning: Less than {s.low_space_warning_gb} GB remaining at {dest}."
                )
                self.lbl_warning.show()
            else:
                self.lbl_warning.hide()
