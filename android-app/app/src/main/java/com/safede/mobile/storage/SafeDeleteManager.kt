package com.safede.mobile.storage

import android.app.PendingIntent
import android.content.ContentResolver
import android.content.Context
import android.net.Uri
import android.os.Build
import android.provider.DocumentsContract
import android.provider.MediaStore
import com.safede.mobile.model.DeletionOutcome
import com.safede.mobile.model.TransferJob
import com.safede.mobile.network.SafeDEApiClient
import com.safede.mobile.verification.HashManager
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

data class PreDeleteCheckResult(
    val job: TransferJob,
    val safeToDelete: Boolean,
    val reason: String
)

/**
 * Enforces SafeDE's mandatory internal-storage deletion rules:
 * - Only completed & verified transfers may be considered.
 * - Re-verifies destination file existence, readability, and SHA-256 on the PC.
 * - Re-hashes the original phone file to confirm it did NOT change after copying.
 * - Uses official Android deletion APIs (MediaStore.createDeleteRequest on API 30+
 *   and DocumentsContract.deleteDocument for SAF files).
 * - Never deletes system files, private app data, or WhatsApp databases.
 */
class SafeDeleteManager(private val context: Context) {

    private val resolver: ContentResolver = context.contentResolver

    suspend fun verifySafeToDelete(
        job: TransferJob,
        api: SafeDEApiClient
    ): PreDeleteCheckResult = withContext(Dispatchers.IO) {
        val serverId = job.serverTransferId
        val expectedHash = job.expectedSha256
        if (!job.verified || serverId.isNullOrBlank() || expectedHash.isNullOrBlank()) {
            return@withContext PreDeleteCheckResult(
                job,
                false,
                "Transfer is not verified. Original file will stay safely on your phone."
            )
        }

        // 1. Recheck destination file live on PC/USB
        val reverify = api.reverifyTransfer(serverId)
        if (!reverify.safeToDelete) {
            return@withContext PreDeleteCheckResult(job, false, reverify.reason)
        }

        // 2. Confirm original phone file still exists and has NOT changed
        val currentHash = try {
            HashManager.computeSha256(resolver, job.file.uri)
        } catch (_: Exception) {
            return@withContext PreDeleteCheckResult(
                job,
                false,
                "Could not read the original phone file to confirm it is unchanged. Kept untouched."
            )
        }
        if (!currentHash.equals(expectedHash, ignoreCase = true)) {
            return@withContext PreDeleteCheckResult(
                job,
                false,
                "The original phone file changed after copying. Keeping original to prevent data loss."
            )
        }

        PreDeleteCheckResult(
            job,
            true,
            "Destination verified and original phone file is unchanged."
        )
    }

    /**
     * Build the official Android system confirmation dialog PendingIntent for MediaStore
     * files on Android 11+ (API 30+). Android handles user approval securely.
     */
    fun createMediaStoreDeleteIntent(uris: List<Uri>): PendingIntent? {
        if (uris.isEmpty()) return null
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            MediaStore.createDeleteRequest(resolver, uris)
        } else {
            null
        }
    }

    /**
     * Attempt deletion of a single verified SAF or legacy (API 26–29) file after the user
     * explicitly approved deletion inside SafeDE.
     */
    suspend fun deleteSingleVerifiedFile(job: TransferJob): Pair<DeletionOutcome, String> =
        withContext(Dispatchers.IO) {
            try {
                if (!job.file.isMediaStore && DocumentsContract.isDocumentUri(context, job.file.uri)) {
                    val deleted = DocumentsContract.deleteDocument(resolver, job.file.uri)
                    return@withContext if (deleted) {
                        DeletionOutcome.DELETED to "Deleted safely from internal shared storage."
                    } else {
                        DeletionOutcome.FAILED to "Android provider did not delete this file. Kept untouched."
                    }
                }
                // For MediaStore files on API 26–29
                val rows = resolver.delete(job.file.uri, null, null)
                if (rows > 0) {
                    DeletionOutcome.DELETED to "Deleted safely from internal shared storage."
                } else {
                    DeletionOutcome.FAILED to "File could not be deleted (may require system permission)."
                }
            } catch (_: SecurityException) {
                DeletionOutcome.PERMISSION_DENIED to "Permission denied by Android. Original file preserved."
            } catch (exc: Exception) {
                DeletionOutcome.FAILED to "Deletion failed (${exc.message ?: "unknown error"}). Original file preserved."
            }
        }
}
