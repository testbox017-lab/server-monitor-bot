package io.github.testbox017lab.monitor

import android.content.Intent
import android.graphics.BitmapFactory
import android.os.Bundle
import androidx.fragment.app.FragmentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.Image
import androidx.compose.foundation.clickable
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.dynamicDarkColorScheme
import androidx.compose.material3.dynamicLightColorScheme
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.key
import androidx.compose.runtime.saveable.Saver
import androidx.compose.runtime.snapshots.Snapshot
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.saveable.rememberSaveableStateHolder
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleEventEffect
import com.journeyapps.barcodescanner.ScanContract
import com.journeyapps.barcodescanner.ScanOptions
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch

/** Вкладка, которую надо открыть (нажатие на push-уведомление). */
var requestedTab by mutableStateOf<Tab?>(null)

/** Нажатое push-уведомление: открыть его экран и показать текст карточкой сверху. */
var pushNote by mutableStateOf<Note?>(null)

private fun takePush(intent: Intent?) {
    val raw = intent?.getStringExtra(Push.EXTRA_NOTE) ?: return
    pushNote = try { JSON.decodeFromString(Note.serializer(), raw) } catch (e: Exception) { null }
}

class MainActivity : FragmentActivity() {  // FragmentActivity — для окна отпечатка (Lock.kt)
    /** Ссылка monitorbot://connect из QR-кода, открытая системной камерой. */
    private var pendingLink by mutableStateOf<String?>(null)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        // Ссылка из QR и уведомление — один раз: не после пересоздания экрана и не при запуске из списка недавних
        val again = savedInstanceState != null ||
            (intent?.flags ?: 0) and Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY != 0
        if (!again) {
            pendingLink = intent?.dataString
            if (intent?.getStringExtra("tab") == "alerts") requestedTab = Tab.ALERTS
            TileSource.tab(QuickAccess.screen(intent))?.let { requestedTab = it }
            takePush(intent)
        }
        QuickAccess.publish(this)
        val store = Store(this)
        setContent {
            val ctx = LocalContext.current
            val dark = isSystemInDarkTheme()
            LaunchedEffect(dark) { enableEdgeToEdge() }   // смена темы не пересоздаёт экран (configChanges)
            MaterialTheme(colorScheme = if (dark) dynamicDarkColorScheme(ctx) else dynamicLightColorScheme(ctx)) {
                App(store, pendingLink) { pendingLink = null }
            }
        }
    }

    override fun onStart() {
        super.onStart()
        AppLock.onStart(this)
    }

    override fun onStop() {
        super.onStop()
        AppLock.onStop()
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        pendingLink = intent.dataString
        if (intent.getStringExtra("tab") == "alerts") requestedTab = Tab.ALERTS
        TileSource.tab(QuickAccess.screen(intent))?.let { requestedTab = it }
        takePush(intent)
    }
}

enum class Tab(val icon: String, val label: String) {
    SERVERS("🖥", "Серверы"), ALERTS("🚨", "Алерты"), INCIDENTS("📒", "Журнал"), REPORT("📋", "Отчёт"), MORE("⚙️", "Ещё")
}

@Composable
fun App(store: Store, link: String?, linkUsed: () -> Unit) {
    var conn by remember { mutableStateOf(store.load()) }
    var linkError by remember { mutableStateOf<String?>(null) }
    var denied by remember { mutableStateOf(false) }   // бот больше не принимает токен этого телефона
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    val screens = rememberSaveableStateHolder()   // после отпечатка — то же место, что и до него
    val fromLink = link?.let { parseConnectUri(it) }
    LaunchedEffect(link) {
        if (link != null && fromLink == null && BuildConfig.FUNNEL && lacksFunnel(link)) {
            linkError = NO_FUNNEL
            linkUsed()
        }
    }
    // Закрыто отпечатком (без подключения закрывать нечего). Новая ссылка подождёт: спросим о ней после входа
    if (conn != null && !denied && AppLock.closed(ctx)) return AppLockScreen()
    /** Подключили только что: владелец у экрана, отпечаток спросим в следующий раз. */
    fun use(new: Connection) {
        store.save(new)
        AppLock.unlock()
        conn = new
        denied = false
    }
    if (fromLink != null && fromLink != conn) {
        // Новый QR-код из бота: спросим, прежде чем заменить подключение
        AlertDialog(
            onDismissRequest = linkUsed,
            title = { Text("Подключиться?") },
            text = { Text("Сервер ${fromLink.url}") },
            confirmButton = { TextButton(onClick = {
                linkUsed()
                scope.launch {
                    try {
                        use(connect(fromLink))
                    } catch (e: ApiError) {
                        linkError = e.message
                    }
                }
            }) { Text("Да") } },
            dismissButton = { TextButton(onClick = linkUsed) { Text("Отмена") } },
        )
    }
    linkError?.let {
        AlertDialog(onDismissRequest = { linkError = null }, title = { Text("Не подключилось") }, text = { Text(it) },
            confirmButton = { TextButton(onClick = { linkError = null }) { Text("OK") } })
    }
    val c = conn
    when {
        c == null -> SetupScreen { use(it) }
        // История уведомлений и настройки остаются: нужен только новый QR-код
        denied -> SetupScreen(
            notice = "Бот не принимает токен этого телефона: доступ отозван или устройство с этим именем подключили заново. " +
                "Отсканируйте новый QR-код — история и настройки сохранятся.",
            onForget = { wipe(ctx); conn = null; denied = false },
        ) { use(it) }
        // Новое подключение — экран с нуля: свои данные и регистрация push на новом токене
        else -> key(c) {
            val api = remember { Api(c, Offline(Offline.dir(ctx.filesDir), c.token)) { denied = true; Offline.wipe(ctx.filesDir) } }
            screens.SaveableStateProvider(c.hashCode()) { MainScreen(api, c) { conn = null } }
        }
    }
}

