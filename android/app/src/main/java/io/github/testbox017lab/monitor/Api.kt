package io.github.testbox017lab.monitor

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withContext
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import okhttp3.Call
import okhttp3.Callback
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response
import java.io.IOException
import java.util.concurrent.TimeUnit
import kotlin.coroutines.resume
import kotlin.coroutines.resumeWithException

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
data class Procs(val html: String = "")

@Serializable
data class LogTarget(val name: String, val kind: String = "ctr")

@Serializable
data class Logs(val targets: List<LogTarget> = emptyList(), val name: String = "", val text: String = "")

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
data class ActionsInfo(val id: String = "", val enabled: Boolean = false, val allowed: Boolean = false,
                       val containers: List<String> = emptyList(), val services: List<String> = emptyList())

@Serializable
data class Prepared(val token: String? = null, val html: String = "", @SerialName("two_step") val twoStep: Boolean = false)

@Serializable
data class Confirmed(val stage: Int? = null, val html: String = "", val job: String? = null, val desc: String = "")

@Serializable
data class Job(val state: String = "", val ok: Boolean? = null, val html: String = "", val desc: String = "")

@Serializable
private data class ErrorResp(val error: String = "")

@Serializable
data class LinkResp(val token: String = "", val device: String = "")

/** Выпуск приложения на GitHub: тег app-vX.Y.Z и постоянный адрес APK (…/releases/download/ТЕГ/monitor-X.Y.Z.apk).
 *  У сборки Funnel своя нумерация: тег funnel-vX.Y.Z, APK monitor-funnel-X.Y.Z.apk. */
data class GhRelease(val tag: String, val apkReady: Boolean, val funnel: Boolean = BuildConfig.FUNNEL) {
    val version: String get() = tag.removePrefix(tagPrefix(funnel))
    val apkUrl: String get() =
        "https://github.com/$GITHUB_REPO/releases/download/$tag/monitor${if (funnel) "-funnel" else ""}-$version.apk"
    val shaUrl: String get() = "$apkUrl.sha256"
}

fun tagPrefix(funnel: Boolean = BuildConfig.FUNNEL) = if (funnel) "funnel-v" else "app-v"

/** Постоянный выпуск-указатель сборки Funnel: файл с номером последней версии (его обновляет android.yml). */
val FUNNEL_VERSION_URL: String get() = "https://github.com/$GITHUB_REPO/releases/download/funnel-latest/funnel-version.txt"

/** Ошибка, понятная человеку. code — ответ сервера, 0 — ответа не было (нет связи). */
class ApiError(message: String, val code: Int = 0) : Exception(message)

val JSON = Json { ignoreUnknownKeys = true; coerceInputValues = true }

private val HTTP = OkHttpClient.Builder()
    .connectTimeout(10, TimeUnit.SECONDS)
    .readTimeout(20, TimeUnit.SECONDS)
    .build()

// Сколько ждать ответа, с: обычный запрос; карточка, график, отчёт; то, что идёт через агента другого сервера;
// тест скорости (до 150 с), apt update и подсчёт мусора.
private const val WAIT = 20
private const val WAIT_PAGE = 60
private const val WAIT_AGENT = 90
private const val WAIT_LONG = 200

/** Запрос, который прерывается вместе с корутиной: withTimeout и уход с экрана отменяют его сразу. */
suspend fun <T> Call.await(read: (Response) -> T): T = suspendCancellableCoroutine { cont ->
    cont.invokeOnCancellation { cancel() }
    enqueue(object : Callback {
        override fun onFailure(call: Call, e: IOException) = cont.resumeWithException(e)
        override fun onResponse(call: Call, response: Response) {
            val res = try { response.use { Result.success(read(it)) } } catch (e: Exception) { Result.failure(e) }
            res.fold({ cont.resume(it) }, { cont.resumeWithException(it) })
        }
    })
}

/** Повторить, если ответа не было. Только для запросов, повтор которых бот узнаёт (подтверждение, обмен QR). */
suspend fun <T> retryNet(times: Int = 3, pause: Long = 1500, block: suspend () -> T): T {
    for (i in 1 until times) {
        try { return block() } catch (e: ApiError) { if (e.code != 0) throw e }
        delay(pause)
    }
    return block()
}

