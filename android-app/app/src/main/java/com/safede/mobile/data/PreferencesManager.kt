package com.safede.mobile.data

import android.content.Context
import com.safede.mobile.model.PairedPcInfo

/**
 * Stores paired PC connection details locally (excluded from cloud backup in manifest).
 */
class PreferencesManager(context: Context) {

    private val prefs = context.getSharedPreferences("safede_prefs", Context.MODE_PRIVATE)

    fun savePairedPc(info: PairedPcInfo) {
        prefs.edit()
            .putString("host", info.host)
            .putInt("port", info.port)
            .putString("fp", info.certFingerprint)
            .putString("pc_name", info.pcName)
            .putString("device_id", info.deviceId)
            .putString("auth_token", info.authToken)
            .putInt("chunk_size", info.chunkSizeBytes)
            .putString("dest_label", info.defaultDestinationLabel)
            .apply()
    }

    fun getPairedPc(): PairedPcInfo? {
        val host = prefs.getString("host", null) ?: return null
        val token = prefs.getString("auth_token", null) ?: return null
        val fp = prefs.getString("fp", null) ?: return null
        return PairedPcInfo(
            host = host,
            port = prefs.getInt("port", 8443),
            certFingerprint = fp,
            pcName = prefs.getString("pc_name", host) ?: host,
            deviceId = prefs.getString("device_id", "") ?: "",
            authToken = token,
            chunkSizeBytes = prefs.getInt("chunk_size", 2 * 1024 * 1024),
            defaultDestinationLabel = prefs.getString("dest_label", "SafeDE PC") ?: "SafeDE PC"
        )
    }

    fun clearPairedPc() {
        prefs.edit().clear().apply()
    }
}