/** Стереть на телефоне всё о боте: подключение, историю, push, данные виджета. */
fun wipe(ctx: android.content.Context) {
    Notes.clear(ctx)
    Offline.wipe(ctx.filesDir)
    Push.cancelAll(ctx)
    Store(ctx).clear()     // сначала стереть подключение, потом FCM-токен (см. Push.forget)
    Push.forget(ctx)
    ServersWidget.forget(ctx)
    QuickAccess.wipe(ctx)
}

const val NO_FUNNEL = "В QR-коде нет адреса Funnel: в config.yaml бота не задан api.funnel_url (или бот не обновлён)."

/** Подключение по токену из QR-кода: сразу меняем его на постоянный (POST /link; бот удаляет сообщение с QR).
 *  Через Funnel токен из QR годится только для обмена. Старый бот без /link (404) — оставляем токен и проверяем /ping. */
suspend fun connect(c: Connection): Connection {
    val api = Api(c)
    val linked = try {
        retryNet { api.link() }.token.takeIf { validToken(it) }?.let { Connection(c.url, it) }
    } catch (e: ApiError) {
        if (e.code != 404) throw e
        null
    }
    if (linked != null) return linked
    api.ping()
    return c
}

/** Разделы вкладки «Ещё», куда ведут уведомления. */
val MORE_SUBS = mapOf("allupd" to "⬆️ Обновления серверов", "notes" to "🔔 Уведомления", "billing" to "💰 Оплата", "stock" to "📦 Тарифы",
    "news" to "📣 Хостинги")
val SERVER_VIEWS = setOf("card", "procs", "logs", "updates", "banned", "speed")

// ---------- подключение ----------

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun SetupScreen(notice: String? = null, onForget: (() -> Unit)? = null, onDone: (Connection) -> Unit) {
    var url by remember { mutableStateOf("") }
    var token by remember { mutableStateOf("") }
    var error by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()

    fun tryConnect(c: Connection) {
        busy = true
        error = null
        scope.launch {
            try {
                onDone(connect(c))
            } catch (e: ApiError) {
                error = e.message
            } finally {
                busy = false
            }
        }
    }

    fun fromText(text: String?) {
        val raw = text?.let { findConnectLink(it) ?: it.trim() }
        val c = raw?.let { parseConnectUri(it) }
        when {
            c != null -> tryConnect(c)
            raw != null && BuildConfig.FUNNEL && lacksFunnel(raw) -> error = NO_FUNNEL
            else -> error = "Это не QR-код и не ссылка из бота (/app add)."
        }
    }

    val ctx = LocalContext.current
    val scan = androidx.activity.compose.rememberLauncherForActivityResult(ScanContract()) { res ->
        res.contents?.let { fromText(it) }
    }
    // Снимок экрана с QR-кодом (бот прислал его на этот же телефон): системный выбор фото, без разрешений
    val pick = androidx.activity.compose.rememberLauncherForActivityResult(
        androidx.activity.result.contract.ActivityResultContracts.PickVisualMedia()
    ) { uri ->
        if (uri != null) scope.launch {
            val text = qrFromImage(ctx, uri)
            if (text == null) error = "На картинке не нашёлся QR-код. Обрежьте снимок до QR-кода или вставьте ссылку."
            else fromText(text)
        }
    }

    Scaffold(topBar = { TopAppBar(title = { Text("Подключение к боту") }) }) { pad ->
        Column(
            Modifier.padding(pad).imePadding().padding(16.dp).verticalScroll(rememberScrollState()),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            notice?.let { Text(it, color = MaterialTheme.colorScheme.error) }
            if (BuildConfig.FUNNEL) {
                Text("Эта сборка ходит к боту через Tailscale Funnel (HTTPS из интернета): Tailscale на телефоне не нужен.")
                Text("1. В Telegram отправьте боту /app add Имя — придёт QR-код. Если на телефоне стоит и основное " +
                    "приложение «Монитор», дайте этому другое имя (например, /app add Телефон-Funnel).")
            } else {
                Text("1. На телефоне включите Tailscale (та же сеть, что у сервера).")
                Text("2. В Telegram отправьте боту /app add Телефон — придёт QR-код.")
            }
            Text("${if (BuildConfig.FUNNEL) 2 else 3}. Отсканируйте его здесь или обычной камерой. Бот прислал QR на этот же " +
                "телефон — нажмите в Telegram на ссылку под QR-кодом (она скопируется) и «📋 Вставить ссылку», " +
                "или сохраните снимок экрана и «🖼 QR из фото».")
            Button(
                onClick = {
                    scan.launch(ScanOptions().setDesiredBarcodeFormats(ScanOptions.QR_CODE)
                        .setPrompt("QR-код из бота").setBeepEnabled(false).setOrientationLocked(true))
                },
                enabled = !busy, modifier = Modifier.fillMaxWidth()
            ) { Text("📷 Сканировать QR-код") }
            OutlinedButton(
                onClick = {
                    val cm = ctx.getSystemService(android.content.ClipboardManager::class.java)
                    val text = cm?.primaryClip?.takeIf { it.itemCount > 0 }?.getItemAt(0)?.coerceToText(ctx)?.toString()
                    if (text.isNullOrBlank()) error = "Буфер обмена пуст: нажмите в Telegram на ссылку под QR-кодом."
                    else fromText(text)
                },
                enabled = !busy, modifier = Modifier.fillMaxWidth()
            ) { Text("📋 Вставить ссылку") }
            OutlinedButton(
                onClick = {
                    pick.launch(androidx.activity.result.PickVisualMediaRequest(
                        androidx.activity.result.contract.ActivityResultContracts.PickVisualMedia.ImageOnly))
                },
                enabled = !busy, modifier = Modifier.fillMaxWidth()
            ) { Text("🖼 QR из фото") }
            Text("Или вручную:", style = MaterialTheme.typography.titleSmall)
            OutlinedTextField(url, { url = it },
                label = { Text(if (BuildConfig.FUNNEL) "Адрес Funnel, например https://сервер.tailnet.ts.net"
                               else "Адрес, например http://100.64.0.1:8787") },
                singleLine = true, modifier = Modifier.fillMaxWidth())
            OutlinedTextField(token, { token = it }, label = { Text("Токен") }, singleLine = true,
                visualTransformation = PasswordVisualTransformation(), modifier = Modifier.fillMaxWidth())
            OutlinedButton(
                onClick = {
                    val u = normalizeUrl(url, httpsOnly = BuildConfig.FUNNEL)
                    when {
                        u == null -> error = if (BuildConfig.FUNNEL) "Адрес Funnel начинается с https://"
                                             else "Адрес должен начинаться с http:// или https://"
                        !validToken(token) -> error = "Токен не похож на токен из бота"
                        else -> tryConnect(Connection(u, token.trim()))
                    }
                },
                enabled = !busy, modifier = Modifier.fillMaxWidth()
            ) { Text("Подключиться") }
            if (busy) CircularProgressIndicator()
            error?.let { Text(it, color = MaterialTheme.colorScheme.error) }
            onForget?.let { TextButton(onClick = it) { Text("🚪 Выйти и стереть данные на телефоне") } }
        }
    }
}

