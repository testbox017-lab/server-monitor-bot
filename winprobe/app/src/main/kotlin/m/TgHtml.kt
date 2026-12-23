package m
import androidx.compose.ui.text.*
import androidx.compose.ui.text.font.*
import androidx.compose.ui.text.style.TextDecoration

private val TOKEN = Regex("<(/?)([a-z]+)(?:\\s+href=\"([^\"]*)\")?[^>]*>|&(#?\\w+);|[^<&]+|[<&]")
private fun entity(e: String) = when (e) { "lt" -> "<"; "gt" -> ">"; "amp" -> "&"; "quot" -> "\""; "nbsp" -> "\u00A0"
    else -> if (e.startsWith("#x")) e.drop(2).toIntOrNull(16)?.let { String(Character.toChars(it)) } ?: "&$e;"
            else if (e.startsWith("#")) e.drop(1).toIntOrNull()?.let { String(Character.toChars(it)) } ?: "&$e;" else "&$e;" }

/** HTML Telegram → AnnotatedString: fromHtml есть только на Android. */
fun parseHtml(s: String): AnnotatedString = buildAnnotatedString {
    val open = ArrayDeque<String>()
    for (m in TOKEN.findAll(s)) {
        val tag = m.groupValues[2]; val ent = m.groupValues[4]
        when {
            ent.isNotEmpty() -> append(entity(ent))
            tag.isEmpty() -> append(m.value)
            tag == "br" -> append("\n")
            m.groupValues[1] == "/" -> if (tag in open) { while (true) { pop(); if (open.removeLast() == tag) break } }
            else -> {
                val href = m.groupValues[3].replace("&amp;", "&")
                if (tag == "a" && href.startsWith("https://"))
                    pushLink(LinkAnnotation.Url(href, TextLinkStyles(SpanStyle(textDecoration = TextDecoration.Underline))))
                else pushStyle(when (tag) {
                    "b", "strong" -> SpanStyle(fontWeight = FontWeight.Bold)
                    "i", "em" -> SpanStyle(fontStyle = FontStyle.Italic)
                    "u" -> SpanStyle(textDecoration = TextDecoration.Underline)
                    "s" -> SpanStyle(textDecoration = TextDecoration.LineThrough)
                    "tt", "code", "pre" -> SpanStyle(fontFamily = FontFamily.Monospace)
                    else -> SpanStyle()
                })
                open.addLast(tag)
            }
        }
    }
    while (open.isNotEmpty()) { pop(); open.removeLast() }
}
