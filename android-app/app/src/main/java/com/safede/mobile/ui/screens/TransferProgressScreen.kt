package com.safede.mobile.ui.screens

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.FilterChip
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.safede.mobile.model.TransferState
import com.safede.mobile.model.formatBytes
import com.safede.mobile.ui.SafeDEUiState

@Composable
fun TransferProgressScreen(
    state: SafeDEUiState,
    onSelectDestination: (String) -> Unit,
    onStartTransfer: () -> Unit,
    onCancel: () -> Unit,
    onRetryFailed: () -> Unit,
    onGoFreeSpace: () -> Unit
) {
    val completed = state.jobs.count { it.state == TransferState.COMPLETED && it.verified }
    val failed = state.jobs.count { it.state == TransferState.FAILED || it.state == TransferState.INTERRUPTED }
    val remaining = state.jobs.size - completed - failed

    Column(
        modifier = Modifier.fillMaxSize().padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp)
    ) {
        Text("Transfer Files", style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold)
        Text(
            "Destination PC: ${state.pairedPc?.pcName ?: "Not connected"} — Originals stay safely on your phone during transfer.",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant
        )

        // Destination selector (PC folder or connected USB drive)
        if (state.destinations.isNotEmpty()) {
            LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                items(state.destinations, key = { it.destinationId }) { dest ->
                    FilterChip(
                        selected = state.selectedDestinationId == dest.destinationId,
                        onClick = { onSelectDestination(dest.destinationId) },
                        label = { Text("${dest.label} (${formatBytes(dest.freeBytes)} free)") }
                    )
                }
            }
        }

        // Summary counts
        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
            Text("Verified: $completed", color = MaterialTheme.colorScheme.secondary, fontWeight = FontWeight.SemiBold)
            Text("Failed: $failed", color = MaterialTheme.colorScheme.error, fontWeight = FontWeight.SemiBold)
            Text("Remaining: $remaining")
        }

        // Action Buttons
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
            Button(
                onClick = onStartTransfer,
                enabled = !state.isTransferring && state.pairedPc != null && state.jobs.isNotEmpty(),
                modifier = Modifier.weight(1f),
                shape = RoundedCornerShape(12.dp)
            ) {
                Text("Start Transfer")
            }
            if (state.isTransferring) {
                Button(
                    onClick = onCancel,
                    colors = ButtonDefaults.buttonColors(containerColor = MaterialTheme.colorScheme.error),
                    modifier = Modifier.weight(1f),
                    shape = RoundedCornerShape(12.dp)
                ) {
                    Text("Cancel")
                }
            } else if (failed > 0) {
                OutlinedButton(
                    onClick = onRetryFailed,
                    modifier = Modifier.weight(1f),
                    shape = RoundedCornerShape(12.dp)
                ) {
                    Text("Retry Failed")
                }
            }
        }

        if (state.verifiedEligibleForDelete.isNotEmpty() && !state.isTransferring) {
            OutlinedButton(
                onClick = onGoFreeSpace,
                modifier = Modifier.fillMaxWidth(),
                shape = RoundedCornerShape(12.dp)
            ) {
                Text("Review ${state.verifiedEligibleForDelete.size} Verified Files to Free Space")
            }
        }

        LazyColumn(
            modifier = Modifier.weight(1f),
            contentPadding = PaddingValues(vertical = 4.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp)
        ) {
            items(state.jobs, key = { it.localId }) { job ->
                val pct = if (job.file.sizeBytes > 0) {
                    (job.bytesSent.toFloat() / job.file.sizeBytes.toFloat()).coerceIn(0f, 1f)
                } else 1f
                Card(
                    modifier = Modifier.fillMaxWidth(),
                    shape = RoundedCornerShape(12.dp),
                    colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)
                ) {
                    Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        Text(job.file.displayName, fontWeight = FontWeight.SemiBold)
                        LinearProgressIndicator(
                            progress = { if (job.state == TransferState.COMPLETED) 1f else pct },
                            modifier = Modifier.fillMaxWidth().height(7.dp)
                        )
                        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                            Text(
                                "${job.state.label}${if (job.verified) " ✓" else ""}",
                                style = MaterialTheme.typography.bodySmall,
                                color = if (job.verified) MaterialTheme.colorScheme.secondary else MaterialTheme.colorScheme.onSurfaceVariant
                            )
                            Text(
                                if (job.speedBytesPerSec > 0) "${formatBytes(job.speedBytesPerSec)}/s" else formatBytes(job.file.sizeBytes),
                                style = MaterialTheme.typography.bodySmall
                            )
                        }
                        job.errorMessage?.let {
                            Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
                        }
                    }
                }
            }
        }
    }
}