// ---------- основной экран ----------

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun MainScreen(api: Api, conn: Connection, onLogout: () -> Unit) {
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    var tab by rememberSaveable { mutableStateOf(Tab.SERVERS) }
    var open by rememberSaveable(stateSaver = SERVER_SAVER) { mutableStateOf<ServerItem?>(null) }
    var serverView by rememberSaveable { mutableStateOf("card") }
    var sub by rememberSaveable { mutableStateOf<String?>(null) }
    var visit by remember { mutableStateOf(0) }   // переход по уведомлению: перечитать экран, даже если он уже открыт
    var newVersion by rememberSaveable { mutableStateOf<String?>(null) }
    var banner by remember { mutableStateOf<Note?>(null) }
    var exit by remember { mutableStateOf(false) }
    PushAuto(api)
    LaunchedEffect(Unit) { AppUpdate.daily(ctx)?.let { newVersion = it } }

    /** Перейти туда, куда ведёт уведомление (из шторки или из истории). */
    fun go(n: Note) {
        open = null; sub = null; visit++
        when {
            n.open == "alerts" -> tab = Tab.ALERTS
            n.open == "report" -> tab = Tab.REPORT
            n.open in MORE_SUBS -> { tab = Tab.MORE; sub = n.open }
            n.open in SERVER_VIEWS && n.srv.isNotEmpty() -> {
                tab = Tab.SERVERS
                serverView = n.open
                open = ServerItem(id = n.srv, title = n.server.ifEmpty { n.srv })
            }
            n.open.isNotEmpty() -> tab = Tab.SERVERS
        }
        banner = if (n.open == "notes") null else n
    }

    fun logout() {
        val api = Api(conn)   // отдельный: отказ 401 здесь — не повод показывать экран переподключения
        scope.launch {
            // Сервер отзывает токен устройства (как /app revoke) и перестаёт слать push. Старый бот без /logout —
            // хотя бы снять push. Нет связи — всё равно выходим и подсказываем /app revoke.
            val revoked = try {
                kotlinx.coroutines.withTimeout(5000) { api.logout() }
                true
            } catch (e: ApiError) {
                if (e.code == 404) try { kotlinx.coroutines.withTimeout(5000) { api.pushRegister("") } } catch (x: Exception) { }
                e.code == 401   // токен уже отозван — закрывать нечего
            } catch (e: Exception) { false }
            wipe(ctx)
            if (!revoked) android.widget.Toast.makeText(ctx,
                "Сервер не ответил: чтобы закрыть доступ этого телефона, отправьте боту /app revoke Имя",
                android.widget.Toast.LENGTH_LONG).show()
            onLogout()
        }
    }

    LaunchedEffect(requestedTab) {
        requestedTab?.let { tab = it; open = null; sub = null; visit++; requestedTab = null }
    }
    LaunchedEffect(pushNote) {
        pushNote?.let { go(it); pushNote = null }
    }
    BackHandler(enabled = open != null) { open = null }
    BackHandler(enabled = open == null && sub != null) { sub = null }
    BackHandler(enabled = open == null && sub == null && tab != Tab.SERVERS) { tab = Tab.SERVERS }
    if (exit) ExitDialog(onClose = { exit = false }, onLogout = { exit = false; logout() })

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text(open?.title ?: sub?.let { MORE_SUBS[it] } ?: tab.label) },
                navigationIcon = {
                    if (open != null) TextButton(onClick = { open = null }) { Text("←") }
                    else if (sub != null) TextButton(onClick = { sub = null }) { Text("←") }
                },
                actions = { TextButton(onClick = { exit = true }) { Text("🚪 Выход") } },
            )
        },
        bottomBar = {
            if (open == null) NavigationBar {
                Tab.entries.forEach { t ->
                    NavigationBarItem(selected = tab == t && sub == null, onClick = { tab = t; sub = null },
                        icon = { Text(t.icon) }, label = { Text(t.label) })
                }
            }
        },
    ) { pad ->
        Column(Modifier.padding(pad).fillMaxSize()) {
            banner?.let { NoteBanner(it) { banner = null } }
            newVersion?.let { v ->
                UpdateBanner(v, onOpen = { newVersion = null; open = null; sub = null; tab = Tab.MORE }, onClose = { newVersion = null })
            }
            Box(Modifier.weight(1f)) {
                val srv = open
                val s2 = sub
                if (srv != null) {
                    key(visit) { ServerScreen(api, srv, serverView) }
                } else if (s2 != null) {
                    when (s2) {
                        "notes" -> NotesScreen { go(it) }
                        "allupd" -> FleetView(api)
                        else -> HostingView(api, s2)
                    }
                } else when (tab) {
                    Tab.SERVERS -> ServersScreen(api, visit, onUpdates = { sub = "allupd" }) { serverView = "card"; open = it }
                    Tab.ALERTS -> AlertsScreen(api, visit)
                    Tab.INCIDENTS -> IncidentsScreen(api, visit)
                    Tab.REPORT -> ReportScreen(api)
                    Tab.MORE -> MoreScreen(api, conn, onOpen = { sub = it }, onExit = { exit = true })
                }
            }
        }
    }
}

