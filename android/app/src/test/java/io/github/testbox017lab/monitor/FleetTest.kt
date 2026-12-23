package io.github.testbox017lab.monitor

import org.junit.Assert.assertEquals
import org.junit.Test

class FleetTest {
    private val json = """{"servers":[
        {"id":"local","title":"cx33","error":null,"busy":false,"reboot":true,"can_reboot":true,"lists_at":1.8e9,"note":null,"security":1,"all":3,
         "held":1,"packages":[{"name":"openssl","old":"3.0","new":"3.1","security":true,"held":false}],
         "install":[{"mode":"security","label":"🛡 Безопасность (1)"},{"mode":"all","label":"⬆️ Все (3)"}]},
        {"id":"ovh","title":"ovh","busy":true,"security":0,"all":0,"packages":[],"install":[]},
        {"id":"c","title":"contabo","error":"timeout"}],
        "install":[{"mode":"all","label":"⬆️ Всё на всех (3)"}]}"""

    @Test
    fun parsesAndSummarises() {
        val f = JSON.decodeFromString<Fleet>(json)
        assertEquals(listOf("security", "all"), f.servers[0].install.map { it.mode })
        assertEquals(listOf(true, false, false), f.servers.map { it.canReboot })
        assertEquals("Ждут обновлений: 1 из 3 · идёт установка: 1 · нет связи: 1", fleetSummary(f))
        assertEquals("Обновлений: 3, из них безопасности: 1", fleetState(f.servers[0]))
        assertEquals("⏳ Идёт установка обновлений", fleetState(f.servers[1]))
        assertEquals("📡 Нет связи: timeout", fleetState(f.servers[2]))
    }

    @Test
    fun keptKernelIsNotUpdated() {
        val s = JSON.decodeFromString<FleetServer>("""{"id":"local","held":1,"manual":1,"held_lines":["🐧 Новое ядро: x"]}""")
        assertEquals("⚠️ Осталось поставить вручную: 1", fleetState(s))
        assertEquals("Ставить вручную: 1", fleetSummary(Fleet(listOf(s))))
        assertEquals(listOf("🐧 Новое ядро: x"), s.heldLines)
    }

    @Test
    fun allUpdated() {
        assertEquals("✅ Все серверы обновлены", fleetSummary(Fleet(listOf(FleetServer(id = "local")))))
    }
}
