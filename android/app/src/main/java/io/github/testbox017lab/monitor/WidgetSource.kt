package io.github.testbox017lab.monitor

import android.content.Context
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.Button
import androidx.compose.material3.Checkbox
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import kotlinx.serialization.builtins.ListSerializer
import kotlinx.serialization.builtins.serializer

/** Своё для общего WidgetCard: какой виджет у этого приложения и что в нём выбирают. Настройка — список ID серверов
 *  с именами для подписи; пусто — все серверы. */
object WidgetSource {
    val provider = ServersWidget::class.java
    private val FORMAT = ListSerializer(ListSerializer(String.serializer()))

    fun linked(ctx: Context): Boolean = Store(ctx).load() != null

    /** Выбранные серверы: ID → имя. */
    fun chosen(setup: String): Map<String, String> = try {
        JSON.decodeFromString(FORMAT, setup).filter { it.size == 2 }.associate { it[0] to it[1] }
    } catch (e: Exception) { emptyMap() }

    fun ids(setup: String): Set<String> = chosen(setup).keys

    fun setup(chosen: Map<String, String>): String =
        if (chosen.isEmpty()) "" else JSON.encodeToString(FORMAT, chosen.map { listOf(it.key, it.value) })

    /** Подпись виджета в списке: имена серверов. */
    fun title(ctx: Context, setup: String): String =
        chosen(setup).values.joinToString(", ").ifEmpty { ctx.getString(R.string.widget_all) }

    fun changed(ctx: Context) = ServersWidget.changed(ctx)

    @Composable
    fun Settings(setup: String, onSave: (String) -> Unit) {
        val ctx = LocalContext.current
        val api = remember {
            val conn = Store(ctx).load() ?: Connection("", "")
            Api(conn, Offline(Offline.dir(ctx.applicationContext.filesDir), conn.token))
        }
        var text by rememberSaveable { mutableStateOf(setup) }
        val now = chosen(text)
        Loader(api, Unit, load = { it.servers() }) { resp ->
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text(stringResource(R.string.widget_servers), style = MaterialTheme.typography.titleSmall)
                Check(stringResource(R.string.widget_all), now.isEmpty()) { text = "" }
                resp.servers.forEach { s ->
                    Check(s.title, s.id in now) { text = setup(if (s.id in now) now - s.id else now + (s.id to s.title)) }
                }
                Button(onClick = { onSave(text) }, modifier = Modifier.fillMaxWidth()) { Text(stringResource(R.string.widget_save)) }
            }
        }
    }

    @Composable
    private fun Check(text: String, on: Boolean, onClick: () -> Unit) = Row(
        Modifier.fillMaxWidth().clickable(onClick = onClick), verticalAlignment = Alignment.CenterVertically,
    ) {
        Checkbox(checked = on, onCheckedChange = { onClick() })
        Text(text)
    }
}