private val SERVER_SAVER = Saver<ServerItem?, String>(
    save = { s -> s?.let { JSON.encodeToString(ServerItem.serializer(), it) } ?: "" },
    restore = { t -> if (t.isEmpty()) null else JSON.decodeFromString(ServerItem.serializer(), t) },
)

/** «🚪 Выход»: закрыть приложение или выйти совсем (адрес, токен, история и push на этом телефоне). */
@Composable
fun ExitDialog(onClose: () -> Unit, onLogout: () -> Unit) {
    val ctx = LocalContext.current
    var sure by remember { mutableStateOf(false) }
    AlertDialog(
        onDismissRequest = onClose,
        title = { Text(if (sure) "Выйти из аккаунта?" else "Выход") },
        text = {
            Text(if (sure) "Бот отзовёт доступ этого телефона, адрес, токен и история уведомлений будут удалены, " +
                    "push сюда больше не придут. Вернуться — снова по QR-коду из /app add."
            else "Закрыть приложение — push-уведомления продолжат приходить.\n\n" +
                    "Выйти из аккаунта — отключить этот телефон от бота.")
        },
        confirmButton = {
            if (sure) TextButton(onClick = onLogout) { Text("Выйти") }
            else TextButton(onClick = { onClose(); (ctx as? android.app.Activity)?.finishAndRemoveTask() }) {
                Text("Закрыть приложение")
            }
        },
        dismissButton = {
            if (sure) TextButton(onClick = onClose) { Text("Отмена") }
            else TextButton(onClick = { sure = true }) { Text("Выйти из аккаунта") }
        },
    )
}

/** Текст нажатого уведомления над экраном, куда оно привело; кнопки-ссылки бота (🛒 Заказать …). */
@Composable
fun NoteBanner(n: Note, onClose: () -> Unit) {
    val ctx = LocalContext.current
    var full by remember(n) { mutableStateOf(false) }
    Card(Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 6.dp).clickable { full = !full },
        colors = CardDefaults.cardColors(containerColor = if (n.category.alarm && n.category != Cat.OK)
            MaterialTheme.colorScheme.errorContainer else MaterialTheme.colorScheme.secondaryContainer)) {
        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(listOf("${n.category.icon} ${n.category.label}", n.server, fmtTime(n.ts / 1000.0))
                    .filter { it.isNotEmpty() }.joinToString(" · "),
                    style = MaterialTheme.typography.labelSmall, modifier = Modifier.weight(1f))
                TextButton(onClick = onClose) { Text("✕") }
            }
            Text(n.head, fontWeight = FontWeight.Bold)
            if (n.text.isNotEmpty()) SelectionContainer {
                Text(n.text, maxLines = if (full) Int.MAX_VALUE else 4,
                    overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis,
                    style = MaterialTheme.typography.bodySmall)
            }
            n.links.forEach { l ->
                OutlinedButton(onClick = { openUrl(ctx, l.url) }, modifier = Modifier.fillMaxWidth()) { Text(l.text) }
            }
        }
    }
}

