package io.github.testbox017lab.monitor

import android.content.Context
import androidx.biometric.BiometricManager
import androidx.biometric.BiometricManager.Authenticators.BIOMETRIC_STRONG
import androidx.biometric.BiometricManager.Authenticators.DEVICE_CREDENTIAL
import androidx.biometric.BiometricPrompt
import androidx.core.content.ContextCompat
import androidx.fragment.app.FragmentActivity
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import kotlinx.coroutines.launch
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlin.coroutines.resume

/** «🔒 Отпечаток перед действиями»: перед выполнением действия телефон спрашивает отпечаток, лицо или PIN. */
object Lock {
    private const val AUTH = BIOMETRIC_STRONG or DEVICE_CREDENTIAL
    private fun prefs(ctx: Context) = ctx.getSharedPreferences("lock", Context.MODE_PRIVATE)

    fun enabled(ctx: Context) = prefs(ctx).getBoolean("actions", true)
    fun setEnabled(ctx: Context, on: Boolean) { prefs(ctx).edit().putBoolean("actions", on).apply() }

    /** На телефоне есть блокировка экрана (отпечаток или PIN) — значит, есть чем подтверждать. */
    fun available(ctx: Context) =
        BiometricManager.from(ctx).canAuthenticate(AUTH) == BiometricManager.BIOMETRIC_SUCCESS

    /** true — подтвердил (или защита выключена / на телефоне нет блокировки), false — отменил. */
    suspend fun confirm(activity: FragmentActivity, what: String): Boolean {
        if (!enabled(activity) || !available(activity)) return true
        return suspendCancellableCoroutine { cont ->
            val prompt = BiometricPrompt(activity, ContextCompat.getMainExecutor(activity),
                object : BiometricPrompt.AuthenticationCallback() {
                    override fun onAuthenticationSucceeded(result: BiometricPrompt.AuthenticationResult) {
                        if (cont.isActive) cont.resume(true)
                    }
                    override fun onAuthenticationError(code: Int, msg: CharSequence) {
                        if (cont.isActive) cont.resume(false)
                    }
                })
            prompt.authenticate(BiometricPrompt.PromptInfo.Builder()
                .setTitle("Подтвердите действие")
                .setSubtitle(what)
                .setAllowedAuthenticators(AUTH)
                .build())
            cont.invokeOnCancellation { prompt.cancelAuthentication() }
        }
    }
}

/** Раздел в «Ещё»: включить/выключить подтверждение действий отпечатком. */
@Composable
fun LockSection() {
    val ctx = LocalContext.current
    var on by remember { mutableStateOf(Lock.enabled(ctx)) }
    val scope = rememberCoroutineScope()
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            Text("🔒 Отпечаток перед действиями")
            Text(
                if (Lock.available(ctx)) "Перезапуск, бан, очистка и перезагрузка — только после отпечатка или PIN телефона."
                else "На телефоне нет блокировки экрана — подтверждать нечем, действия выполняются без него.",
                style = MaterialTheme.typography.bodySmall)
        }
        Switch(checked = on, onCheckedChange = { v ->
            scope.launch {
                // Выключить защиту — тоже только с отпечатком, иначе её снимет любой, у кого телефон в руках
                val activity = ctx as? FragmentActivity
                if (!v && activity != null && !Lock.confirm(activity, "Выключить отпечаток перед действиями")) return@launch
                on = v
                Lock.setEnabled(ctx, v)
            }
        })
    }
}
