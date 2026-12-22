package io.github.testbox017lab.monitor

import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.fromHtml
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/** HTML сообщений бота (Telegram: <b>, <i>, <code>, <a>, переводы строк \n) → текст для Compose. */
fun tgHtml(s: String): AnnotatedString =
    AnnotatedString.fromHtml(
        keepColumns(s).replace("<tg-spoiler>", "").replace("</tg-spoiler>", "")
            .replace("<pre>", "<tt>").replace("</pre>", "</tt>")
            .replace("<code>", "<tt>").replace("</code>", "</tt>")
            .replace("\n", "<br>")
    )

private val PRE_RE = Regex("<pre>.*?</pre>", RegexOption.DOT_MATCHES_ALL)
private val SPACES_RE = Regex("(?m)^ +|(?<=<pre>) +| {2,}")

/** В HTML подряд идущие пробелы сжимаются в один — столбцы таблиц в <pre> съезжали бы. Меняем их на неразрывные. */
fun keepColumns(s: String): String =
    PRE_RE.replace(s) { m -> SPACES_RE.replace(m.value) { "\u00A0".repeat(it.value.length) } }

private val DT = SimpleDateFormat("dd.MM HH:mm", Locale.getDefault())

fun fmtTime(ts: Double?): String = if (ts == null) "—" else DT.format(Date((ts * 1000).toLong()))

fun fmtAgo(ts: Double?, now: Long = System.currentTimeMillis()): String {
    if (ts == null) return ""
    val m = ((now / 1000.0 - ts) / 60).toLong()
    return when {
        m < 1 -> "только что"
        m < 60 -> "$m мин"
        m < 48 * 60 -> "${m / 60} ч ${m % 60} мин"
        else -> "${m / 1440} дн"
    }
}
