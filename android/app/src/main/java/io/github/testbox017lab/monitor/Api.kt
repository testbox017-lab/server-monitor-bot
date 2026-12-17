package io.github.testbox017lab.monitor

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import okhttp3.OkHttpClient
import okhttp3.Request
import java.io.IOException
import java.util.concurrent.TimeUnit

// Ответы API бота (api.py, /api/v1/…). Поля, которых приложение не знает, пропускаются.

@Serializable
data class Ping(val ok: Boolean = false, val server: String = "", val device: String = "", val version: String? = null)

@Serializable
data class Traffic(
    @SerialName("day_rx") val dayRx: Long = 0, @SerialName("day_tx") val dayTx: Long = 0,
    @SerialName("month_rx") val monthRx: Long = 0, @SerialName("month_tx") val monthTx: Long = 0,
)

@Serializable
data class ServerItem(
    val id: String,
    val title: String,
    val local: Boolean = false,
    val ts: Double? = null,
    val cpu: Double? = null,
    val ram: Double? = null,
    val disk: Double? = null,
    val alerts: Int = 0,
    @SerialName("no_link") val noLink: Boolean = false,
    val error: String? = null,
    val traffic: Traffic? = null,
)

@Serializable
data class ServersResp(val servers: List<ServerItem> = emptyList())

@Serializable
data class Card(val id: String, val title: String, val html: String)

@Serializable
data class AlertItem(
    val key: String,
    val server: String,
    val text: String,
    val since: Double? = null,
    val acked: Boolean = false,
    @SerialName("snoozed_until") val snoozedUntil: Double? = null,
)

@Serializable
data class AlertsResp(
    val alerts: List<AlertItem> = emptyList(),
    @SerialName("muted_until") val mutedUntil: Double? = null,
    @SerialName("maint_until") val maintUntil: Double? = null,
    @SerialName("quiet_hours") val quietHours: Boolean = false,
)

@Serializable
data class Incident(val key: String? = null, val server: String = "", val text: String = "",
                    val start: Double = 0.0, val end: Double? = null)

@Serializable
data class IncidentsResp(val incidents: List<Incident> = emptyList())

@Serializable
data class ReportResp(val period: String = "", val html: List<String> = emptyList())

@Serializable
private data class ErrorResp(val error: String = "")

@Serializable
data class GhRelease(@SerialName("tag_name") val tag: String = "", @SerialName("html_url") val url: String = "",
                     val draft: Boolean = false, val prerelease: Boolean = false)

/** Ошибка, понятная человеку. */
class ApiError(message: String, val code: Int = 0) : Exception(message)

val JSON = Json { ignoreUnknownKeys = true; coerceInputValues = true }

private val HTTP = OkHttpClient.Builder()
    .connectTimeout(10, TimeUnit.SECONDS)
    .readTimeout(90, TimeUnit.SECONDS)  // карточка и отчёт собираются на сервере несколько секунд
    .build()

class Api(private val conn: Connection) {

    suspend fun bytes(path: String): ByteArray = withContext(Dispatchers.IO) {
        val req = Request.Builder().url(conn.url + "/api/v1" + path)
            .header("Authorization", "Bearer " + conn.token).build()
        try {
            HTTP.newCall(req).execute().use { r ->
                val body = r.body?.bytes() ?: ByteArray(0)
                if (!r.isSuccessful) {
                    val msg = try { JSON.decodeFromString<ErrorResp>(body.decodeToString()).error } catch (e: Exception) { "" }
                    throw ApiError(explain(r.code, msg), r.code)
                }
                body
            }
        } catch (e: IOException) {
            throw ApiError("Нет связи с сервером (${e.message ?: e.javaClass.simpleName}). Включён ли Tailscale на телефоне?")
        }
    }

    suspend inline fun <reified T> get(path: String): T {
        val b = bytes(path)
        return try {
            JSON.decodeFromString<T>(b.decodeToString())
        } catch (e: Exception) {
            throw ApiError("Непонятный ответ сервера: ${e.message}")
        }
    }

    suspend fun ping(): Ping = get("/ping")
    suspend fun servers(): ServersResp = get("/servers")
    suspend fun card(id: String): Card = get("/servers/${enc(id)}")
    suspend fun chart(id: String, period: String): ByteArray = bytes("/servers/${enc(id)}/chart?period=$period")
    suspend fun alerts(): AlertsResp = get("/alerts")
    suspend fun incidents(n: Int = 50): IncidentsResp = get("/incidents?n=$n")
    suspend fun report(period: String): ReportResp = get("/report?period=$period")

    private fun enc(s: String) = java.net.URLEncoder.encode(s, "UTF-8").replace("+", "%20")

    private fun explain(code: Int, msg: String): String = when (code) {
        401 -> "Сервер не принял токен: подключите телефон заново (/app add в боте)."
        429 -> "Слишком много неверных попыток с этого адреса, подождите 10 минут."
        404 -> if (msg == "no history yet") "Истории для графика пока нет." else "Не найдено ($msg)."
        else -> "Ошибка сервера $code${if (msg.isNotEmpty()) ": $msg" else ""}"
    }
}

/** Последний выпуск приложения на GitHub (теги app-vX.Y.Z). null — не удалось узнать. */
suspend fun latestRelease(): GhRelease? = withContext(Dispatchers.IO) {
    val req = Request.Builder()
        .url("https://api.github.com/repos/$GITHUB_REPO/releases?per_page=20")
        .header("Accept", "application/vnd.github+json").build()
    try {
        HTTP.newCall(req).execute().use { r ->
            if (!r.isSuccessful) return@use null
            JSON.decodeFromString<List<GhRelease>>(r.body?.string() ?: "[]")
                .filter { !it.draft && !it.prerelease && it.tag.startsWith("app-v") }
                .maxWithOrNull { a, b -> if (versionNewer(a.tag.removePrefix("app-v"), b.tag.removePrefix("app-v"))) 1 else -1 }
        }
    } catch (e: Exception) {
        null
    }
}

const val GITHUB_REPO = "testbox017-lab/server-monitor-bot"
