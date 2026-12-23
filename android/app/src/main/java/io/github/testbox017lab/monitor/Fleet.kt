package io.github.testbox017lab.monitor

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.first

/** Пока где-то идёт установка, открытый экран перечитывает отчёт с такой паузой. */
private const val BUSY_POLL_MS = 15_000L

/** «⬆️ Обновления серверов»: отчёт по каждому серверу, установка на всех сразу или на одном — безопасность или всё. */
@Composable
fun FleetView(api: Api) {
    var reload by remember { mutableStateOf(0) }
    var refresh by remember { mutableStateOf(false) }
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    val flow = rememberActionFlow(api, ALL_SERVERS) { reload++ }
    // refresh — один раз: следующая загрузка (после установки) уже без apt update
    Loader(api, Unit, reload, load = { bot ->
        val r = refresh
        if (bot === api) refresh = false
        bot.fleet(r)
    }) { f ->
        LaunchedEffect(f, reload) {   // reload — ответ мог прийти таким же, а следить надо дальше
            if (f.servers.any { it.busy }) {
                delay(BUSY_POLL_MS)
                lifecycle.currentStateFlow.first { it.isAtLeast(Lifecycle.State.RESUMED) }   // в фоне не опрашиваем
                reload++
            }
        }
        Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Text(fleetSummary(f), style = MaterialTheme.typography.titleMedium)
            f.install.forEach { i ->
                Button(onClick = { flow.start("apt", i.mode) }, modifier = Modifier.fillMaxWidth()) { Text(i.label) }
            }
            f.servers.forEach { s ->
                FleetCard(s, onInstall = { mode -> flow.start("apt", mode, s.id) }, onReboot = { flow.start("reboot", server = s.id) })
            }
            OutlinedButton(onClick = { refresh = true; reload++ }, modifier = Modifier.fillMaxWidth()) {
                Text("🔍 Проверить заново")
            }
            Text("Установка идёт на серверах в фоне 1–5 минут, итог по каждому придёт в Telegram и push-ом. " +
                    "Серверы сами не перезагружаются.", style = MaterialTheme.typography.bodySmall)
        }
    }
    ActionDialogs(flow)
}

/** Строка над кнопками: что с обновлениями в целом. */
fun fleetSummary(f: Fleet): String {
    val waiting = f.servers.count { it.error == null && !it.busy && (it.all > 0 || it.security > 0) }
    val parts = listOfNotNull(
        if (waiting > 0) "ждут обновлений: $waiting из ${f.servers.size}" else null,
        f.servers.count { it.error == null && it.manual > 0 }.takeIf { it > 0 }?.let { "ставить вручную: $it" },
        f.servers.count { it.busy }.takeIf { it > 0 }?.let { "идёт установка: $it" },
        f.servers.count { it.error != null }.takeIf { it > 0 }?.let { "нет связи: $it" },
    )
    return if (parts.isEmpty()) "✅ Все серверы обновлены" else parts.joinToString(" · ").replaceFirstChar { it.uppercase() }
}

/** Состояние одного сервера одной строкой. */
fun fleetState(s: FleetServer): String = when {
    s.error != null -> "📡 Нет связи: ${s.error}"
    s.busy -> "⏳ Идёт установка обновлений"
    s.all == 0 && s.security == 0 && s.manual > 0 -> "⚠️ Осталось поставить вручную: ${s.manual}"
    s.all == 0 && s.security == 0 -> "✅ Все пакеты обновлены"
    else -> "Обновлений: ${maxOf(s.all, s.security)}, из них безопасности: ${s.security}"
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun FleetCard(s: FleetServer, onInstall: (String) -> Unit, onReboot: () -> Unit) {
    var full by rememberSaveable(s.id) { mutableStateOf(false) }
    val color = when {
        s.error != null -> MaterialTheme.colorScheme.surfaceVariant
        s.security > 0 -> MaterialTheme.colorScheme.errorContainer
        else -> MaterialTheme.colorScheme.secondaryContainer
    }
    Card(Modifier.fillMaxWidth().clickable { full = !full }, colors = CardDefaults.cardColors(containerColor = color)) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Text("🖥 ${s.title}", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
            Text(fleetState(s))
            val named = if (s.heldLines.isEmpty()) s.packages else s.packages.filter { !it.held || it.security }   // отложенные — строками ниже
            val shown = if (full) named else named.take(5)
            shown.forEach { p ->
                val ver = if (p.new.isEmpty()) "" else if (p.old.isEmpty()) " ${p.new}" else " ${p.old} → ${p.new}"
                Text((if (p.security) "🛡 " else if (p.held) "⏸ " else "• ") + p.name + ver,
                    style = MaterialTheme.typography.bodySmall)
            }
            if (shown.size < named.size) Text("…ещё ${named.size - shown.size}, нажмите, чтобы показать",
                style = MaterialTheme.typography.bodySmall)
            s.heldLines.forEach { Text(it) }
            if (s.held > 0 && s.heldLines.isEmpty()) Text("⏸ отложено Ubuntu или apt: ${s.held}", style = MaterialTheme.typography.bodySmall)
            if (s.reboot) Text("♻️ Нужна перезагрузка")
            s.note?.let { Text("Не удалось обновить списки пакетов: $it", color = MaterialTheme.colorScheme.error) }
            s.listsAt?.let { Text("Списки пакетов обновлены: ${fmtTime(it)}", style = MaterialTheme.typography.bodySmall) }
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                s.install.forEach { i -> OutlinedButton(onClick = { onInstall(i.mode) }) { Text(i.label) } }
                if (s.canReboot) OutlinedButton(onClick = onReboot) { Text("🔄 Перезагрузить") }
            }
        }
    }
}
