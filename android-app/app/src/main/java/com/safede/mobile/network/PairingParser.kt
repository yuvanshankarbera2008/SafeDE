package com.safede.mobile.network

import org.json.JSONObject

data class QrPairingPayload(
    val host: String,
    val port: Int,
    val certFingerprint: String,
    val secret: String,
    val expiresAtEpochSec: Long,
    val pcName: String
)

/**
 * Safely parses and validates the pairing QR JSON emitted by SafeDE PC.
 */
object PairingParser {
    private val HEX_64 = Regex("^[0-9a-fA-F]{64}$")

    fun parseQr(rawJson: String): Result<QrPairingPayload> {
        return runCatching {
            val obj = JSONObject(rawJson.trim())
            require(obj.optString("app") == "SafeDE") { "QR code is not a SafeDE pairing code." }
            val host = obj.getString("host").trim()
            val port = obj.getInt("port")
            val fp = obj.getString("fp").trim().lowercase()
            val secret = obj.getString("secret").trim()
            val exp = obj.optLong("exp", 0L)
            val name = obj.optString("name", "SafeDE-PC").trim()

            require(host.isNotEmpty()) { "Missing PC IP address." }
            require(port in 1024..65535) { "Invalid PC port." }
            require(HEX_64.matches(fp)) { "Invalid TLS certificate fingerprint." }
            require(secret.length >= 6) { "Invalid pairing secret." }
            if (exp > 0L && (System.currentTimeMillis() / 1000L) >= exp) {
                throw IllegalArgumentException("This QR code has expired. Generate a new one on SafeDE PC.")
            }

            QrPairingPayload(host, port, fp, secret, exp, name)
        }
    }
}