fun openUrl(ctx: android.content.Context, url: String) {
    try {
        ctx.startActivity(Intent(Intent.ACTION_VIEW, android.net.Uri.parse(url)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    } catch (e: Exception) { }
}

/** «🔔 Уведомления»: всё, что пришло на телефон, с фильтром по видам и серверам. Новые — внизу, как в чате
 *  (список перевёрнут: первый элемент — нижний). Нажатие — туда же, куда push. */
@Composable
fun NotesScreen(onOpen: (Note) -> Unit) {
    val ctx = LocalContext.current
    var version by remember { mutableStateOf(0) }
    val all = remember(version, Notes.tick) { Notes.all(ctx) }
    var cat by remember { mutableStateOf<Cat?>(null) }
    var server by remember { mutableStateOf<String?>(null) }
    val shown = remember(all, cat, server) {
        all.filter { (cat == null || it.category == cat) && (server == null || it.server == server) }
    }
    val list = rememberSaveable(cat, server, saver = LazyListState.Saver) { LazyListState() }
    // Смотрели на самое новое — показать и пришедшее; читали старое — оно остаётся на месте (ключи записей)
    val follow = remember(shown) {
        Snapshot.withoutReadObservation { list.firstVisibleItemIndex == 0 && list.firstVisibleItemScrollOffset == 0 }
    }
    LaunchedEffect(shown) { if (follow) list.scrollToItem(0) }
    Column(Modifier.fillMaxSize()) {
        Column(Modifier.padding(start = 12.dp, end = 12.dp, top = 12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                FilterChip(selected = cat == null, onClick = { cat = null }, label = { Text("Все ${all.size}") })
                Cat.entries.forEach { c ->
                    val n = all.count { it.category == c }
                    if (n > 0) FilterChip(selected = cat == c, onClick = { cat = if (cat == c) null else c },
                        label = { Text("${c.icon} ${c.label} $n") })
                }
            }
            val servers = all.map { it.server }.filter { it.isNotEmpty() }.distinct()
            if (servers.size > 1) Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                FilterChip(selected = server == null, onClick = { server = null }, label = { Text("Все серверы") })
                servers.forEach { sv ->
                    FilterChip(selected = server == sv, onClick = { server = if (server == sv) null else sv },
                        label = { Text("🖥 $sv") })
                }
            }
        }
        LazyColumn(Modifier.weight(1f).fillMaxWidth(), list, contentPadding = PaddingValues(12.dp), reverseLayout = true,
            verticalArrangement = Arrangement.spacedBy(8.dp, Alignment.Top)) {
            if (shown.isEmpty()) item {
                Text(if (all.isEmpty()) "Пока ничего не пришло. Здесь будут push-уведомления бота, по видам." else "Таких уведомлений нет.")
            }
            val seen = HashMap<String, Int>()   // одинаковые записи одной секунды: ключи в списке не должны повторяться
            shown.groupBy { DAY.format(java.util.Date(it.ts)) }.forEach { (day, notes) ->
                notes.forEach { n ->
                    val id = "${n.ts}|${n.key}|${n.head}"
                    val copy = seen.merge(id, 1, Int::plus)
                    item(key = "$id|$copy") { NoteCard(n) { onOpen(n) } }
                }
                item(key = "day|$day") { Text(day, style = MaterialTheme.typography.titleSmall, modifier = Modifier.padding(top = 4.dp)) }
            }
            if (all.isNotEmpty()) item {
                TextButton(onClick = { Notes.clear(ctx); version++ }) { Text("🗑 Очистить историю") }
            }
        }
    }
}

@Composable
private fun NoteCard(n: Note, onClick: () -> Unit) {
    Card(Modifier.fillMaxWidth().clickable(onClick = onClick)) {
        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Text(listOf(n.category.icon, TIME.format(java.util.Date(n.ts)), n.server)
                .filter { it.isNotEmpty() }.joinToString(" · "), style = MaterialTheme.typography.labelSmall)
            Text(n.head, fontWeight = FontWeight.Bold)
            if (n.text.isNotEmpty()) Text(n.text, maxLines = 3,
                overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis,
                style = MaterialTheme.typography.bodySmall)
        }
    }
}

private val DAY = java.text.SimpleDateFormat("d MMMM, EEEE", java.util.Locale("ru"))
private val TIME = java.text.SimpleDateFormat("HH:mm", java.util.Locale.getDefault())

/** «💰 Оплата», «📦 Тарифы» (с кнопками заказа), «📣 Хостинги» — тот же текст, что в Telegram. */
@Composable
fun HostingView(api: Api, what: String) {
    val ctx = LocalContext.current
    var refresh by remember(what) { mutableStateOf(false) }
    var reload by remember(what) { mutableStateOf(0) }
    Loader(api, what to reload, load = { bot ->
        val r = refresh
        if (bot === api) refresh = false
        bot.hosting(what, r)
    }) { h ->
        Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
            h.links.forEach { l ->
                Button(onClick = { openUrl(ctx, l.url) }, modifier = Modifier.fillMaxWidth()) { Text(l.text) }
            }
            SelectionContainer { Text(tgHtml(h.html)) }
            if (what != "stock") OutlinedButton(onClick = { refresh = true; reload++ }, modifier = Modifier.fillMaxWidth()) {
                Text("🔄 Обновить с сайта")
            }
            if (what == "stock") Text("Список наблюдения меняется в Telegram: «📦 Тарифы».",
                style = MaterialTheme.typography.bodySmall)
        }
    }
}

