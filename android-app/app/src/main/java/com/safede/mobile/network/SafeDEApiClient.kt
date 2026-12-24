package com.safede.mobile.network

import android.os.Build
import com.safede.mobile.model.DeletionOutcome
import com.safede.mobile.model.DestinationOption
import com.safede.mobile.model.PairedPcInfo
import com.safede.mobile.model.PhoneFileItem
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.io.IOException

data class CreateTransferApiResult(
    val transferId: String,
    val status: String,
    val verified: Boolean,
    val duplicate: Boolean,
    val destinationLabel: String,
    val destinationPath: String?
)

data class CompleteTransferApiResult(
    val transferId: String,
    val status: String,
    val verified: Boolean,
    val duplicate: Boolean,
    val sha256Match: Boolean,
    val sizeMatch: Boolean,
    val destinationReadable: Boolean,
    val destinationPath: String?,
    val destinationLabel: String,
    val errorMessage: String?
)

data class ReverifyApiResult(
    val safeToDelete: Boolean,
    val verified: Boolean,
    val sha256Match: Boolean,
    val destinationExists: Boolean,
    val reason: String
)

/**
 * Authenticated, cert-pinned REST client matching SafeDE PC FastAPI endpoints.
 */
class SafeDEApiClient(
    private val host: String,
    private val port: Int,
    private val certFingerprint: String,
    private val authToken: String? = null
) {
    private val jsonMedia = "application/json; charset=utf-8".toMediaType()
    private val octetMedia = "application/octet-stream".toMediaType()
    private val baseUrl = "https://$host:$port"
    private val client: OkHttpClient = CertificatePinningClient.createPinnedClient(
        expectedFingerprintHex = certFingerprint,
        expectedHost = host
    )

    private fun Request.Builder.withAuth(): Request.Builder {
        if (!authToken.isNullOrBlank()) {
            header("Authorization", "Bearer $authToken")
        }
        return this
    }

    private fun parseError(body: String, fallback: String): String {
        return try {
            JSONObject(body).optString("detail", fallback).ifBlank { fallback }
        } catch (_: Exception) {
            fallback
        }
    }

    suspend fun pair(pairingSecret: String, deviceName: String): PairedPcInfo =
        withContext(Dispatchers.IO) {
            val payload = JSONObject().apply {
                put("pairing_secret", pairingSecret)
                put("device_name", deviceName)
                put("android_version", "Android ${Build.VERSION.RELEASE}")
            }
            val req = Request.Builder()
                .url("$baseUrl/api/pair")
                .post(payload.toString().toRequestBody(jsonMedia))
                .build()

            client.newCall(req).execute().use { resp ->
                val text = resp.body?.string().orEmpty()
                if (!resp.isSuccessful) {
                    throw IOException(parseError(text, "Pairing failed (HTTP ${resp.code})."))
                }
                val json = JSONObject(text)
                PairedPcInfo(
                    host = host,
                    port = port,
                    certFingerprint = json.getString("cert_fingerprint").lowercase(),
                    pcName = json.getString("pc_name"),
                    deviceId = json.getString("device_id"),
                    authToken = json.getString("auth_token"),
                    chunkSizeBytes = json.optInt("chunk_size_bytes", 2 * 1024 * 1024),
                    defaultDestinationLabel = json.optString("default_destination_label", "SafeDE PC")
                )
            }
        }

    suspend fun getDestinations(): List<DestinationOption> = withContext(Dispatchers.IO) {
        val req = Request.Builder()
            .url("$baseUrl/api/destinations")
            .withAuth()
            .get()
            .build()
        client.newCall(req).execute().use { resp ->
            val text = resp.body?.string().orEmpty()
            if (!resp.isSuccessful) {
                throw IOException(parseError(text, "Cannot fetch destinations (HTTP ${resp.code})."))
            }
            val arr = JSONArray(text)
            buildList {
                for (i in 0 until arr.length()) {
                    val o = arr.getJSONObject(i)
                    add(
                        DestinationOption(
                            destinationId = o.getString("destination_id"),
                            label = o.getString("label"),
                            kind = o.getString("kind"),
                            available = o.getBoolean("available"),
                            freeBytes = o.optLong("free_bytes", 0L),
                            totalBytes = o.optLong("total_bytes", 0L),
                            filesystem = o.optString("filesystem", "Unknown")
                        )
                    )
                }
            }
        }
    }

    suspend fun checkStatus(): Pair<Boolean, String> = withContext(Dispatchers.IO) {
        val req = Request.Builder()
            .url("$baseUrl/api/status")
            .withAuth()
            .get()
            .build()
        client.newCall(req).execute().use { resp ->
            val text = resp.body?.string().orEmpty()
            if (!resp.isSuccessful) {
                return@withContext false to parseError(text, "Disconnected (HTTP ${resp.code})")
            }
            val obj = JSONObject(text)
            val avail = obj.optBoolean("default_destination_available", false)
            val pcName = obj.optString("pc_name", host)
            val msg = if (avail) "Connected to $pcName" else "Connected to $pcName (choose PC folder)"
            true to msg
        }
    }

    suspend fun createTransfer(
        file: PhoneFileItem,
        expectedSha256: String,
        destinationId: String
    ): CreateTransferApiResult = withContext(Dispatchers.IO) {
        val payload = JSONObject().apply {
            put("filename", file.displayName)
            put("file_size", file.sizeBytes)
            put("expected_sha256", expectedSha256)
            put("category_hint", file.category.label)
            put("source_relative_path", file.relativePath)
            put("source_uri_id", file.stableId)
            put("source_last_modified", file.lastModifiedMillis)
            put("mime_type", file.mimeType)
            put("destination_id", destinationId)
            put("connection_method", "Wi-Fi")
        }
        val req = Request.Builder()
            .url("$baseUrl/api/transfers")
            .withAuth()
            .post(payload.toString().toRequestBody(jsonMedia))
            .build()

        client.newCall(req).execute().use { resp ->
            val text = resp.body?.string().orEmpty()
            if (!resp.isSuccessful) {
                throw IOException(parseError(text, "Transfer rejected (HTTP ${resp.code})."))
            }
            val o = JSONObject(text)
            CreateTransferApiResult(
                transferId = o.getString("transfer_id"),
                status = o.getString("status"),
                verified = o.getBoolean("verified"),
                duplicate = o.optBoolean("duplicate", false),
                destinationLabel = o.optString("destination_label", "SafeDE PC"),
                destinationPath = o.optString("destination_path").takeIf { it.isNotBlank() && it != "null" }
            )
        }
    }

    suspend fun uploadChunk(
        transferId: String,
        offset: Long,
        data: ByteArray,
        length: Int
    ): Long = withContext(Dispatchers.IO) {
        val body = data.toRequestBody(octetMedia, 0, length)
        val req = Request.Builder()
            .url("$baseUrl/api/transfers/$transferId/chunks")
            .withAuth()
            .header("X-Chunk-Offset", offset.toString())
            .put(body)
            .build()

        client.newCall(req).execute().use { resp ->
            val text = resp.body?.string().orEmpty()
            if (!resp.isSuccessful) {
                throw IOException(parseError(text, "Chunk upload failed (HTTP ${resp.code})."))
            }
            JSONObject(text).getLong("next_offset")
        }
    }

    suspend fun completeTransfer(transferId: String): CompleteTransferApiResult =
        withContext(Dispatchers.IO) {
            val req = Request.Builder()
                .url("$baseUrl/api/transfers/$transferId/complete")
                .withAuth()
                .post("{}".toRequestBody(jsonMedia))
                .build()
            client.newCall(req).execute().use { resp ->
                val text = resp.body?.string().orEmpty()
                if (!resp.isSuccessful) {
                    throw IOException(parseError(text, "Verification request failed (HTTP ${resp.code})."))
                }
                val o = JSONObject(text)
                CompleteTransferApiResult(
                    transferId = o.getString("transfer_id"),
                    status = o.getString("status"),
                    verified = o.getBoolean("verified"),
                    duplicate = o.optBoolean("duplicate", false),
                    sha256Match = o.optBoolean("sha256_match", false),
                    sizeMatch = o.optBoolean("size_match", false),
                    destinationReadable = o.optBoolean("destination_readable", false),
                    destinationPath = o.optString("destination_path").takeIf { it.isNotBlank() && it != "null" },
                    destinationLabel = o.optString("destination_label", "SafeDE PC"),
                    errorMessage = o.optString("error_message").takeIf { it.isNotBlank() && it != "null" }
                )
            }
        }

    suspend fun cancelTransfer(transferId: String) = withContext(Dispatchers.IO) {
        val req = Request.Builder()
            .url("$baseUrl/api/transfers/$transferId/cancel")
            .withAuth()
            .post("{}".toRequestBody(jsonMedia))
            .build()
        runCatching { client.newCall(req).execute().close() }
    }

    suspend fun reverifyTransfer(transferId: String): ReverifyApiResult =
        withContext(Dispatchers.IO) {
            val req = Request.Builder()
                .url("$baseUrl/api/transfers/$transferId/reverify")
                .withAuth()
                .post("{}".toRequestBody(jsonMedia))
                .build()
            client.newCall(req).execute().use { resp ->
                val text = resp.body?.string().orEmpty()
                if (!resp.isSuccessful) {
                    return@withContext ReverifyApiResult(
                        safeToDelete = false,
                        verified = false,
                        sha256Match = false,
                        destinationExists = false,
                        reason = parseError(text, "Could not reach PC to re-verify file.")
                    )
                }
                val o = JSONObject(text)
                ReverifyApiResult(
                    safeToDelete = o.getBoolean("safe_to_delete"),
                    verified = o.getBoolean("verified"),
                    sha256Match = o.optBoolean("sha256_match", false),
                    destinationExists = o.optBoolean("destination_exists", false),
                    reason = o.optString("reason", "Verification failed.")
                )
            }
        }

    suspend fun reportDeletionResult(
        transferId: String,
        outcome: DeletionOutcome,
        freedBytes: Long,
        message: String?
    ) = withContext(Dispatchers.IO) {
        val payload = JSONObject().apply {
            put("status", outcome.apiValue)
            put("freed_bytes", if (outcome == DeletionOutcome.DELETED) freedBytes else 0L)
            put("message", message ?: "")
        }
        val req = Request.Builder()
            .url("$baseUrl/api/transfers/$transferId/deletion-result")
            .withAuth()
            .post(payload.toString().toRequestBody(jsonMedia))
            .build()
        runCatching { client.newCall(req).execute().close() }
    }
}
