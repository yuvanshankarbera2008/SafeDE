"""Background thread runner for the SafeDE FastAPI/Uvicorn TLS receiver."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Optional

import uvicorn
from fastapi import FastAPI


class ServerRunner:
    """Runs Uvicorn in a daemon thread so the PySide6 UI stays responsive."""

    def __init__(
        self,
        app: FastAPI,
        host: str,
        port: int,
        cert_path: Path,
        key_path: Path,
    ) -> None:
        self._app = app
        self._host = host
        self._port = port
        self._cert_path = cert_path
        self._key_path = key_path
        self._server: Optional[uvicorn.Server] = None
        self._thread: Optional[threading.Thread] = None
        self.last_error: Optional[str] = None

    @property
    def is_running(self) -> bool:
        return bool(
            self._thread is not None
            and self._thread.is_alive()
            and self._server is not None
            and not self._server.should_exit
        )

    def start(self) -> None:
        if self.is_running:
            return
        self.last_error = None
        config = uvicorn.Config(
            app=self._app,
            host=self._host,
            port=self._port,
            ssl_certfile=str(self._cert_path),
            ssl_keyfile=str(self._key_path),
            log_level="warning",
            access_log=False,
        )
        server = uvicorn.Server(config)
        # Prevent uvicorn from installing signal handlers outside the main thread
        server.install_signal_handlers = lambda: None  # type: ignore[method-assign]
        self._server = server

        def _run() -> None:
            try:
                server.run()
            except Exception as exc:
                self.last_error = str(exc)

        self._thread = threading.Thread(target=_run, name="SafeDE-ReceiverServer", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 3.0) -> None:
        if self._server is not None:
            self._server.should_exit = True
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=timeout)
        self._thread = None
        self._server = None
