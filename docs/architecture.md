# SafeDE Architecture

**Tagline:** Transfer. Receive. Delete Safely.

SafeDE is a two-app system built around one non-negotiable rule:

> **Copy first. Verify second. Confirm third. Delete last.**

## High-Level Diagram

```text
Android Phone (SafeDE Mobile)
  ├── FileScanner (MediaStore + SAF)
  ├── HashManager (streaming SHA-256)
  ├── TransferManager (bounded chunked uploads)
  ├── CertificatePinningClient (OkHttp pinned TLS)
  ├── SafeDeleteManager (re-verify + unchanged check + Android approval)
  └── Room Database (local transfer history)
                │
                │  HTTPS (TLS + SHA-256 cert fingerprint pinning)
                │  Bearer auth token (issued via QR or 6-digit PIN)
                ▼
Windows Laptop (SafeDE PC)
  ├── FastAPI / Uvicorn TLS Server (background thread)
  ├── PairingService (single-use QR secret / 6-digit PIN, rate limiter)
  ├── ReceiverService (staging .part → independent SHA-256 → atomic move)
  ├── Organizer (WhatsApp / Photos / Videos / Documents / Downloads / Audio / Other)
  ├── DatabaseService (SQLite WAL mode, restart recovery)
  ├── SettingsService (persistent JSON in %APPDATA%\SafeDE)
  ├── UsbDeviceService (stable volume GUID detection, safe eject, MTP/ADB probe)
  └── PySide6 Desktop UI (7 screens, light/dark themes)
                │
        ┌───────┴────────┐
        ▼                ▼
   PC Storage       USB Storage
```

## Component Guide (Beginner-Friendly)

### Windows PC (`pc-app/`)
- `main.py` — Wires backend services, starts the background HTTPS server, and opens the desktop window.
- `backend/security.py` — Blocks dangerous filenames (`../`, `C:\`, reserved names like `CON`), limits request rates, and generates the self-signed TLS certificate.
- `backend/settings.py` — Saves your chosen destination folder permanently inside `%APPDATA%\SafeDE\settings.json`.
- `backend/database.py` — SQLite log of every file transfer, SHA-256 hash, trusted phone, and deletion outcome. Marks unfinished transfers as `Interrupted` if the app restarts unexpectedly.
- `backend/pairing.py` — Creates 5-minute single-use QR secrets and 6-digit PINs. Stores only SHA-256 hashes of device tokens.
- `backend/verification.py` — Computes SHA-256 hashes in 1 MB chunks so big videos don't fill up RAM.
- `backend/organizer.py` — Builds `Photos/`, `Videos/`, `Documents/`, `Downloads/`, `Audio/`, `WhatsApp/`, and `Other/`, avoids overwriting files, and keeps unfinished files isolated in `.safede_staging/`.
- `backend/receiver.py` — Handles chunked uploads, disk-space checks, FAT32 4 GB checks, duplicate SHA-256 detection, atomic finalization, and live re-verification before phone deletion.
- `backend/usb_devices.py` — Detects USB pen drives/external HDDs/SSDs by stable volume GUID (not just drive letter), supports safe eject, and probes MTP/ADB Android phones.
- `transports/` — `wifi.py` (fully implemented), `usb.py` (verified PC→USB archive copy), `bluetooth.py` (clearly disabled until hardware-tested).
- `ui/` — Seven PySide6 screens connected to the backend via Qt signals (`ServerEventBridge`).

### Android App (`android-app/`)
- `network/CertificatePinningClient.kt` — Custom OkHttp `X509TrustManager` pinned strictly to the PC's SHA-256 certificate fingerprint (never disables TLS globally).
- `storage/FileScanner.kt` — Reads internal shared media via `MediaStore` and user-picked files via Storage Access Framework (`OpenMultipleDocuments`). Never touches private WhatsApp chat databases.
- `transfer/TransferManager.kt` — Streams files in bounded chunks over Wi-Fi while leaving originals untouched.
- `storage/SafeDeleteManager.kt` — Re-verifies the PC/USB copy and re-hashes the phone original before requesting official Android deletion approval (`MediaStore.createDeleteRequest` on Android 11+).
- `ui/screens/` — Home, Connect, File Browser, Transfer Progress, Free Phone Space, and History screens built with Jetpack Compose Material 3.
