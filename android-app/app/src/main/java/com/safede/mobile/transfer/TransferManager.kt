package com.safede.mobile.transfer

import android.content.ContentResolver
import com.safede.mobile.model.TransferJob
import com.safede.mobile.model.TransferState
import com.safede.mobile.network.SafeDEApiClient
import com.safede.mobile.verification.HashManager
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.withContext
import kotlin.coroutines.coroutineContext

/**
 * Streams selected files in bounded chunks to SafeDE PC over pinned TLS.
 * Never deletes original files during transfer.
 */
class TransferManager(private val contentResolver: ContentResolver) {

    suspend fun transferFile(
        initialJob: TransferJob,
        api: SafeDEApiClient,
        chunkSizeBytes: Int,
        onUpdate: (TransferJob) -> Unit
    ): TransferJob = withContext(Dispatchers.IO) {
        var current = initialJob.copy(
            state = TransferState.HASHING,
            bytesSent = 0L,
            verified = false,
            errorMessage = null
        )
        onUpdate(current)

        val sha256 = try {
            HashManager.computeSha256(contentResolver, current.file.uri)
        } catch (ce: CancellationException) {
            current = current.copy(state = TransferState.CANCELLED, errorMessage = "Cancelled. Original preserved.")
            onUpdate(current)
            throw ce
        } catch (exc: Exception) {
            current = current.copy(
                state = TransferState.FAILED,
                errorMessage = "Could not read file: ${exc.message}"
            )
            onUpdate(current)
            return@withContext current
        }

        current = current.copy(expectedSha256 = sha256)
        onUpdate(current)

        val created = try {
            api.createTransfer(current.file, sha256, current.destinationId)
        } catch (exc: Exception) {
            current = current.copy(
                state = TransferState.FAILED,
                errorMessage = exc.message ?: "Transfer rejected by PC."
            )
            onUpdate(current)
            return@withContext current
        }

        current = current.copy(
            serverTransferId = created.transferId,
            destinationLabel = created.destinationLabel,
            destinationPath = created.destinationPath,
            duplicate = created.duplicate
        )

        // If PC already verified an identical SHA-256 copy, skip re-uploading bytes!
        if (created.duplicate && created.verified) {
            current = current.copy(
                bytesSent = current.file.sizeBytes,
                state = TransferState.COMPLETED,
                verified = true
            )
            onUpdate(current)
            return@withContext current
        }

        val safeChunkSize = chunkSizeBytes.coerceIn(256 * 1024, 4 * 1024 * 1024)
        val buffer = ByteArray(safeChunkSize)
        var offset = 0L
        var lastTickMs = System.currentTimeMillis()
        var bytesSinceTick = 0L

        current = current.copy(state = TransferState.SENDING)
        onUpdate(current)

        try {
            contentResolver.openInputStream(current.file.uri)?.use { stream ->
                while (true) {
                    coroutineContext.ensureActive()
                    val read = stream.read(buffer)
                    if (read <= 0) break

                    offset = api.uploadChunk(created.transferId, offset, buffer, read)
                    bytesSinceTick += read

                    val now = System.currentTimeMillis()
                    val elapsedMs = now - lastTickMs
                    val speed = if (elapsedMs >= 300) {
                        val bps = (bytesSinceTick * 1000L) / elapsedMs
                        lastTickMs = now
                        bytesSinceTick = 0L
                        bps
                    } else current.speedBytesPerSec

                    current = current.copy(bytesSent = offset, speedBytesPerSec = speed)
                    onUpdate(current)
                }
            } ?: throw IllegalStateException("Unable to read original file stream.")
        } catch (ce: CancellationException) {
            api.cancelTransfer(created.transferId)
            current = current.copy(
                state = TransferState.CANCELLED,
                verified = false,
                errorMessage = "Cancelled by user. Original phone file preserved."
            )
            onUpdate(current)
            throw ce
        } catch (exc: Exception) {
            current = current.copy(
                state = TransferState.INTERRUPTED,
                verified = false,
                errorMessage = "Transfer interrupted (${exc.message}). Original phone file preserved."
            )
            onUpdate(current)
            return@withContext current
        }

        current = current.copy(state = TransferState.VERIFYING, speedBytesPerSec = 0L)
        onUpdate(current)

        return@withContext try {
            val done = api.completeTransfer(created.transferId)
            if (done.verified && done.sha256Match && done.sizeMatch && done.destinationReadable) {
                current.copy(
                    state = TransferState.COMPLETED,
                    verified = true,
                    destinationPath = done.destinationPath,
                    destinationLabel = done.destinationLabel,
                    errorMessage = null
                )
            } else {
                val st = if (done.status == "Interrupted") TransferState.INTERRUPTED else TransferState.FAILED
                current.copy(
                    state = st,
                    verified = false,
                    errorMessage = done.errorMessage ?: "Verification failed. Original phone file preserved."
                )
            }
        } catch (exc: Exception) {
            current.copy(
                state = TransferState.INTERRUPTED,
                verified = false,
                errorMessage = "Could not verify copy (${exc.message}). Original phone file preserved."
            )
        }.also(onUpdate)
    }
}
