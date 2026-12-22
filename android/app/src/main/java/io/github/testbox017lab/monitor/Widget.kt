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
import kotlinx.coroutines.withTimeoutOrNull
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/** Виджет «Серверы» на главный экран: строка на сервер — CPU, RAM, диск, число алертов. */
class ServersWidget : AppWidgetProvider() {

    /** Нажатие на строку «🔄 обновлено …» — обновить сразу, пока грузится — «🔄 Обновление…». */
    override fun onReceive(ctx: Context, intent: Intent) {
        if (intent.action != ACTION_REFRESH) return super.onReceive(ctx, intent)
        val manager = AppWidgetManager.getInstance(ctx)
        val ids = manager.getAppWidgetIds(ComponentName(ctx, ServersWidget::class.java))
        if (ids.isEmpty()) return
        val busy = RemoteViews(ctx.packageName, R.layout.widget_servers)
        busy.setTextViewText(R.id.widget_time, "🔄 Обновление…")
        ids.forEach { manager.partiallyUpdateAppWidget(it, busy) }
        onUpdate(ctx, manager, ids)
    }

    override fun onUpdate(ctx: Context, manager: AppWidgetManager, ids: IntArray) {
        val pending = goAsync()
        scope.launch {
            try {
                val views = render(ctx, load(ctx))   // не дольше LOAD_MS: иначе Android остановит обновление
                ids.forEach { manager.updateAppWidget(it, views) }
            } finally {
                pending.finish()
            }
        }
    }

    companion object {
        private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
        private const val ACTION_REFRESH = "io.github.testbox017lab.monitor.WIDGET_REFRESH"

        /** После push виджет обновляется не чаще раза в 5 минут: серия уведомлений (ночные алерты, итоги
         *  действий) не будит связь ради виджета каждый раз. Тревога (не восстановление) — сразу. */
        const val PUSH_GAP_MS = 5 * 60 * 1000L
        private const val LOAD_MS = 25_000L

        fun shouldRefresh(cat: Cat, last: Long, now: Long): Boolean =
            (cat.alarm && cat != Cat.OK) || now - last >= PUSH_GAP_MS || now < last

        fun afterPush(ctx: Context, cat: Cat, now: Long = System.currentTimeMillis()) {
            val prefs = ctx.getSharedPreferences("widget", Context.MODE_PRIVATE)
            if (!shouldRefresh(cat, prefs.getLong("push_refresh", 0), now)) return
            prefs.edit().putLong("push_refresh", now).apply()
            refresh(ctx)
        }

        /** Обновить все виджеты (при открытии приложения, после push — через afterPush). */
        fun refresh(ctx: Context) {
            val manager = AppWidgetManager.getInstance(ctx)
            val ids = manager.getAppWidgetIds(ComponentName(ctx, ServersWidget::class.java))
            if (ids.isEmpty()) return
            ctx.sendBroadcast(Intent(ctx, ServersWidget::class.java)
                .setAction(AppWidgetManager.ACTION_APPWIDGET_UPDATE)
                .putExtra(AppWidgetManager.EXTRA_APPWIDGET_IDS, ids))
        }

        /** Что показать: свежие строки, прежние со временем (нет связи) или только сообщение. */
        private class View(val body: String, val alerts: Int, val note: String)

        private fun saved(ctx: Context) = ctx.getSharedPreferences("widget", Context.MODE_PRIVATE)

        /** «Выйти»: на виджете не остаётся данных серверов. */
        fun forget(ctx: Context) {
            saved(ctx).edit().clear().apply()
            refresh(ctx)
        }

        private suspend fun load(ctx: Context): View {
            val now = SimpleDateFormat("HH:mm", Locale.getDefault()).format(Date())
            val conn = Store(ctx).load() ?: return View("Откройте приложение и подключите телефон", 0, "⚠️ не подключено")
            val prefs = saved(ctx)
            val err = try {
                val list = withTimeoutOrNull(LOAD_MS) { Api(conn).servers().servers }
                if (list != null) {
                    val v = View(list.joinToString("\n") { line(it) }.ifEmpty { "Серверов нет" }, list.sumOf { it.alerts }, "🔄 обновлено $now")
                    val time = SimpleDateFormat("dd.MM HH:mm", Locale.getDefault()).format(Date())
                    prefs.edit().putString("body", v.body).putInt("alerts", v.alerts).putString("time", time).apply()
                    return v
                }
                "Нет связи с сервером"
            } catch (e: ApiError) {
                if (e.code == 401) prefs.edit().remove("body").apply()   // доступ отозван — прежние данные ни к чему
                e.message ?: "Нет связи"
            }
            val body = prefs.getString("body", null) ?: return View(err, 0, "⚠️ не удалось в $now")
            return View(body, prefs.getInt("alerts", 0), "⚠️ нет связи, данные за ${prefs.getString("time", null) ?: "?"}")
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

        private fun render(ctx: Context, data: View): RemoteViews {
            val v = RemoteViews(ctx.packageName, R.layout.widget_servers)
            val alerts = data.alerts
            val title = ctx.getString(R.string.widget_title)
            v.setTextViewText(R.id.widget_title, if (alerts > 0) "$title · 🚨 $alerts" else title)
            v.setTextViewText(R.id.widget_body, data.body)
            v.setTextViewText(R.id.widget_time, data.note + " · нажмите, чтобы обновить")
            v.setOnClickPendingIntent(R.id.widget_time, PendingIntent.getBroadcast(ctx, 2,
                Intent(ctx, ServersWidget::class.java).setAction(ACTION_REFRESH),
                PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT))
            val open = Intent(ctx, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            if (alerts > 0) open.putExtra("tab", "alerts")
            v.setOnClickPendingIntent(R.id.widget_root, PendingIntent.getActivity(ctx, 1, open,
                PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT))
            return v
        }
    }
}