/** Данные старше этого при возврате в приложение перечитываются. */
private const val STALE_MS = 60_000L

/** Загрузка с «потянуть вниз — обновить», временем обновления и текстом ошибки. key — другие данные (экран с нуля),
 *  reload — те же данные заново (прежние остаются на экране, пока не придут новые). На только что открытом экране
 *  сразу показывается последний ответ бота, сохранённый на телефоне: он же остаётся, если связи нет.
 *  end — новое внизу: список открывается с конца, время обновления и ошибка остаются над ним. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun <T> Loader(api: Api, key: Any?, reload: Any? = null, load: suspend (Api) -> T, end: Boolean = false, content: @Composable (T) -> Unit) {
    var data by remember(key) { mutableStateOf<T?>(null) }
    var error by remember(key) { mutableStateOf<String?>(null) }
    var refreshing by remember(key) { mutableStateOf(false) }
    var tick by remember(key) { mutableStateOf(0) }
    var loadedAt by remember(key) { mutableStateOf(0L) }
    LifecycleEventEffect(Lifecycle.Event.ON_RESUME) {
        if (loadedAt > 0 && System.currentTimeMillis() - loadedAt > STALE_MS) tick++
    }
    LaunchedEffect(key, tick, reload) {
        refreshing = true
        if (data == null) {
            val phone = api.saved()
            try {
                data = load(phone)
                loadedAt = phone.savedAt
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) { }   // ещё не сохраняли или формат уже другой — ждём бота
        }
        try {
            data = load(api)
            loadedAt = System.currentTimeMillis()
            error = null
        } catch (e: ApiError) {
            error = e.message
        } finally {
            refreshing = false
        }
    }
    PullToRefreshBox(isRefreshing = refreshing, onRefresh = { tick++ }, modifier = Modifier.fillMaxSize()) {
        val d = data
        val status: @Composable () -> Unit = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                error?.let { Text(it, color = MaterialTheme.colorScheme.error) }
                if (loadedAt > 0) Text((if (error != null) "⚠️ " else "") + "обновлено ${fmtTime(loadedAt / 1000.0)}",
                    style = MaterialTheme.typography.labelSmall,
                    color = if (error != null) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
        val hasStatus = error != null || loadedAt > 0
        Column(Modifier.fillMaxSize()) {
            if (end && hasStatus) Box(Modifier.padding(start = 12.dp, end = 12.dp, top = 12.dp)) { status() }
            LazyColumn(Modifier.weight(1f).fillMaxWidth(), contentPadding = PaddingValues(12.dp), reverseLayout = end,
                verticalArrangement = Arrangement.spacedBy(8.dp, Alignment.Top)) {
                if (!end && hasStatus) item { status() }
                if (d != null) item { content(d) }
                else if (error == null) item { Text("Загрузка…") }
            }
        }
    }
}

@Composable
fun ServersScreen(api: Api, visit: Int, onUpdates: () -> Unit, onOpen: (ServerItem) -> Unit) {
    Loader(api, Unit, visit to Notes.tick, load = { it.servers() }) { resp ->
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            resp.servers.forEach { s -> ServerRow(s) { onOpen(s) } }
            OutlinedButton(onClick = onUpdates, modifier = Modifier.fillMaxWidth()) { Text(MORE_SUBS.getValue("allupd")) }
        }
    }
}

@Composable
fun ServerRow(s: ServerItem, onClick: () -> Unit) {
    val icon = if (s.noLink) "📡" else if (s.alerts > 0) "🔴" else "🟢"
    val color = when {
        s.noLink -> MaterialTheme.colorScheme.surfaceVariant
        s.alerts > 0 -> MaterialTheme.colorScheme.errorContainer
        else -> MaterialTheme.colorScheme.secondaryContainer
    }
    Card(Modifier.fillMaxWidth().clickable(onClick = onClick), colors = CardDefaults.cardColors(containerColor = color)) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Text("$icon ${s.title}", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
            val parts = listOfNotNull(
                s.cpu?.let { "CPU %.0f%%".format(it) }, s.ram?.let { "RAM %.0f%%".format(it) },
                s.disk?.let { "диск %.0f%%".format(it) })
            if (parts.isNotEmpty()) Text(parts.joinToString(" · "))
            if (s.noLink) Text("нет связи" + (s.error?.let { ": $it" } ?: ""))
            else if (s.alerts > 0) Text("алертов: ${s.alerts}")
            s.traffic?.let { t ->
                Text("🌐 сутки ↓ ${fmtBytes(t.dayRx)} ↑ ${fmtBytes(t.dayTx)} · месяц ↓ ${fmtBytes(t.monthRx)} ↑ ${fmtBytes(t.monthTx)}",
                    style = MaterialTheme.typography.bodySmall)
            }
        }
    }
}

@Composable
fun ServerScreen(api: Api, s: ServerItem, initial: String = "card") {
    var view by rememberSaveable(s.id, initial) { mutableStateOf(initial) }
    Column(Modifier.fillMaxSize()) {
        Row(Modifier.horizontalScroll(rememberScrollState()).padding(horizontal = 12.dp, vertical = 4.dp),
            horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            listOf("card" to "🖥 Карточка", "procs" to "🔝 Процессы", "logs" to "📜 Логи", "updates" to "📦 Обновления",
                "banned" to "🚫 IP", "speed" to "🚀 Скорость").forEach { (v, name) ->
                FilterChip(selected = view == v, onClick = { view = v }, label = { Text(name) })
            }
        }
        Box(Modifier.weight(1f)) {
            when (view) {
                "procs" -> ProcsView(api, s.id)
                "logs" -> LogsView(api, s.id)
                "updates" -> UpdatesView(api, s.id)
                "banned" -> BannedView(api, s.id)
                "speed" -> SpeedView(api, s.id)
                else -> CardView(api, s)
            }
        }
    }
}

@Composable
fun CardView(api: Api, s: ServerItem) {
    var period by remember { mutableStateOf("24h") }
    var gen by remember(s.id) { mutableStateOf(0) }   // карточка перечитана — перерисовать и график
    Loader(api, s.id, load = { bot -> bot.card(s.id).also { if (bot === api) gen++ } }) { card ->
        Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                listOf("1h" to "1 час", "24h" to "24 часа", "7d" to "7 дней").forEach { (p, name) ->
                    FilterChip(selected = period == p, onClick = { period = p }, label = { Text(name) })
                }
            }
            Chart(api, s.id, period, gen)
            SelectionContainer { Text(tgHtml(card.html)) }
            ActionsSection(api, s.id)
        }
    }
}

/** Топ процессов: тот же текст, что «🔝 Процессы» в Telegram. Потянуть вниз — обновить. */
@Composable
fun ProcsView(api: Api, id: String) {
    var by by remember(id) { mutableStateOf("cpu") }
    Loader(api, id to by, load = { it.procs(id, by) }) { p ->
        Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                FilterChip(selected = by == "cpu", onClick = { by = "cpu" }, label = { Text("По CPU") })
                FilterChip(selected = by == "mem", onClick = { by = "mem" }, label = { Text("По памяти") })
            }
            SelectionContainer {
                Text(tgHtml(p.html), Modifier.horizontalScroll(rememberScrollState()), fontSize = 12.sp, softWrap = false)
            }
        }
    }
}

