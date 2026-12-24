# SafeDE Setup, Build & Testing Guide

## 1. Prerequisites

- **Windows PC**: Python **3.11 or newer** (make sure to check *"Add Python to PATH"* during installation from [python.org](https://www.python.org/downloads/)).
- **Android Build** (optional, to build the APK): Android Studio (Koala or newer) with Android SDK 35 and JDK 17.
- **Same Wi-Fi Network**: Phone and laptop must be connected to the same local Wi-Fi (no internet needed after installation).

---

## 2. Running SafeDE PC (From Source)

1. Open Command Prompt / PowerShell inside `SafeDE\`.
2. Double-click or run:
   ```bat
   scripts\start_safede.bat
   ```
   The script creates a `.venv` virtual environment on first run, installs `pc-app\requirements.txt`, and launches **SafeDE PC**.
3. On first launch, go to **Storage Settings** and choose your default folder once (for example `D:\SafeDE\`). SafeDE remembers it permanently.

---

## 3. Running Automated PC Tests

With Python installed:
```bat
cd SafeDE\pc-app
..\.venv\Scripts\activate
pytest -v
```
All tests use temporary folders (`tmp_path`) and **never** touch real user files.

---

## 4. Building `SafeDE.exe` (No Python Needed for End Users)

Run:
```bat
scripts\build_windows.bat
```
This runs PyInstaller with `pc-app\safede_pc.spec` and outputs:
```text
SafeDE\pc-app\dist\SafeDE\SafeDE.exe
```
Share the entire `dist\SafeDE\` folder (or create a desktop shortcut to `SafeDE.exe`). End users can double-click `SafeDE.exe` without installing Python.

### Windows Firewall Tip
When Windows Defender Firewall prompts on first launch, allow SafeDE PC on **Private networks** so your Android phone can reach port `8443` on your local Wi-Fi.

---

## 5. Building & Installing SafeDE Mobile (Android APK)

1. Open **Android Studio** → **Open** → select `SafeDE\android-app`.
2. Wait for Gradle sync to finish (requires internet once to download dependencies).
3. Connect your Android phone (Android 8.0 / API 26 or newer) with **USB Debugging** enabled, or choose **Build → Build Bundle(s) / APK(s) → Build APK(s)**.
4. For a signed release APK: **Build → Generate Signed Bundle / APK → APK**, create a keystore, keep the keystore safely backed up, and build the `release` variant.

### Android Version Compatibility
- **Android 14–15 (API 34–35)**: Uses scoped media permissions + partial visual media access (`READ_MEDIA_VISUAL_USER_SELECTED`) and `MediaStore.createDeleteRequest` system confirmation dialogs.
- **Android 11–13 (API 30–33)**: Uses `READ_MEDIA_*` (13) or `READ_EXTERNAL_STORAGE` (11–12) and `MediaStore.createDeleteRequest`.
- **Android 8–10 (API 26–29)**: Uses legacy storage permissions with `ContentResolver.delete` after explicit SafeDE confirmation.

---

## 6. USB & ADB Notes (Optional)
- **USB Pen Drives / External HDDs / SSDs**: Fully supported directly through Windows filesystem access with stable volume GUID tracking, FAT32 4 GiB limit checks, SHA-256 verification, and safe eject.
- **Android Phones over USB (MTP)**: Detected in Connection Center. Unlock phone and select *File Transfer (MTP)*. MTP cannot guarantee safe SHA-256 verified deletion on all devices, so use **Wi-Fi** for the full safe-delete workflow.
- **ADB Developer Mode**: Optional toggle in Storage Settings detects `adb` devices on PATH for testing (`USB Debugging` must be enabled and authorized on the phone; no root required).
