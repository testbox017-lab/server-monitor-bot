package io.github.testbox017lab.monitor

import kotlinx.coroutines.TimeoutCancellationException
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test
import java.net.InetAddress
import java.net.ServerSocket
import java.util.concurrent.atomic.AtomicInteger
import kotlin.concurrent.thread

/** Сеть приложения против маленького сервера на этом же компьютере. */
class ApiTest {
    /** answer — ответ сервера по номеру запроса; null — оборвать связь без ответа. */
    private fun server(answer: (Int) -> String?): Pair<ServerSocket, AtomicInteger> {
        val hits = AtomicInteger()
        val s = ServerSocket(0, 50, InetAddress.getByName("127.0.0.1"))
        thread(isDaemon = true) {
            while (!s.isClosed) try {
                s.accept().use { c ->
                    if (c.getInputStream().read(ByteArray(4096)) > 0) {
                        val a = answer(hits.incrementAndGet())
                        if (a != null) c.getOutputStream().write(a.toByteArray())
                    }
                }
            } catch (e: Exception) { }
        }
        return s to hits
    }

    private fun http(code: String, body: String) =
        "HTTP/1.1 $code\r\nContent-Length: ${body.length}\r\nConnection: close\r\n\r\n$body"

    private fun api(s: ServerSocket, denied: () -> Unit = {}) = Api(Connection("http://127.0.0.1:${s.localPort}", "mb_0123456789"), denied)

    @Test
    fun timeoutStopsRequest() = runBlocking {
        val silent = ServerSocket(0)   // принимает связь и молчит
        val t = System.currentTimeMillis()
        try {
            withTimeout(500) { api(silent).logout() }
            fail("ответа не было")
        } catch (e: TimeoutCancellationException) { }
        assertTrue(System.currentTimeMillis() - t < 5000)
        silent.close()
    }

    @Test
    fun confirmRepeatsAfterLostAnswer() = runBlocking {
        val (s, hits) = server { if (it == 1) null else http("200 OK", """{"job":"j1","desc":"x"}""") }
        assertEquals("j1", retryNet(pause = 1) { api(s).confirm("t") }.job)
        assertEquals(2, hits.get())
        s.close()
    }

    @Test
    fun postIsNotRepeatedByItself() = runBlocking {
        val (s, hits) = server { null }
        try { api(s).logout(); fail() } catch (e: ApiError) { assertEquals(0, e.code) }
        assertEquals(1, hits.get())
        s.close()
    }

    @Test
    fun revokedTokenIsReportedOnce() = runBlocking {
        val (s, hits) = server { http("401 Unauthorized", """{"error":"bad token"}""") }
        var denied = 0
        try { retryNet(pause = 1) { api(s) { denied++ }.servers() }; fail() } catch (e: ApiError) { assertEquals(401, e.code) }
        assertEquals(1, denied)
        assertEquals(1, hits.get())   // отказ — это ответ, повторять нечего
        s.close()
    }
}
