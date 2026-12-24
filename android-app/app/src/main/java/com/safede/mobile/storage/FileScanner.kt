package com.safede.mobile.storage

import android.content.ContentResolver
import android.content.ContentUris
import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.os.StatFs
import android.provider.MediaStore
import android.provider.OpenableColumns
import android.util.LruCache
import android.util.Size
import androidx.documentfile.provider.DocumentFile
import com.safede.mobile.model.FileCategory
import com.safede.mobile.model.PhoneFileItem
import com.safede.mobile.model.StorageSummary
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/**
 * Scans accessible internal shared storage using MediaStore and Storage Access Framework.
 * Respects scoped storage: never accesses private app data or WhatsApp chat databases.
 */
class FileScanner(private val context: Context) {

    private val resolver: ContentResolver = context.contentResolver
    private val thumbCache = LruCache<String, Bitmap>(48)

    fun getInternalStorageSummary(): StorageSummary {
        return try {
            val stat = StatFs(Environment.getDataDirectory().path)
            StorageSummary(
                totalBytes = stat.totalBytes,
                availableBytes = stat.availableBytes
            )
        } catch (_: Exception) {
            StorageSummary(0L, 0L)
        }
    }

    suspend fun loadCategory(category: FileCategory): List<PhoneFileItem> =
        withContext(Dispatchers.IO) {
            when (category) {
                FileCategory.PHOTOS -> queryMediaStore(
                    MediaStore.Images.Media.EXTERNAL_CONTENT_URI,
                    FileCategory.PHOTOS,
                    excludeWhatsApp = true
                )
                FileCategory.VIDEOS -> queryMediaStore(
                    MediaStore.Video.Media.EXTERNAL_CONTENT_URI,
                    FileCategory.VIDEOS,
                    excludeWhatsApp = true
                )
                FileCategory.AUDIO -> queryMediaStore(
                    MediaStore.Audio.Media.EXTERNAL_CONTENT_URI,
                    FileCategory.AUDIO,
                    excludeWhatsApp = true
                )
                FileCategory.WHATSAPP -> queryWhatsAppMedia()
                FileCategory.DOWNLOADS -> queryDownloads()
                FileCategory.DOCUMENTS -> queryDocuments()
                FileCategory.OTHER -> emptyList()
            }
        }

    private fun queryMediaStore(
        collection: Uri,
        defaultCategory: FileCategory,
        excludeWhatsApp: Boolean
    ): List<PhoneFileItem> {
        val items = mutableListOf<PhoneFileItem>()
        val projection = buildList {
            add(MediaStore.MediaColumns._ID)
            add(MediaStore.MediaColumns.DISPLAY_NAME)
            add(MediaStore.MediaColumns.SIZE)
            add(MediaStore.MediaColumns.DATE_MODIFIED)
            add(MediaStore.MediaColumns.MIME_TYPE)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                add(MediaStore.MediaColumns.RELATIVE_PATH)
            }
        }.toTypedArray()

