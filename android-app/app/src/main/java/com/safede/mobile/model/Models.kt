package com.safede.mobile.model

import android.net.Uri

enum class FileCategory(val label: String) {
    PHOTOS("Photos"),
    VIDEOS("Videos"),
    DOCUMENTS("Documents"),
    DOWNLOADS("Downloads"),
    WHATSAPP("WhatsApp Media"),
    AUDIO("Audio"),
    OTHER("Other")
}

enum class TransferState(val label: String) {
    WAITING("Waiting"),
    HASHING("Security Check"),
    SENDING("Sending"),
    VERIFYING("Verifying"),
    COMPLETED("Verified"),
    INTERRUPTED("Interrupted"),
    FAILED("Failed"),
    CANCELLED("Cancelled")
}

enum class DeletionOutcome(val apiValue: String, val label: String) {
    NOT_REQUESTED("Not Requested", "Not Requested"),
    DELETED("Deleted", "Deleted"),
    TRASHED("Moved to Trash", "Moved to Trash"),
    KEPT("Kept on Phone", "Kept on Phone"),
    PERMISSION_DENIED("Permission Denied", "Permission Denied"),
    FAILED("Delete Failed", "Delete Failed"),
    UNSUPPORTED("Unsupported", "Unsupported")
}

data class PhoneFileItem(
    val uri: Uri,
    val stableId: String,
    val displayName: String,
    val sizeBytes: Long,
    val lastModifiedMillis: Long,
    val mimeType: String,
    val relativePath: String?,
    val category: FileCategory,
    val isMediaStore: Boolean
)

data class PairedPcInfo(
    val host: String,
    val port: Int,
    val certFingerprint: String,
    val pcName: String,
    val deviceId: String,
    val authToken: String,
    val chunkSizeBytes: Int,
    val defaultDestinationLabel: String
)

data class DestinationOption(
    val destinationId: String,
    val label: String,
    val kind: String,
    val available: Boolean,
    val freeBytes: Long,
    val totalBytes: Long,
    val filesystem: String
)

data class TransferJob(
    val localId: String,
    val file: PhoneFileItem,
    val destinationId: String,
    val destinationLabel: String,
    val serverTransferId: String? = null,
    val expectedSha256: String? = null,
    val bytesSent: Long = 0L,
    val speedBytesPerSec: Long = 0L,
    val state: TransferState = TransferState.WAITING,
    val verified: Boolean = false,
    val duplicate: Boolean = false,
    val errorMessage: String? = null,
    val destinationPath: String? = null,
    val deletionOutcome: DeletionOutcome = DeletionOutcome.NOT_REQUESTED
)

data class StorageSummary(
    val totalBytes: Long,
    val availableBytes: Long
) {
    val usedBytes: Long get() = (totalBytes - availableBytes).coerceAtLeast(0L)
    val usedFraction: Float
        get() = if (totalBytes > 0) (usedBytes.toFloat() / totalBytes.toFloat()).coerceIn(0f, 1f) else 0f
}

fun formatBytes(bytes: Long): String {
    val safe = bytes.coerceAtLeast(0L).toDouble()
    val units = arrayOf("B", "KB", "MB", "GB", "TB")
    var value = safe
    var idx = 0
    while (value >= 1024.0 && idx < units.lastIndex) {
        value /= 1024.0
        idx++
    }
    return if (idx == 0) "${value.toLong()} B" else String.format("%.1f %s", value, units[idx])
}
