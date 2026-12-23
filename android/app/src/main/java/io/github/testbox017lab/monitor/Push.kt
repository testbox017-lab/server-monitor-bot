package io.github.testbox017lab.monitor

import android.Manifest
import android.annotation.SuppressLint
import android.app.Application
import android.app.NotificationChannel
import android.app.NotificationChannelGroup
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalContext
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import com.google.firebase.FirebaseApp
import com.google.firebase.FirebaseOptions
import com.google.firebase.messaging.FirebaseMessaging
import com.google.firebase.messaging.FirebaseMessagingService
import com.google.firebase.messaging.RemoteMessage
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlin.coroutines.resume
import kotlin.coroutines.resumeWithException

/** Push через Firebase: настройки проекта приходят с сервера (GET /api/v1/push), поэтому google-services.json
 *  в приложение не встроен. Сохраняются здесь, чтобы Firebase поднимался при запуске процесса от push-а. */
object Push {
    private const val PREFS = "push"
    const val EXTRA_NOTE = "push_note"
    private const val GROUP_ALARMS = "alarms"
    private const val GROUP_INFO = "info"
    private const val SEEN_MAX = 300

    private fun prefs(ctx: Context) = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

    fun saved(ctx: Context): PushOptions? = prefs(ctx).getString("options", null)?.let {
        try { JSON.decodeFromString<PushOptions>(it) } catch (e: Exception) { null }
    }

    /** Виды, выключенные на телефоне: в шторке их нет, в истории — есть. Пробный push (/app test) — всегда. */
    const val TEST_KEY = "app:test"
    fun catOn(ctx: Context, c: Cat) = c.id !in prefs(ctx).getStringSet("off_cats", emptySet()).orEmpty()
    fun setCat(ctx: Context, c: Cat, on: Boolean) {
        val off = prefs(ctx).getStringSet("off_cats", emptySet()).orEmpty().toMutableSet()
        if (on) off.remove(c.id) else off.add(c.id)
        prefs(ctx).edit().putStringSet("off_cats", off).apply()
    }

    /** Пользователь выключил push кнопкой — сами не включаем. */
    fun wanted(ctx: Context) = prefs(ctx).getBoolean("wanted", true)
    fun setWanted(ctx: Context, on: Boolean) { prefs(ctx).edit().putBoolean("wanted", on).apply() }

    /** Канал на каждый вид (Cat): звук, вибрацию и важность можно настроить в Android отдельно для тревог,
     *  бэкапов, отчётов… Каналы в двух группах: тревоги и сводки. Старые каналы «Алерты»/«Без звука» убираются. */
    fun channels(ctx: Context) {
        val nm = ctx.getSystemService(NotificationManager::class.java)
        nm.createNotificationChannelGroup(NotificationChannelGroup(GROUP_ALARMS, "Тревоги"))
        nm.createNotificationChannelGroup(NotificationChannelGroup(GROUP_INFO, "Сводки и новости"))
        Cat.entries.forEach { c ->
            val importance = when (c) {
                Cat.ALERT, Cat.SECURITY, Cat.BACKUP -> NotificationManager.IMPORTANCE_HIGH
                Cat.REPORT, Cat.ACTION -> NotificationManager.IMPORTANCE_LOW
                else -> NotificationManager.IMPORTANCE_DEFAULT
            }
            nm.createNotificationChannel(NotificationChannel(c.channel, "${c.icon} ${c.label}", importance).apply {
                group = if (c.alarm) GROUP_ALARMS else GROUP_INFO
            })
        }
        listOf("alerts", "quiet").forEach { nm.deleteNotificationChannel(it) }
    }

    /** Поднять Firebase с настройками сервера. Другие настройки (другой проект) — пересоздать. */
    fun init(ctx: Context, o: PushOptions): Boolean {
        if (o.appId.isEmpty() || o.apiKey.isEmpty() || o.projectId.isEmpty()) return false
        val opts = FirebaseOptions.Builder().setApplicationId(o.appId).setApiKey(o.apiKey)
            .setProjectId(o.projectId).setGcmSenderId(o.senderId).build()
        val existing = FirebaseApp.getApps(ctx).firstOrNull { it.name == FirebaseApp.DEFAULT_APP_NAME }
        if (existing != null) {
            if (existing.options == opts) return true
            existing.delete()
        }
        FirebaseApp.initializeApp(ctx.applicationContext, opts)
        prefs(ctx).edit().putString("options", JSON.encodeToString(PushOptions.serializer(), o)).apply()
        return true
    }

