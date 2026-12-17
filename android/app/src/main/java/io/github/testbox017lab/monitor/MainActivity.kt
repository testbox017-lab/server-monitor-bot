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
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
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
import com.journeyapps.barcodescanner.ScanContract
import com.journeyapps.barcodescanner.ScanOptions
import kotlinx.coroutines.launch

/** Вкладка, которую надо открыть (нажатие на push-уведомление). */
var requestedTab by mutableStateOf<Tab?>(null)

/** Сообщение бота из нажатого push-уведомления: заголовок и текст. */
var pushMessage by mutableStateOf<Pair<String, String>?>(null)

private fun takePush(intent: Intent?) {
    val title = intent?.getStringExtra(Push.EXTRA_TITLE) ?: return
    pushMessage = title to (intent.getStringExtra(Push.EXTRA_BODY) ?: "")
}

class MainActivity : FragmentActivity() {  // FragmentActivity — для окна отпечатка (Lock.kt)
    /** Ссылка monitorbot://connect из QR-кода, открытая системной камерой. */
    private var pendingLink by mutableStateOf<String?>(null)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        pendingLink = intent?.dataString
        if (intent?.getStringExtra("tab") == "alerts") requestedTab = Tab.ALERTS
        takePush(intent)
        val store = Store(this)
        setContent {
            val ctx = LocalContext.current
            val dark = isSystemInDarkTheme()
            MaterialTheme(colorScheme = if (dark) dynamicDarkColorScheme(ctx) else dynamicLightColorScheme(ctx)) {
                App(store, pendingLink) { pendingLink = null }
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        pendingLink = intent.dataString
        if (intent.getStringExtra("tab") == "alerts") requestedTab = Tab.ALERTS
        takePush(intent)
    }
}

enum class Tab(val icon: String, val label: String) {
    SERVERS("🖥", "Серверы"), ALERTS("🚨", "Алерты"), INCIDENTS("📒", "Журнал"), REPORT("📋", "Отчёт"), MORE("⚙️", "Ещё")
}

@Composable
fun App(store: Store, link: String?, linkUsed: () -> Unit) {
    var conn by remember { mutableStateOf(store.load()) }
    val fromLink = link?.let { parseConnectUri(it) }
    if (fromLink != null && fromLink != conn) {
        // Новый QR-код из бота: спросим, прежде чем заменить подключение
        AlertDialog(
            onDismissRequest = linkUsed,
            title = { Text("Подключиться?") },
            text = { Text("Сервер ${fromLink.url}") },
            confirmButton = { TextButton(onClick = { store.save(fromLink); conn = fromLink; linkUsed() }) { Text("Да") } },
            dismissButton = { TextButton(onClick = linkUsed) { Text("Отмена") } },
        )
    }
    val c = conn
    if (c == null) {
        SetupScreen { store.save(it); conn = it }
    } else {
        MainScreen(Api(c), c) { store.clear(); conn = null }
    }
}

// ---------- подключение ----------

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun SetupScreen(onDone: (Connection) -> Unit) {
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
                Api(c).ping()
                onDone(c)
            } catch (e: ApiError) {
                error = e.message
            } finally {
                busy = false
            }
        }
    }

    val scan = androidx.activity.compose.rememberLauncherForActivityResult(ScanContract()) { res ->
        val text = res.contents ?: return@rememberLauncherForActivityResult
        val c = parseConnectUri(text)
        if (c == null) error = "Это не QR-код из бота (/app add)." else tryConnect(c)
    }

    Scaffold(topBar = { TopAppBar(title = { Text("Подключение к боту") }) }) { pad ->
        Column(
            Modifier.padding(pad).padding(16.dp).verticalScroll(rememberScrollState()),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            Text("1. На телефоне включите Tailscale (та же сеть, что у сервера).")
            Text("2. В Telegram отправьте боту /app add Телефон — придёт QR-код.")
            Text("3. Отсканируйте его здесь или обычной камерой телефона.")
            Button(
                onClick = {
                    scan.launch(ScanOptions().setDesiredBarcodeFormats(ScanOptions.QR_CODE)
                        .setPrompt("QR-код из бота").setBeepEnabled(false).setOrientationLocked(true))
                },
                enabled = !busy, modifier = Modifier.fillMaxWidth()
            ) { Text("📷 Сканировать QR-код") }
            Text("Или вручную:", style = MaterialTheme.typography.titleSmall)
            OutlinedTextField(url, { url = it }, label = { Text("Адрес, например http://100.64.0.1:8787") },
                singleLine = true, modifier = Modifier.fillMaxWidth())
            OutlinedTextField(token, { token = it }, label = { Text("Токен") }, singleLine = true,
                visualTransformation = PasswordVisualTransformation(), modifier = Modifier.fillMaxWidth())
            OutlinedButton(
                onClick = {
                    val u = normalizeUrl(url)
                    when {
                        u == null -> error = "Адрес должен начинаться с http:// или https://"
                        !validToken(token) -> error = "Токен не похож на токен из бота"
                        else -> tryConnect(Connection(u, token.trim()))
                    }
                },
                enabled = !busy, modifier = Modifier.fillMaxWidth()
            ) { Text("Подключиться") }
            if (busy) CircularProgressIndicator()
            error?.let { Text(it, color = MaterialTheme.colorScheme.error) }
        }
    }
}