/** onDenied — бот не принял токен (отозван): пора показать экран подключения, а не слать запросы дальше. */
class Api(private val conn: Connection, private val onDenied: () -> Unit = {}) {

    suspend fun bytes(path: String, post: Boolean = false, wait: Int = WAIT): ByteArray {
        val b = Request.Builder().url(conn.url + "/api/v1" + path).header("Authorization", "Bearer " + conn.token)
        if (post) b.post(ByteArray(0).toRequestBody(null))
        // Без автоповтора POST: OkHttp слал бы его по другим адресам сервера ещё раз
        val http = HTTP.newBuilder().readTimeout(wait.toLong(), TimeUnit.SECONDS).retryOnConnectionFailure(!post).build()
        try {
            return http.newCall(b.build()).await { r ->
                val body = r.body?.bytes() ?: ByteArray(0)
                if (!r.isSuccessful) {
                    val msg = try { JSON.decodeFromString<ErrorResp>(body.decodeToString()).error } catch (e: Exception) { "" }
                    if (r.code == 401) onDenied()
                    throw ApiError(explain(r.code, msg), r.code)
                }
                body
            }
        } catch (e: IOException) {
            throw ApiError("Нет связи с сервером (${e.message ?: e.javaClass.simpleName}). " +
                if (BuildConfig.FUNNEL) "Есть ли интернет на телефоне и включён ли Funnel на сервере?"
                else "Включён ли Tailscale на телефоне?")
        }
    }

    suspend inline fun <reified T> get(path: String, post: Boolean = false, wait: Int = 20): T {
        val b = bytes(path, post, wait)
        return try {
            JSON.decodeFromString<T>(b.decodeToString())
        } catch (e: Exception) {
            throw ApiError("Непонятный ответ сервера: ${e.message}", -1)
        }
    }

    suspend fun ping(): Ping = get("/ping")
    /** Обменять токен из QR-кода на постоянный (сообщение с QR бот сразу удаляет). */
    suspend fun link(): LinkResp = get("/link", post = true)
    suspend fun servers(): ServersResp = get("/servers")
    suspend fun card(id: String): Card = get("/servers/${enc(id)}", wait = WAIT_PAGE)
    suspend fun chart(id: String, period: String): ByteArray = bytes("/servers/${enc(id)}/chart?period=$period", wait = WAIT_PAGE)
    suspend fun procs(id: String, by: String): Procs = get("/servers/${enc(id)}/procs?by=$by", wait = WAIT_AGENT)
    suspend fun logTargets(id: String): Logs = get("/servers/${enc(id)}/logs")
    suspend fun logs(id: String, name: String, tail: Int): Logs = get("/servers/${enc(id)}/logs?name=${enc(name)}&tail=$tail", wait = WAIT_AGENT)
    suspend fun alerts(): AlertsResp = get("/alerts")
    suspend fun incidents(n: Int = 50): IncidentsResp = get("/incidents?n=$n")
    suspend fun report(period: String): ReportResp = get("/report?period=$period", wait = WAIT_PAGE)
    suspend fun actions(id: String): ActionsInfo = get("/servers/${enc(id)}/actions")
    suspend fun prepare(id: String, kind: String, arg: String = ""): Prepared =
        get("/actions/prepare?server=${enc(id)}&kind=$kind&arg=${enc(arg)}", post = true, wait = WAIT_LONG)
    suspend fun confirm(token: String, step2: Boolean = false): Confirmed =
        get("/actions/confirm?token=${enc(token)}" + if (step2) "&step=2" else "", post = true)
    suspend fun cancel(token: String) { bytes("/actions/cancel?token=${enc(token)}", post = true) }
    suspend fun job(id: String): Job = get("/actions/job?id=${enc(id)}")

    private fun enc(s: String) = java.net.URLEncoder.encode(s, "UTF-8").replace("+", "%20")

