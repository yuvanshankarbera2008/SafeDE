package com.safede.mobile.ui.screens

import android.graphics.Bitmap
import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Add
import androidx.compose.material.icons.rounded.InsertDriveFile
import androidx.compose.material.icons.rounded.Search
import androidx.compose.material3.Button
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.safede.mobile.model.FileCategory
import com.safede.mobile.model.PhoneFileItem
import com.safede.mobile.model.formatBytes
import com.safede.mobile.storage.FileScanner
import com.safede.mobile.ui.SafeDEUiState

private val BROWSER_CATEGORIES = listOf(
    FileCategory.PHOTOS,
    FileCategory.VIDEOS,
    FileCategory.DOCUMENTS,
    FileCategory.DOWNLOADS,
    FileCategory.WHATSAPP,
    FileCategory.AUDIO
)

@Composable
fun FileBrowserScreen(
    state: SafeDEUiState,
    fileScanner: FileScanner,
    hasPermission: Boolean,
    onRequestPermissions: () -> Unit,
    onSelectCategory: (FileCategory) -> Unit,
    onAddSafFiles: (List<Uri>) -> Unit,
    onToggleFile: (String) -> Unit,
    onSelectAll: () -> Unit,
    onClearSelection: () -> Unit,
    onProceedToTransfer: () -> Unit
) {
    var search by remember { mutableStateOf("") }
    var sortNewest by remember { mutableStateOf(true) }

    val safPicker = rememberLauncherForActivityResult(
        ActivityResultContracts.OpenMultipleDocuments()
    ) { uris ->
        onAddSafFiles(uris)
    }

    val filteredFiles = remember(state.files, search, sortNewest) {
        val list = state.files.filter {
            search.isBlank() || it.displayName.contains(search.trim(), ignoreCase = true)
        }
        if (sortNewest) list.sortedByDescending { it.lastModifiedMillis }
        else list.sortedBy { it.displayName.lowercase() }
    }

    Column(modifier = Modifier.fillMaxSize()) {
        Column(modifier = Modifier.padding(horizontal = 16.dp, vertical = 12.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Text("Internal Storage Browser", style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold)

            if (!hasPermission) {
                Button(onClick = onRequestPermissions, modifier = Modifier.fillMaxWidth()) {
                    Text("Grant Media Permission")
                }
            }

            LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                items(BROWSER_CATEGORIES) { cat ->
                    FilterChip(
                        selected = state.activeCategory == cat,
                        onClick = { onSelectCategory(cat) },
                        label = { Text(cat.label) }
                    )
                }
            }

            if (state.activeCategory == FileCategory.WHATSAPP) {
                Text(
                    "WhatsApp Note: SafeDE only reads accessible shared WhatsApp media (never private chat databases). Deleting local media may make it unavailable in old chats.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }

            OutlinedTextField(
                value = search,
                onValueChange = { search = it },
                leadingIcon = { Icon(Icons.Rounded.Search, contentDescription = null) },
                placeholder = { Text("Search file name...") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth()
            )

            Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                OutlinedButton(onClick = onSelectAll) { Text("Select All") }
                OutlinedButton(onClick = onClearSelection) { Text("Clear") }
                OutlinedButton(onClick = { sortNewest = !sortNewest }) {
                    Text(if (sortNewest) "Newest" else "Name A–Z")
                }
                OutlinedButton(onClick = { safPicker.launch(arrayOf("*/*")) }) {
                    Icon(Icons.Rounded.Add, contentDescription = null, modifier = Modifier.size(18.dp))
                    Text("Pick")
                }
            }
        }

        if (state.isLoadingFiles) {
            Box(modifier = Modifier.weight(1f).fillMaxWidth(), contentAlignment = Alignment.Center) {
                CircularProgressIndicator()
            }
        } else if (filteredFiles.isEmpty()) {
            Box(modifier = Modifier.weight(1f).fillMaxWidth().padding(24.dp), contentAlignment = Alignment.Center) {
                Text(
                    "No accessible files found here. Tap 'Pick' to choose documents or WhatsApp media via Android's file picker.",
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }
        } else {
            LazyColumn(
                modifier = Modifier.weight(1f),
                contentPadding = PaddingValues(horizontal = 16.dp, vertical = 6.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp)
            ) {
                items(filteredFiles, key = { it.stableId }) { item ->
                    val isSelected = item.stableId in state.selectedFileIds
                    FileRow(
                        item = item,
                        selected = isSelected,
                        fileScanner = fileScanner,
                        onToggle = { onToggleFile(item.stableId) }
                    )
                }
            }
        }

        // Bottom selection summary bar
        Surface(tonalElevation = 4.dp, modifier = Modifier.fillMaxWidth()) {
            Row(
                modifier = Modifier.padding(16.dp).fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween
            ) {
                Column {
                    Text("${state.selectedFileIds.size} selected", fontWeight = FontWeight.Bold)
                    Text(
                        formatBytes(state.selectedTotalBytes),
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.secondary
                    )
                }
                Button(
                    onClick = onProceedToTransfer,
                    enabled = state.selectedFileIds.isNotEmpty(),
                    shape = RoundedCornerShape(12.dp)
                ) {
                    Text("Queue Transfer")
                }
            }
        }
    }
}

@Composable
private fun FileRow(
    item: PhoneFileItem,
    selected: Boolean,
    fileScanner: FileScanner,
    onToggle: () -> Unit
) {
    var thumb by remember(item.stableId) { mutableStateOf<Bitmap?>(null) }
    LaunchedEffect(item.stableId) {
        thumb = fileScanner.loadThumbnail(item)
    }

    Surface(
        shape = RoundedCornerShape(12.dp),
        color = MaterialTheme.colorScheme.surface,
        modifier = Modifier.fillMaxWidth().clickable(onClick = onToggle)
    ) {
        Row(
            modifier = Modifier.padding(10.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(10.dp)
        ) {
            Checkbox(checked = selected, onCheckedChange = { onToggle() })
            Box(
                modifier = Modifier
                    .size(48.dp)
                    .clip(RoundedCornerShape(8.dp))
                    .background(MaterialTheme.colorScheme.surfaceVariant),
                contentAlignment = Alignment.Center
            ) {
                val bmp = thumb
                if (bmp != null) {
                    Image(
                        bitmap = bmp.asImageBitmap(),
                        contentDescription = null,
                        contentScale = ContentScale.Crop,
                        modifier = Modifier.fillMaxSize()
                    )
                } else {
                    Icon(Icons.Rounded.InsertDriveFile, contentDescription = null)
                }
            }
            Column(modifier = Modifier.weight(1f)) {
                Text(item.displayName, maxLines = 1, overflow = TextOverflow.Ellipsis, fontWeight = FontWeight.Medium)
                Text(
                    "${formatBytes(item.sizeBytes)} • ${item.category.label}",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }
        }
    }
}