    fun permitted(ctx: Context) = Build.VERSION.SDK_INT < 33 ||
        ContextCompat.checkSelfPermission(ctx, Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED

    /** Свой номер каждому уведомлению (и его PendingIntent, +1…+3 — кнопки-ссылки). По времени нельзя: бот шлёт
     *  его с точностью до секунды, и две тревоги сразу открывали бы текст друг друга. Номера до 1000 — сводкам. */
    @Synchronized
    private fun nextId(ctx: Context): Int {
        val p = ctx.getSharedPreferences("push_ids", Context.MODE_PRIVATE)
        val id = nextNoteId(p.getInt("id", 0))
        p.edit().putInt("id", id).apply()
        return id
    }

    /** Не старше последнего показанного с тем же ключом. Повтор после «💤 На час» сюда не попадает: у него время
     *  повтора, и «✅», отправленное чуть раньше, иначе не убрало бы его из шторки. */
    @Synchronized
    private fun inOrder(ctx: Context, n: Note): Boolean {
        val p = ctx.getSharedPreferences("push_seen", Context.MODE_PRIVATE)
        if (!newEnough(n.ts, p.getLong(n.key, 0))) return false
        val e = p.edit().putLong(n.key, n.ts)
        if (p.all.size > SEEN_MAX) p.all.entries.sortedBy { it.value as? Long ?: 0 }.take(SEEN_MAX / 2)
            .forEach { if (it.key != n.key) e.remove(it.key) }
        e.apply()
        return true
    }

    /** FCM сменил токен, а бот о нём ещё не знает. */
    fun tokenPending(ctx: Context) = prefs(ctx).getBoolean("token_pending", false)
    fun setTokenPending(ctx: Context, on: Boolean) { prefs(ctx).edit().putBoolean("token_pending", on).apply() }

    fun offText() = if (BuildConfig.FUNNEL)
        "На сервере нет push для этой сборки: в Firebase нужно приложение ${BuildConfig.APPLICATION_ID} " +
            "(новый google-services.json на сервер) или push не настроен вовсе."
    else "На сервере push не настроен (секция push в config.yaml бота)."

    private suspend fun fcmToken(): String = suspendCancellableCoroutine { cont ->
        FirebaseMessaging.getInstance().token
            .addOnSuccessListener { cont.resume(it) }
            .addOnFailureListener { cont.resumeWithException(it) }
    }

    private val syncLock = Mutex()

    /** Сообщить боту о выборе на телефоне: включены — настройки с сервера → Firebase → токен на сервер,
     *  выключены — токен убрать. Возвращает причину, по которой push не заработают, или null. */
    suspend fun sync(ctx: Context, api: Api): String? = syncLock.withLock {
        if (!wanted(ctx)) {
            api.pushRegister("")
            if (FirebaseApp.getApps(ctx).isNotEmpty()) {
                try { FirebaseMessaging.getInstance().deleteToken() } catch (e: Exception) { }
            }
            return@withLock null
        }
        val info = api.pushInfo()
        if (!info.enabled) return@withLock "⚪ " + offText()
        if (!init(ctx, info.options)) return@withLock "⚠️ Сервер прислал неполные настройки Firebase."
        val token = try { fcmToken() } catch (e: CancellationException) { throw e } catch (e: Exception) {
            return@withLock "⚠️ Firebase не выдал токен: ${e.message ?: e.javaClass.simpleName}. Есть ли на телефоне сервисы Google?"
        }
        api.pushRegister(token)
        setTokenPending(ctx, false)
        null
    }

    /** До общего раздела push «Только тревоги» хранил сервер, и переключатели видов ему не мешали: выбор
     *  переносится в виды на телефоне, а сервер снова шлёт всё. */
    private suspend fun moveMode(ctx: Context, api: Api, info: PushInfo) {
        if (info.mode != "alerts") return
        Cat.entries.filterNot { it.alarm }.forEach { setCat(ctx, it, false) }
        api.pushMode("all")
    }

    /** При открытии приложения: дослать боту то, о чём он не знает. Возвращает true, если нужно разрешение. */
    suspend fun catchUp(ctx: Context, api: Api): Boolean {
        val info = api.pushInfo()
        moveMode(ctx, api, info)
        if (!wanted(ctx)) {
            if (info.registered) sync(ctx, api)   // выключили без связи
            return false
        }
        if (!info.enabled) return false
        if (saved(ctx) == null) init(ctx, info.options)
        if (!permitted(ctx)) return true
        if (!info.registered || tokenPending(ctx)) sync(ctx, api)
        return false
    }

    /** Нажатие открывает нужный экран приложения (Note.open), а текст уведомления — карточкой сверху. */
    private fun openIntent(ctx: Context, n: Note, code: Int): PendingIntent =
        PendingIntent.getActivity(ctx, code, Intent(ctx, MainActivity::class.java)
            .putExtra(EXTRA_NOTE, JSON.encodeToString(Note.serializer(), n))
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)

    @SuppressLint("MissingPermission")  // разрешение проверено в permitted()
    fun show(ctx: Context, n: Note, silent: Boolean, record: Boolean = true) {
        // Тревога дошла позже своего «✅ Восстановлено» (телефон был без сети): в историю, но не в шторку
        val late = record && SnoozeReceiver.wanted(n) && SnoozeReceiver.resolved(Notes.all(ctx), n)
        if (record) Notes.add(ctx, n)
        // Порядок — до выбора видов: опоздавшее не должно заменить в шторке более новое об этой же проблеме
        if (late || record && n.key.isNotEmpty() && n.key != TEST_KEY && !inOrder(ctx, n)) return
        if (!wanted(ctx) || !permitted(ctx)) return   // выключили без связи — сервер ещё шлёт
        val cat = n.category
        // У алерта с ключом — одно уведомление на проблему: «⏰ всё ещё», «✅ Восстановлено» заменяют прежнее.
        val tag = n.key.ifEmpty { null }?.let { "k:$it" }
        if (!catOn(ctx, cat) && n.key != TEST_KEY) {
            if (tag != null) NoteGroup.cancel(ctx, tag, 1)   // «✅» скрыто, а его тревога уже закончилась
            return
        }
        val id = nextId(ctx)
        val nid = if (tag != null) 1 else id
        val b = NotificationCompat.Builder(ctx, cat.channel)
            .setSmallIcon(R.drawable.ic_notify)
            .setContentTitle(n.head)
            .setContentText(n.text.lineSequence().firstOrNull() ?: "")
            .setStyle(NotificationCompat.BigTextStyle().bigText(n.text.ifEmpty { n.head }))
            .setSubText(listOf("${cat.icon} ${cat.label}", n.server).filter { it.isNotEmpty() }.joinToString(" · "))
            .setWhen(n.ts).setShowWhen(true)
            .setPriority(if (silent) NotificationCompat.PRIORITY_LOW else NotificationCompat.PRIORITY_HIGH)
            .setSilent(silent)
            .setContentIntent(openIntent(ctx, n, id))
            .setGroup("cat:${cat.id}")
            .setGroupAlertBehavior(NotificationCompat.GROUP_ALERT_CHILDREN)
            .setAutoCancel(true)
            .addExtras(Bundle().apply {   // строка в общей сводке вида: чей это сервер
                putString(NoteGroup.LINE, listOf(n.server, n.head).filter { it.isNotEmpty() }.joinToString(": "))
            })
        if (SnoozeReceiver.wanted(n)) b.addAction(
            NotificationCompat.Action.Builder(0, "💤 На час", SnoozeReceiver.action(ctx, n))
                .setAuthenticationRequired(true).build())   // с заблокированного экрана — после разблокировки
        // Кнопки-ссылки бота (🛒 Заказать …) — прямо в уведомлении
        n.links.forEachIndexed { i, l ->
            val pi = PendingIntent.getActivity(ctx, id + 1 + i, Intent(Intent.ACTION_VIEW, Uri.parse(l.url)),
                PendingIntent.FLAG_IMMUTABLE)
            b.addAction(0, l.text, pi)
        }
        val all = openIntent(ctx, Note(ts = n.ts, cat = cat.id, head = cat.label, open = "notes"), cat.ordinal)
        try {
            NoteGroup.show(ctx, tag, nid, b.build(), R.drawable.ic_notify, "${cat.icon} ${cat.label}", all)
        } catch (e: SecurityException) { }
    }

    /** «Выйти»: FCM-токен этого телефона недействителен — даже если сервер не узнал о выходе, следующий push
     *  FCM отклонит (UNREGISTERED), и бот забудет токен. Звать после того, как подключение стёрто, иначе
     *  onNewToken успеет отправить боту новый токен. */
    fun forget(ctx: Context) {
        prefs(ctx).edit().clear().apply()
        if (FirebaseApp.getApps(ctx).isNotEmpty()) {
            try { FirebaseMessaging.getInstance().deleteToken() } catch (e: Exception) { }
        }
    }

    /** «Выйти»: убрать все уведомления бота из шторки. */
    fun cancelAll(ctx: Context) {
        ctx.getSharedPreferences("push_seen", Context.MODE_PRIVATE).edit().clear().apply()
        NotificationManagerCompat.from(ctx).cancelAll()
    }
}

/** Сообщение не старше [last] — времени последнего показанного о том же. Время бот шлёт с точностью до секунды. */
fun newEnough(ts: Long, last: Long): Boolean = ts >= last

/** Следующий номер уведомления: 1000, 1010, … и снова с начала, не выходя за Int. */
fun nextNoteId(last: Int): Int = if (last < 1000 || last > Int.MAX_VALUE - 100) 1000 else last + 10

class MonitorApp : Application() {
    override fun onCreate() {
        super.onCreate()
        Push.channels(this)
        Push.saved(this)?.let { if (Push.wanted(this)) Push.init(this, it) }
    }
}

/** Сообщения FCM: только data (title, body, silent) — показываем сами, и в фоне, и при открытом приложении. */
class PushService : FirebaseMessagingService() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)

    override fun onMessageReceived(message: RemoteMessage) {
        if (Store(this).load() == null) return   // вышли из приложения — уведомлений нет
        PushProbe.arrived(this, message.data["probe"])
        val note = Note.fromData(message.data) ?: return
        Push.show(this, note, message.data["silent"] == "1")
        ServersWidget.afterPush(this, note.category)
    }

    override fun onNewToken(token: String) {
        val conn = Store(this).load() ?: return
        if (!Push.wanted(this)) return
        Push.setTokenPending(this, true)   // не дойдёт сейчас — PushAuto отправит при открытии приложения
        scope.launch {
            for (pause in listOf(0L, 5_000L, 30_000L)) {
                delay(pause)
                try {
                    Api(conn).pushRegister(token)
                    Push.setTokenPending(this@PushService, false)
                    return@launch
                } catch (e: Exception) { }
            }
        }
    }
}