    private fun explain(code: Int, msg: String): String = when (code) {
        401 -> if (msg.contains("QR")) "QR-код устарел: через интернет он действует 10 минут. Пришлите боту /app add ещё раз."
               else "Сервер не принял токен: подключите телефон заново (/app add в боте)."
        403 -> if (msg.contains("funnel")) "Funnel на сервере выключен: в config.yaml бота нет api.funnel_url."
               else if (msg.contains("read-only")) "Этот токен только для просмотра. Для действий подключите телефон командой /app full Имя."
               else if (msg.contains("disabled")) "Действия выключены в config.yaml бота (actions_enabled)."
               else "Запрещено: $msg"
        400, 409, 410, 502 -> msg.ifEmpty { "Ошибка $code" }
        429 -> if (msg.contains("requests")) "Слишком много запросов, подождите минуту."
               else "Слишком много неверных попыток с этого адреса, подождите 10 минут."
        404 -> if (msg == "no history yet") "Истории для графика пока нет." else "Не найдено ($msg)."
        else -> "Ошибка сервера $code${if (msg.isNotEmpty()) ": $msg" else ""}"
    }
}

// Без переадресаций: по заголовку Location видно тег выпуска и есть ли APK (HEAD по ссылке хранилища
// после переадресации отвечает 401/403 — туда не ходим).
private val HTTP_NOREDIR = HTTP.newBuilder().followRedirects(false).followSslRedirects(false).build()

/** Тег из Location: «…/releases/tag/app-v0.3.9» → «app-v0.3.9». */
fun tagFromLocation(location: String?): String? =
    location?.substringAfter("/releases/tag/", "")?.substringBefore('?')?.takeIf { it.startsWith("app-v") }

/** Номер версии из funnel-version.txt: «0.1.3\n» → «0.1.3»; null — не номер. */
fun parseVersionFile(text: String?): String? = text?.trim()?.takeIf { Regex("\\d+\\.\\d+\\.\\d+").matches(it) }

/** Последний выпуск приложения. Не через api.github.com: там без входа 60 запросов в час на IP, а у мобильного
 *  оператора IP общий («HTTP 403»). HEAD github.com/…/releases/latest → Location с тегом; HEAD адреса APK:
 *  302 — файл есть, 404 — ещё собирается. null — нет связи или выпусков. */
suspend fun latestRelease(): GhRelease? = withContext(Dispatchers.IO) {
    try {
        val tag = if (BuildConfig.FUNNEL) {
            // «Latest» на GitHub — выпуск основного приложения; у Funnel номер лежит в выпуске funnel-latest
            // (обычный GET с переадресациями: для GET хранилище GitHub отвечает 200)
            HTTP.newCall(Request.Builder().url(FUNNEL_VERSION_URL).build()).execute().use { r ->
                if (r.isSuccessful) parseVersionFile(r.body?.string())?.let { "funnel-v$it" } else null
            }
        } else {
            HTTP_NOREDIR.newCall(Request.Builder().head()
                .url("https://github.com/$GITHUB_REPO/releases/latest").build()).execute()
                .use { tagFromLocation(it.header("Location")) }
        } ?: return@withContext null
        val probe = GhRelease(tag, false)
        val ready = HTTP_NOREDIR.newCall(Request.Builder().head().url(probe.apkUrl).build()).execute()
            .use { it.code in 300..399 }
        GhRelease(tag, ready)
    } catch (e: Exception) {
        null
    }
}

/** Контрольная сумма APK из файла .sha256 выпуска (первое слово). null — файла нет (старые выпуски). */
suspend fun releaseSha256(rel: GhRelease): String? = withContext(Dispatchers.IO) {
    try {
        HTTP.newCall(Request.Builder().url(rel.shaUrl).build()).execute().use { r ->
            if (!r.isSuccessful) return@use null
            r.body?.string()?.trim()?.split(Regex("\\s+"))?.firstOrNull()?.lowercase()
                ?.takeIf { it.matches(Regex("[0-9a-f]{64}")) }
        }
    } catch (e: IOException) {
        null
    }
}