/** Логи контейнеров и служб: сначала список, затем последние строки выбранного. */
@Composable
fun LogsView(api: Api, id: String) {
    var name by remember(id) { mutableStateOf<String?>(null) }
    var tail by remember(id) { mutableStateOf(50) }
    BackHandler(enabled = name != null) { name = null }
    val n = name
    if (n == null) {
        Loader(api, id, load = { it.logTargets(id) }) { r ->
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                if (r.targets.isEmpty()) Text("Логов для просмотра нет: бот не следит ни за одним контейнером или службой.")
                r.targets.forEach { t ->
                    OutlinedButton(onClick = { name = t.name }, modifier = Modifier.fillMaxWidth()) {
                        Text((if (t.kind == "svc") "⚙️ " else "🐳 ") + t.name)
                    }
                }
            }
        }
    } else {
        Loader(api, Triple(id, n, tail), load = { it.logs(id, n, tail) }) { r ->
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                    TextButton(onClick = { name = null }) { Text("← Все логи") }
                    listOf(50, 200).forEach { t ->
                        FilterChip(selected = tail == t, onClick = { tail = t }, label = { Text("$t строк") })
                    }
                }
                Text("📜 $n", fontWeight = FontWeight.Bold)
                SelectionContainer {
                    Text(r.text.ifEmpty { "(пусто)" }, Modifier.horizontalScroll(rememberScrollState()),
                        fontFamily = FontFamily.Monospace, fontSize = 11.sp, softWrap = false)
                }
            }
        }
    }
}

@Composable
fun Chart(api: Api, id: String, period: String, gen: Int) {
    var img by remember(id, period) { mutableStateOf<android.graphics.Bitmap?>(null) }
    var err by remember(id, period) { mutableStateOf<String?>(null) }
    LaunchedEffect(id, period, gen) {
        if (img == null) try {
            val b = api.saved().chart(id, period)
            img = BitmapFactory.decodeByteArray(b, 0, b.size)
        } catch (e: NotSaved) { }
        try {
            val b = api.chart(id, period)
            img = BitmapFactory.decodeByteArray(b, 0, b.size)
            err = if (img == null) "Не удалось показать график." else null
        } catch (e: ApiError) {
            err = e.message
        }
    }
    val b = img
    when {
        b != null -> Image(b.asImageBitmap(), "График", Modifier.fillMaxWidth(), contentScale = ContentScale.FillWidth)
        err != null -> Text(err ?: "", style = MaterialTheme.typography.bodySmall)
        else -> Box(Modifier.fillMaxWidth().height(120.dp), contentAlignment = Alignment.Center) { CircularProgressIndicator() }
    }
}

