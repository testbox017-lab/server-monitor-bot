package io.github.testbox017lab.monitor

import java.net.URI
import java.net.URLDecoder

/** Адрес API бота и токен устройства. */
data class Connection(val url: String, val token: String)

/** QR-код из бота: monitorbot://connect?url=…&token=… (api.connect_uri в боте). null — не наш код. */
fun parseConnectUri(text: String): Connection? {
    val uri = try { URI(text.trim()) } catch (e: Exception) { return null }
    if (uri.scheme != "monitorbot" || uri.host != "connect") return null
    val q = (uri.rawQuery ?: return null).split("&").mapNotNull {
        val i = it.indexOf('=')
        if (i <= 0) null else it.substring(0, i) to URLDecoder.decode(it.substring(i + 1), "UTF-8")
    }.toMap()
    val url = normalizeUrl(q["url"] ?: return null) ?: return null
    val token = q["token"]?.takeIf { TOKEN_RE.matches(it) } ?: return null
    return Connection(url, token)
}

private val TOKEN_RE = Regex("^[A-Za-z0-9_\\-]{10,200}$")

/** http(s)://хост[:порт] без завершающего «/»; null — не адрес. */
fun normalizeUrl(raw: String): String? {
    val s = raw.trim().trimEnd('/')
    val uri = try { URI(s) } catch (e: Exception) { return null }
    if (uri.scheme !in listOf("http", "https") || uri.host.isNullOrEmpty()) return null
    return s
}

fun validToken(t: String): Boolean = TOKEN_RE.matches(t.trim())

/** true, если версия a новее b: «1.2.10» > «1.2.9». */
fun versionNewer(a: String, b: String): Boolean {
    val pa = a.split(".").map { it.toIntOrNull() ?: 0 }
    val pb = b.split(".").map { it.toIntOrNull() ?: 0 }
    for (i in 0 until maxOf(pa.size, pb.size)) {
        val x = pa.getOrElse(i) { 0 }
        val y = pb.getOrElse(i) { 0 }
        if (x != y) return x > y
    }
    return false
}

/** Байты в «1.2 ГБ», как checks.fmt_bytes в боте. */
fun fmtBytes(n: Long): String {
    var v = n.toDouble()
    for (unit in listOf("Б", "КБ", "МБ", "ГБ")) {
        if (v < 1024) return if (unit == "Б") "${v.toLong()} $unit" else String.format("%.1f %s", v, unit)
        v /= 1024
    }
    return String.format("%.1f ТБ", v)
}
