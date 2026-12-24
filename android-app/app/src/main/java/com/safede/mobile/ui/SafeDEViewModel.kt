package com.safede.mobile.ui

import android.app.Application
import android.app.PendingIntent
import android.net.Uri
import android.os.Build
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.safede.mobile.data.AppDatabase
import com.safede.mobile.data.PreferencesManager
import com.safede.mobile.data.TransferHistoryEntity
import com.safede.mobile.model.DeletionOutcome
import com.safede.mobile.model.DestinationOption
import com.safede.mobile.model.FileCategory
import com.safede.mobile.model.PairedPcInfo
import com.safede.mobile.model.PhoneFileItem
import com.safede.mobile.model.StorageSummary
import com.safede.mobile.model.TransferJob
import com.safede.mobile.model.TransferState
import com.safede.mobile.network.PairingParser
import com.safede.mobile.network.SafeDEApiClient
import com.safede.mobile.storage.FileScanner
import com.safede.mobile.storage.SafeDeleteManager
import com.safede.mobile.transfer.TransferManager
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import java.util.UUID

data class SafeDEUiState(
    val storage: StorageSummary = StorageSummary(0L, 0L),
    val pairedPc: PairedPcInfo? = null,
    val isConnected: Boolean = false,
    val connectionMessage: String = "Not connected to any PC",
    val isPairing: Boolean = false,
    val pairingError: String? = null,
    val destinations: List<DestinationOption> = emptyList(),
    val selectedDestinationId: String = "default",
    val activeCategory: FileCategory = FileCategory.PHOTOS,
    val files: List<PhoneFileItem> = emptyList(),
    val isLoadingFiles: Boolean = false,
    val selectedFileIds: Set<String> = emptySet(),
    val jobs: List<TransferJob> = emptyList(),
    val isTransferring: Boolean = false,
    val pendingDeleteJobs: List<TransferJob> = emptyList(),
    val deleteMessage: String? = null,
    val isCheckingDelete: Boolean = false
) {
    val selectedFiles: List<PhoneFileItem>
        get() = files.filter { it.stableId in selectedFileIds }

    val selectedTotalBytes: Long
        get() = selectedFiles.sumOf { it.sizeBytes }

    val verifiedEligibleForDelete: List<TransferJob>
        get() = jobs.filter {
            it.verified &&
                it.state == TransferState.COMPLETED &&
                it.deletionOutcome != DeletionOutcome.DELETED
        }
}

class SafeDEViewModel(application: Application) : AndroidViewModel(application) {

    private val prefs = PreferencesManager(application)
    private val db = AppDatabase.get(application)
    private val dao = db.transferDao()
    val fileScanner = FileScanner(application)
    private val transferManager = TransferManager(application.contentResolver)
    private val safeDeleteManager = SafeDeleteManager(application)

    private val _uiState = MutableStateFlow(
        SafeDEUiState(
            storage = fileScanner.getInternalStorageSummary(),
            pairedPc = prefs.getPairedPc()
        )
    )
    val uiState: StateFlow<SafeDEUiState> = _uiState.asStateFlow()

