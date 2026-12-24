"""Screen 3: USB Transfer — two-panel file manager with verified PC->USB archiving."""

from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from backend.settings import SettingsService
from backend.usb_devices import UsbDeviceService, UsbVolume
from backend.verification import verify_file
from transports.usb import UsbTransport
from .widgets import CardFrame, format_bytes, make_page_header


class _UsbCopySignals(QObject):
    progress = Signal(str, int, int, str)
    finished = Signal(int, int, str)


class UsbTransferScreen(QWidget):
    """Two-panel manager to copy verified SafeDE PC archives to USB drives and safely eject."""

    def __init__(
        self,
        settings: SettingsService,
        usb_devices: UsbDeviceService,
        usb_transport: UsbTransport,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._settings = settings
        self._usb = usb_devices
        self._usb_transport = usb_transport
        self._volumes: list[UsbVolume] = []
        self._cancel_event: threading.Event | None = None
        self._signals = _UsbCopySignals()
        self._signals.progress.connect(self._on_progress)
        self._signals.finished.connect(self._on_finished)
        self._last_copied: list[tuple[Path, str]] = []
        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(14)

        top = QHBoxLayout()
        top.addWidget(
            make_page_header(
                "USB Transfer",
                "Copy archived SafeDE PC files to a USB pen drive or external HDD/SSD with SHA-256 verification.",
            )
        )
        top.addStretch(1)
        btn_refresh = QPushButton("Refresh Drives")
        btn_refresh.setObjectName("secondaryButton")
        btn_refresh.clicked.connect(self.refresh)
        top.addWidget(btn_refresh, alignment=Qt.AlignmentFlag.AlignTop)
        root.addLayout(top)

        # Two-panel layout
        panels = QHBoxLayout()
        panels.setSpacing(14)

        # Left panel: SafeDE PC Archive (or phone source note)
        left_card = CardFrame()
        l_layout = QVBoxLayout(left_card)
        l_layout.setContentsMargins(16, 14, 16, 14)
        l_layout.setSpacing(8)
        lbl_left = QLabel("Source: SafeDE PC Archive")
        lbl_left.setObjectName("sectionTitle")
        l_layout.addWidget(lbl_left)
        self.lbl_source_info = QLabel("Default folder not set")
        self.lbl_source_info.setObjectName("muted")
        self.lbl_source_info.setWordWrap(True)
        l_layout.addWidget(self.lbl_source_info)

        self.source_list = QListWidget()
        self.source_list.setSelectionMode(QListWidget.SelectionMode.MultiSelection)
        l_layout.addWidget(self.source_list, 1)

        src_btns = QHBoxLayout()
        btn_sel_all = QPushButton("Select All")
        btn_sel_all.setObjectName("secondaryButton")
        btn_sel_all.clicked.connect(self.source_list.selectAll)
        btn_clear_sel = QPushButton("Clear Selection")
        btn_clear_sel.setObjectName("secondaryButton")
        btn_clear_sel.clicked.connect(self.source_list.clearSelection)
        src_btns.addWidget(btn_sel_all)
        src_btns.addWidget(btn_clear_sel)
        src_btns.addStretch(1)
        l_layout.addLayout(src_btns)
        panels.addWidget(left_card, 1)

        # Right panel: USB Destination
        right_card = CardFrame()
        r_layout = QVBoxLayout(right_card)
        r_layout.setContentsMargins(16, 14, 16, 14)
        r_layout.setSpacing(8)
        lbl_right = QLabel("Destination: USB Storage Drive")
        lbl_right.setObjectName("sectionTitle")
        r_layout.addWidget(lbl_right)

        self.drive_combo = QComboBox()
        self.drive_combo.currentIndexChanged.connect(self._on_drive_changed)
        r_layout.addWidget(self.drive_combo)

        self.lbl_drive_details = QLabel("No USB drive detected. Plug in a USB pen drive, HDD, or SSD.")
        self.lbl_drive_details.setObjectName("muted")
        self.lbl_drive_details.setWordWrap(True)
        r_layout.addWidget(self.lbl_drive_details)

        self.dest_list = QListWidget()
        r_layout.addWidget(self.dest_list, 1)

        dest_btns = QHBoxLayout()
        btn_eject = QPushButton("Safe Eject Drive")
        btn_eject.setObjectName("secondaryButton")
        btn_eject.clicked.connect(self._safe_eject)
        dest_btns.addStretch(1)
        dest_btns.addWidget(btn_eject)
        r_layout.addLayout(dest_btns)
        panels.addWidget(right_card, 1)

        root.addLayout(panels, 1)

        # Action bar & progress
        action_card = CardFrame()
        a_layout = QVBoxLayout(action_card)
        a_layout.setContentsMargins(16, 12, 16, 12)
        a_layout.setSpacing(8)

        btns = QHBoxLayout()
        self.btn_copy = QPushButton("Copy Selected Files")
        self.btn_copy.setObjectName("primaryButton")
        self.btn_copy.clicked.connect(self._start_copy)
        self.btn_verify = QPushButton("Verify Copies")
        self.btn_verify.setObjectName("secondaryButton")
        self.btn_verify.clicked.connect(self._verify_last_copies)
        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setObjectName("dangerButton")
        self.btn_cancel.setEnabled(False)
        self.btn_cancel.clicked.connect(self._cancel_copy)
        btns.addWidget(self.btn_copy)
        btns.addWidget(self.btn_verify)
        btns.addWidget(self.btn_cancel)
        btns.addStretch(1)
        self.lbl_status = QLabel("Ready")
        self.lbl_status.setObjectName("muted")
        btns.addWidget(self.lbl_status)
        a_layout.addLayout(btns)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        a_layout.addWidget(self.progress)
        root.addWidget(action_card)

        note = QLabel(
            "Note: To copy directly from an Android phone to a USB drive with full SHA-256 verification and safe deletion, "
            "connect the phone over Wi-Fi in SafeDE Mobile and choose the connected USB drive as the destination."
        )
        note.setObjectName("muted")
        note.setWordWrap(True)
        root.addWidget(note)

    def _selected_volume(self) -> UsbVolume | None:
        idx = self.drive_combo.currentIndex()
        if 0 <= idx < len(self._volumes):
            return self._volumes[idx]
        return None

    def _on_drive_changed(self) -> None:
        self.dest_list.clear()
        vol = self._selected_volume()
        if vol is None:
            self.lbl_drive_details.setText(
                "No USB storage drive detected. Connect a USB pen drive, external HDD, or SSD and click Refresh Drives."
            )
            self.btn_copy.setEnabled(False)
            return
        max_note = " • FAT32 limit: < 4 GB per file" if vol.max_file_bytes else ""
        self.lbl_drive_details.setText(
            f"{vol.device_type} • FS: {vol.filesystem} • "
            f"{format_bytes(vol.free_bytes)} free / {format_bytes(vol.total_bytes)}{max_note}"
        )
        self.btn_copy.setEnabled(True)
        safede_dir = vol.root_path / "SafeDE"
        if safede_dir.is_dir():
            for p in sorted(safede_dir.rglob("*")):
                if p.is_file() and ".safede_staging" not in p.parts:
                    rel = p.relative_to(safede_dir)
                    self.dest_list.addItem(f"{rel}  ({format_bytes(p.stat().st_size)})")

    def _start_copy(self) -> None:
        vol = self._selected_volume()
        if vol is None:
            QMessageBox.warning(self, "No USB Drive", "Connect and select a USB storage drive first.")
            return
        items = self.source_list.selectedItems()
        if not items:
            QMessageBox.information(self, "Select Files", "Select one or more archived PC files to copy.")
            return
        paths = [Path(it.data(Qt.ItemDataRole.UserRole)) for it in items]
        self._cancel_event = threading.Event()
        self._last_copied = []
        self.btn_copy.setEnabled(False)
        self.btn_cancel.setEnabled(True)
        self.progress.setValue(0)
        self.lbl_status.setText(f"Copying {len(paths)} file(s)...")

        def _worker() -> None:
            ok_count = 0
            fail_count = 0
            errors: list[str] = []
            for p in paths:
                if self._cancel_event and self._cancel_event.is_set():
                    break
                res = self._usb_transport.copy_file_to_usb_verified(
                    source_path=p,
                    target_volume=vol,
                    cancel_event=self._cancel_event,
                    on_progress=lambda name, cur, tot, stage: self._signals.progress.emit(name, cur, tot, stage),
                )
                if res.verified and res.destination_path and res.sha256:
                    ok_count += 1
                    self._last_copied.append((res.destination_path, res.sha256))
                else:
                    fail_count += 1
                    if res.error:
                        errors.append(f"{p.name}: {res.error}")
            self._signals.finished.emit(ok_count, fail_count, "\n".join(errors))

        threading.Thread(target=_worker, name="SafeDE-UsbCopy", daemon=True).start()

    def _cancel_copy(self) -> None:
        if self._cancel_event:
            self._cancel_event.set()
            self.lbl_status.setText("Cancelling...")

    def _on_progress(self, name: str, cur: int, tot: int, stage: str) -> None:
        pct = int((cur / max(1, tot)) * 100)
        self.progress.setValue(pct)
        self.lbl_status.setText(f"{stage}: {name} ({pct}%)")

    def _on_finished(self, ok_count: int, fail_count: int, errors: str) -> None:
        self.btn_copy.setEnabled(self._selected_volume() is not None)
        self.btn_cancel.setEnabled(False)
        self.progress.setValue(100 if fail_count == 0 and ok_count > 0 else self.progress.value())
        self.lbl_status.setText(f"Done: {ok_count} verified, {fail_count} failed/interrupted")
        self._on_drive_changed()
        if fail_count > 0:
            QMessageBox.warning(
                self,
                "USB Transfer Completed With Issues",
                f"{ok_count} file(s) copied and verified.\n{fail_count} file(s) failed or were interrupted.\n\n{errors}",
            )
        else:
            QMessageBox.information(
                self,
                "USB Transfer Verified",
                f"All {ok_count} file(s) copied to USB and verified with SHA-256.",
            )

    def _verify_last_copies(self) -> None:
        if not self._last_copied:
            QMessageBox.information(
                self,
                "Verify Copies",
                "Copy files to a USB drive in this session first to re-verify them.",
            )
            return
        ok = 0
        bad = 0
        for path, expected_hash in self._last_copied:
            if not path.is_file():
                bad += 1
                continue
            check = verify_file(path, path.stat().st_size, expected_hash)
            if check.is_verified:
                ok += 1
            else:
                bad += 1
        QMessageBox.information(
            self,
            "USB Verification Report",
            f"Verified intact: {ok}\nMissing or corrupted: {bad}",
        )

    def _safe_eject(self) -> None:
        vol = self._selected_volume()
        if vol is None:
            return
        ok, msg = self._usb.safe_eject_volume(vol.drive_letter)
        if ok:
            QMessageBox.information(self, "Safe Eject", msg)
            self.refresh()
        else:
            QMessageBox.warning(self, "Safe Eject Failed", msg)

    def refresh(self) -> None:
        # Refresh left panel archive list
        self.source_list.clear()
        dest = self._settings.get_default_destination()
        ok, msg = self._settings.check_destination_available(dest)
        if not ok or dest is None:
            self.lbl_source_info.setText(msg)
        else:
            self.lbl_source_info.setText(str(dest))
            for p in sorted(dest.rglob("*")):
                if p.is_file() and ".safede_staging" not in p.parts:
                    rel = p.relative_to(dest)
                    item = QListWidgetItem(f"{rel}  ({format_bytes(p.stat().st_size)})")
                    item.setData(Qt.ItemDataRole.UserRole, str(p))
                    self.source_list.addItem(item)

        # Refresh right panel USB volumes
        self._volumes = self._usb.refresh_volumes()
        self.drive_combo.blockSignals(True)
        self.drive_combo.clear()
        for v in self._volumes:
            self.drive_combo.addItem(f"{v.label} ({v.drive_letter}) — {format_bytes(v.free_bytes)} free")
        self.drive_combo.blockSignals(False)
        self._on_drive_changed()
