package com.safede.mobile.verification

import android.content.ContentResolver
import android.net.Uri
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.withContext
import java.security.MessageDigest
import kotlin.coroutines.coroutineContext

/**
 * Streaming SHA-256 calculator using bounded buffers so large videos never
 * exhaust mobile RAM.
 */
object HashManager {

    private const val BUFFER_SIZE = 256 * 1024 // 256 KiB bounded buffer

    suspend fun computeSha256(
        contentResolver: ContentResolver,
        uri: Uri
    ): String = withContext(Dispatchers.IO) {
        val digest = MessageDigest.getInstance("SHA-256")
        val buffer = ByteArray(BUFFER_SIZE)
        contentResolver.openInputStream(uri)?.use { stream ->
            while (true) {
                coroutineContext.ensureActive()
                val read = stream.read(buffer)
                if (read <= 0) break
                digest.update(buffer, 0, read)
            }
        } ?: throw IllegalStateException("Unable to open file for SHA-256 verification.")

        digest.digest().joinToString("") { "%02x".format(it) }
    }
}
