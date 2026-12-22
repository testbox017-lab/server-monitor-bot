package io.github.testbox017lab.monitor

import org.junit.Assert.assertEquals
import org.junit.Test
import java.time.ZoneId

class TileTest {
    @Test fun text() {
        val a = ServerItem(id = "local", title = "cx33")
        assertEquals(TileInfo("🟢 Алертов нет", false), tileOf(listOf(a)))
        assertEquals(TileInfo("🚨 Алертов: 3", true), tileOf(listOf(a.copy(alerts = 1), a.copy(alerts = 2))))
        assertEquals(TileInfo("⚫ Нет связи: ovh", true), tileOf(listOf(a, a.copy(title = "ovh", noLink = true))))
        assertEquals(TileInfo("🚨 Алертов: 1 · ⚫ Нет связи: ovh", true), tileOf(listOf(a.copy(alerts = 1), a.copy(title = "ovh", error = "x"))))
    }

    @Test fun shortcutTabs() {
        assertEquals(Tab.ALERTS, TileSource.tab("alerts"))
        assertEquals(null, TileSource.tab(null))
    }

    @Test fun time() {
        val z = ZoneId.of("GMT+2")
        assertEquals("02:00", tileTime(0, 3600_000, z))
        assertEquals("01.01 02:00", tileTime(0, 3 * 86400_000L, z))
    }
}
