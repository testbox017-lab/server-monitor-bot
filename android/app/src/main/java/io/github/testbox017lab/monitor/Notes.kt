package io.github.testbox017lab.monitor

import android.content.Context
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.setValue
import kotlinx.serialization.Serializable

/** Вид уведомления: свой канал Android (звук и важность настраиваются по видам), своя группа в шторке
 *  и фильтр в истории. id совпадает с полем cat, которое шлёт бот (push.CATS). */
enum class Cat(val id: String, val icon: String, val label: String, val alarm: Boolean) {
    ALERT("alert", "🚨", "Тревоги", true),
    OK("ok", "✅", "Восстановление", true),
    SECURITY("security", "🔐", "Безопасность", true),
    BACKUP("backup", "💾", "Бэкапы", true),
    UPDATE("update", "⬆️", "Обновления", false),
    REPORT("report", "📋", "Отчёты и сводки", false),
    NEWS("news", "📣", "Хостинги, оплата, тарифы", false),
    ACTION("action", "🧰", "Действия", false);

    val channel: String get() = "cat_$id"

    companion object {
        fun of(id: String?): Cat = entries.firstOrNull { it.id == id } ?: ALERT
    }
}

@Serializable
data class Link(val text: String = "", val url: String = "")

/** Одно уведомление бота. open — экран приложения: alerts, report, stock, billing, news (вкладки и разделы),
 *  card, logs, updates, banned (экраны сервера srv). */
@Serializable
data class Note(
    val ts: Long = 0,
    val cat: String = "alert",
    val server: String = "",
    val srv: String = "",
    val head: String = "",
    val text: String = "",
    val open: String = "",
    val key: String = "",
    val links: List<Link> = emptyList(),
) {
    val category: Cat get() = Cat.of(cat)

    companion object {
        /** Из data-сообщения FCM. Бот до этой версии шлёт только title/body — тогда заголовок как раньше. */
        fun fromData(d: Map<String, String>, now: Long = System.currentTimeMillis()): Note? {
            val title = d["title"] ?: return null
            val links = d["links"]?.let {
                try { JSON.decodeFromString<List<Link>>(it) } catch (e: Exception) { null }
            }.orEmpty().filter { it.url.startsWith("https://") }
            return Note(
                ts = d["ts"]?.toLongOrNull()?.times(1000) ?: now,
                cat = Cat.of(d["cat"]).id,
                server = d["server"].orEmpty(),
                srv = d["srv"].orEmpty(),
                head = d["head"]?.ifEmpty { null } ?: title,
                text = if (d.containsKey("head")) d["text"].orEmpty() else d["body"].orEmpty(),
                open = d["open"].orEmpty(),
                key = d["key"].orEmpty(),
                links = links,
            )
        }
    }
}

/** История полученных уведомлений на телефоне (последние MAX), для экрана «🔔 Уведомления». */
object Notes {
    /** Растёт с каждым новым уведомлением: открытый экран перечитывает данные. */
    var tick by mutableIntStateOf(0)
        private set

    private const val PREFS = "notes"
    private const val MAX = 300

    private fun prefs(ctx: Context) = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

    fun all(ctx: Context): List<Note> = prefs(ctx).getString("list", null)?.let {
        try { JSON.decodeFromString<List<Note>>(it) } catch (e: Exception) { null }
    }.orEmpty()

    @Synchronized
    fun add(ctx: Context, n: Note) {
        val list = (listOf(n) + all(ctx)).sortedByDescending { it.ts }.take(MAX)   // push доходят не по порядку
        prefs(ctx).edit().putString("list", JSON.encodeToString(kotlinx.serialization.builtins.ListSerializer(Note.serializer()), list)).apply()
        tick++
    }

    @Synchronized
    fun clear(ctx: Context) {
        prefs(ctx).edit().clear().apply()
        tick++
    }

    /** Последние заголовки вида — для сводки группы в шторке. */
    fun recent(ctx: Context, cat: Cat, n: Int = 5): List<Note> = all(ctx).filter { it.category == cat }.take(n)
}