/** При открытии приложения: сообщить серверу выбор на телефоне, если он его ещё не знает (с разрешением Android). */
@Composable
fun PushAuto(api: Api) {
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    val ask = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        if (granted) scope.launch { try { Push.sync(ctx, api) } catch (e: Exception) { } }
    }
    LaunchedEffect(Unit) {
        ServersWidget.refresh(ctx)   // открыли приложение — виджет тоже свежий
        val askPermission = try { Push.catchUp(ctx, api) } catch (e: CancellationException) { throw e } catch (e: Exception) { false }
        if (askPermission) ask.launch(Manifest.permission.POST_NOTIFICATIONS)
    }
}

/** Раздел «🔔 Push-уведомления» на экране «Ещё» (вид — общий PushCard). */
@Composable
fun PushSection(api: Api) {
    val ctx = LocalContext.current
    var unavailable by remember { mutableStateOf<String?>(null) }
    var trouble by remember { mutableStateOf<String?>(null) }
    LaunchedEffect(Unit) {
        // Строка состояния: по ней сразу видно, где обрыв (сервер, Firebase, регистрация)
        val info = try { api.pushInfo() } catch (e: ApiError) {
            trouble = ctx.getString(R.string.push_no_link)
            return@LaunchedEffect
        }
        unavailable = if (info.enabled) null else "⚪ " + Push.offText()
        trouble = when {
            FirebaseApp.getApps(ctx).isEmpty() -> "⚠️ Firebase не запустился (нужны сервисы Google)."
            !info.registered -> ctx.getString(R.string.push_off_server)
            else -> null
        }
    }
    PushCard(
        unavailable = unavailable,
        trouble = trouble,
        wanted = Push.wanted(ctx),
        onWanted = { Push.setWanted(ctx, it) },
        kinds = Cat.entries.map { PushKind(it.id, "${it.icon} ${it.label}", it.alarm) },
        off = Cat.entries.filterNot { Push.catOn(ctx, it) }.map { it.id }.toSet(),
        onOff = { off -> Cat.entries.forEach { Push.setCat(ctx, it, it.id !in off) } },
        sync = { try { Push.sync(ctx, api) } catch (e: ApiError) { ctx.getString(R.string.push_no_link) } },
        probe = api::pushTest,
    )
}
