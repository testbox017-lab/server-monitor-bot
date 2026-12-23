package io.github.testbox017lab.monitor

import android.app.PendingIntent
import android.appwidget.AppWidgetManager
import android.appwidget.AppWidgetProvider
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

/** Виджет «Серверы» на главный экран: строка на сервер — CPU, RAM, диск, число алертов. Какие серверы показывать,
 *  у каждого виджета выбирают отдельно (WidgetSource), без настройки — все. */
class ServersWidget : AppWidgetProvider() {

    /** Нажатие на строку «🔄 обновлено …» — обновить сразу, пока грузится — «🔄 Обновление…». */
    override fun onReceive(ctx: Context, intent: Intent) {
        if (intent.action != ACTION_REFRESH) return super.onReceive(ctx, intent)
        val manager = AppWidgetManager.getInstance(ctx)
        val ids = Widgets.ids(ctx)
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
                val data = load(ctx)   // не дольше LOAD_MS: иначе Android остановит обновление
                ids.forEach { manager.updateAppWidget(it, render(ctx, it, data)) }
            } finally {
                pending?.finish()
            }
        }
    }

    override fun onDeleted(ctx: Context, ids: IntArray) = ids.forEach { Widgets.forget(ctx, it) }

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

        /** Изменили настройку виджета: сразу последние данные, потом свежие. */
        fun changed(ctx: Context) {
            last(ctx)?.let { data ->
                Widgets.ids(ctx).forEach { AppWidgetManager.getInstance(ctx).updateAppWidget(it, render(ctx, it, data)) }
            }
            refresh(ctx)
        }

        /** Обновить все виджеты (при открытии приложения, после push — через afterPush). */
        fun refresh(ctx: Context) {
            val ids = Widgets.ids(ctx)
            if (ids.isEmpty()) return
            ctx.sendBroadcast(Intent(ctx, ServersWidget::class.java)
                .setAction(AppWidgetManager.ACTION_APPWIDGET_UPDATE)
                .putExtra(AppWidgetManager.EXTRA_APPWIDGET_IDS, ids))
        }

        private fun saved(ctx: Context) = ctx.getSharedPreferences("widget", Context.MODE_PRIVATE)

        /** «Выйти»: на виджете не остаётся данных серверов. */
        fun forget(ctx: Context) {
            saved(ctx).edit().clear().apply()
            Widgets.wipe(ctx)
            refresh(ctx)
        }

        /** Что показать: серверы (свежие или прежние со временем) или, если их нет, только [text]. */
        private class View(val list: List<ServerItem>, val note: String, val text: String = "")

        private suspend fun load(ctx: Context): View {
            val now = SimpleDateFormat("HH:mm", Locale.getDefault()).format(Date())
            val conn = Store(ctx).load() ?: return View(emptyList(), "⚠️ не подключено", "Откройте приложение и подключите телефон")
            val prefs = saved(ctx)
            val err = try {
                val list = withTimeoutOrNull(LOAD_MS) { Api(conn).servers().servers }
                if (Store(ctx).load() != conn) return load(ctx)   // пока грузили, телефон отключили или подключили заново
                if (list != null) {
                    val time = SimpleDateFormat("dd.MM HH:mm", Locale.getDefault()).format(Date())
                    prefs.edit().putString("servers", JSON.encodeToString(ServersResp.serializer(), ServersResp(list)))
                        .putString("time", time).apply()
                    return View(list, "🔄 обновлено $now", "Серверов нет")
                }
                "Нет связи с сервером"
            } catch (e: ApiError) {
                if (e.code == 401) prefs.edit().remove("servers").apply()   // доступ отозван — прежние данные ни к чему
                e.message ?: "Нет связи"
            }
            return last(ctx) ?: View(emptyList(), "⚠️ не удалось в $now", err)
        }

        /** Последние данные без сети, с пометкой, за какое они время. */
        private fun last(ctx: Context): View? {
            val prefs = saved(ctx)
            val raw = prefs.getString("servers", null) ?: return null
            val list = try { JSON.decodeFromString<ServersResp>(raw).servers } catch (e: Exception) { return null }
            return View(list, "⚠️ нет связи, данные за ${prefs.getString("time", null) ?: "?"}", "Серверов нет")
        }

        private fun pct(v: Double?) = v?.let { "${it.toInt()}%" } ?: "—"

        /** Строка сервера: значок с именем и числа, каждое — своей колонкой. Нет связи — вместо чисел «нет связи». */
        class Cells(val name: String, val cpu: String, val ram: String, val disk: String, val alerts: String, val down: Boolean)

        fun cells(s: ServerItem): Cells {
            val down = s.noLink || s.error != null
            val icon = when {
                down -> "⚫"
                s.alerts > 0 -> "🔴"
                listOfNotNull(s.cpu, s.ram, s.disk).any { it >= 85 } -> "🟡"
                else -> "🟢"
            }
            return Cells("$icon ${s.title}", pct(s.cpu), pct(s.ram), pct(s.disk), if (s.alerts > 0) "${s.alerts}" else "", down)
        }

        /** Серверы одного виджета: выбранные [ids]; пусто или таких у бота больше нет — все. */
        fun pick(all: List<ServerItem>, ids: Set<String>): List<ServerItem> = all.filter { it.id in ids }.ifEmpty { all }

        private fun render(ctx: Context, id: Int, data: View): RemoteViews {
            val v = RemoteViews(ctx.packageName, R.layout.widget_servers)
            val list = pick(data.list, WidgetSource.ids(Widgets.setup(ctx, id)))
            val alerts = list.sumOf { it.alerts }
            v.setTextViewText(R.id.widget_title, ctx.getString(R.string.widget_title))
            v.setViewVisibility(R.id.widget_head, if (list.isEmpty()) android.view.View.GONE else android.view.View.VISIBLE)
            v.setViewVisibility(R.id.widget_body, if (list.isEmpty()) android.view.View.VISIBLE else android.view.View.GONE)
            v.setTextViewText(R.id.widget_body, data.text)
            v.removeAllViews(R.id.widget_rows)
            list.forEach { s ->
                val c = cells(s)
                val row = RemoteViews(ctx.packageName, R.layout.widget_server_row)
                row.setTextViewText(R.id.row_name, c.name)
                row.setViewVisibility(R.id.row_numbers, if (c.down) android.view.View.GONE else android.view.View.VISIBLE)
                row.setViewVisibility(R.id.row_down, if (c.down) android.view.View.VISIBLE else android.view.View.GONE)
                row.setTextViewText(R.id.row_cpu, c.cpu)
                row.setTextViewText(R.id.row_ram, c.ram)
                row.setTextViewText(R.id.row_disk, c.disk)
                row.setTextViewText(R.id.row_alerts, c.alerts)
                v.addView(R.id.widget_rows, row)
            }
            v.setTextViewText(R.id.widget_time, data.note + " · нажмите, чтобы обновить")
            v.setOnClickPendingIntent(R.id.widget_time, PendingIntent.getBroadcast(ctx, 2,
                Intent(ctx, ServersWidget::class.java).setAction(ACTION_REFRESH),
                PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT))
            val open = Intent(ctx, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            if (alerts > 0) open.putExtra("tab", "alerts")
            // свой номер у каждого виджета: у одного тревоги есть, у другого — нет. Уведомления считают с 1000
            v.setOnClickPendingIntent(R.id.widget_root, PendingIntent.getActivity(ctx, -1 - id, open,
                PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT))
            return v
        }
    }
}
