package com.safede.mobile

import android.app.Activity
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.result.IntentSenderRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.DeleteSweep
import androidx.compose.material.icons.rounded.FolderOpen
import androidx.compose.material.icons.rounded.History
import androidx.compose.material.icons.rounded.Home
import androidx.compose.material.icons.rounded.Upload
import androidx.compose.material.icons.rounded.Wifi
import androidx.compose.material3.Icon
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.lifecycle.viewmodel.compose.viewModel
import com.safede.mobile.permissions.PermissionManager
import com.safede.mobile.ui.SafeDEViewModel
import com.safede.mobile.ui.screens.ConnectScreen
import com.safede.mobile.ui.screens.FileBrowserScreen
import com.safede.mobile.ui.screens.FreeSpaceScreen
import com.safede.mobile.ui.screens.HistoryScreen
import com.safede.mobile.ui.screens.HomeScreen
import com.safede.mobile.ui.screens.TransferProgressScreen
import com.safede.mobile.ui.theme.SafeDETheme

private enum class Route(val label: String) {
    HOME("Home"),
    CONNECT("Connect"),
    FILES("Files"),
    TRANSFER("Transfer"),
    CLEANUP("Free"),
    HISTORY("History")
}

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            SafeDETheme {
                SafeDEAppRoot()
            }
        }
    }
}

@Composable
private fun SafeDEAppRoot(vm: SafeDEViewModel = viewModel()) {
    val context = LocalContext.current
    val state by vm.uiState.collectAsState()
    val history by vm.history.collectAsState()
    val totalFreed by vm.totalFreedBytes.collectAsState()
    var route by remember { mutableStateOf(Route.HOME) }
    var hasMediaPerm by remember { mutableStateOf(PermissionManager.hasMediaAccess(context)) }

    val permLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions()
    ) {
        hasMediaPerm = PermissionManager.hasMediaAccess(context)
        if (hasMediaPerm) vm.loadCategory(state.activeCategory)
    }

    val deleteLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.StartIntentSenderForResult()
    ) { result ->
        vm.onMediaStoreDeleteResult(result.resultCode == Activity.RESULT_OK)
    }

    LaunchedEffect(route) {
        if (route == Route.HOME) vm.refreshStorage()
        if (route == Route.FILES && hasMediaPerm && state.files.isEmpty()) {
            vm.loadCategory(state.activeCategory)
        }
    }

    Scaffold(
        bottomBar = {
            NavigationBar {
                Route.entries.forEach { r ->
                    val icon = when (r) {
                        Route.HOME -> Icons.Rounded.Home
                        Route.CONNECT -> Icons.Rounded.Wifi
                        Route.FILES -> Icons.Rounded.FolderOpen
                        Route.TRANSFER -> Icons.Rounded.Upload
                        Route.CLEANUP -> Icons.Rounded.DeleteSweep
                        Route.HISTORY -> Icons.Rounded.History
                    }
                    NavigationBarItem(
                        selected = route == r,
                        onClick = { route = r },
                        icon = { Icon(icon, contentDescription = r.label) },
                        label = { Text(r.label) }
                    )
                }
            }
        }
    ) { innerPadding ->
        androidx.compose.foundation.layout.Box(modifier = Modifier.padding(innerPadding)) {
            when (route) {
                Route.HOME -> HomeScreen(
                    state = state,
                    totalFreedBytes = totalFreed,
                    onConnectClick = { route = Route.CONNECT },
                    onSelectFilesClick = { route = Route.FILES },
                    onTransferClick = { route = Route.TRANSFER },
                    onFreeSpaceClick = { route = Route.CLEANUP },
                    onHistoryClick = { route = Route.HISTORY }
                )

                Route.CONNECT -> ConnectScreen(
                    state = state,
                    onQrScanned = { raw -> vm.pairWithQr(raw) { route = Route.HOME } },
                    onManualPair = { h, p, fp, pin -> vm.pairManually(h, p, fp, pin) { route = Route.HOME } },
                    onRefreshStatus = { vm.checkConnection() },
                    onDisconnect = { vm.disconnectPc() }
                )

                Route.FILES -> FileBrowserScreen(
                    state = state,
                    fileScanner = vm.fileScanner,
                    hasPermission = hasMediaPerm,
                    onRequestPermissions = { permLauncher.launch(PermissionManager.requiredMediaPermissions()) },
                    onSelectCategory = { vm.loadCategory(it) },
                    onAddSafFiles = { vm.addSafFiles(it) },
                    onToggleFile = { vm.toggleFileSelection(it) },
                    onSelectAll = { vm.selectAllVisible() },
                    onClearSelection = { vm.clearSelection() },
                    onProceedToTransfer = {
                        vm.queueSelectedFilesForTransfer()
                        route = Route.TRANSFER
                    }
                )

                Route.TRANSFER -> TransferProgressScreen(
                    state = state,
                    onSelectDestination = { vm.selectDestination(it) },
                    onStartTransfer = { vm.startTransferQueue() },
                    onCancel = { vm.cancelTransfers() },
                    onRetryFailed = { vm.retryFailedTransfers() },
                    onGoFreeSpace = { route = Route.CLEANUP }
                )

                Route.CLEANUP -> FreeSpaceScreen(
                    state = state,
                    onKeepFiles = { vm.keepVerifiedFiles(it) },
                    onConfirmDelete = { selected ->
                        vm.prepareSafeDeletion(selected) { pendingIntent ->
                            val req = IntentSenderRequest.Builder(pendingIntent.intentSender).build()
                            deleteLauncher.launch(req)
                        }
                    },
                    onDismissMessage = { vm.clearDeleteMessage() }
                )

                Route.HISTORY -> HistoryScreen(history = history)
            }
        }
    }
}
