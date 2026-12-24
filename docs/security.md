# SafeDE Security Design

## Threat Model & Protections

1. **Network Eavesdropping & MITM**
   - SafeDE PC generates a 2048-bit RSA self-signed TLS certificate on first launch.
   - The certificate's SHA-256 fingerprint is embedded in the pairing QR code (and displayed for manual pairing).
   - SafeDE Mobile uses a custom `X509TrustManager` pinned strictly to that exact fingerprint (constant-time `MessageDigest.isEqual`).
   - Android `network_security_config.xml` sets `cleartextTrafficPermitted="false"`. TLS validation is **never** globally disabled.

2. **Unauthorized Devices**
   - Pairing uses a 5-minute, single-use random secret (QR) or 6-digit PIN, protected by a per-IP sliding-window rate limiter (5 attempts / 60s).
   - Only SHA-256 hashes of issued bearer tokens are stored in SQLite (`trusted_devices`).
   - Removing a trusted device in Connection Center immediately invalidates its token.
   - Transfers are bound to the issuing `device_id`; another device cannot inspect, cancel, or upload chunks to someone else's transfer.

3. **Path Traversal & Arbitrary File Writes**
   - Clients never choose PC destination paths (only server-registered `destination_id`).
   - `sanitize_filename(..., strict=True)` rejects `/`, `\`, `..`, null bytes, drive prefixes (`C:`), and illegal characters, and prefixes Windows reserved device names (`CON`, `PRN`, `NUL`, `COM1`–`COM9`, `LPT1`–`LPT9`).
   - `ensure_within_directory()` resolves canonical paths with `Path.resolve().relative_to()` before any write or move.

4. **Data Loss Prevention**
   - Chunks stream to `.safede_staging/<transfer_id>.part` — never into the user's verified library.
   - Files are moved into final category folders only after independent SHA-256 and file-size verification.
   - Existing files are never overwritten; different content with the same name gets a unique suffix (`photo (1).jpg`).
   - USB drives are verified against their stable Windows volume GUID so a changed drive letter cannot redirect writes to the wrong disk.
   - On app restart/crash, any unfinished transfer (`Waiting`, `Receiving`, `Verifying`) is automatically marked `Interrupted`.

5. **Safe Deletion Enforcement (12-Step Gate)**
   - Before requesting deletion, SafeDE Mobile calls `POST /api/transfers/{id}/reverify` to live-hash the saved PC/USB copy.
   - It then re-hashes the phone original to confirm it has not changed since copying.
   - Explicit user confirmation is required inside SafeDE AND via Android's official system dialog (`MediaStore.createDeleteRequest` on Android 11+).
   - SafeDE never deletes system files, private app data, or WhatsApp chat databases.
   - If the destination is missing, corrupted, disconnected, or the original changed, the phone file is preserved.

6. **Malicious Received Files**
   - SafeDE never automatically executes or opens received files. Opening requires an explicit user click.

7. **Sensitive Data Hygiene**
   - Pairing secrets, auth tokens, and file contents are never logged.
   - Android backup/cloud extraction excludes SafeDE's `sharedpref` and `database` directories.