        val sortOrder = "${MediaStore.MediaColumns.DATE_MODIFIED} DESC"
        runCatching {
            resolver.query(collection, projection, null, null, sortOrder)?.use { cursor ->
                val idCol = cursor.getColumnIndexOrThrow(MediaStore.MediaColumns._ID)
                val nameCol = cursor.getColumnIndexOrThrow(MediaStore.MediaColumns.DISPLAY_NAME)
                val sizeCol = cursor.getColumnIndexOrThrow(MediaStore.MediaColumns.SIZE)
                val modCol = cursor.getColumnIndexOrThrow(MediaStore.MediaColumns.DATE_MODIFIED)
                val mimeCol = cursor.getColumnIndexOrThrow(MediaStore.MediaColumns.MIME_TYPE)
                val relCol = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                    cursor.getColumnIndex(MediaStore.MediaColumns.RELATIVE_PATH)
                } else -1

                while (cursor.moveToNext()) {
                    val id = cursor.getLong(idCol)
                    val name = cursor.getString(nameCol) ?: continue
                    val size = cursor.getLong(sizeCol)
                    if (size <= 0L) continue
                    val modSec = cursor.getLong(modCol)
                    val mime = cursor.getString(mimeCol) ?: "application/octet-stream"
                    val relPath = if (relCol >= 0) cursor.getString(relCol) else null
                    val isWa = isWhatsAppRelativePath(relPath)
                    if (excludeWhatsApp && isWa) continue

                    val uri = ContentUris.withAppendedId(collection, id)
                    items.add(
                        PhoneFileItem(
                            uri = uri,
                            stableId = "ms:${collection.lastPathSegment}:$id",
                            displayName = name,
                            sizeBytes = size,
                            lastModifiedMillis = modSec * 1000L,
                            mimeType = mime,
                            relativePath = relPath?.let { "$it$name" },
                            category = if (isWa) FileCategory.WHATSAPP else defaultCategory,
                            isMediaStore = true
                        )
                    )
                }
            }
        }
        return items
    }

    private fun queryWhatsAppMedia(): List<PhoneFileItem> {
        val result = mutableListOf<PhoneFileItem>()
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            val all = queryMediaStore(
                MediaStore.Files.getContentUri("external"),
                FileCategory.WHATSAPP,
                excludeWhatsApp = false
            )
            result.addAll(all.filter { isWhatsAppRelativePath(it.relativePath) })
        }
        return result.sortedByDescending { it.lastModifiedMillis }
    }

    private fun queryDownloads(): List<PhoneFileItem> {
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            queryMediaStore(
                MediaStore.Downloads.EXTERNAL_CONTENT_URI,
                FileCategory.DOWNLOADS,
                excludeWhatsApp = true
            )
        } else {
            emptyList()
        }
    }

    private fun queryDocuments(): List<PhoneFileItem> {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q) return emptyList()
        val files = queryMediaStore(
            MediaStore.Files.getContentUri("external"),
            FileCategory.DOCUMENTS,
            excludeWhatsApp = true
        )
        return files.filter { item ->
            val m = item.mimeType.lowercase()
            val n = item.displayName.lowercase()
            m.startsWith("application/pdf") ||
                m.startsWith("text/") ||
                m.contains("word") ||
                m.contains("excel") ||
                m.contains("spreadsheet") ||
                m.contains("presentation") ||
                n.endsWith(".pdf") ||
                n.endsWith(".doc") ||
                n.endsWith(".docx") ||
                n.endsWith(".xls") ||
                n.endsWith(".xlsx") ||
                n.endsWith(".ppt") ||
                n.endsWith(".pptx") ||
                n.endsWith(".txt")
        }
    }

    /**
     * Converts user-picked SAF URIs (including WhatsApp folders granted by the user)
     * into PhoneFileItem entries using ContentResolver metadata.
     */
    fun itemsFromSafUris(uris: List<Uri>, defaultCategory: FileCategory = FileCategory.DOCUMENTS): List<PhoneFileItem> {
        return uris.mapNotNull { uri ->
            runCatching {
                val doc = DocumentFile.fromSingleUri(context, uri)
                var name = doc?.name
                var size = doc?.length() ?: 0L
                val mime = resolver.getType(uri) ?: "application/octet-stream"
                val mod = doc?.lastModified() ?: 0L

                resolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE), null, null, null)
                    ?.use { cursor ->
                        if (cursor.moveToFirst()) {
                            val nameIdx = cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME)
                            val sizeIdx = cursor.getColumnIndex(OpenableColumns.SIZE)
                            if (nameIdx >= 0) name = cursor.getString(nameIdx) ?: name
                            if (sizeIdx >= 0 && !cursor.isNull(sizeIdx)) size = cursor.getLong(sizeIdx)
                        }
                    }

                val safeName = name ?: return@runCatching null
                val rel = uri.lastPathSegment
                val cat = if (isWhatsAppRelativePath(rel)) FileCategory.WHATSAPP else defaultCategory
                PhoneFileItem(
                    uri = uri,
                    stableId = "saf:$uri",
                    displayName = safeName,
                    sizeBytes = size,
                    lastModifiedMillis = mod,
                    mimeType = mime,
                    relativePath = rel,
                    category = cat,
                    isMediaStore = false
                )
            }.getOrNull()
        }
    }

    suspend fun loadThumbnail(item: PhoneFileItem): Bitmap? = withContext(Dispatchers.IO) {
        thumbCache.get(item.stableId)?.let { return@withContext it }
        if (!item.mimeType.startsWith("image/") && !item.mimeType.startsWith("video/")) {
            return@withContext null
        }
        val bmp = runCatching {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                resolver.loadThumbnail(item.uri, Size(144, 144), null)
            } else {
                val opts = BitmapFactory.Options().apply { inSampleSize = 4 }
                resolver.openInputStream(item.uri)?.use { BitmapFactory.decodeStream(it, null, opts) }
            }
        }.getOrNull()
        if (bmp != null) {
            thumbCache.put(item.stableId, bmp)
        }
        bmp
    }

    companion object {
        fun isWhatsAppRelativePath(path: String?): Boolean {
            if (path.isNullOrBlank()) return false
            val norm = path.replace('\\', '/').lowercase()
            return norm.contains("android/media/com.whatsapp/whatsapp/media/") ||
                norm.contains("android/media/com.whatsapp.w4b/whatsapp business/media/") ||
                norm.contains("whatsapp/media/")
        }
    }
}
