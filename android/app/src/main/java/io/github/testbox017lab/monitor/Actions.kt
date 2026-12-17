package io.github.testbox017lab.monitor

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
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
import androidx.fragment.app.FragmentActivity
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/** Что сейчас на экране в ходе действия. */
private sealed class Step {
    data object Idle : Step()
    data class Busy(val text: String) : Step()
    data class Ask(val token: String, val html: String, val stage2: Boolean) : Step()
    data class Running(val job: String, val desc: String) : Step()
    data class Result(val html: String) : Step()
    data class Error(val text: String) : Step()
    data object BanInput : Step()
}

/** «🧰 Действия» в карточке сервера: каждое — подготовка на сервере, подтверждение здесь, итог (и в Telegram). */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun ActionsSection(api: Api, serverId: String) {
    var info by remember(serverId) { mutableStateOf<ActionsInfo?>(null) }
    var loadError by remember(serverId) { mutableStateOf<String?>(null) }
    var step by remember(serverId) { mutableStateOf<Step>(Step.Idle) }
    val scope = rememberCoroutineScope()
    val ctx = LocalContext.current

    LaunchedEffect(serverId) {
        try { info = api.actions(serverId) } catch (e: ApiError) { loadError = e.message }
    }

    fun start(kind: String, arg: String = "") {
        step = Step.Busy("Готовлю…")
        scope.launch {
            step = try {
                val p = api.prepare(serverId, kind, arg)
                if (p.token == null) Step.Result(p.html) else Step.Ask(p.token, p.html, false)
            } catch (e: ApiError) { Step.Error(e.message ?: "") }
        }
    }

    fun confirm(s: Step.Ask) {
        scope.launch {
            // отпечаток или PIN телефона перед выполнением (у перезагрузки — перед первым подтверждением)
            val activity = ctx as? FragmentActivity
            if (!s.stage2 && activity != null && !Lock.confirm(activity, "Действие на сервере")) {
                step = Step.Error("Действие отменено: не подтверждено отпечатком или PIN.")
                return@launch
            }
            step = Step.Busy("Отправляю…")
            try {
                val c = api.confirm(s.token, step2 = s.stage2)
                if (c.stage == 2) { step = Step.Ask(s.token, c.html, true); return@launch }
                val job = c.job ?: run { step = Step.Error("Сервер не вернул задачу"); return@launch }
                step = Step.Running(job, c.desc)
                // Действие идёт в фоне на сервере (очистка и обновление образа — минуты): спрашиваем итог
                var fails = 0
                val until = System.currentTimeMillis() + 50 * 60 * 1000L
                while (true) {
                    delay(2000)
                    val j = try { api.job(job) } catch (e: ApiError) { null }
                    if (j != null && j.state == "done") { step = Step.Result(j.html); break }
                    fails = if (j == null) fails + 1 else 0
                    if (fails >= 5 || System.currentTimeMillis() > until) {
                        // перезагрузка сервера или перезапуск бота: итог всё равно придёт в Telegram
                        step = Step.Result("Связь с сервером пропала (например, он перезагружается). Итог придёт в Telegram.")
                        break
                    }
                }
            } catch (e: ApiError) { step = Step.Error(e.message ?: "") }
        }
    }

    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text("🧰 Действия", style = MaterialTheme.typography.titleMedium)
            val i = info
            when {
                loadError != null -> Text(loadError ?: "", color = MaterialTheme.colorScheme.error)
                i == null -> Text("Загрузка…")
                !i.enabled -> Text("Действия выключены в config.yaml бота.")
                !i.allowed -> Text("Этот телефон подключён только для просмотра. Чтобы перезапускать, чистить и " +
                        "банить отсюда, отправьте боту /app full Имя и отсканируйте новый QR-код.")
                else -> {
                    if (i.containers.isNotEmpty()) Text("Контейнеры", style = MaterialTheme.typography.labelLarge)
                    i.containers.forEach { c ->
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                            Text(c, Modifier.weight(1f))
                            OutlinedButton(onClick = { start("ctr", c) }) { Text("♻️") }
                            OutlinedButton(onClick = { start("img", c) }) { Text("⬆️") }
                        }
                    }
                    if (i.services.isNotEmpty()) Text("Службы", style = MaterialTheme.typography.labelLarge)
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        i.services.forEach { s -> OutlinedButton(onClick = { start("svc", s) }) { Text("♻️ $s") } }
                    }
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        OutlinedButton(onClick = { start("clean") }) { Text("🧹 Очистка") }
                        OutlinedButton(onClick = { step = Step.BanInput }) { Text("🚫 IP") }
                        OutlinedButton(onClick = { start("reboot") }) { Text("🔄 Перезагрузка") }
                    }
                    Text("♻️ — перезапуск, ⬆️ — обновить образ. Каждое действие нужно подтвердить, итог приходит и в Telegram.",
                        style = MaterialTheme.typography.bodySmall)
                }
            }
        }
    }

    when (val s = step) {
        Step.Idle -> {}
        is Step.Busy -> ProgressDialog(s.text)
        is Step.Running -> ProgressDialog("⏳ ${s.desc}…")
        is Step.Ask -> AlertDialog(
            onDismissRequest = {},
            text = { Column(Modifier.verticalScroll(rememberScrollState())) { Text(tgHtml(s.html)) } },
            confirmButton = {
                TextButton(onClick = { confirm(s) }) { Text(if (s.stage2) "Перезагрузить сейчас" else "Да, выполнить") }
            },
            dismissButton = {
                TextButton(onClick = { step = Step.Idle; scope.launch { try { api.cancel(s.token) } catch (e: ApiError) {} } }) {
                    Text("Отмена")
                }
            },
        )
        is Step.Result -> AlertDialog(
            onDismissRequest = { step = Step.Idle },
            text = { Column(Modifier.verticalScroll(rememberScrollState())) { Text(tgHtml(s.html)) } },
            confirmButton = { TextButton(onClick = { step = Step.Idle }) { Text("OK") } },
        )
        is Step.Error -> AlertDialog(
            onDismissRequest = { step = Step.Idle },
            text = { Text(s.text, color = MaterialTheme.colorScheme.error) },
            confirmButton = { TextButton(onClick = { step = Step.Idle }) { Text("OK") } },
        )
        Step.BanInput -> BanDialog(onDismiss = { step = Step.Idle }) { ip, ban -> start(if (ban) "ban" else "unban", ip) }
    }
}

@Composable
private fun ProgressDialog(text: String) {
    AlertDialog(
        onDismissRequest = {},
        text = {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(16.dp)) {
                CircularProgressIndicator()
                Text(text)
            }
        },
        confirmButton = {},
    )
}

@Composable
private fun BanDialog(onDismiss: () -> Unit, onGo: (String, Boolean) -> Unit) {
    var ip by remember { mutableStateOf("") }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Блокировка IP") },
        text = { OutlinedTextField(ip, { ip = it.trim() }, label = { Text("IP-адрес") }, singleLine = true) },
        confirmButton = { TextButton(onClick = { onGo(ip, true) }, enabled = ip.isNotEmpty()) { Text("🚫 Заблокировать") } },
        dismissButton = { TextButton(onClick = { onGo(ip, false) }, enabled = ip.isNotEmpty()) { Text("✅ Разблокировать") } },
    )
}
