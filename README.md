# SafeDE

**Transfer. Receive. Delete Safely.**

SafeDE helps you free up space on an Android phone safely by copying photos, videos, documents, downloads, audio, and accessible WhatsApp media to your Windows laptop or external USB drive — verifying every single copy with **SHA-256** before ever asking to delete the original from your phone.

> **Final Safety Principle:** Copy first. Verify second. Confirm third. Delete last.

---

## Downloads (GitHub Releases)

Pre-built binaries are automatically tested, packaged, and published to **[Releases](https://github.com/yuvanshankarbera2008/SafeDE/releases/latest)**:
- **Android Mobile App:** `SafeDE-mobile-debug.apk` (Android 8.0+ / API 26+)
- **Windows PC Interface:** `SafeDE-PC-Windows.zip` (extract and double-click `SafeDE.exe` — no Python needed)

---

## Project Layout

```text
SafeDE/
├── pc-app/          # Windows desktop app (PySide6 UI + FastAPI/Uvicorn TLS backend)
│   ├── main.py
│   ├── safede_pc.spec
│   ├── requirements.txt
│   ├── backend/     # security, settings, SQLite DB, pairing, verifier, organizer, receiver, USB, FastAPI
│   ├── transports/  # wifi (active), usb (verified archive copy), bluetooth (disabled/documented)
│   ├── ui/          # 7 screens + dark/light QSS themes + reusable widgets
│   └── tests/       # pytest suite (uses temp files only)
├── android-app/     # Android companion app (Kotlin + Jetpack Compose + Material 3 + Room + OkHttp)
├── docs/            # architecture.md, api.md, security.md, setup.md
└── scripts/         # start_safede.bat, build_windows.bat
```

## Implemented Features

### SafeDE PC (Windows)
- Modern dark & light desktop interface with blue/teal theme and sidebar navigation.
- One-time persistent default storage folder saved in `%APPDATA%\SafeDE\settings.json` (never silently switches folders if unplugged).
- Authenticated local HTTPS (TLS) receiver with 2048-bit self-signed certificate and SHA-256 fingerprint pinning.
- Single-use QR code pairing + 6-digit manual PIN pairing + trusted device management/revocation.
- Chunked streaming receiver (bounded memory) with staging isolation (`.safede_staging/`), independent SHA-256 verification, duplicate detection, unique non-overwriting names, and automatic crash/restart recovery (`Interrupted`).
- Automatic folder organization (`Photos`, `Videos`, `Documents`, `Downloads`, `Audio`, `WhatsApp/*`, `Other`).
- Dedicated **USB Transfer** two-panel interface with Windows volume GUID detection, FAT32 4 GiB limit check, verified PC→USB archive copy, and safe eject.
- Searchable/sortable **File Explorer** (never auto-executes received files) and **Transfer History**.

### SafeDE Mobile (Android)
- Home storage usage dashboard, Connect to PC (offline ZXing QR scanner + manual pairing), Internal Storage Browser (MediaStore + SAF picker + thumbnails + multi-select), Transfer Progress (PC folder or connected USB destination selector, cancel, retry), Free Phone Space (strict 12-step pre-delete check + official Android `MediaStore.createDeleteRequest` approval), and Room-backed Transfer History.

## Current Limitations (Honest Status)
- **Bluetooth Transfer**: Intentionally **disabled** and labeled in both apps until tested end-to-end on real Bluetooth hardware (OBEX speed is also too slow for large videos).
- **Android MTP Direct Delete over USB**: Windows MTP does not reliably guarantee SHA-256 verified deletion on every phone. Use **Wi-Fi** to transfer straight to your PC folder or a connected USB drive with full verification and safe deletion.
- **ADB Mode**: Optional developer-mode probe only (requires USB Debugging enabled; no root required).
- **WhatsApp Databases**: SafeDE accesses only shared WhatsApp media via supported Android APIs — never private chat databases, and it does not restore chat history.
- **Verification Environment Note**: On the machine where these files were authored, Python and the Android SDK were not installed, so the pytest suite, PyInstaller build, and Gradle APK build should be run after installing those prerequisites (see [docs/setup.md](docs/setup.md)).

## Quick Start
See **[docs/setup.md](docs/setup.md)** for step-by-step instructions to:
- Run `scripts\start_safede.bat`
- Run `pytest` tests safely
- Build `SafeDE.exe` with `scripts\build_windows.bat`
- Build & install the Android APK from Android Studio

## Documentation
- [Architecture Overview](docs/architecture.md)
- [REST API Reference](docs/api.md)
- [Security Design](docs/security.md)
- [Setup & Packaging Guide](docs/setup.md)
