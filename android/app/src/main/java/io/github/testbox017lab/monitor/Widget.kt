package io.github.testbox017lab.monitor

import android.app.PendingIntent
import android.appwidget.AppWidgetManager
import android.appwidget.AppWidgetProvider
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.widget.RemoteViews
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/** Виджет «Серверы» на главный экран: строка на сервер — CPU, RAM, диск, число алертов. */
class ServersWidget : AppWidgetProvider() {

    override fun onUpdate(ctx: Context, manager: AppWidgetManager, ids: IntArray) {
        val pending = goAsync()
        scope.launch {
            try {
                val views = render(ctx, load(ctx))
                ids.forEach { manager.updateAppWidget(it, views) }
            } finally {
                pending.finish()
            }
        }
    }

    companion object {
        private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)

        /** Обновить все виджеты (после push и при открытии приложения). */
        fun refresh(ctx: Context) {
            val manager = AppWidgetManager.getInstance(ctx)
            val ids = manager.getAppWidgetIds(ComponentName(ctx, ServersWidget::class.java))
            if (ids.isEmpty()) return
            ctx.sendBroadcast(Intent(ctx, ServersWidget::class.java)
                .setAction(AppWidgetManager.ACTION_APPWIDGET_UPDATE)
                .putExtra(AppWidgetManager.EXTRA_APPWIDGET_IDS, ids))
        }

        private suspend fun load(ctx: Context): Pair<List<ServerItem>?, String?> {
            val conn = Store(ctx).load() ?: return null to "Откройте приложение и подключите телефон"
            return try {
                Api(conn).servers().servers to null
            } catch (e: ApiError) {
                null to (e.message ?: "Нет связи")
            }
        }

        private fun pct(v: Double?) = v?.let { "${it.toInt()}%" } ?: "—"

        fun line(s: ServerItem): String {
            val icon = when {
                s.noLink || s.error != null -> "⚫"
                s.alerts > 0 -> "🔴"
                listOfNotNull(s.cpu, s.ram, s.disk).any { it >= 85 } -> "🟡"
                else -> "🟢"
            }
            val tail = if (s.alerts > 0) " · 🚨 ${s.alerts}" else ""
            if (s.noLink || s.error != null) return "$icon ${s.title}: нет связи$tail"
            return "$icon ${s.title}  CPU ${pct(s.cpu)} · RAM ${pct(s.ram)} · 💽 ${pct(s.disk)}$tail"
        }

        private fun render(ctx: Context, data: Pair<List<ServerItem>?, String?>): RemoteViews {
            val v = RemoteViews(ctx.packageName, R.layout.widget_servers)
            val (servers, error) = data
            val alerts = servers?.sumOf { it.alerts } ?: 0
            v.setTextViewText(R.id.widget_title, if (alerts > 0) "🖥 Серверы · 🚨 $alerts" else "🖥 Серверы")
            v.setTextViewText(R.id.widget_body, error ?: servers.orEmpty().joinToString("\n") { line(it) }
                .ifEmpty { "Серверов нет" })
            val time = SimpleDateFormat("HH:mm", Locale.getDefault()).format(Date())
            v.setTextViewText(R.id.widget_time, if (error != null) "не удалось в $time" else "обновлено в $time")
            val open = Intent(ctx, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            if (alerts > 0) open.putExtra("tab", "alerts")
            v.setOnClickPendingIntent(R.id.widget_root, PendingIntent.getActivity(ctx, 1, open,
                PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT))
            return v
        }
    }
}
