package io.github.testbox017lab.monitor

import org.junit.Assert.assertEquals
import org.junit.Test

class WidgetTest {
    private fun row(s: ServerItem) = ServersWidget.cells(s).run { listOf(name, cpu, ram, disk, alerts) }

    @Test
    fun rowShowsStateAndMetrics() {
        assertEquals(listOf("🟢 cx33", "12%", "40%", "55%", ""),
            row(ServerItem(id = "local", title = "cx33", cpu = 12.4, ram = 40.0, disk = 55.0)))
        assertEquals(listOf("🟡 ovh", "90%", "40%", "—", ""),
            row(ServerItem(id = "ovh", title = "ovh", cpu = 90.0, ram = 40.0)))
        assertEquals(listOf("🔴 ovh", "1%", "2%", "3%", "2"),
            row(ServerItem(id = "ovh", title = "ovh", cpu = 1.0, ram = 2.0, disk = 3.0, alerts = 2)))
        val down = ServersWidget.cells(ServerItem(id = "c", title = "contabo", noLink = true))
        assertEquals("⚫ contabo", down.name)
        assertEquals(true, down.down)
    }

    @Test
    fun eachWidgetHasItsServers() {
        val all = listOf(ServerItem(id = "local", title = "cx33"), ServerItem(id = "ovh", title = "ovh \"1\""))
        val setup = WidgetSource.setup(mapOf("ovh" to "ovh \"1\""))
        assertEquals(listOf("ovh"), ServersWidget.pick(all, WidgetSource.ids(setup)).map { it.id })
        assertEquals(mapOf("ovh" to "ovh \"1\""), WidgetSource.chosen(setup))
        // без настройки, с испорченной и когда выбранного сервера у бота больше нет — все
        for (s in listOf("", "не JSON", WidgetSource.setup(mapOf("old" to "old"))))
            assertEquals(all, ServersWidget.pick(all, WidgetSource.ids(s)))
    }

    @Test
    fun lateNoteDoesNotReplaceNewer() {
        assertEquals(false, newEnough(1000, last = 2000))
        assertEquals(true, newEnough(2000, last = 2000))    // время бота — до секунды: два сообщения сразу не теряем
        assertEquals(true, newEnough(3000, last = 2000))
    }

    @Test
    fun lockAfterMinuteInBackground() {
        AppLock.unlock()
        AppLock.onStop(now = 1_000)
        AppLock.shown(now = 1_000 + AppLock.GRACE_MS)       // звонок или выбор фото: ещё открыто
        assertEquals(true, AppLock.open)
        AppLock.onStop(now = 100_000)
        AppLock.shown(now = 100_001 + AppLock.GRACE_MS)
        assertEquals(false, AppLock.open)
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
