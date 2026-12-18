package io.github.testbox017lab.monitor

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class NotesTest {
    @Test
    fun newFormat() {
        val n = Note.fromData(mapOf(
            "title" to "ubuntu-cx33", "body" to "🟢 CX33 можно заказать\nFSN1", "ts" to "1800000000",
            "head" to "🟢 CX33 можно заказать", "text" to "FSN1", "server" to "ubuntu-cx33", "srv" to "local",
            "cat" to "news", "open" to "stock",
            "links" to """[{"text":"🛒 Hetzner CX33","url":"https://console.hetzner.com/projects"},{"text":"x","url":"http://bad"}]"""))!!
        assertEquals(Cat.NEWS, n.category)
        assertEquals("🟢 CX33 можно заказать", n.head)
        assertEquals("FSN1", n.text)
        assertEquals("stock", n.open)
        assertEquals(1_800_000_000_000L, n.ts)
        assertEquals(listOf(Link("🛒 Hetzner CX33", "https://console.hetzner.com/projects")), n.links)  // только https
    }

    @Test
    fun oldServerFormat() {
        val n = Note.fromData(mapOf("title" to "ubuntu-cx33", "body" to "🚨 CPU 95%"), now = 5)!!
        assertEquals(Cat.ALERT, n.category)
        assertEquals("ubuntu-cx33", n.head)
        assertEquals("🚨 CPU 95%", n.text)
        assertEquals("", n.open)
        assertEquals(5L, n.ts)
        assertNull(Note.fromData(mapOf("body" to "x")))
        assertEquals(Cat.ALERT, Cat.of("unknown"))
    }

    @Test
    fun channelsPerCategory() {
        assertEquals(Cat.entries.size, Cat.entries.map { it.channel }.toSet().size)
        assertEquals(listOf("alert", "ok", "security", "backup"), Cat.entries.filter { it.alarm }.map { it.id })
    }
}
