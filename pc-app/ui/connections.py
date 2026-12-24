"""Screen 2: Connection Center (Wi-Fi active, USB devices, Bluetooth disabled/labeled)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from backend.pairing import PairingService
from backend.settings import SettingsService
from backend.usb_devices import UsbDeviceService
from transports.bluetooth import BluetoothTransport
from transports.wifi import WifiTransport
from .widgets import CardFrame, StatusBadge, format_bytes, make_page_header


class ConnectionsScreen(QWidget):
    """Manage Wi-Fi QR/manual pairing, trusted phones, USB detection, and Bluetooth info."""

    def __init__(
        self,
        settings: SettingsService,
        pairing: PairingService,
        wifi: WifiTransport,
        usb_devices: UsbDeviceService,
        bluetooth: BluetoothTransport,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._settings = settings
        self._pairing = pairing
        self._wifi = wifi
        self._usb = usb_devices
        self._bt = bluetooth
        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(16)
        root.addWidget(
            make_page_header(
                "Connection Center",
                "Pair your Android phone securely over Wi-Fi (encrypted TLS), view USB devices, or check Bluetooth status.",
            )
        )

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_wifi_tab(), "Wi-Fi (Active)")
        self.tabs.addTab(self._build_usb_tab(), "USB (Storage & Probe)")
        self.tabs.addTab(self._build_bt_tab(), "Bluetooth (Disabled)")
        root.addWidget(self.tabs, 1)

    def _build_wifi_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(16)

        top_row = QHBoxLayout()
        top_row.setSpacing(16)

        # QR Card
        qr_card = CardFrame()
        qr_layout = QVBoxLayout(qr_card)
        qr_layout.setContentsMargins(20, 18, 20, 18)
        qr_layout.setSpacing(10)
        lbl_qr_title = QLabel("Scan QR Code to Pair")
        lbl_qr_title.setObjectName("sectionTitle")
        lbl_qr_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        qr_layout.addWidget(lbl_qr_title)

        self.qr_label = QLabel("Starting Wi-Fi receiver...")
        self.qr_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.qr_label.setFixedSize(220, 220)
        self.qr_label.setStyleSheet("background: #FFFFFF; border-radius: 12px; padding: 8px; color: #0F172A;")
        qr_layout.addWidget(self.qr_label, alignment=Qt.AlignmentFlag.AlignCenter)

        btn_new_qr = QPushButton("Generate New Pairing Code")
        btn_new_qr.setObjectName("secondaryButton")
        btn_new_qr.clicked.connect(self._rotate_pairing)
        qr_layout.addWidget(btn_new_qr)
        top_row.addWidget(qr_card)

        # Connection details & manual pairing card
        info_card = CardFrame()
        info_layout = QVBoxLayout(info_card)
        info_layout.setContentsMargins(20, 18, 20, 18)
        info_layout.setSpacing(10)

        hdr = QHBoxLayout()
        lbl_status = QLabel("Wi-Fi TLS Receiver")
        lbl_status.setObjectName("sectionTitle")
        self.wifi_badge = StatusBadge("Disconnected")
        hdr.addWidget(lbl_status)
        hdr.addStretch(1)
        hdr.addWidget(self.wifi_badge)
        info_layout.addLayout(hdr)

        self.lbl_ip = QLabel("Local IP: —")
        self.lbl_ip.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.lbl_pin = QLabel("Manual Pairing PIN: —")
        self.lbl_pin.setStyleSheet("font-size: 20px; font-weight: 700; color: #2DD4BF; letter-spacing: 3px;")
        self.lbl_pin.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.lbl_fp = QLabel("Certificate SHA-256 Fingerprint: —")
        self.lbl_fp.setObjectName("muted")
        self.lbl_fp.setWordWrap(True)
        self.lbl_fp.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.lbl_err = QLabel("")
        self.lbl_err.setStyleSheet("color: #EF4444;")
        self.lbl_err.setWordWrap(True)
        self.lbl_help = QLabel(
            "Both your Windows laptop and Android phone must be on the same Wi-Fi network. "
            "No internet access is required after installation. Pairing codes expire after 5 minutes."
        )
        self.lbl_help.setObjectName("muted")
        self.lbl_help.setWordWrap(True)

        info_layout.addWidget(self.lbl_ip)
        info_layout.addWidget(self.lbl_pin)
        info_layout.addWidget(self.lbl_fp)
        info_layout.addWidget(self.lbl_help)
        info_layout.addWidget(self.lbl_err)
        info_layout.addStretch(1)

        btn_row = QHBoxLayout()
        self.btn_toggle_server = QPushButton("Restart Receiver")
        self.btn_toggle_server.setObjectName("primaryButton")
        self.btn_toggle_server.clicked.connect(self._toggle_server)
        btn_row.addWidget(self.btn_toggle_server)
        btn_row.addStretch(1)
        info_layout.addLayout(btn_row)
        top_row.addWidget(info_card, 1)

        layout.addLayout(top_row)

        # Trusted devices table
        dev_hdr = QHBoxLayout()
        lbl_dev = QLabel("Trusted Paired Devices")
        lbl_dev.setObjectName("sectionTitle")
        dev_hdr.addWidget(lbl_dev)
        dev_hdr.addStretch(1)
        btn_revoke = QPushButton("Remove Selected Device")
        btn_revoke.setObjectName("dangerButton")
        btn_revoke.clicked.connect(self._revoke_selected_device)
        dev_hdr.addWidget(btn_revoke)
        layout.addLayout(dev_hdr)

        self.devices_table = QTableWidget(0, 4)
        self.devices_table.setHorizontalHeaderLabels(
            ["Device Name", "Android Version", "Paired At", "Last Seen"]
        )
        self.devices_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col in (1, 2, 3):
            self.devices_table.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        self.devices_table.verticalHeader().setVisible(False)
        self.devices_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.devices_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        layout.addWidget(self.devices_table, 1)
        return tab

    def _build_usb_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(14)

        top = QHBoxLayout()
        lbl = QLabel("Detected USB Storage Drives & Android Phones")
        lbl.setObjectName("sectionTitle")
        btn_scan = QPushButton("Refresh USB Devices")
        btn_scan.setObjectName("primaryButton")
        btn_scan.clicked.connect(self._refresh_usb)
        top.addWidget(lbl)
        top.addStretch(1)
        top.addWidget(btn_scan)
        layout.addLayout(top)

        self.usb_table = QTableWidget(0, 5)
        self.usb_table.setHorizontalHeaderLabels(
            ["Device Name", "Type", "Status", "Capacity", "Notes"]
        )
        self.usb_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.usb_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self.usb_table.verticalHeader().setVisible(False)
        self.usb_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self.usb_table, 1)

        note_card = CardFrame()
        note_layout = QVBoxLayout(note_card)
        note_layout.setContentsMargins(16, 12, 16, 12)
        note = QLabel(
            "USB Guide: USB pen drives and external HDDs/SSDs work directly with normal Windows file access "
            "and SHA-256 verification. Android phones connected over MTP require unlocking the phone and choosing "
            "'File Transfer'. Because Windows MTP does not guarantee safe SHA-256 read/delete verification on all devices, "
            "use Wi-Fi (or optional ADB developer mode with USB Debugging enabled) for verified phone-to-PC deletion."
        )
        note.setObjectName("muted")
        note.setWordWrap(True)
        note_layout.addWidget(note)
        layout.addWidget(note_card)
        return tab

    def _build_bt_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)

        hdr = QHBoxLayout()
        lbl = QLabel("Bluetooth Transfer")
        lbl.setObjectName("sectionTitle")
        badge = StatusBadge("Disabled")
        hdr.addWidget(lbl)
        hdr.addStretch(1)
        hdr.addWidget(badge)
        layout.addLayout(hdr)

        card = CardFrame()
        c_layout = QVBoxLayout(card)
        c_layout.setContentsMargins(18, 16, 18, 16)
        c_layout.setSpacing(8)
        summary = QLabel(self._bt.status_summary())
        summary.setWordWrap(True)
        summary.setStyleSheet("font-weight: 600;")
        c_layout.addWidget(summary)
        for line in self._bt.limitation_notes():
            item = QLabel(f"• {line}")
            item.setObjectName("muted")
            item.setWordWrap(True)
            c_layout.addWidget(item)
        layout.addWidget(card)
        layout.addStretch(1)
        return tab

    def _rotate_pairing(self) -> None:
        self._pairing.rotate_session()
        self.refresh()

    def _toggle_server(self) -> None:
        if self._wifi.is_running:
            self._wifi.stop()
        ok, msg = self._wifi.start()
        if not ok:
            QMessageBox.critical(self, "Receiver Error", msg)
        self.refresh()

    def _revoke_selected_device(self) -> None:
        row = self.devices_table.currentRow()
        if row < 0:
            QMessageBox.information(self, "Select Device", "Select a trusted device to remove.")
            return
        dev_id = self.devices_table.item(row, 0).data(Qt.ItemDataRole.UserRole)
        dev_name = self.devices_table.item(row, 0).text()
        ans = QMessageBox.question(
            self,
            "Remove Trusted Device",
            f"Disconnect and remove '{dev_name}'? It will need to pair again before sending files.",
        )
        if ans == QMessageBox.StandardButton.Yes:
            self._pairing.revoke_device(dev_id)
            self.refresh()

    def _refresh_usb(self) -> None:
        volumes = self._usb.refresh_volumes()
        phones = self._usb.list_android_devices(
            include_adb=self._settings.settings.adb_dev_mode_enabled
        )
        total_rows = len(volumes) + len(phones)
        self.usb_table.setRowCount(total_rows)
        idx = 0
        for v in volumes:
            self.usb_table.setItem(idx, 0, QTableWidgetItem(f"{v.label} ({v.drive_letter})"))
            self.usb_table.setItem(idx, 1, QTableWidgetItem(v.device_type))
            self.usb_table.setItem(idx, 2, QTableWidgetItem("Connected"))
            self.usb_table.setItem(
                idx, 3, QTableWidgetItem(f"{format_bytes(v.free_bytes)} free / {format_bytes(v.total_bytes)}")
            )
            self.usb_table.setItem(idx, 4, QTableWidgetItem(f"FS: {v.filesystem} • Ready for SafeDE backup"))
            idx += 1
        for p in phones:
            self.usb_table.setItem(idx, 0, QTableWidgetItem(p.name))
            self.usb_table.setItem(idx, 1, QTableWidgetItem(f"Android ({p.transport})"))
            self.usb_table.setItem(idx, 2, QTableWidgetItem(p.status))
            self.usb_table.setItem(idx, 3, QTableWidgetItem("—"))
            self.usb_table.setItem(idx, 4, QTableWidgetItem(p.notes))
            idx += 1

    def refresh(self) -> None:
        if self._wifi.is_running:
            self.wifi_badge.set_status("Active")
            self.btn_toggle_server.setText("Restart Receiver")
            self.lbl_err.setText("")
            ip = self._wifi.get_primary_ip()
            self.lbl_ip.setText(f"Local Address:  https://{ip}:{self._wifi.port}")
            session = self._pairing.get_active_session()
            pin = session.manual_pin
            self.lbl_pin.setText(f"Manual Pairing PIN:  {pin[:3]} {pin[3:]}")
            fp = self._wifi.cert_fingerprint
            short_fp = ":".join(fp[i : i + 2].upper() for i in range(0, min(len(fp), 32), 2))
            self.lbl_fp.setText(f"TLS Fingerprint (SHA-256): {short_fp}…  (expires in {session.remaining_seconds()}s)")
            try:
                png = self._wifi.generate_qr_png_bytes(ip)
                pix = QPixmap()
                pix.loadFromData(png)
                self.qr_label.setPixmap(
                    pix.scaled(
                        204,
                        204,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
            except Exception as exc:
                self.qr_label.setText(f"QR error:\n{exc}")
        else:
            self.wifi_badge.set_status("Disconnected")
            self.btn_toggle_server.setText("Start Receiver")
            self.lbl_ip.setText("Local Address:  Stopped")
            self.lbl_pin.setText("Manual Pairing PIN:  —")
            self.lbl_fp.setText("TLS Fingerprint:  —")
            self.lbl_err.setText(self._wifi.last_error or "")
            self.qr_label.clear()
            self.qr_label.setText("Receiver stopped")

        devices = self._pairing.list_devices()
        self.devices_table.setRowCount(len(devices))
        for idx, d in enumerate(devices):
            name_item = QTableWidgetItem(d.device_name)
            name_item.setData(Qt.ItemDataRole.UserRole, d.device_id)
            self.devices_table.setItem(idx, 0, name_item)
            self.devices_table.setItem(idx, 1, QTableWidgetItem(d.android_version))
            self.devices_table.setItem(idx, 2, QTableWidgetItem(d.paired_at))
            self.devices_table.setItem(idx, 3, QTableWidgetItem(d.last_seen_at))
