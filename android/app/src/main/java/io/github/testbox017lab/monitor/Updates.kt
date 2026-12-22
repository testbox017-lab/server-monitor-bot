package io.github.testbox017lab.monitor

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.provider.Settings
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.Button
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.core.content.FileProvider
import kotlinx.coroutines.launch
import java.io.File

/** Раз в сутки при открытии приложения: номер новой версии, если APK уже готов (иначе null). */
suspend fun newVersionDaily(ctx: Context, now: Long = System.currentTimeMillis()): String? {
    val prefs = ctx.getSharedPreferences("updates", Context.MODE_PRIVATE)
    if (now - prefs.getLong("checked", 0) in 0 until 24 * 60 * 60 * 1000L) return null
    val r = latestRelease() ?: return null
    prefs.edit().putLong("checked", now).apply()
    return r.version.takeIf { r.apkReady && versionNewer(it, BuildConfig.VERSION_NAME) }
}

/** «Проверить обновления»: новый выпуск app-vX.Y.Z на GitHub → скачать APK → сверить SHA-256 → системный установщик. */
@Composable
fun UpdateSection() {
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    val installed = BuildConfig.VERSION_NAME
    var status by remember { mutableStateOf("Проверяю обновления…") }
    var release by remember { mutableStateOf<GhRelease?>(null) }
    var done by remember { mutableStateOf(-1L) }    // скачано байт; -1 — загрузки нет
    var total by remember { mutableStateOf(0L) }
    var checking by remember { mutableStateOf(false) }

    fun check() {
        checking = true
        status = "Проверяю обновления…"
        scope.launch {
            val r = latestRelease()
            release = r?.takeIf { versionNewer(it.version, installed) && it.apkReady }
            status = when {
                r == null -> "Не удалось проверить обновления: нет связи с GitHub. APK можно скачать вручную: " +
                    "github.com/$GITHUB_REPO/releases/" + (if (BuildConfig.FUNNEL) "tag/funnel-latest" else "latest") +
                    " (ставится поверх, настройки сохранятся)."
                release != null -> "Установлена $installed, доступна ${r.version}."
                // Выпуск только что создан, APK ещё собирается (3–5 минут) — не «последняя версия».
                versionNewer(r.version, installed) ->
                    "Установлена $installed. Версия ${r.version} ещё собирается на GitHub — проверьте через 3–5 минут."
                else -> "Установлена $installed — это последняя версия."
            }
            checking = false
        }
    }

    LaunchedEffect(Unit) { check() }

    Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Text("Версия приложения: $installed")
        Text(status, style = MaterialTheme.typography.bodySmall)
        val r = release
        val loading = done >= 0
        if (loading) {
            if (total > 0) {
                LinearProgressIndicator(progress = { done.toFloat() / total }, modifier = Modifier.fillMaxWidth())
                Text("${fmtBytes(done)} из ${fmtBytes(total)} · ${done * 100 / total}%", style = MaterialTheme.typography.bodySmall)
            } else {
                LinearProgressIndicator(modifier = Modifier.fillMaxWidth())
                Text(fmtBytes(done), style = MaterialTheme.typography.bodySmall)
            }
        }
        if (r != null) {
            Button(enabled = !loading, onClick = {
                if (!ctx.packageManager.canRequestPackageInstalls()) {
                    status = "Разрешите приложению «${ctx.getString(R.string.app_name)}» установку приложений и нажмите кнопку ещё раз."
                    ctx.startActivity(Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:" + ctx.packageName)))
                    return@Button
                }
                done = 0; total = 0
                status = "Скачиваю ${r.version}…"
                scope.launch {
                    try {
                        val file = File(ctx.cacheDir, "updates/monitor.apk")
                        val expected = releaseSha256(r)
                        val got = downloadApk(r, file) { d, t -> done = d; total = t }
                        if (expected != null && expected != got) {
                            file.delete()
                            status = "Файл скачался с ошибкой (контрольная сумма не совпала). Нажмите ещё раз."
                            return@launch
                        }
                        status = (if (expected != null) "Проверено (SHA-256), открываю установку" else "Скачано, открываю установку") +
                            " — подтвердите в окне Android."
                        install(ctx, file)
                    } catch (e: ApiError) {
                        status = e.message ?: "Ошибка"
                    } finally {
                        done = -1
                    }
                }
            }) { Text("⬆️ Скачать и установить ${r.version}") }
        }
        OutlinedButton(onClick = { check() }, enabled = !checking && !loading) { Text("🔄 Проверить обновления") }
        if (BuildConfig.DEBUG) {
            Text("Это отладочная сборка: релизная версия встанет только после её удаления (и нового QR-кода).",
                style = MaterialTheme.typography.bodySmall)
        }
    }
}

private fun install(ctx: Context, file: File) {
    val uri = FileProvider.getUriForFile(ctx, ctx.packageName + ".files", file)
    val intent = Intent(Intent.ACTION_VIEW)
        .setDataAndType(uri, "application/vnd.android.package-archive")
        .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
    ctx.startActivity(intent)
}
