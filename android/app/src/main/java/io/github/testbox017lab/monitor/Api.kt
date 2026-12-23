package io.github.testbox017lab.monitor

import kotlinx.coroutines.delay
import kotlinx.coroutines.suspendCancellableCoroutine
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
class Api(
    private val conn: Connection,
    private val offline: Offline? = null,       // куда складывать последние ответы для показа без связи
    private val fromPhone: Boolean = false,     // отвечать только из них, без сети
    private val onDenied: () -> Unit = {},
) {
    /** Для saved(): время самого старого из прочитанных ответов. */
    var savedAt = Long.MAX_VALUE
        private set

    /** Тот же бот, но ответы — последние сохранённые на телефоне (нет такого — NotSaved). */
    fun saved() = Api(conn, offline, fromPhone = true)

    /** «Обновить с сайта» и обычная загрузка — один и тот же экран, поэтому и сохранённый ответ у них один. */
    private fun name(path: String) = path.replace(Regex("[?&]refresh=1"), "")

    /** Запомнить проверенный ответ на GET. */
    suspend fun keep(path: String, body: ByteArray) {
        if (!fromPhone) offline?.put(name(path), body)
    }

    suspend fun bytes(path: String, post: Boolean = false, wait: Int = WAIT): ByteArray {
        if (fromPhone) {
            val r = if (!post && offline != null) offline.get(name(path)) else throw NotSaved()
            savedAt = minOf(savedAt, r.at)
            return r.body
        }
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
        val res = try {
            JSON.decodeFromString<T>(b.decodeToString())
        } catch (e: Exception) {
            throw ApiError("Непонятный ответ сервера: ${e.message}", -1)
        }
        if (!post) keep(path, b)
        return res
    }

    suspend fun ping(): Ping = get("/ping")
    /** Обменять токен из QR-кода на постоянный (сообщение с QR бот сразу удаляет). */
    suspend fun link(): LinkResp = get("/link", post = true)
    suspend fun servers(): ServersResp = get("/servers")
    suspend fun card(id: String): Card = get("/servers/${enc(id)}", wait = WAIT_PAGE)
    suspend fun chart(id: String, period: String): ByteArray {
        val path = "/servers/${enc(id)}/chart?period=$period"
        val png = bytes(path, wait = WAIT_PAGE)
        if (png.size > 8 && png[0] == 0x89.toByte()) keep(path, png)
        return png
    }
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
        404 -> if (msg == "no history yet") "Истории для графика пока нет." else if (msg == "not found") "Бот на сервере старой версии и этого ещё не умеет. Обновите его: в Telegram «Настройки → ⬆️ Обновление бота»."
               else "Не найдено ($msg)."
        else -> "Ошибка сервера $code${if (msg.isNotEmpty()) ": $msg" else ""}"
    }
}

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

/** Пробный push с меткой id только на этот телефон. -> код ответа, 0 — нет связи. */
suspend fun Api.pushTest(id: String, delaySec: Int): Int = try {
    bytes("/push/test?id=$id&delay=$delaySec", post = true)
    200
} catch (e: ApiError) {
    e.code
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
data class FleetPkg(val name: String = "", val old: String = "", val new: String = "", val security: Boolean = false,
                    val held: Boolean = false)

/** Обновления одного сервера: security и all — сколько пакетов поставят «Безопасность» и «Все». */
@Serializable
data class FleetServer(
    val id: String = "", val title: String = "", val error: String? = null, val busy: Boolean = false,
    val reboot: Boolean = false, @SerialName("can_reboot") val canReboot: Boolean = false,
    @SerialName("lists_at") val listsAt: Double? = null, val note: String? = null,
    val security: Int = 0, val all: Int = 0, val held: Int = 0,
    val manual: Int = 0, @SerialName("held_lines") val heldLines: List<String> = emptyList(),
    val packages: List<FleetPkg> = emptyList(), val install: List<Install> = emptyList(),
)

@Serializable
data class Fleet(val servers: List<FleetServer> = emptyList(), val install: List<Install> = emptyList())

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
/** Обновления пакетов на всех серверах; установка на всех сразу — действие apt с сервером ALL_SERVERS. */
suspend fun Api.fleet(refresh: Boolean = false): Fleet = get("/updates" + if (refresh) "?refresh=1" else "", wait = WAIT_LONG)
const val ALL_SERVERS = "*"
suspend fun Api.banned(id: String): Banned = get("/servers/${enc2(id)}/banned", wait = WAIT_AGENT)
suspend fun Api.speedTargets(id: String): SpeedTargets = get("/servers/${enc2(id)}/speed")
suspend fun Api.speed(id: String, target: Int): SpeedResult = get("/servers/${enc2(id)}/speed?target=$target", post = true, wait = WAIT_LONG)

@Serializable
data class Hosting(val what: String = "", val html: String = "", val links: List<Link> = emptyList())

/** «💰 Оплата», «📦 Тарифы», «📣 Хостинги»: what = billing | stock | news. */
suspend fun Api.hosting(what: String, refresh: Boolean = false): Hosting =
    get("/hosting?what=$what" + if (refresh) "&refresh=1" else "", wait = WAIT_PAGE)