    val history: StateFlow<List<TransferHistoryEntity>> = dao.observeHistory()
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5000), emptyList())

    val totalFreedBytes: StateFlow<Long> = dao.observeTotalFreedBytes()
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5000), 0L)

    private var transferCoroutine: Job? = null
    private var apiClient: SafeDEApiClient? = null

    init {
        refreshStorage()
        _uiState.value.pairedPc?.let { pc ->
            apiClient = SafeDEApiClient(pc.host, pc.port, pc.certFingerprint, pc.authToken)
            checkConnection()
        }
    }

    fun refreshStorage() {
        _uiState.update { it.copy(storage = fileScanner.getInternalStorageSummary()) }
    }

    fun checkConnection() {
        val pc = _uiState.value.pairedPc ?: return
        val client = apiClient ?: SafeDEApiClient(pc.host, pc.port, pc.certFingerprint, pc.authToken).also {
            apiClient = it
        }
        viewModelScope.launch {
            runCatching { client.checkStatus() }
                .onSuccess { (ok, msg) ->
                    _uiState.update { it.copy(isConnected = ok, connectionMessage = msg) }
                    if (ok) refreshDestinations()
                }
                .onFailure { exc ->
                    _uiState.update {
                        it.copy(
                            isConnected = false,
                            connectionMessage = "PC unreachable: ${exc.message ?: "Check Wi-Fi"}"
                        )
                    }
                }
        }
    }

    fun refreshDestinations() {
        val client = apiClient ?: return
        viewModelScope.launch {
            runCatching { client.getDestinations() }
                .onSuccess { list ->
                    _uiState.update { state ->
                        val keep = state.selectedDestinationId.takeIf { id -> list.any { it.destinationId == id } }
                            ?: list.firstOrNull()?.destinationId
                            ?: "default"
                        state.copy(destinations = list, selectedDestinationId = keep)
                    }
                }
        }
    }

    fun selectDestination(destinationId: String) {
        _uiState.update { it.copy(selectedDestinationId = destinationId) }
    }

    fun pairWithQr(rawQr: String, onSuccess: () -> Unit) {
        val parsed = PairingParser.parseQr(rawQr)
        parsed.onFailure { err ->
            _uiState.update { it.copy(pairingError = err.message ?: "Invalid QR code.") }
            return
        }
        val payload = parsed.getOrThrow()
        pairInternal(payload.host, payload.port, payload.certFingerprint, payload.secret, onSuccess)
    }

    fun pairManually(host: String, portStr: String, fingerprint: String, pin: String, onSuccess: () -> Unit) {
        val port = portStr.trim().toIntOrNull()
        if (host.isBlank() || port == null || port !in 1024..65535) {
            _uiState.update { it.copy(pairingError = "Enter a valid PC IP address and port (default 8443).") }
            return
        }
        val cleanFp = fingerprint.replace(":", "").replace(" ", "").trim().lowercase()
        if (cleanFp.length != 64) {
            _uiState.update { it.copy(pairingError = "Enter the 64-character SHA-256 certificate fingerprint shown on SafeDE PC.") }
            return
        }
        if (pin.trim().length < 6) {
            _uiState.update { it.copy(pairingError = "Enter the 6-digit manual pairing PIN shown on SafeDE PC.") }
            return
        }
        pairInternal(host.trim(), port, cleanFp, pin.trim(), onSuccess)
    }

    private fun pairInternal(
        host: String,
        port: Int,
        fingerprint: String,
        secret: String,
        onSuccess: () -> Unit
    ) {
        viewModelScope.launch {
            _uiState.update { it.copy(isPairing = true, pairingError = null) }
            try {
                val pairingApi = SafeDEApiClient(host, port, fingerprint)
                val deviceName = "${Build.MANUFACTURER} ${Build.MODEL}".trim()
                val paired = pairingApi.pair(secret, deviceName)
                prefs.savePairedPc(paired)
                apiClient = SafeDEApiClient(paired.host, paired.port, paired.certFingerprint, paired.authToken)
                _uiState.update {
                    it.copy(
                        pairedPc = paired,
                        isConnected = true,
                        isPairing = false,
                        pairingError = null,
                        connectionMessage = "Connected to ${paired.pcName}"
                    )
                }
                refreshDestinations()
                onSuccess()
            } catch (exc: Exception) {
                _uiState.update {
                    it.copy(
                        isPairing = false,
                        pairingError = exc.message ?: "Pairing failed. Verify Wi-Fi network and PIN."
                    )
                }
            }
        }
    }

    fun disconnectPc() {
        cancelTransfers()
        prefs.clearPairedPc()
        apiClient = null
        _uiState.update {
            it.copy(
                pairedPc = null,
                isConnected = false,
                destinations = emptyList(),
                connectionMessage = "Disconnected"
            )
        }
    }

    fun loadCategory(category: FileCategory) {
        _uiState.update { it.copy(activeCategory = category, isLoadingFiles = true) }
        viewModelScope.launch {
            val loaded = fileScanner.loadCategory(category)
            _uiState.update { it.copy(files = loaded, isLoadingFiles = false) }
        }
    }

    fun addSafFiles(uris: List<Uri>) {
        if (uris.isEmpty()) return
        val items = fileScanner.itemsFromSafUris(uris, _uiState.value.activeCategory)
        _uiState.update { state ->
            val existingIds = state.files.mapTo(mutableSetOf()) { it.stableId }
            val merged = items.filter { it.stableId !in existingIds } + state.files
            val newSel = state.selectedFileIds + items.map { it.stableId }
            state.copy(files = merged, selectedFileIds = newSel)
        }
    }

    fun toggleFileSelection(stableId: String) {
        _uiState.update { state ->
            val updated = if (stableId in state.selectedFileIds) {
                state.selectedFileIds - stableId
            } else {
                state.selectedFileIds + stableId
            }
            state.copy(selectedFileIds = updated)
        }
    }

    fun selectAllVisible() {
        _uiState.update { state ->
            state.copy(selectedFileIds = state.selectedFileIds + state.files.map { it.stableId })
        }
    }

    fun clearSelection() {
        _uiState.update { it.copy(selectedFileIds = emptySet()) }
    }

    fun queueSelectedFilesForTransfer() {
        val state = _uiState.value
        val destId = state.selectedDestinationId
        val destLabel = state.destinations.firstOrNull { it.destinationId == destId }?.label
            ?: state.pairedPc?.defaultDestinationLabel
            ?: "SafeDE PC"

        val existingUris = state.jobs
            .filter { it.state != TransferState.CANCELLED }
            .mapTo(mutableSetOf()) { it.file.stableId }

        val newJobs = state.selectedFiles
            .filter { it.stableId !in existingUris }
            .map { file ->
                TransferJob(
                    localId = UUID.randomUUID().toString(),
                    file = file,
                    destinationId = destId,
                    destinationLabel = destLabel
                )
            }
        _uiState.update { it.copy(jobs = it.jobs + newJobs) }
    }

    fun startTransferQueue() {
        val pc = _uiState.value.pairedPc ?: return
        val client = apiClient ?: return
        if (_uiState.value.isTransferring) return

        val pendingIds = _uiState.value.jobs
            .filter { it.state == TransferState.WAITING || it.state == TransferState.FAILED || it.state == TransferState.INTERRUPTED }
            .map { it.localId }
        if (pendingIds.isEmpty()) return

        transferCoroutine = viewModelScope.launch {
            _uiState.update { it.copy(isTransferring = true) }
            try {
                for (localId in pendingIds) {
                    val job = _uiState.value.jobs.firstOrNull { it.localId == localId } ?: continue
                    val result = transferManager.transferFile(
                        initialJob = job,
                        api = client,
                        chunkSizeBytes = pc.chunkSizeBytes
                    ) { updated ->
                        _uiState.update { st ->
                            st.copy(jobs = st.jobs.map { if (it.localId == updated.localId) updated else it })
                        }
                    }
                    persistHistory(result)
                }
            } catch (_: CancellationException) {
                // Originals remain safe on phone
            } finally {
                _uiState.update { it.copy(isTransferring = false) }
            }
        }
    }

    fun cancelTransfers() {
        transferCoroutine?.cancel()
        transferCoroutine = null
        _uiState.update { it.copy(isTransferring = false) }
    }

    fun retryFailedTransfers() {
        _uiState.update { state ->
            state.copy(
                jobs = state.jobs.map { job ->
                    if (job.state == TransferState.FAILED || job.state == TransferState.INTERRUPTED) {
                        job.copy(state = TransferState.WAITING, errorMessage = null, bytesSent = 0L)
                    } else job
                }
            )
        }
        startTransferQueue()
    }

    /**
     * Re-verifies every selected job against both the live PC destination AND
     * the original phone file hash before requesting Android deletion approval.
     */
    fun prepareSafeDeletion(
        selectedJobs: List<TransferJob>,
        onMediaStoreIntentReady: (PendingIntent) -> Unit
    ) {
        val client = apiClient
        if (client == null) {
            _uiState.update { it.copy(deleteMessage = "Connect to SafeDE PC first to re-verify destination copies before deleting.") }
            return
        }
        viewModelScope.launch {
            _uiState.update { it.copy(isCheckingDelete = true, deleteMessage = "Re-verifying destination copies and phone originals...") }
            val safeToDelete = mutableListOf<TransferJob>()
            val skippedReasons = mutableListOf<String>()

            for (job in selectedJobs) {
                val check = safeDeleteManager.verifySafeToDelete(job, client)
                if (check.safeToDelete) {
                    safeToDelete.add(job)
                } else {
                    skippedReasons.add("${job.file.displayName}: ${check.reason}")
                }
            }

            if (safeToDelete.isEmpty()) {
                _uiState.update {
                    it.copy(
                        isCheckingDelete = false,
                        deleteMessage = "Nothing deleted — safety checks failed:\n${skippedReasons.joinToString("\n")}"
                    )
                }
                return@launch
            }

            val mediaStoreJobs = safeToDelete.filter { it.file.isMediaStore }
            val safJobs = safeToDelete.filter { !it.file.isMediaStore }

            // Delete SAF-granted files directly after explicit SafeDE confirmation
            for (job in safJobs) {
                val (outcome, msg) = safeDeleteManager.deleteSingleVerifiedFile(job)
                updateJobDeletion(job, outcome, msg)
            }

            // Use official Android system confirmation dialog for MediaStore files (API 30+)
            if (mediaStoreJobs.isNotEmpty() && Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                val intent = safeDeleteManager.createMediaStoreDeleteIntent(mediaStoreJobs.map { it.file.uri })
                if (intent != null) {
                    _uiState.update {
                        it.copy(
                            isCheckingDelete = false,
                            pendingDeleteJobs = mediaStoreJobs,
                            deleteMessage = if (skippedReasons.isEmpty()) null else "Kept unsafe files:\n${skippedReasons.joinToString("\n")}"
                        )
                    }
                    onMediaStoreIntentReady(intent)
                    return@launch
                }
            } else {
                for (job in mediaStoreJobs) {
                    val (outcome, msg) = safeDeleteManager.deleteSingleVerifiedFile(job)
                    updateJobDeletion(job, outcome, msg)
                }
            }

            refreshStorage()
            _uiState.update {
                it.copy(
                    isCheckingDelete = false,
                    deleteMessage = buildString {
                        append("Finished safe deletion.")
                        if (skippedReasons.isNotEmpty()) {
                            append("\nKept untouched:\n${skippedReasons.joinToString("\n")}")
                        }
                    }
                )
            }
        }
    }

    fun onMediaStoreDeleteResult(approved: Boolean) {
        val pending = _uiState.value.pendingDeleteJobs
        _uiState.update { it.copy(pendingDeleteJobs = emptyList()) }
        viewModelScope.launch {
            if (approved) {
                var freed = 0L
                for (job in pending) {
                    updateJobDeletion(job, DeletionOutcome.DELETED, "Deleted via Android system approval.")
                    freed += job.file.sizeBytes
                }
                refreshStorage()
                _uiState.update {
                    it.copy(deleteMessage = "Deleted ${pending.size} verified file(s). Freed ${com.safede.mobile.model.formatBytes(freed)}.")
                }
            } else {
                for (job in pending) {
                    updateJobDeletion(job, DeletionOutcome.PERMISSION_DENIED, "User declined Android deletion prompt.")
                }
                _uiState.update {
                    it.copy(deleteMessage = "Deletion cancelled. All original files remain safely on your phone.")
                }
            }
        }
    }

    fun keepVerifiedFiles(selectedJobs: List<TransferJob>) {
        viewModelScope.launch {
            for (job in selectedJobs) {
                updateJobDeletion(job, DeletionOutcome.KEPT, "User chose to keep original on phone.")
            }
            _uiState.update { it.copy(deleteMessage = "Original files kept safely on your phone.") }
        }
    }

    private suspend fun updateJobDeletion(job: TransferJob, outcome: DeletionOutcome, msg: String) {
        val updated = job.copy(deletionOutcome = outcome)
        _uiState.update { st ->
            st.copy(jobs = st.jobs.map { if (it.localId == job.localId) updated else it })
        }
        persistHistory(updated)
        job.serverTransferId?.let { sid ->
            apiClient?.reportDeletionResult(sid, outcome, job.file.sizeBytes, msg)
        }
    }

    private suspend fun persistHistory(job: TransferJob) {
        dao.upsert(
            TransferHistoryEntity(
                id = job.localId,
                fileName = job.file.displayName,
                sizeBytes = job.file.sizeBytes,
                destinationLabel = job.destinationLabel,
                status = job.state.label,
                verified = job.verified,
                deletionOutcome = job.deletionOutcome.label,
                sha256 = job.expectedSha256,
                timestampMillis = System.currentTimeMillis()
            )
        )
    }

    fun clearDeleteMessage() {
        _uiState.update { it.copy(deleteMessage = null) }
    }
}
