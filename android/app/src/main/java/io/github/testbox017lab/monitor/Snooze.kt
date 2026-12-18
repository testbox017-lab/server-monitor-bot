package io.github.testbox017lab.monitor

import android.app.AlarmManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import androidx.core.app.NotificationManagerCompat
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeout

/** «💤 На час» прямо в уведомлении тревоги. Уведомление убирается; бот откладывает напоминания об этой
 *  проблеме на час (как кнопка в «Алертах», нужен токен «с действиями»). Не вышло (токен только для чтения,
 *  нет связи) — через час телефон сам покажет уведомление снова: неточный AlarmManager.set(RTC) — без
 *  разрешения на точные будильники и без пробуждения телефона. */
class SnoozeReceiver : BroadcastReceiver() {
    override fun onReceive(ctx: Context, intent: Intent) {
        val note = intent.getStringExtra(EXTRA)?.let {
            try { JSON.decodeFromString(Note.serializer(), it) } catch (e: Exception) { null }
        } ?: return
        when (intent.action) {
            ACTION_SNOOZE -> snooze(ctx, note)
            ACTION_REMIND -> remind(ctx, note)
        }
    }

    private fun snooze(ctx: Context, n: Note) {
        NotificationManagerCompat.from(ctx).cancel("k:${n.key}", 1)
        val conn = Store(ctx).load() ?: return
        val pending = goAsync()
        scope.launch {
            try {
                val ok = try {
                    withTimeout(8000) { Api(conn).alertOp("snooze", n.key, "3600") }
                    true
                } catch (e: Exception) { false }
                if (!ok) remindLater(ctx, n)
            } finally {
                pending.finish()
            }
        }
    }

    private fun remind(ctx: Context, n: Note) {
        if (Store(ctx).load() == null) return          // вышли из приложения
        if (resolved(Notes.all(ctx), n)) return        // уже пришло «✅ Восстановлено»
        Push.show(ctx, n.copy(ts = System.currentTimeMillis()), silent = false, record = false)
    }

    private fun remindLater(ctx: Context, n: Note) {
        val am = ctx.getSystemService(AlarmManager::class.java) ?: return
        val pi = PendingIntent.getBroadcast(ctx, n.key.hashCode(), intent(ctx, ACTION_REMIND, n),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        am.set(AlarmManager.RTC, System.currentTimeMillis() + HOUR_MS, pi)
    }

    companion object {
        private const val ACTION_SNOOZE = "io.github.testbox017lab.monitor.SNOOZE"
        private const val ACTION_REMIND = "io.github.testbox017lab.monitor.REMIND"
        private const val EXTRA = "note"
        const val HOUR_MS = 60 * 60 * 1000L
        private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)

        /** Кнопка нужна у начала тревоги с ключом (не у восстановления и не у сводок). */
        fun wanted(n: Note): Boolean = n.key.isNotEmpty() && n.category.alarm && n.category != Cat.OK

        /** После этой тревоги по тому же ключу пришло восстановление — напоминать не о чем. */
        fun resolved(history: List<Note>, n: Note): Boolean =
            history.any { it.key == n.key && it.category == Cat.OK && it.ts > n.ts }

        private fun intent(ctx: Context, action: String, n: Note) = Intent(ctx, SnoozeReceiver::class.java)
            .setAction(action).putExtra(EXTRA, JSON.encodeToString(Note.serializer(), n))

        /** PendingIntent кнопки «💤 На час»; requestCode по ключу — у каждого алерта своё «отложить». */
        fun action(ctx: Context, n: Note): PendingIntent = PendingIntent.getBroadcast(ctx, n.key.hashCode(),
            intent(ctx, ACTION_SNOOZE, n), PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
    }
}
