package io.github.testbox017lab.monitor

import android.Manifest
import android.annotation.SuppressLint
import android.app.Application
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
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
import kotlinx.coroutines.launch
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlin.coroutines.resume
import kotlin.coroutines.resumeWithException

/** Push через Firebase: настройки проекта приходят с сервера (GET /api/v1/push), поэтому google-services.json
 *  в приложение не встроен. Сохраняются здесь, чтобы Firebase поднимался при запуске процесса от push-а. */
object Push {
    const val CH_LOUD = "alerts"
    const val CH_QUIET = "quiet"
    private const val PREFS = "push"
    const val EXTRA_TITLE = "push_title"
    const val EXTRA_BODY = "push_body"

    private fun prefs(ctx: Context) = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

    fun saved(ctx: Context): PushOptions? = prefs(ctx).getString("options", null)?.let {
        try { JSON.decodeFromString<PushOptions>(it) } catch (e: Exception) { null }
    }

    /** Пользователь выключил push кнопкой — сами не включаем. */
    fun wanted(ctx: Context) = prefs(ctx).getBoolean("wanted", true)
    fun setWanted(ctx: Context, on: Boolean) { prefs(ctx).edit().putBoolean("wanted", on).apply() }

    fun channels(ctx: Context) {
        val nm = ctx.getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(NotificationChannel(CH_LOUD, "Алерты", NotificationManager.IMPORTANCE_HIGH)
            .apply { description = "Сообщения бота со звуком" })
        nm.createNotificationChannel(NotificationChannel(CH_QUIET, "Без звука", NotificationManager.IMPORTANCE_LOW)
            .apply { description = "Тихие часы, отчёты и другие сообщения без звука" })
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

    private suspend fun fcmToken(): String = suspendCancellableCoroutine { cont ->
        FirebaseMessaging.getInstance().token
            .addOnSuccessListener { cont.resume(it) }
            .addOnFailureListener { cont.resumeWithException(it) }
    }

    /** Включить: настройки с сервера → Firebase → токен устройства на сервер. Текст — для экрана. */
    suspend fun enable(ctx: Context, api: Api): String {
        val info = api.pushInfo()
        if (!info.enabled) return "На сервере push не настроен (секция push в config.yaml бота)."
        if (!init(ctx, info.options)) return "Сервер прислал неполные настройки Firebase."
        val token = try { fcmToken() } catch (e: Exception) {
            return "Firebase не выдал токен: ${e.message ?: e.javaClass.simpleName}. Есть ли на телефоне сервисы Google?"
        }
        api.pushRegister(token)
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

    @SuppressLint("MissingPermission")  // разрешение проверено в permitted()
    fun show(ctx: Context, title: String, body: String, silent: Boolean) {
        if (!permitted(ctx)) return
        val id = (System.currentTimeMillis() % Int.MAX_VALUE).toInt()
        // Нажатие открывает само сообщение (не вкладку «Алерты»: push приходит на любое сообщение бота —
        // отчёт, итог действия, «снова работает»). Свой requestCode — у каждого уведомления свой текст.
        val open = PendingIntent.getActivity(ctx, id, Intent(ctx, MainActivity::class.java)
            .putExtra(EXTRA_TITLE, title).putExtra(EXTRA_BODY, body)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        val n = NotificationCompat.Builder(ctx, if (silent) CH_QUIET else CH_LOUD)
            .setSmallIcon(R.drawable.ic_notify)
            .setContentTitle(title)
            .setContentText(body.lineSequence().firstOrNull() ?: "")
            .setStyle(NotificationCompat.BigTextStyle().bigText(body))
            .setPriority(if (silent) NotificationCompat.PRIORITY_LOW else NotificationCompat.PRIORITY_HIGH)
            .setContentIntent(open)
            .setAutoCancel(true)
            .build()
        try {
            NotificationManagerCompat.from(ctx).notify(id, n)
        } catch (e: SecurityException) { }
    }
}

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
        val d = message.data
        val title = d["title"] ?: return
        Push.show(this, title, d["body"] ?: "", d["silent"] == "1")
        ServersWidget.refresh(this)
    }

    override fun onNewToken(token: String) {
        val conn = Store(this).load() ?: return
        if (!Push.wanted(this)) return
        scope.launch { try { Api(conn).pushRegister(token) } catch (e: Exception) { } }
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
            !info.registered -> try { Push.enable(ctx, api) } catch (e: Exception) { }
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
        status = when {
            !info.enabled -> "На сервере push не настроен (секция push в config.yaml бота)."
            on -> "Push-уведомления включены."
            else -> "Push-уведомления выключены."
        }
    }

    Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Text("🔔 Push-уведомления")
        Text(status, style = MaterialTheme.typography.bodySmall)
        if (on) OutlinedButton(onClick = { act { Push.disable(ctx, api) } }, enabled = !busy) { Text("Выключить") }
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
    }
}
