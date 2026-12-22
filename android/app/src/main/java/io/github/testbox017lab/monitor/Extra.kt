package io.github.testbox017lab.monitor

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.launch

/** «📦 Обновления пакетов»: тот же текст, что в Telegram; установка — через подтверждение, как действия. */
@Composable
fun UpdatesView(api: Api, id: String) {
    var reload by remember(id) { mutableStateOf(0) }
    var refresh by remember(id) { mutableStateOf(false) }
    val flow = rememberActionFlow(api, id) { reload++ }
    // refresh — один раз: следующая загрузка (после установки) уже без apt update
    Loader(api, id to reload, load = { bot ->
        val r = refresh
        if (bot === api) refresh = false
        bot.updates(id, r)
    }) { u ->
        Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
            SelectionContainer { Text(tgHtml(u.html)) }
            u.install.forEach { i ->
                Button(onClick = { flow.start("apt", i.mode) }, modifier = Modifier.fillMaxWidth()) { Text(i.label) }
            }
            OutlinedButton(onClick = { refresh = true; reload++ }, modifier = Modifier.fillMaxWidth()) {
                Text("🔍 Проверить заново (apt update)")
            }
            Text("Установка идёт на сервере в фоне 1–5 минут, итог придёт в Telegram и push-ом. Потом потяните " +
                    "экран вниз — список обновится.", style = MaterialTheme.typography.bodySmall)
        }
    }
    ActionDialogs(flow)
}

/** «🚫 Заблокированные IP»: у своего сервера — баны бота в ufw, у другого — fail2ban. Снять и добавить бан. */
@Composable
fun BannedView(api: Api, id: String) {
    var reload by remember(id) { mutableStateOf(0) }
    val flow = rememberActionFlow(api, id) { reload++ }
    Loader(api, id to reload, load = { it.banned(id) }) { b ->
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(if (b.source == "fail2ban") "🚫 Заблокировано fail2ban сейчас: ${b.ips.size}"
                 else "🚫 Заблокировано ботом (ufw): ${b.ips.size}", style = MaterialTheme.typography.titleMedium)
            b.error?.let { Text(it, color = MaterialTheme.colorScheme.error) }
            if (b.ips.isEmpty() && b.error == null) Text("Список пуст.")
            b.ips.forEach { ip ->
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(ip, Modifier.weight(1f), fontFamily = FontFamily.Monospace)
                    OutlinedButton(onClick = { flow.start("unban", ip) }) { Text("✅ Снять") }
                }
            }
            OutlinedButton(onClick = { flow.step = Step.BanInput }, modifier = Modifier.fillMaxWidth()) {
                Text("🚫 Заблокировать IP вручную")
            }
            if (b.source == "fail2ban") Text("Здесь только текущие баны fail2ban: они снимаются сами через время, " +
                    "заданное на сервере.", style = MaterialTheme.typography.bodySmall)
        }
    }
    ActionDialogs(flow)
}

/** «🚀 Тест скорости»: выбор цели, затем ~30 с замера на сервере. */
@Composable
fun SpeedView(api: Api, id: String) {
    var running by remember(id) { mutableStateOf<String?>(null) }
    var result by remember(id) { mutableStateOf<String?>(null) }
    var error by remember(id) { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()
    Loader(api, id, load = { it.speedTargets(id) }) { t ->
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text("Пинг, загрузка и отдача с сервера до выбранной цели. Около 30 секунд, тратит до 140 МБ трафика.",
                style = MaterialTheme.typography.bodySmall)
            t.targets.forEach { target ->
                OutlinedButton(enabled = running == null, modifier = Modifier.fillMaxWidth(), onClick = {
                    running = target.name; error = null
                    scope.launch {
                        try { result = api.speed(id, target.index).html }
                        catch (e: ApiError) { error = e.message }
                        running = null
                    }
                }) { Text("🎯 ${target.name}") }
            }
            running?.let {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    CircularProgressIndicator()
                    Text("Меряю до $it…")
                }
            }
            error?.let { Text(it, color = MaterialTheme.colorScheme.error) }
            result?.let { SelectionContainer { Text(tgHtml(it)) } }
        }
    }
}
