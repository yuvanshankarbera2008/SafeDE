package com.safede.mobile

import com.safede.mobile.network.PairingParser
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class PairingParserTest {

    @Test
    fun parsesValidSafeDEQrPayload() {
        val fp = "a".repeat(64)
        val future = (System.currentTimeMillis() / 1000L) + 300
        val json = """{"v":1,"app":"SafeDE","host":"192.168.1.10","port":8443,"fp":"$fp","secret":"supersecret123","exp":$future,"name":"MY-LAPTOP"}"""
        val res = PairingParser.parseQr(json)
        assertTrue(res.isSuccess)
        val payload = res.getOrThrow()
        assertEquals("192.168.1.10", payload.host)
        assertEquals(8443, payload.port)
        assertEquals("MY-LAPTOP", payload.pcName)
    }

    @Test
    fun rejectsExpiredQrPayload() {
        val fp = "b".repeat(64)
        val past = (System.currentTimeMillis() / 1000L) - 60
        val json = """{"v":1,"app":"SafeDE","host":"192.168.1.10","port":8443,"fp":"$fp","secret":"supersecret123","exp":$past,"name":"OLD-PC"}"""
        assertTrue(PairingParser.parseQr(json).isFailure)
    }

    @Test
    fun rejectsNonSafeDEQrPayload() {
        val json = """{"app":"OtherApp","host":"192.168.1.10","port":8443}"""
        assertTrue(PairingParser.parseQr(json).isFailure)
    }
}
