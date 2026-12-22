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
import android.provider.Settings
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import com.google.firebase.FirebaseApp
import com.google.firebase.FirebaseOptions
import com.google.firebase.messaging.FirebaseMessaging
import com.google.firebase.messaging.FirebaseMessagingService
import com.google.firebase.messaging.RemoteMessage
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlin.coroutines.resume
import kotlin.coroutines.resumeWithException

/** Push через Firebase: настройки проекта приходят с сервера (GET /api/v1/push), поэтому google-services.json
 *  в приложение не встроен. Сохраняются здесь, чтобы Firebase поднимался при запуске процесса от push-а. */
object Push {
    private const val PREFS = "push"
    const val EXTRA_NOTE = "push_note"
    private const val GROUP_ALARMS = "alarms"
    private const val GROUP_INFO = "info"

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

    /** Системные настройки уведомлений приложения: звук и важность по видам. */
    fun openSettings(ctx: Context) {
        ctx.startActivity(Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS)
            .putExtra(Settings.EXTRA_APP_PACKAGE, ctx.packageName).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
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

    /** Включить: настройки с сервера → Firebase → токен устройства на сервер. Текст — для экрана. */
    suspend fun enable(ctx: Context, api: Api): String {
        val info = api.pushInfo()
        if (!info.enabled) return offText()
        if (!init(ctx, info.options)) return "Сервер прислал неполные настройки Firebase."
        val token = try { fcmToken() } catch (e: Exception) {
            return "Firebase не выдал токен: ${e.message ?: e.javaClass.simpleName}. Есть ли на телефоне сервисы Google?"
        }
        api.pushRegister(token)
        setTokenPending(ctx, false)
        setWanted(ctx, true)
        return "Push-уведомления включены."
    }

    suspend fun disable(ctx: Context, api: Api): String {
        api.pushRegister("")
        setWanted(ctx, false)
        if (FirebaseApp.getApps(ctx).isNotEmpty()) {
            try { FirebaseMessaging.getInstance().deleteToken() } catch (e: Exception) { }
        }
        return "Push-уведомления выключены."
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
        if (late) return
        if (!permitted(ctx)) return
        val cat = n.category
        if (!catOn(ctx, cat) && n.key != TEST_KEY) return
        val id = nextId(ctx)
        // У алерта с ключом — одно уведомление на проблему: «⏰ всё ещё», «✅ Восстановлено» заменяют прежнее.
        val tag = n.key.ifEmpty { null }?.let { "k:$it" }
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
        if (SnoozeReceiver.wanted(n)) b.addAction(
            NotificationCompat.Action.Builder(0, "💤 На час", SnoozeReceiver.action(ctx, n))
                .setAuthenticationRequired(true).build())   // с заблокированного экрана — после разблокировки
        // Кнопки-ссылки бота (🛒 Заказать …) — прямо в уведомлении
        n.links.forEachIndexed { i, l ->
            val pi = PendingIntent.getActivity(ctx, id + 1 + i, Intent(Intent.ACTION_VIEW, Uri.parse(l.url)),
                PendingIntent.FLAG_IMMUTABLE)
            b.addAction(0, l.text, pi)
        }
        // Сводка группы: уведомления одного вида собираются под одной строкой
        val recent = Notes.recent(ctx, cat)
        val summary = NotificationCompat.Builder(ctx, cat.channel)
            .setSmallIcon(R.drawable.ic_notify)
            .setContentTitle("${cat.icon} ${cat.label}")
            .setStyle(NotificationCompat.InboxStyle().also { st ->
                recent.forEach { r -> st.addLine(listOf(r.server, r.head).filter { it.isNotEmpty() }.joinToString(": ")) }
            })
            .setGroup("cat:${cat.id}").setGroupSummary(true)
            .setGroupAlertBehavior(NotificationCompat.GROUP_ALERT_CHILDREN)
            .setSilent(true)
            .setContentIntent(openIntent(ctx, Note(ts = n.ts, cat = cat.id, head = cat.label, open = "notes"), cat.ordinal))
            .setAutoCancel(true)
        try {
            val nm = NotificationManagerCompat.from(ctx)
            nm.notify(tag, nid, b.build())
            nm.notify("sum:${cat.id}", 0, summary.build())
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
        NotificationManagerCompat.from(ctx).cancelAll()
    }
}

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

/** При открытии приложения: push не выключали кнопкой, а сервер его ещё не знает — включить (с разрешением). */
@Composable
fun PushAuto(api: Api) {
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    val ask = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        if (granted) scope.launch { try { Push.enable(ctx, api) } catch (e: Exception) { } }
    }
    LaunchedEffect(Unit) {
        ServersWidget.refresh(ctx)   // открыли приложение — виджет тоже свежий
        if (!Push.wanted(ctx)) return@LaunchedEffect
        val info = try { api.pushInfo() } catch (e: Exception) { return@LaunchedEffect }
        if (!info.enabled) return@LaunchedEffect
        if (Push.saved(ctx) == null) Push.init(ctx, info.options)
        when {
            !Push.permitted(ctx) -> ask.launch(Manifest.permission.POST_NOTIFICATIONS)
            !info.registered || Push.tokenPending(ctx) -> try { Push.enable(ctx, api) } catch (e: Exception) { }
        }
    }
}

/** Раздел «Push-уведомления» на экране «Ещё»: состояние и кнопка включить/выключить. */
@Composable
fun PushSection(api: Api) {
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    var status by remember { mutableStateOf("Проверяю push-уведомления…") }
    var on by remember { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    var onlyAlerts by remember { mutableStateOf(false) }

    fun act(block: suspend () -> String) {
        busy = true
        scope.launch {
            status = try { block() } catch (e: ApiError) { e.message ?: "Ошибка" }
            on = try { api.pushInfo().registered && Push.permitted(ctx) } catch (e: Exception) { on }
            busy = false
        }
    }
    val ask = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        if (granted) act { Push.enable(ctx, api) }
        else status = "Без разрешения на уведомления Android их не покажет. Его можно дать в настройках приложения."
    }

    LaunchedEffect(Unit) {
        val info = try { api.pushInfo() } catch (e: ApiError) { status = e.message ?: ""; return@LaunchedEffect }
        on = info.registered && Push.permitted(ctx)
        onlyAlerts = info.mode == "alerts"
        // Строка состояния: по ней сразу видно, где обрыв (сервер, разрешение Android, Firebase)
        status = when {
            !info.enabled -> "⚪ " + Push.offText()
            !Push.wanted(ctx) -> "⚪ Push выключены на этом телефоне."
            !Push.permitted(ctx) -> "⚠️ Нет разрешения Android на уведомления — нажмите «Включить»."
            FirebaseApp.getApps(ctx).isEmpty() -> "⚠️ Firebase не запустился — нажмите «Включить» (нужны сервисы Google)."
            !info.registered -> "⚠️ Сервер не знает этот телефон — нажмите «Включить»."
            else -> "✅ Push-уведомления включены."
        }
    }

    Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Text("🔔 Push-уведомления")
        Text(status, style = MaterialTheme.typography.bodySmall)
        if (on) Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedButton(onClick = { act { Push.disable(ctx, api) } }, enabled = !busy) { Text("Выключить") }
            OutlinedButton(onClick = { Push.openSettings(ctx) }) { Text("🔊 Звук по видам") }
        }
        else Button(onClick = {
            if (Push.permitted(ctx)) act { Push.enable(ctx, api) } else ask.launch(Manifest.permission.POST_NOTIFICATIONS)
        }, enabled = !busy) { Text("Включить") }
        if (on) Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text("Только тревоги")
                Text("Без отчётов, сводок, новостей хостингов, тарифов и итогов действий.",
                    style = MaterialTheme.typography.bodySmall)
            }
            Switch(checked = onlyAlerts, enabled = !busy, onCheckedChange = { v ->
                busy = true
                scope.launch {
                    try { api.pushMode(if (v) "alerts" else "all"); onlyAlerts = v }
                    catch (e: ApiError) { status = e.message ?: "Ошибка" }
                    busy = false
                }
            })
        }
        if (on) {
            Text("Какие виды показывать на этом телефоне", style = MaterialTheme.typography.titleSmall)
            Text("Выключенные не появляются в шторке, но остаются в истории «🔔 Уведомления». Пробный /app test " +
                "приходит всегда. Звук каждого вида — кнопкой «🔊 Звук по видам».", style = MaterialTheme.typography.bodySmall)
            Cat.entries.forEach { c -> CatSwitch(c) }
        }
    }
}

@Composable
private fun CatSwitch(c: Cat) {
    val ctx = LocalContext.current
    var checked by remember { mutableStateOf(Push.catOn(ctx, c)) }
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Text("${c.icon} ${c.label}", Modifier.weight(1f))
        Switch(checked = checked, onCheckedChange = { v -> Push.setCat(ctx, c, v); checked = v })
    }
}
