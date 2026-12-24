using System.IO;
using System.Net.Http;
using System.Text;
using Monitor.Core;

namespace Monitor.Win;

/// <summary>Monitor.exe --selftest файл: проверка установленного приложения (в CI): сеть, шифрование, реестр, уведомления,
/// окно. Сборка бывает зелёной, а установленное приложение — нет.</summary>
public static class SelfTest
{
    public static int Run(string report)
    {
        var lines = new StringBuilder();
        var failed = false;
        void Step(string name, Func<string> run)
        {
            try { lines.AppendLine($"OK   {name}: {run()}"); }
            catch (Exception e) { failed = true; lines.AppendLine($"FAIL {name}: {e}"); }
            File.WriteAllText(report, lines.ToString());   // после каждого шага: упадём совсем — видно, где
        }
        void Check(bool ok, string what) { if (!ok) throw new InvalidOperationException(what); }

        Step("версия", () => $"{AppInfo.Version}, {AppInfo.Exe}, установлено: {new Updates().Installed}");
        Step("https", () =>
        {
            using var http = new HttpClient { Timeout = TimeSpan.FromSeconds(30) };
            using var r = http.GetAsync(AppInfo.Repo).GetAwaiter().GetResult();
            return r.EnsureSuccessStatusCode().StatusCode.ToString();
        });
        Step("dpapi", () =>
        {
            var enc = Settings.Protect("токен_123");
            Check(!enc.Contains("токен") && Settings.Unprotect(enc) == "токен_123", "расшифровалось не то");
            return "ok";
        });
        Step("json", () =>
        {
            Check(Json.Read<EventsResp>("""{"events":[{"id":5,"head":"й"}],"last":5}"""u8)!.Events![0].Head == "й", "разбор");
            return "ok";
        });
        Step("реестр", () =>
        {
            WinSetup.Register();
            var was = WinSetup.Autostart;
            WinSetup.Autostart = true;
            Check(WinSetup.Autostart, "автозапуск не включился");
            WinSetup.Autostart = was;
            return "ok";
        });
        Step("уведомление", () =>
        {
            var alarm = new Note(1, 0, "alert", "🔴 Диск / занят на 95%", "Проверка из CI", "сервер", Key: "selftest");
            Toaster.Show(ToastPlan.For([alarm], new HashSet<string>(), false));
            Toaster.Show(ToastPlan.For([alarm with { Id = 2, Cat = "ok", Head = "✅ Диск / снова в норме" }], new HashSet<string>(), false));
            var n = 0;
            for (var i = 0; i < 20 && n == 0; i++) { Thread.Sleep(250); n = Toaster.Count(alarm.Tag); }
            Check(n == 1, $"в центре уведомлений {n}, а нужно 1: «✅» заменяет тревогу");
            Toaster.Remove(alarm.Tag);
            return "состояние: " + (Toaster.Blocked() ?? "разрешены");
        });
        Step("окно", () =>
        {
            var dir = Directory.CreateTempSubdirectory("monitor-selftest").FullName;
            var app = new App();
            app.InitializeComponent();
            var shell = new Shell(app, dir);
            shell.Start(showWindow: true);
            Check(shell.Window!.IsVisible && shell.Window.Page is SetupPage, "нет экрана подключения");
            shell.Quit();
            Directory.Delete(dir, true);
            return "ok";
        });
        lines.AppendLine(failed ? "ИТОГ: FAIL" : "ИТОГ: OK");
        File.WriteAllText(report, lines.ToString());
        return failed ? 1 : 0;
    }
}
