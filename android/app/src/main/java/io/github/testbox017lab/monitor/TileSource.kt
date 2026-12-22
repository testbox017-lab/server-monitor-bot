package io.github.testbox017lab.monitor

import android.content.Context

/** Своё для QuickAccess.kt: ярлыки «Монитора» и что показывает плитка — активные алерты всех серверов. */
object TileSource {
    val icon = R.drawable.ic_notify
    const val screen = "alerts"

    fun screens(ctx: Context) = listOf(Tab.SERVERS, Tab.ALERTS, Tab.REPORT).map { QuickScreen(it.name.lowercase(), it.icon, it.label) }

    /** Вкладка по id ярлыка. */
    fun tab(id: String?): Tab? = Tab.entries.firstOrNull { it.name.lowercase() == id }

    /** Метка подключения (не сам токен); null — телефон не подключён. */
    fun account(ctx: Context): String? = Store(ctx).load()?.let { "${it.url} ${it.token.hashCode()}" }

    suspend fun load(ctx: Context): TileInfo {
        val conn = Store(ctx).load() ?: throw IllegalStateException("not linked")
        return tileOf(Api(conn).servers().servers)
    }
}

/** «🟢 Алертов нет», «🚨 Алертов: 3» или «⚫ Нет связи: ovh» — тревогу важнее показать первой. */
fun tileOf(list: List<ServerItem>): TileInfo {
    val alerts = list.sumOf { it.alerts }
    val lost = list.filter { it.noLink || it.error != null }.map { it.title }
    val parts = listOfNotNull(
        if (alerts > 0) "🚨 Алертов: $alerts" else null,
        if (lost.isNotEmpty()) "⚫ Нет связи: ${lost.joinToString(", ")}" else null,
    )
    return TileInfo(parts.joinToString(" · ").ifEmpty { "🟢 Алертов нет" }, parts.isNotEmpty())
}
