"""Windows USB storage & Android device detection service.

Identifies removable USB drives using stable volume GUID identity (not just
drive letters, which can change across reconnects), checks filesystem max file
size (e.g. FAT32 4 GiB limit), provides safe eject where supported, and probes
optional ADB development mode availability.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .models import DestinationInfo

FAT32_MAX_FILE_BYTES = (4 * 1024 * 1024 * 1024) - 1  # 4 GiB - 1 byte


@dataclass
class UsbVolume:
    destination_id: str
    drive_letter: str
    label: str
    root_path: Path
    volume_identity: str
    device_type: str  # "USB Drive" | "External HDD/SSD" | "Fixed Drive"
    filesystem: str
    total_bytes: int
    free_bytes: int
    is_removable: bool

    @property
    def max_file_bytes(self) -> Optional[int]:
        if self.filesystem.upper() == "FAT32":
            return FAT32_MAX_FILE_BYTES
        return None

    def to_destination_info(self) -> DestinationInfo:
        available = self.root_path.exists() and self.root_path.is_dir()
        return DestinationInfo(
            destination_id=self.destination_id,
            label=f"{self.label} ({self.drive_letter})" if self.label else f"USB Drive ({self.drive_letter})",
            kind="usb_removable",
            available=available,
            free_bytes=self.free_bytes,
            total_bytes=self.total_bytes,
            filesystem=self.filesystem,
            volume_identity=self.volume_identity,
            max_file_bytes=self.max_file_bytes,
        )


@dataclass
class AndroidUsbDevice:
    name: str
    serial: str
    transport: str  # "ADB" | "MTP"
    status: str
    notes: str


def _make_volume_id(unique_id: str, fallback_letter: str) -> str:
    cleaned = "".join(ch for ch in (unique_id or "") if ch.isalnum())
    if cleaned:
        return f"usb_{cleaned[-16:].lower()}"
    letter = fallback_letter.strip(":\\ ").lower() or "x"
    return f"usb_drive_{letter}"


def _probe_windows_volumes() -> list[UsbVolume]:
    """Query Windows removable/USB volumes with CIM via PowerShell."""
    ps_script = (
        "$vols = Get-Volume | Where-Object { $_.DriveLetter -and "
        "($_.DriveType -eq 'Removable' -or $_.DriveType -eq 'Fixed') }; "
        "$usbDisks = @(); "
        "try { $usbDisks = Get-Disk | Where-Object { $_.BusType -eq 'USB' } | "
        "Select-Object -ExpandProperty Number } catch {}; "
        "$result = foreach ($v in $vols) { "
        "  $bus = 'Unknown'; "
        "  try { "
        "    $part = Get-Partition -DriveLetter $v.DriveLetter -ErrorAction SilentlyContinue; "
        "    if ($part) { $d = Get-Disk -Number $part.DiskNumber -ErrorAction SilentlyContinue; if ($d) { $bus = [string]$d.BusType } } "
        "  } catch {}; "
        "  if ($v.DriveType -eq 'Removable' -or $bus -eq 'USB') { "
        "    [PSCustomObject]@{ "
        "      DriveLetter = [string]$v.DriveLetter; "
        "      Label = [string]$v.FileSystemLabel; "
        "      FileSystem = [string]$v.FileSystem; "
        "      UniqueId = [string]$v.UniqueId; "
        "      DriveType = [string]$v.DriveType; "
        "      BusType = $bus; "
        "      Size = [int64]($v.Size); "
        "      SizeRemaining = [int64]($v.SizeRemaining) "
        "    } "
        "  } "
        "}; "
        "$result | ConvertTo-Json -Compress"
    )
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_script],
            capture_output=True,
            text=True,
            timeout=6,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return []
        parsed = json.loads(proc.stdout)
        if isinstance(parsed, dict):
            parsed = [parsed]
        volumes: list[UsbVolume] = []
        for item in parsed:
            letter = str(item.get("DriveLetter") or "").strip()
            if not letter:
                continue
            drive = f"{letter}:\\"
            unique_id = str(item.get("UniqueId") or "").strip()
            drive_type = str(item.get("DriveType") or "")
            bus_type = str(item.get("BusType") or "")
            dev_type = "USB Pen Drive" if drive_type == "Removable" else "External USB HDD/SSD"
            if bus_type == "USB" and drive_type == "Fixed":
                dev_type = "External USB HDD/SSD"
            volumes.append(
                UsbVolume(
                    destination_id=_make_volume_id(unique_id, letter),
                    drive_letter=f"{letter}:",
                    label=str(item.get("Label") or "").strip() or dev_type,
                    root_path=Path(drive),
                    volume_identity=unique_id or drive,
                    device_type=dev_type,
                    filesystem=str(item.get("FileSystem") or "Unknown"),
                    total_bytes=int(item.get("Size") or 0),
                    free_bytes=int(item.get("SizeRemaining") or 0),
                    is_removable=True,
                )
            )
        return volumes
    except Exception:
        return []


def _probe_mtp_devices() -> list[AndroidUsbDevice]:
    """Best-effort detection of MTP-connected Android phones on Windows."""
    if os.name != "nt":
        return []
    ps_script = (
        "Get-PnpDevice -Class WPD -Status OK -ErrorAction SilentlyContinue | "
        "Select-Object FriendlyName, InstanceId, Status | ConvertTo-Json -Compress"
    )
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_script],
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return []
        parsed = json.loads(proc.stdout)
        if isinstance(parsed, dict):
            parsed = [parsed]
        devices: list[AndroidUsbDevice] = []
        for item in parsed:
            name = str(item.get("FriendlyName") or "MTP Portable Device")
            inst = str(item.get("InstanceId") or "")
            devices.append(
                AndroidUsbDevice(
                    name=name,
                    serial=inst,
                    transport="MTP",
                    status="Connected (MTP)",
                    notes=(
                        "MTP detected. Unlock the phone and select 'File Transfer (MTP)'. "
                        "Use Wi-Fi or optional ADB mode for SHA-256 verified safe deletion."
                    ),
                )
            )
        return devices
    except Exception:
        return []


def _probe_adb_devices() -> list[AndroidUsbDevice]:
    """Probe connected Android devices via ADB if installed on PATH."""
    adb_bin = shutil.which("adb")
    if not adb_bin:
        return []
    try:
        proc = subprocess.run(
            [adb_bin, "devices", "-l"],
            capture_output=True,
            text=True,
            timeout=4,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode != 0:
            return []
        devices: list[AndroidUsbDevice] = []
        for line in proc.stdout.splitlines()[1:]:
            line = line.strip()
            if not line:
                continue
            parts = line.split()
            if len(parts) < 2:
                continue
            serial, state = parts[0], parts[1]
            model = serial
            for token in parts[2:]:
                if token.startswith("model:"):
                    model = token.split(":", 1)[1].replace("_", " ")
            if state == "device":
                status = "Authorized (ADB)"
                notes = "Ready for ADB developer-mode file operations."
            elif state == "unauthorized":
                status = "Unauthorized"
                notes = "Accept the USB Debugging authorization prompt on your phone."
            else:
                status = state.capitalize()
                notes = "Check USB cable and USB Debugging setting on your phone."
            devices.append(
                AndroidUsbDevice(
                    name=model,
                    serial=serial,
                    transport="ADB",
                    status=status,
                    notes=notes,
                )
            )
        return devices
    except Exception:
        return []


def get_storage_usage(path: Path) -> tuple[int, int]:
    """Return (free_bytes, total_bytes) for path, or (0, 0) if unavailable."""
    try:
        usage = shutil.disk_usage(path)
        return int(usage.free), int(usage.total)
    except OSError:
        return 0, 0


class UsbDeviceService:
    """Monitors connected USB storage drives and Android USB devices."""

    def __init__(self) -> None:
        self._cached_volumes: dict[str, UsbVolume] = {}

    def refresh_volumes(self) -> list[UsbVolume]:
        volumes: list[UsbVolume] = _probe_windows_volumes() if os.name == "nt" else []
        self._cached_volumes = {v.destination_id: v for v in volumes}
        return volumes

    def get_volume(self, destination_id: str) -> Optional[UsbVolume]:
        vol = self._cached_volumes.get(destination_id)
        if vol is not None:
            return vol
        # Refresh once in case a drive was just plugged in
        self.refresh_volumes()
        return self._cached_volumes.get(destination_id)

    def verify_volume_identity(self, destination_id: str, expected_identity: str) -> bool:
        """Confirm the target USB destination still matches its stable volume GUID."""
        volumes = self.refresh_volumes()
        for v in volumes:
            if v.destination_id == destination_id and v.volume_identity == expected_identity:
                return v.root_path.exists() and v.root_path.is_dir()
        return False

    def list_android_devices(self, include_adb: bool = False) -> list[AndroidUsbDevice]:
        devices: list[AndroidUsbDevice] = _probe_mtp_devices()
        if include_adb:
            devices.extend(_probe_adb_devices())
        return devices

    def safe_eject_volume(self, drive_letter: str) -> tuple[bool, str]:
        """Request Windows to safely eject a removable USB volume."""
        if os.name != "nt":
            return False, "Safe eject is only supported on Windows."
        clean = drive_letter.strip().rstrip("\\").rstrip(":")
        if len(clean) != 1 or not clean.isalpha():
            return False, f"Invalid drive letter: {drive_letter}"
        ps_script = (
            f"$drive = '{clean.upper()}:'; "
            "$shell = New-Object -ComObject Shell.Application; "
            "$item = $shell.Namespace(17).ParseName($drive); "
            "if ($null -eq $item) { Write-Error 'Drive not found'; exit 1 }; "
            "$item.InvokeVerb('Eject')"
        )
        try:
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps_script],
                capture_output=True,
                text=True,
                timeout=8,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if proc.returncode == 0:
                return True, f"Safe eject requested for {clean.upper()}:. Wait for Windows confirmation before unplugging."
            return False, proc.stderr.strip() or f"Could not eject {clean.upper()}: (files may still be in use)."
        except Exception as exc:
            return False, f"Safe eject failed: {exc}"