/** Скачать APK выпуска в файл; onProgress(скачано, всего) — всего 0, если неизвестно. Возвращает SHA-256 файла. */
suspend fun downloadApk(rel: GhRelease, file: java.io.File, onProgress: (Long, Long) -> Unit): String =
    withContext(Dispatchers.IO) {
    val req = Request.Builder().url(rel.apkUrl).build()
    try {
        HTTP.newCall(req).execute().use { r ->
            if (!r.isSuccessful) throw ApiError("GitHub ответил ${r.code}")
            val body = r.body ?: throw ApiError("Пустой ответ GitHub")
            val total = body.contentLength().coerceAtLeast(0)
            val md = java.security.MessageDigest.getInstance("SHA-256")
            file.parentFile?.mkdirs()
            file.outputStream().use { out ->
                val inp = body.byteStream()
                val buf = ByteArray(64 * 1024)
                var done = 0L
                while (true) {
                    val n = inp.read(buf)
                    if (n < 0) break
                    out.write(buf, 0, n)
                    md.update(buf, 0, n)
                    done += n
                    onProgress(done, total)
                }
            }
            md.digest().joinToString("") { "%02x".format(it) }
        }
    } catch (e: IOException) {
        throw ApiError("Не удалось скачать обновление: ${e.message}")
    }
}

const val GITHUB_REPO = "testbox017-lab/server-monitor-bot"

@Serializable
data class PushOptions(
    @SerialName("project_id") val projectId: String = "", @SerialName("sender_id") val senderId: String = "",
    @SerialName("app_id") val appId: String = "", @SerialName("api_key") val apiKey: String = "",
)

@Serializable
data class PushInfo(val enabled: Boolean = false, val options: PushOptions = PushOptions(), val registered: Boolean = false,
                    val mode: String = "all")

/** pkg — пакет сборки: у основной и у Funnel свои клиенты Firebase в google-services.json на сервере. */
suspend fun Api.pushInfo(): PushInfo = get("/push?pkg=" + BuildConfig.APPLICATION_ID)
/** «Выйти»: сервер отзывает токен этого устройства (и забывает его FCM-токен). */
suspend fun Api.logout() {
    bytes("/logout", post = true)
}
suspend fun Api.pushRegister(fcm: String) {
    bytes("/push?token=" + java.net.URLEncoder.encode(fcm, "UTF-8"), post = true)
}

/** Какие push получать: "alerts" — только тревоги, "all" — все сообщения бота. */
suspend fun Api.pushMode(mode: String) {
    bytes("/push?mode=$mode", post = true)
}

@Serializable
data class OpResult(val ok: Boolean = false, val note: String = "")

/** «✔️ Принял», «Отложить», /mute, /maint — POST /alerts/OP (токен «с действиями»). */
suspend fun Api.alertOp(op: String, key: String? = null, sec: String? = null): OpResult {
    fun e(s: String) = java.net.URLEncoder.encode(s, "UTF-8").replace("+", "%20")
    val q = listOfNotNull(key?.let { "key=" + e(it) }, sec?.let { "sec=" + e(it) }).joinToString("&")
    return get("/alerts/$op" + if (q.isEmpty()) "" else "?$q", post = true)
}

@Serializable
data class Install(val mode: String = "", val label: String = "")

@Serializable
data class Updates(val html: String = "", val install: List<Install> = emptyList())

@Serializable
data class Banned(val ips: List<String> = emptyList(), val source: String = "", val error: String? = null)

@Serializable
data class SpeedTarget(val index: Int = 0, val name: String = "")

@Serializable
data class SpeedTargets(val targets: List<SpeedTarget> = emptyList())

@Serializable
data class SpeedResult(val ok: Boolean = false, val html: String = "")

private fun enc2(s: String) = java.net.URLEncoder.encode(s, "UTF-8").replace("+", "%20")
suspend fun Api.updates(id: String, refresh: Boolean = false): Updates =
    get("/servers/${enc2(id)}/updates" + if (refresh) "?refresh=1" else "", wait = WAIT_LONG)
suspend fun Api.banned(id: String): Banned = get("/servers/${enc2(id)}/banned", wait = WAIT_AGENT)
suspend fun Api.speedTargets(id: String): SpeedTargets = get("/servers/${enc2(id)}/speed")
suspend fun Api.speed(id: String, target: Int): SpeedResult = get("/servers/${enc2(id)}/speed?target=$target", post = true, wait = WAIT_LONG)

@Serializable
data class Hosting(val what: String = "", val html: String = "", val links: List<Link> = emptyList())

/** «💰 Оплата», «📦 Тарифы», «📣 Хостинги»: what = billing | stock | news. */
suspend fun Api.hosting(what: String, refresh: Boolean = false): Hosting =
    get("/hosting?what=$what" + if (refresh) "&refresh=1" else "", wait = WAIT_PAGE)
