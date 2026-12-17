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

/** «Проверить обновления»: новый выпуск app-vX.Y.Z на GitHub → скачать APK → системный установщик. */
@Composable
fun UpdateSection() {
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    var status by remember { mutableStateOf("Проверяю обновления…") }
    var release by remember { mutableStateOf<GhRelease?>(null) }
    var progress by remember { mutableStateOf<Float?>(null) }
    var checking by remember { mutableStateOf(false) }

    fun check() {
        checking = true
        status = "Проверяю обновления…"
        scope.launch {
            val r = latestRelease()
            release = r?.takeIf { versionNewer(it.version, BuildConfig.VERSION_NAME) && it.apk != null }
            status = when {
                r == null -> "Выпусков на GitHub пока нет (или нет связи)."
                release != null -> "Есть новая версия ${r.version}."
                // Выпуск только что создан, APK ещё собирается (3–5 минут) — не «последняя версия».
                versionNewer(r.version, BuildConfig.VERSION_NAME) ->
                    "Версия ${r.version} ещё собирается на GitHub. Проверьте снова через 3–5 минут."
                else -> "У вас последняя версия."
            }
            checking = false
        }
    }

    LaunchedEffect(Unit) { check() }

    Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Text("Версия приложения: ${BuildConfig.VERSION_NAME}")
        Text(status, style = MaterialTheme.typography.bodySmall)
        val r = release
        val apk = r?.apk
        val p = progress
        if (p != null) {
            LinearProgressIndicator(progress = { p }, modifier = Modifier.fillMaxWidth())
        } else if (r != null && apk != null) {
            Button(onClick = {
                if (!ctx.packageManager.canRequestPackageInstalls()) {
                    status = "Разрешите приложению «Монитор» установку приложений и нажмите кнопку ещё раз."
                    ctx.startActivity(Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:" + ctx.packageName)))
                    return@Button
                }
                progress = 0f
                scope.launch {
                    try {
                        val file = File(ctx.cacheDir, "updates/monitor.apk")
                        downloadApk(apk, file) { progress = it }
                        install(ctx, file)
                        status = "Подтвердите установку в окне Android."
                    } catch (e: ApiError) {
                        status = e.message ?: "Ошибка"
                    } finally {
                        progress = null
                    }
                }
            }) { Text("⬆️ Скачать и установить ${r.version} (${fmtBytes(apk.size)})") }
        }
        OutlinedButton(onClick = { check() }, enabled = !checking && p == null) { Text("🔄 Проверить обновления") }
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
