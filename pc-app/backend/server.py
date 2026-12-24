"""FastAPI server exposing SafeDE PC REST API endpoints over authenticated TLS."""

from __future__ import annotations

from typing import Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse

from .models import (
    CancelResponse,
    ChunkUploadResponse,
    CompleteTransferResponse,
    CreateTransferRequest,
    DeletionResultRequest,
    DestinationInfo,
    PairRequest,
    PairResponse,
    ReverifyResponse,
    StatusResponse,
    TransferResponse,
)
from .pairing import PairingError, PairingService
from .receiver import ReceiverService, TransferError
from .security import SlidingWindowRateLimiter
from .settings import SettingsService
from .usb_devices import get_storage_usage

MAX_SINGLE_CHUNK_BYTES = 16 * 1024 * 1024  # 16 MiB hard cap per chunk


def create_app(
    settings: SettingsService,
    pairing: PairingService,
    receiver: ReceiverService,
    cert_fingerprint: str,
) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    app = FastAPI(
        title="SafeDE PC API",
        version="1.0.0",
        description="Authenticated, TLS-encrypted local receiver API for SafeDE.",
        docs_url="/api/docs",
        redoc_url=None,
    )

    api_rate_limiter = SlidingWindowRateLimiter(max_requests=600, window_seconds=60.0)

    def _client_ip(request: Request) -> str:
        return request.client.host if request.client else "unknown"

    def require_device(
        request: Request,
        authorization: Optional[str] = Header(default=None),
    ) -> dict:
        ip = _client_ip(request)
        if not api_rate_limiter.allow(f"api:{ip}"):
            raise HTTPException(status_code=429, detail="Rate limit exceeded. Slow down requests.")
        if not authorization or not authorization.lower().startswith("bearer "):
            raise HTTPException(status_code=401, detail="Missing bearer authentication token.")
        raw_token = authorization.split(" ", 1)[1].strip()
        device = pairing.authenticate_token(raw_token)
        if not device:
            raise HTTPException(status_code=401, detail="Invalid or revoked device token.")
        return device

    @app.exception_handler(TransferError)
    async def handle_transfer_error(_request: Request, exc: TransferError):
        return JSONResponse(status_code=exc.status_code, content={"detail": str(exc)})

    @app.exception_handler(PairingError)
    async def handle_pairing_error(_request: Request, exc: PairingError):
        return JSONResponse(status_code=exc.status_code, content={"detail": str(exc)})

    @app.get("/api/health")
    async def health():
        return {"app": "SafeDE", "status": "ok"}

    @app.post("/api/pair", response_model=PairResponse)
    async def pair_device(req: PairRequest, request: Request):
        record, raw_token = pairing.pair_device(
            provided_secret=req.pairing_secret,
            device_name=req.device_name,
            android_version=req.android_version,
            client_ip=_client_ip(request),
        )
        default_path = settings.get_default_destination()
        label = (
            f"SafeDE PC ({default_path.name or str(default_path)})"
            if default_path
            else "SafeDE PC (Folder not set)"
        )
        return PairResponse(
            device_id=record.device_id,
            auth_token=raw_token,
            pc_name=settings.settings.pc_name,
            cert_fingerprint=cert_fingerprint,
            default_destination_label=label,
            chunk_size_bytes=settings.settings.chunk_size_bytes(),
        )

    @app.get("/api/status", response_model=StatusResponse)
    async def get_status(device: dict = Depends(require_device)):
        default_path = settings.get_default_destination()
        available, _ = settings.check_destination_available(default_path)
        free_b, total_b = (
            get_storage_usage(default_path) if (default_path and available) else (0, 0)
        )
        label = (
            f"SafeDE PC ({default_path.name or str(default_path)})"
            if default_path
            else "Not configured"
        )
        return StatusResponse(
            pc_name=settings.settings.pc_name,
            device_id=device["device_id"],
            device_name=device["device_name"],
            default_destination_available=available,
            default_destination_label=label,
            free_bytes=free_b,
            total_bytes=total_b,
            chunk_size_bytes=settings.settings.chunk_size_bytes(),
            max_file_bytes=settings.settings.max_file_bytes(),
            destinations=receiver.list_destinations(),
        )

    @app.get("/api/destinations", response_model=list[DestinationInfo])
    async def list_destinations(_device: dict = Depends(require_device)):
        return receiver.list_destinations()

    @app.post("/api/transfers", response_model=TransferResponse)
    async def create_transfer(
        req: CreateTransferRequest,
        device: dict = Depends(require_device),
    ):
        return receiver.create_transfer(req, device)

    @app.put("/api/transfers/{transfer_id}/chunks", response_model=ChunkUploadResponse)
    async def upload_chunk(
        transfer_id: str,
        request: Request,
        offset: Optional[int] = Query(default=None, ge=0),
        x_chunk_offset: Optional[int] = Header(default=None, alias="X-Chunk-Offset"),
        device: dict = Depends(require_device),
    ):
        chunk_offset = offset if offset is not None else x_chunk_offset
        if chunk_offset is None or chunk_offset < 0:
            raise HTTPException(
                status_code=400,
                detail="Missing valid chunk offset (provide X-Chunk-Offset header or offset query param).",
            )

        content_length_hdr = request.headers.get("content-length")
        if content_length_hdr:
            try:
                declared_len = int(content_length_hdr)
                if declared_len > MAX_SINGLE_CHUNK_BYTES:
                    raise HTTPException(
                        status_code=413,
                        detail=f"Chunk exceeds maximum allowed size ({MAX_SINGLE_CHUNK_BYTES} bytes).",
                    )
            except ValueError:
                raise HTTPException(status_code=400, detail="Invalid Content-Length header.")

        # Read body with bounded cap so a rogue client cannot exhaust RAM
        chunks: list[bytes] = []
        total_read = 0
        async for part in request.stream():
            total_read += len(part)
            if total_read > MAX_SINGLE_CHUNK_BYTES:
                raise HTTPException(
                    status_code=413,
                    detail=f"Chunk exceeds maximum allowed size ({MAX_SINGLE_CHUNK_BYTES} bytes).",
                )
            chunks.append(part)
        data = b"".join(chunks)

        return receiver.write_chunk(transfer_id, device, chunk_offset, data)

    @app.post("/api/transfers/{transfer_id}/complete", response_model=CompleteTransferResponse)
    async def complete_transfer(
        transfer_id: str,
        device: dict = Depends(require_device),
    ):
        return receiver.complete_transfer(transfer_id, device)

    @app.get("/api/transfers/{transfer_id}", response_model=TransferResponse)
    async def get_transfer(
        transfer_id: str,
        device: dict = Depends(require_device),
    ):
        return receiver.get_transfer(transfer_id, device)

    @app.post("/api/transfers/{transfer_id}/cancel", response_model=CancelResponse)
    async def cancel_transfer(
        transfer_id: str,
        device: dict = Depends(require_device),
    ):
        return receiver.cancel_transfer(transfer_id, device)

    @app.post("/api/transfers/{transfer_id}/reverify", response_model=ReverifyResponse)
    async def reverify_transfer(
        transfer_id: str,
        device: dict = Depends(require_device),
    ):
        return receiver.reverify_transfer(transfer_id, device)

    @app.post("/api/transfers/{transfer_id}/deletion-result", response_model=TransferResponse)
    async def deletion_result(
        transfer_id: str,
        req: DeletionResultRequest,
        device: dict = Depends(require_device),
    ):
        return receiver.record_deletion_result(transfer_id, device, req)

    return app
