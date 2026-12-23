package m
import androidx.compose.material3.*
import androidx.compose.ui.window.*
import com.sun.jna.platform.win32.*
import okhttp3.*
import java.io.File
import java.nio.charset.StandardCharsets

const val AUMID = "Probe.Monitor"

fun selftest(out: File) {
    val r = StringBuilder()
    fun t(name: String, f: () -> Any?) { r.append(name).append(": ").append(try { f() } catch (e: Throwable) { "FAIL $e" }).append("\n") }
    t("app-path") { System.getProperty("jpackage.app-path") }
    t("html") { tgHtml("<b>Жир</b> <pre>a   b</pre>\nx <a href=\"https://e.x\">l</a>").text }
    t("dpapi") { val e = Crypt32Util.cryptProtectData("токен".toByteArray()); String(Crypt32Util.cryptUnprotectData(e)) }
    t("https") { OkHttpClient().newCall(Request.Builder().url("https://github.com/robots.txt").build()).execute().use { it.code } }
    t("json") { JSON.decodeFromString<Ping>("""{"ok":true,"server":"s"}""") }
    t("registry") {
        val k = "Software\\Classes\\AppUserModelId\\$AUMID"
        Advapi32Util.registryCreateKey(WinReg.HKEY_CURRENT_USER, k)
        Advapi32Util.registrySetStringValue(WinReg.HKEY_CURRENT_USER, k, "DisplayName", "Проба")
        Advapi32Util.registryGetStringValue(WinReg.HKEY_CURRENT_USER, k, "DisplayName") }
    t("toast") {
        val xml = """<toast activationType="protocol" launch="monitorprobe://open?x=1"><visual><binding template="ToastGeneric"><text>Тревога</text><text>Диск 95%</text></binding></visual></toast>"""
        val ps = """${'$'}ErrorActionPreference='Stop'
[Windows.UI.Notifications.ToastNotificationManager,Windows.UI.Notifications,ContentType=WindowsRuntime]|Out-Null
[Windows.Data.Xml.Dom.XmlDocument,Windows.Data.Xml.Dom.XmlDocument,ContentType=WindowsRuntime]|Out-Null
${'$'}x=New-Object Windows.Data.Xml.Dom.XmlDocument
${'$'}x.LoadXml(${'$'}env:TOAST_XML)
${'$'}t=New-Object Windows.UI.Notifications.ToastNotification ${'$'}x
${'$'}t.Tag='k1'; ${'$'}t.Group='alerts'
${'$'}n=[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('$AUMID')
${'$'}n.Show(${'$'}t); Start-Sleep 1
${'$'}t2=New-Object Windows.UI.Notifications.ToastNotification ${'$'}x
${'$'}t2.Tag='k1'; ${'$'}t2.Group='alerts'; ${'$'}t2.SuppressPopup=${'$'}true
${'$'}n.Show(${'$'}t2); Start-Sleep 1
'setting='+${'$'}n.Setting
${'$'}h=[Windows.UI.Notifications.ToastNotificationManager]::History.GetHistory('$AUMID')
'history='+@(${'$'}h).Count
@(${'$'}h)|%{ ${'$'}_.Content.GetXml() }"""
        val b = java.util.Base64.getEncoder().encodeToString(ps.toByteArray(StandardCharsets.UTF_16LE))
        val p = ProcessBuilder("powershell.exe", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-EncodedCommand", b)
            .redirectErrorStream(true).apply { environment()["TOAST_XML"] = xml }.start()
        p.inputStream.readBytes().toString(java.nio.charset.Charset.defaultCharset()) + " exit=" + p.waitFor() }
    t("tray") { java.awt.SystemTray.isSupported() }
    out.writeText(r.toString())
}

fun main(args: Array<String>) {
    if (args.firstOrNull() == "--selftest") { selftest(File(args[1])); return }
    application { Window(onCloseRequest = ::exitApplication) { MaterialTheme { Text("hi") } } }
}