// ---------- основной экран ----------

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun MainScreen(api: Api, conn: Connection, onLogout: () -> Unit) {
    var tab by remember { mutableStateOf(Tab.SERVERS) }
    var open by remember { mutableStateOf<ServerItem?>(null) }
    PushAuto(api)
    LaunchedEffect(requestedTab) {
        requestedTab?.let { tab = it; open = null; requestedTab = null }
    }
    BackHandler(enabled = open != null) { open = null }
    BackHandler(enabled = open == null && tab != Tab.SERVERS) { tab = Tab.SERVERS }
    pushMessage?.let { (title, body) ->
        AlertDialog(
            onDismissRequest = { pushMessage = null },
            title = { Text(title) },
            text = {
                SelectionContainer {
                    Text(body.ifEmpty { title }, Modifier.verticalScroll(rememberScrollState()))
                }
            },
            confirmButton = { TextButton(onClick = { pushMessage = null }) { Text("Закрыть") } },
            dismissButton = {
                TextButton(onClick = { pushMessage = null; tab = Tab.ALERTS; open = null }) { Text("🚨 Алерты") }
            },
        )
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text(open?.title ?: tab.label) },
                navigationIcon = { if (open != null) TextButton(onClick = { open = null }) { Text("←") } },
            )
        },
        bottomBar = {
            if (open == null) NavigationBar {
                Tab.entries.forEach { t ->
                    NavigationBarItem(selected = tab == t, onClick = { tab = t },
                        icon = { Text(t.icon) }, label = { Text(t.label) })
                }
            }
        },
    ) { pad ->
        Box(Modifier.padding(pad).fillMaxSize()) {
            val srv = open
            if (srv != null) {
                ServerScreen(api, srv)
            } else when (tab) {
                Tab.SERVERS -> ServersScreen(api) { open = it }
                Tab.ALERTS -> AlertsScreen(api)
                Tab.INCIDENTS -> IncidentsScreen(api)
                Tab.REPORT -> ReportScreen(api)
                Tab.MORE -> MoreScreen(api, conn, onLogout)
            }
        }
    }
}

