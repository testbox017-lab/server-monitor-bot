using System.Text.Json;

namespace Monitor.Core;

// Ответы API бота (api.py, /api/v1/…). Имена полей — snake_case; чего приложение не знает, пропускается.

public record Ping(bool Ok = false, string Server = "", string Device = "", string? Version = null);

public record LinkResp(string Token = "", string Device = "");

public record Traffic(long DayRx = 0, long DayTx = 0, long MonthRx = 0, long MonthTx = 0);

public record ServerItem(string Id = "", string Title = "", bool Local = false, double? Ts = null, double? Cpu = null,
    double? Ram = null, double? Disk = null, int Alerts = 0, bool NoLink = false, string? Error = null, Traffic? Traffic = null);

public record ServersResp(List<ServerItem>? Servers = null);

public record Card(string Id = "", string Title = "", string Html = "");

/// <summary>Процесс. Kill — цель для действия kill («PID-время запуска»), null — остановить нельзя (системный).</summary>
public record ProcItem(int Pid = 0, string Name = "", double Cpu = 0, double Mem = 0, string? Kill = null);

/// <summary>Items нет у бота старой версии: тогда показываем его текст.</summary>
public record Procs(string Html = "", List<ProcItem>? Items = null);

public record LogTarget(string Name = "", string Kind = "ctr");

public record Logs(List<LogTarget>? Targets = null, string Name = "", string Text = "");

public record AlertItem(string Key = "", string Server = "", string Text = "", double? Since = null, bool Acked = false,
    double? SnoozedUntil = null);

public record AlertsResp(List<AlertItem>? Alerts = null, double? MutedUntil = null, double? MaintUntil = null,
    bool QuietHours = false);

public record Incident(string? Key = null, string Server = "", string Text = "", double Start = 0, double? End = null);

public record IncidentsResp(List<Incident>? Incidents = null);

public record ReportResp(string Period = "", List<string>? Html = null);

public record Link(string Text = "", string Url = "");

public record Hosting(string What = "", string Html = "", List<Link>? Links = null);

public record SpeedTarget(int Index = 0, string Name = "");

public record SpeedTargets(List<SpeedTarget>? Targets = null);

public record SpeedResult(bool Ok = false, string Html = "");

/// <summary>Кнопка установки обновлений: Mode — security или all.</summary>
public record Install(string Mode = "", string Label = "");

public record UpdatesResp(string Html = "", List<Install>? Install = null);

public record Banned(List<string>? Ips = null, string Source = "", string? Error = null);

public record FleetPkg(string Name = "", string Old = "", string New = "", bool Security = false, bool Held = false);

/// <summary>Обновления одного сервера: Security и All — сколько пакетов поставят «Безопасность» и «Все».</summary>
public record FleetServer(string Id = "", string Title = "", string? Error = null, bool Busy = false, bool Reboot = false,
    double? ListsAt = null, string? Note = null, int Security = 0, int All = 0, int Held = 0, int Manual = 0,
    List<string>? HeldLines = null, List<FleetPkg>? Packages = null, List<Install>? Install = null, bool CanReboot = false)
{
    /// <summary>Состояние одной строкой.</summary>
    public string State =>
        Error != null ? $"📡 Нет связи: {Error}"
        : Busy ? "⏳ Идёт установка обновлений"
        : All == 0 && Security == 0 ? Manual > 0 ? $"⚠️ Осталось поставить вручную: {Manual}" : "✅ Все пакеты обновлены"
        : $"Обновлений: {Math.Max(All, Security)}, из них безопасности: {Security}";
}

public record Fleet(List<FleetServer>? Servers = null, List<Install>? Install = null)
{
    /// <summary>Что с обновлениями в целом.</summary>
    public string Summary
    {
        get
        {
            var s = Servers ?? [];
            var parts = new List<string>();
            void Add(string what, int n, string tail = "") { if (n > 0) parts.Add($"{what}: {n}{tail}"); }
            Add("ждут обновлений", s.Count(x => x.Error == null && !x.Busy && (x.All > 0 || x.Security > 0)), $" из {s.Count}");
            Add("ставить вручную", s.Count(x => x.Error == null && x.Manual > 0));
            Add("идёт установка", s.Count(x => x.Busy));
            Add("нет связи", s.Count(x => x.Error != null));
            if (parts.Count == 0) return "✅ Все серверы обновлены";
            var t = string.Join(" · ", parts);
            return char.ToUpper(t[0]) + t[1..];
        }
    }
}

// ---------- действия ----------

/// <summary>Что можно сделать на сервере. Enabled — действия включены в боте, Allowed — токен этого ПК их разрешает.</summary>
public record ActionsInfo(bool Enabled = false, bool Allowed = false, List<string>? Containers = null, List<string>? Services = null)
{
    /// <summary>Почему действий нет, или null.</summary>
    public string? Why => !Allowed
        ? "Этот ПК подключён только для просмотра. Чтобы управлять отсюда, отправьте боту /app full ПК (имя — то же, под которым " +
          "ПК подключён): приложение само откроет экран для новой ссылки. История и настройки сохранятся."
        : Enabled ? null : "Действия выключены в config.yaml бота (actions_enabled или api.funnel_actions).";
}

/// <summary>Вопрос перед действием. Token пуст — подтверждать нечего, Html — почему.</summary>
public record Prepared(string? Token = null, string Html = "", bool TwoStep = false);

/// <summary>Ответ на подтверждение: Stage 2 — бот спрашивает ещё раз, иначе Job — номер начатого действия.</summary>
public record Confirmed(string? Job = null, string Desc = "", int Stage = 0, string Html = "");

public record Job(string State = "", bool? Ok = null, string Html = "");

public record OpNote(string Note = "");

/// <summary>Сообщение бота из ленты /events — те же поля, что в push на телефон.</summary>
public record BotEvent(long Id = 0, double Ts = 0, bool Silent = false, string? Head = null, string? Text = null,
    string? Server = null, string? Srv = null, string? Cat = null, string? Open = null, string? Key = null,
    List<Link>? Links = null);

public record EventsResp(List<BotEvent>? Events = null, long Last = 0, bool More = false, bool Reset = false);

public static class Json
{
    public static readonly JsonSerializerOptions Options = new()
    {
        PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower,
        Encoder = System.Text.Encodings.Web.JavaScriptEncoder.UnsafeRelaxedJsonEscaping,
    };

    public static T? Read<T>(ReadOnlySpan<byte> data) => JsonSerializer.Deserialize<T>(data, Options);

    public static byte[] Write<T>(T value) => JsonSerializer.SerializeToUtf8Bytes(value, Options);
}
