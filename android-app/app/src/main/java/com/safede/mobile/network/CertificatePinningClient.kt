package com.safede.mobile.network

import okhttp3.OkHttpClient
import java.security.MessageDigest
import java.security.SecureRandom
import java.security.cert.CertificateException
import java.security.cert.X509Certificate
import java.util.concurrent.TimeUnit
import javax.net.ssl.HostnameVerifier
import javax.net.ssl.SSLContext
import javax.net.ssl.TrustManager
import javax.net.ssl.X509TrustManager

/**
 * Builds an OkHttpClient strictly pinned to the paired PC's SHA-256 leaf
 * certificate fingerprint. Never disables TLS validation globally.
 */
object CertificatePinningClient {

    fun createPinnedClient(expectedFingerprintHex: String, expectedHost: String): OkHttpClient {
        val cleanExpected = expectedFingerprintHex.replace(":", "").trim().lowercase()
        require(cleanExpected.length == 64 && cleanExpected.all { it in '0'..'9' || it in 'a'..'f' }) {
            "A valid 64-character SHA-256 TLS certificate fingerprint is required."
        }
        val expectedBytes = hexToBytes(cleanExpected)

        val pinnedTrustManager = object : X509TrustManager {
            override fun checkClientTrusted(chain: Array<out X509Certificate>?, authType: String?) {
                throw CertificateException("Client certificates are not used.")
            }

            override fun checkServerTrusted(chain: Array<out X509Certificate>?, authType: String?) {
                if (chain.isNullOrEmpty()) {
                    throw CertificateException("Server presented an empty certificate chain.")
                }
                val leaf = chain[0]
                leaf.checkValidity()
                val actualBytes = MessageDigest.getInstance("SHA-256").digest(leaf.encoded)
                if (!MessageDigest.isEqual(actualBytes, expectedBytes)) {
                    throw CertificateException(
                        "TLS certificate fingerprint mismatch! Refusing connection for your safety."
                    )
                }
            }

            override fun getAcceptedIssuers(): Array<X509Certificate> = emptyArray()
        }

        val sslContext = SSLContext.getInstance("TLS")
        sslContext.init(null, arrayOf<TrustManager>(pinnedTrustManager), SecureRandom())

        // Bind strictly to the paired host string in addition to cert fingerprint pinning
        val hostVerifier = HostnameVerifier { hostname, _ ->
            hostname.equals(expectedHost.trim(), ignoreCase = true)
        }

        return OkHttpClient.Builder()
            .sslSocketFactory(sslContext.socketFactory, pinnedTrustManager)
            .hostnameVerifier(hostVerifier)
            .connectTimeout(15, TimeUnit.SECONDS)
            .readTimeout(60, TimeUnit.SECONDS)
            .writeTimeout(60, TimeUnit.SECONDS)
            .build()
    }

    private fun hexToBytes(hex: String): ByteArray {
        val len = hex.length
        val out = ByteArray(len / 2)
        var i = 0
        while (i < len) {
            out[i / 2] = ((Character.digit(hex[i], 16) shl 4) + Character.digit(hex[i + 1], 16)).toByte()
            i += 2
        }
        return out
    }
}
