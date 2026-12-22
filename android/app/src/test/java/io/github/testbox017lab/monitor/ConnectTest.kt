package io.github.testbox017lab.monitor

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class ConnectTest {
    @Test
    fun rejectsBadPort() {
        // OkHttp на таком адресе бросил бы исключение, и приложение закрылось бы
        assertNull(normalizeUrl("https://srv.ts.net:99999", httpsOnly = true))
        assertEquals("https://srv.ts.net:8443", normalizeUrl("https://srv.ts.net:8443/", httpsOnly = true))
    }

    @Test
    fun keepsTableColumns() {
        val nb = "\u00A0"
        assertEquals("<b>a  b</b><pre>$nb${nb}CPU%$nb${nb}Имя x\n${nb}1.0</pre>",
            keepColumns("<b>a  b</b><pre>  CPU%  Имя x\n 1.0</pre>"))
    }

    @Test
    fun parsesBotQr() {
        // То же, что выдаёт api.connect_uri в боте (тест test_conf_and_uri)
        val c = parseConnectUri("monitorbot://connect?url=http%3A%2F%2F100.64.0.1%3A8787&token=mb_a-b_0123456789", funnel = false)
        assertEquals(Connection("http://100.64.0.1:8787", "mb_a-b_0123456789"), c)
    }

    @Test
    fun funnelBuildTakesFunnelAddress() {
        // api.connect_uri с funnel_url: один QR для обеих сборок (тест test_uri_and_caption в боте)
        val qr = "monitorbot://connect?url=http%3A%2F%2F100.64.0.1%3A8787&token=mb_a-b_0123456789&f=https%3A%2F%2Fsrv.ts.net%3A8443"
        assertEquals(Connection("https://srv.ts.net:8443", "mb_a-b_0123456789"), parseConnectUri(qr, funnel = true))
        assertEquals(Connection("http://100.64.0.1:8787", "mb_a-b_0123456789"), parseConnectUri(qr, funnel = false))
        val old = "monitorbot://connect?url=http%3A%2F%2F100.64.0.1%3A8787&token=mb_a-b_0123456789"
        assertNull(parseConnectUri(old, funnel = true))
        assertTrue(lacksFunnel(old))
        assertFalse(lacksFunnel(qr))
        assertFalse(lacksFunnel("https://example.com"))
        // Funnel — только https
        assertNull(parseConnectUri("monitorbot://connect?url=x&token=mb_a-b_0123456789&f=http%3A%2F%2Fsrv.ts.net", funnel = true))
    }

    @Test
    fun linkFromCopiedText() {
        val msg = "📱 Отсканируйте…\nmonitorbot://connect?url=http%3A%2F%2Fh&amp;token=mb_0123456789&amp;f=https%3A%2F%2Fs ещё текст"
        assertEquals("monitorbot://connect?url=http%3A%2F%2Fh&token=mb_0123456789&f=https%3A%2F%2Fs", findConnectLink(msg))
        assertNull(findConnectLink("просто текст"))
    }

    @Test
    fun rejectsForeignCodes() {
        for (f in listOf(false, true)) {
            assertNull(parseConnectUri("https://example.com", f))
            assertNull(parseConnectUri("monitorbot://connect?url=ftp%3A%2F%2Fx&f=ftp%3A%2F%2Fx&token=mb_0123456789", f))
            assertNull(parseConnectUri("monitorbot://connect?url=http%3A%2F%2Fx&f=https%3A%2F%2Fx&token=short", f))
            assertNull(parseConnectUri("monitorbot://connect", f))
            assertNull(parseConnectUri("not a uri at all", f))
        }
    }

    @Test
    fun urls() {
        assertEquals("http://h:1", normalizeUrl(" http://h:1/ "))
        assertNull(normalizeUrl("h:1"))
        assertNull(normalizeUrl("http://h:1", httpsOnly = true))
        assertEquals("https://h.ts.net", normalizeUrl("https://h.ts.net/", httpsOnly = true))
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
        val r = GhRelease("app-v1.2.3", true, funnel = false)
        assertEquals("https://github.com/$GITHUB_REPO/releases/download/app-v1.2.3/monitor-1.2.3.apk", r.apkUrl)
        val f = GhRelease("funnel-v0.1.2", true, funnel = true)
        assertEquals("0.1.2", f.version)
        assertEquals("https://github.com/$GITHUB_REPO/releases/download/funnel-v0.1.2/monitor-funnel-0.1.2.apk", f.apkUrl)
        assertEquals("0.1.3", parseVersionFile("0.1.3\n"))
        assertNull(parseVersionFile("<html>"))
        assertNull(parseVersionFile(null))
    }

    @Test
    fun bytes() {
        assertEquals("512 Б", fmtBytes(512))
        assertEquals("1.5 КБ", fmtBytes(1536).replace(',', '.'))
    }
}