/** Загрузка с «потянуть вниз — обновить» и текстом ошибки. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun <T> Loader(key: Any?, load: suspend () -> T, content: @Composable (T) -> Unit) {
    var data by remember(key) { mutableStateOf<T?>(null) }
    var error by remember(key) { mutableStateOf<String?>(null) }
    var refreshing by remember(key) { mutableStateOf(false) }
    var tick by remember(key) { mutableStateOf(0) }
    LaunchedEffect(key, tick) {
        refreshing = true
        try {
            data = load()
            error = null
        } catch (e: ApiError) {
            error = e.message
        } finally {
            refreshing = false
        }
    }
    PullToRefreshBox(isRefreshing = refreshing, onRefresh = { tick++ }, modifier = Modifier.fillMaxSize()) {
        val d = data
        LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(12.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp)) {
            error?.let { e -> item { Text(e, color = MaterialTheme.colorScheme.error) } }
            if (d != null) item { content(d) }
            else if (error == null) item { Text("Загрузка…") }
        }
    }
}

@Composable
fun ServersScreen(api: Api, onOpen: (ServerItem) -> Unit) {
    Loader(Unit, { api.servers() }) { resp ->
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            resp.servers.forEach { s -> ServerRow(s) { onOpen(s) } }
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
fun ServerScreen(api: Api, s: ServerItem) {
    var view by remember(s.id) { mutableStateOf("card") }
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
    Loader(s.id, { api.card(s.id) }) { card ->
        Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                listOf("1h" to "1 час", "24h" to "24 часа", "7d" to "7 дней").forEach { (p, name) ->
                    FilterChip(selected = period == p, onClick = { period = p }, label = { Text(name) })
                }
            }
            Chart(api, s.id, period)
            SelectionContainer { Text(tgHtml(card.html)) }
            ActionsSection(api, s.id)
        }
    }
}

/** Топ процессов: тот же текст, что «🔝 Процессы» в Telegram. Потянуть вниз — обновить. */
@Composable
fun ProcsView(api: Api, id: String) {
    var by by remember(id) { mutableStateOf("cpu") }
    Loader(id to by, { api.procs(id, by) }) { p ->
        Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                FilterChip(selected = by == "cpu", onClick = { by = "cpu" }, label = { Text("По CPU") })
                FilterChip(selected = by == "mem", onClick = { by = "mem" }, label = { Text("По памяти") })
            }
            SelectionContainer { Text(tgHtml(p.html)) }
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
        Loader(id, { api.logTargets(id) }) { r ->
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
        Loader(Triple(id, n, tail), { api.logs(id, n, tail) }) { r ->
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
fun Chart(api: Api, id: String, period: String) {
    var img by remember(id, period) { mutableStateOf<android.graphics.Bitmap?>(null) }
    var err by remember(id, period) { mutableStateOf<String?>(null) }
    LaunchedEffect(id, period) {
        try {
            val b = api.chart(id, period)
            img = BitmapFactory.decodeByteArray(b, 0, b.size)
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
fun AlertsScreen(api: Api) {
    val scope = rememberCoroutineScope()
    var version by remember { mutableStateOf(0) }
    var note by remember { mutableStateOf<String?>(null) }
    fun op(name: String, key: String? = null, sec: String? = null) {
        scope.launch {
            note = try { api.alertOp(name, key, sec).note } catch (e: ApiError) { e.message }
            version++
        }
    }
    Loader(version, { api.alerts() }) { r ->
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
fun IncidentsScreen(api: Api) {
    Loader(Unit, { api.incidents() }) { r ->
        Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
            if (r.incidents.isEmpty()) Text("Журнал пуст")
            r.incidents.forEach { i ->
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
        Loader(period, { api.report(period) }) { r ->
            Column(verticalArrangement = Arrangement.spacedBy(16.dp)) {
                r.html.forEach { SelectionContainer { Text(tgHtml(it)) } }
            }
        }
    }
}

@Composable
fun MoreScreen(api: Api, conn: Connection, onLogout: () -> Unit) {
    var confirm by remember { mutableStateOf(false) }
    Loader(Unit, { api.ping() }) { p ->
        Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Text("Сервер: ${p.server}")
            Text("Устройство: ${p.device}")
            Text("Адрес: ${conn.url}")
            Text("Версия бота: ${p.version?.take(7) ?: "неизвестна"}")
            PushSection(api)
            LockSection()
            UpdateSection()
            Spacer(Modifier.height(12.dp))
            OutlinedButton(onClick = { confirm = true }) { Text("Отключить телефон") }
        }
    }
    if (confirm) {
        AlertDialog(
            onDismissRequest = { confirm = false },
            title = { Text("Отключить?") },
            text = { Text("Адрес и токен будут удалены с телефона. Чтобы закрыть доступ и на сервере, отправьте боту /app revoke Имя.") },
            confirmButton = { TextButton(onClick = { confirm = false; onLogout() }) { Text("Отключить") } },
            dismissButton = { TextButton(onClick = { confirm = false }) { Text("Отмена") } },
        )
    }
}
