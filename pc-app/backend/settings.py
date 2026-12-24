"""Persistent settings service for SafeDE PC.

Settings live in %APPDATA%\\SafeDE on Windows (or ~/.config/SafeDE elsewhere),
never inside temporary folders, so the saved destination folder persists across
app restarts and PyInstaller executable runs.
"""

from __future__ import annotations

import json
import os
import socket
import threading
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional


def get_app_data_dir() -> Path:
    """Return the persistent per-user SafeDE data directory."""
    if os.name == "nt":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(base) / "SafeDE"
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg) / "SafeDE"
    return Path.home() / ".config" / "SafeDE"


@dataclass
class AppSettings:
    default_destination: str = ""
    theme: str = "dark"  # "dark" | "light"
    pc_name: str = field(default_factory=lambda: socket.gethostname() or "SafeDE-PC")
    server_port: int = 8443
    chunk_size_mb: int = 2
    max_file_size_gb: int = 20
    low_space_warning_gb: int = 5
    auto_start_receiver: bool = True
    organize_whatsapp: bool = True
    adb_dev_mode_enabled: bool = False

    def chunk_size_bytes(self) -> int:
        return max(256 * 1024, min(self.chunk_size_mb, 16) * 1024 * 1024)

    def max_file_bytes(self) -> int:
        return max(100 * 1024 * 1024, self.max_file_size_gb * 1024 * 1024 * 1024)

    def low_space_warning_bytes(self) -> int:
        return max(256 * 1024 * 1024, self.low_space_warning_gb * 1024 * 1024 * 1024)


class SettingsService:
    """Thread-safe JSON persistence for SafeDE PC settings."""

    def __init__(self, data_dir: Optional[Path] = None) -> None:
        self.data_dir = (data_dir or get_app_data_dir()).resolve()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.settings_path = self.data_dir / "settings.json"
        self.certs_dir = self.data_dir / "certs"
        self.db_path = self.data_dir / "safede.db"
        self._lock = threading.RLock()
        self._settings = self._load_unlocked()

    def _load_unlocked(self) -> AppSettings:
        if not self.settings_path.exists():
            defaults = AppSettings()
            self._save_unlocked(defaults)
            return defaults
        try:
            raw = json.loads(self.settings_path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                return AppSettings()
            valid_fields = set(AppSettings.__dataclass_fields__.keys())
            filtered = {k: v for k, v in raw.items() if k in valid_fields}
            return AppSettings(**filtered)
        except Exception:
            return AppSettings()

    def _save_unlocked(self, settings: AppSettings) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        tmp_path = self.settings_path.with_suffix(".json.tmp")
        tmp_path.write_text(
            json.dumps(asdict(settings), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        os.replace(tmp_path, self.settings_path)

    @property
    def settings(self) -> AppSettings:
        with self._lock:
            return AppSettings(**asdict(self._settings))

    def update(self, **kwargs) -> AppSettings:
        with self._lock:
            data = asdict(self._settings)
            valid_fields = set(AppSettings.__dataclass_fields__.keys())
            for key, value in kwargs.items():
                if key not in valid_fields:
                    raise KeyError(f"Unknown setting: {key}")
                data[key] = value
            self._settings = AppSettings(**data)
            self._save_unlocked(self._settings)
            return AppSettings(**asdict(self._settings))

    def get_default_destination(self) -> Optional[Path]:
        """Return configured default destination Path, or None if not set yet."""
        raw = self.settings.default_destination.strip()
        if not raw:
            return None
        return Path(raw)

    def set_default_destination(self, path: str | Path) -> Path:
        """Persist the user-chosen default storage folder permanently."""
        p = Path(path).expanduser().resolve()
        p.mkdir(parents=True, exist_ok=True)
        self.update(default_destination=str(p))
        return p

    def is_destination_configured(self) -> bool:
        return bool(self.settings.default_destination.strip())

    def check_destination_available(self, path: Optional[Path] = None) -> tuple[bool, str]:
        """Verify destination folder exists and is writable without switching folders."""
        target = path if path is not None else self.get_default_destination()
        if target is None:
            return False, "No default storage folder has been chosen yet. Please select one in Storage Settings."
        if not target.exists():
            return False, f"Storage destination is unavailable: {target}. Reconnect the drive or choose another folder."
        if not target.is_dir():
            return False, f"Storage destination is not a folder: {target}."
        probe = target / ".safede_write_test"
        try:
            probe.write_bytes(b"ok")
            probe.unlink(missing_ok=True)
        except OSError as exc:
            return False, f"Storage destination is not writable ({target}): {exc}"
        return True, "Ready"
