package io.github.testbox017lab.monitor

import org.junit.Assert.assertEquals
import org.junit.Test

class WidgetTest {
    @Test
    fun lineShowsStateAndMetrics() {
        assertEquals("🟢 cx33  CPU 12% · RAM 40% · 💽 55%",
            ServersWidget.line(ServerItem(id = "local", title = "cx33", cpu = 12.4, ram = 40.0, disk = 55.0)))
        assertEquals("🟡 ovh  CPU 90% · RAM 40% · 💽 —",
            ServersWidget.line(ServerItem(id = "ovh", title = "ovh", cpu = 90.0, ram = 40.0)))
        assertEquals("🔴 ovh  CPU 1% · RAM 2% · 💽 3% · 🚨 2",
            ServersWidget.line(ServerItem(id = "ovh", title = "ovh", cpu = 1.0, ram = 2.0, disk = 3.0, alerts = 2)))
        assertEquals("⚫ contabo: нет связи",
            ServersWidget.line(ServerItem(id = "c", title = "contabo", noLink = true)))
    }

    @Test
    fun pushRefreshThrottled() {
        val gap = ServersWidget.PUSH_GAP_MS
        assertEquals(true, ServersWidget.shouldRefresh(Cat.ALERT, 1000, 1001))      // тревога — сразу
        assertEquals(false, ServersWidget.shouldRefresh(Cat.REPORT, 1000, 1000 + gap - 1))
        assertEquals(false, ServersWidget.shouldRefresh(Cat.OK, 1000, 2000))
        assertEquals(true, ServersWidget.shouldRefresh(Cat.REPORT, 1000, 1000 + gap))
        assertEquals(true, ServersWidget.shouldRefresh(Cat.NEWS, 5000, 10))           // часы перевели назад
    }
}