@Composable
fun AlertsScreen(api: Api, visit: Int) {
    val scope = rememberCoroutineScope()
    var version by remember { mutableStateOf(0) }
    var note by remember { mutableStateOf<String?>(null) }
    fun op(name: String, key: String? = null, sec: String? = null) {
        scope.launch {
            note = try { api.alertOp(name, key, sec).note } catch (e: ApiError) { e.message }
            version++
        }
    }
    Loader(api, Unit, Triple(version, visit, Notes.tick), load = { it.alerts() }) { r ->
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            note?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.primary) }
            r.mutedUntil?.let { Text("🔕 Уведомления выключены до ${fmtTime(it)}") }
            r.maintUntil?.let { Text("🔧 Обслуживание до ${fmtTime(it)}") }
            if (r.quietHours) Text("🌙 Тихие часы: приходят только критичные алерты")
            Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                if (r.mutedUntil != null) OutlinedButton(onClick = { op("mute", sec = "off") }) { Text("🔔 Включить") }
                else {
                    OutlinedButton(onClick = { op("mute", sec = "3600") }) { Text("🔕 1 ч") }
                    OutlinedButton(onClick = { op("mute", sec = "10800") }) { Text("🔕 3 ч") }
                    OutlinedButton(onClick = { op("mute", sec = "morning") }) { Text("🌙 До утра") }
                }
                if (r.maintUntil != null) OutlinedButton(onClick = { op("maint", sec = "off") }) { Text("✅ Закончить обслуживание") }
                else OutlinedButton(onClick = { op("maint", sec = "1800") }) { Text("🔧 Обслуживание 30 мин") }
            }
            if (r.alerts.isEmpty()) Text("✅ Активных алертов нет", style = MaterialTheme.typography.titleMedium)
            else if (r.alerts.any { !it.acked }) TextButton(onClick = { op("ackall") }) { Text("✔️ Принять все") }
            r.alerts.forEach { a ->
                Card(Modifier.fillMaxWidth(), colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.errorContainer)) {
                    Column(Modifier.padding(12.dp)) {
                        Text(a.text)
                        val marks = listOfNotNull(
                            a.since?.let { "уже ${fmtAgo(it)}" },
                            if (a.acked) "✔️ принято" else null,
                            a.snoozedUntil?.let { "💤 до ${fmtTime(it)}" })
                        if (marks.isNotEmpty()) Text(marks.joinToString(" · "), style = MaterialTheme.typography.bodySmall)
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            if (!a.acked) TextButton(onClick = { op("ack", a.key) }) { Text("✔️ Принял") }
                            if (a.snoozedUntil == null) TextButton(onClick = { op("snooze", a.key, "3600") }) { Text("💤 На 1 ч") }
                        }
                    }
                }
            }
        }
    }
}

@Composable
fun IncidentsScreen(api: Api, visit: Int) {
    Loader(api, Unit, visit to Notes.tick, load = { it.incidents() }, end = true) { r ->
        Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
            if (r.incidents.isEmpty()) Text("Журнал пуст")
            r.incidents.sortedBy { it.start }.forEach { i ->
                val state = if (i.end == null) "🔴 идёт" else "✅ до ${fmtTime(i.end)}"
                Column(Modifier.fillMaxWidth().padding(vertical = 4.dp)) {
                    Text(i.text)
                    Text("${fmtTime(i.start)} · $state", style = MaterialTheme.typography.bodySmall)
                }
            }
        }
    }
}

@Composable
fun ReportScreen(api: Api) {
    var period by remember { mutableStateOf("d") }
    Column {
        Row(Modifier.horizontalScroll(rememberScrollState()).padding(start = 12.dp, end = 12.dp, top = 8.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            listOf("d" to "Сутки", "w" to "Неделя", "m" to "Месяц", "pm" to "Прошлый месяц").forEach { (p, name) ->
                FilterChip(selected = period == p, onClick = { period = p }, label = { Text(name) })
            }
        }
        Loader(api, period, load = { it.report(period) }) { r ->
            Column(verticalArrangement = Arrangement.spacedBy(16.dp)) {
                r.html.forEach { SelectionContainer { Text(tgHtml(it)) } }
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun MoreScreen(api: Api, conn: Connection, onOpen: (String) -> Unit, onExit: () -> Unit) {
    // Без общей загрузки: история, настройки и обновление приложения нужны и тогда, когда сервер недоступен
    var ping by remember { mutableStateOf<Ping?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var tries by remember { mutableStateOf(0) }
    var busy by remember { mutableStateOf(false) }
    LaunchedEffect(tries) {
        busy = true
        try { ping = api.ping(); error = null } catch (e: ApiError) { error = e.message } finally { busy = false }
    }
    PullToRefreshBox(isRefreshing = busy, onRefresh = { tries++ }, modifier = Modifier.fillMaxSize()) {
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(12.dp)) {
        Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
            MORE_SUBS.forEach { (k, name) ->
                OutlinedButton(onClick = { onOpen(k) }, modifier = Modifier.fillMaxWidth()) { Text(name) }
            }
            Spacer(Modifier.height(4.dp))
            Text("Адрес: ${conn.url}")
            val p = ping
            if (p != null) {
                Text("Сервер: ${p.server}")
                Text("Устройство: ${p.device}")
                Text("Версия бота: ${p.version?.take(7) ?: "неизвестна"}")
            }
            error?.let {
                Text(it, color = MaterialTheme.colorScheme.error)
                OutlinedButton(onClick = { tries++ }) { Text("🔄 Проверить связь") }
            }
            PushSection(api)
            QuickAccessCard()
            AppLockCard()
            LockSection()
            WidgetsCard()
            UpdateCard(ready = ping != null || error != null)
            Spacer(Modifier.height(12.dp))
            Button(onClick = onExit, modifier = Modifier.fillMaxWidth()) { Text("🚪 Выход") }
        }
    }
    }
}
