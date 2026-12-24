# SafeDE PC REST API Documentation

All endpoints run locally over **HTTPS (TLS)** with certificate fingerprint pinning (default port `8443`).
Protected endpoints require:

```http
Authorization: Bearer <auth_token>
```

The client **never** supplies raw Windows filesystem paths — only a server-issued `destination_id` (`"default"` or a connected USB volume ID from `/api/destinations`).

---

## `GET /api/health`
Unauthenticated liveness check.
- **Response 200**: `{"app": "SafeDE", "status": "ok"}`

## `POST /api/pair`
Pair an Android phone using the single-use QR secret or 6-digit manual pairing PIN shown in SafeDE PC. Rate-limited (5 attempts / 60s per IP).
- **Request**:
```json
{
  "pairing_secret": "<qr-secret-or-6-digit-pin>",
  "device_name": "Pixel 9",
  "android_version": "Android 15"
}
```
- **Response 200**:
```json
{
  "device_id": "uuid",
  "auth_token": "random-token",
  "pc_name": "MY-LAPTOP",
  "cert_fingerprint": "<64-char-sha256-hex>",
  "default_destination_label": "SafeDE PC (SafeDE)",
  "chunk_size_bytes": 2097152
}
```
- **Errors**: `401` invalid/expired code, `429` rate limited.

## `GET /api/status` *(Auth Required)*
Returns PC availability, configured storage folder status, free space, chunk size, and connected destinations.

## `GET /api/destinations` *(Auth Required)*
Lists the saved default PC folder (`destination_id: "default"`) and any connected writable USB drives (`destination_id: "usb_..."`).

## `POST /api/transfers` *(Auth Required)*
Starts a transfer session after validating filename safety, hash format, max size, destination availability, free space, FAT32 4 GiB limit, and duplicate SHA-256 check.
- **Request**:
```json
{
  "filename": "IMG_20261224.jpg",
  "file_size": 1048576,
  "expected_sha256": "<64-char-sha256-hex>",
  "category_hint": "Photos",
  "source_relative_path": "DCIM/Camera/IMG_20261224.jpg",
  "source_uri_id": "ms:media:42",
  "source_last_modified": 1735000000000,
  "mime_type": "image/jpeg",
  "destination_id": "default",
  "connection_method": "Wi-Fi"
}
```
- **Response 200**: `TransferResponse` (includes `transfer_id`, `duplicate`, `verified`).
- **Errors**: `400` unsafe filename/hash, `413` file too large, `503` destination unavailable, `507` insufficient space or filesystem limit.

## `PUT /api/transfers/{id}/chunks` *(Auth Required)*
Uploads a raw binary chunk (`application/octet-stream`). Max 16 MiB per chunk.
- **Header**: `X-Chunk-Offset: <byte-offset>` (or query param `?offset=<byte-offset>`)
- **Response 200**: `{ "transfer_id": "...", "status": "Receiving", "bytes_received": 1048576, "file_size": 2097152, "next_offset": 1048576 }`
- **Errors**: `403` wrong device, `404` unknown transfer, `409` invalid offset or closed transfer, `507` write failure/disk full.

## `POST /api/transfers/{id}/complete` *(Auth Required)*
Flushes staged file, computes independent SHA-256, checks size + hash, atomically moves into the organized SafeDE folder (never overwriting existing files), and re-reads the final file to verify readability.
- **Response 200**: `CompleteTransferResponse` (`verified`, `sha256_match`, `size_match`, `destination_readable`, `destination_path`, `error_message`).

## `GET /api/transfers/{id}` *(Auth Required)*
Returns the current record for a transfer owned by the authenticated device.

## `POST /api/transfers/{id}/cancel` *(Auth Required)*
Cancels an active transfer and deletes only its temporary `.part` staging file. Already verified files remain untouched.

## `POST /api/transfers/{id}/reverify` *(Auth Required)*
Called by SafeDE Mobile right before asking the user to delete originals. Re-checks USB volume identity (if applicable), file existence, readability, file size, and live SHA-256 hash.
- **Response 200**: `{ "safe_to_delete": true/false, "verified": true/false, "sha256_match": true/false, "reason": "..." }`

## `POST /api/transfers/{id}/deletion-result` *(Auth Required)*
Reports the actual outcome (`Deleted`, `Moved to Trash`, `Kept on Phone`, `Permission Denied`, `Delete Failed`, `Unsupported`). SafeDE PC counts freed storage **only** when `status == "Deleted"`.
