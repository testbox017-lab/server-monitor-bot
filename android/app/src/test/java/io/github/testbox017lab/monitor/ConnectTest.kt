package io.github.testbox017lab.monitor

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class ConnectTest {
    @Test
    fun parsesBotQr() {
        // То же, что выдаёт api.connect_uri в боте (тест test_conf_and_uri)
        val c = parseConnectUri("monitorbot://connect?url=http%3A%2F%2F100.64.0.1%3A8787&token=mb_a-b_0123456789")
        assertEquals(Connection("http://100.64.0.1:8787", "mb_a-b_0123456789"), c)
    }

    @Test
    fun rejectsForeignCodes() {
        assertNull(parseConnectUri("https://example.com"))
        assertNull(parseConnectUri("monitorbot://connect?url=ftp%3A%2F%2Fx&token=mb_0123456789"))
        assertNull(parseConnectUri("monitorbot://connect?url=http%3A%2F%2Fx&token=short"))
        assertNull(parseConnectUri("monitorbot://connect"))
        assertNull(parseConnectUri("not a uri at all"))
    }

    @Test
    fun urls() {
        assertEquals("http://h:1", normalizeUrl(" http://h:1/ "))
        assertNull(normalizeUrl("h:1"))
    }

    @Test
    fun versions() {
        assertTrue(versionNewer("1.2.10", "1.2.9"))
        assertTrue(versionNewer("0.2", "0.1.9"))
        assertFalse(versionNewer("1.0.0", "1.0"))
        assertFalse(versionNewer("0.9.9", "1.0.0"))
    }

    @Test
    fun releaseTag() {
        assertEquals("app-v0.3.9", tagFromLocation("https://github.com/o/r/releases/tag/app-v0.3.9"))
        assertNull(tagFromLocation("https://github.com/o/r/releases"))
        assertNull(tagFromLocation(null))
        val r = GhRelease("app-v1.2.3", true)
        assertEquals("https://github.com/$GITHUB_REPO/releases/download/app-v1.2.3/monitor-1.2.3.apk", r.apkUrl)
    }

    @Test
    fun bytes() {
        assertEquals("512 Б", fmtBytes(512))
        assertEquals("1.5 КБ", fmtBytes(1536).replace(',', '.'))
    }
}
