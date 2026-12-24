using System.Net;
using System.Text.Json;

namespace Monitor.Core;

/// <summary>Ошибка, понятная человеку. Code — ответ сервера, 0 — ответа не было (нет связи), −1 — непонятный ответ.</summary>
public class ApiError(string message, int code = 0, bool denied = false) : Exception(message)
{
    public int Code { get; } = code;

    /// <summary>Токен отверг сам бот. Код 401 бывает и у страницы прокси или входа в Wi-Fi: тогда токен ещё годен.</summary>
    public bool Denied { get; } = denied;
}

public class BotApi(Connection conn, Offline? offline = null, bool savedOnly = false, Action? onDenied = null)
{
    // Сколько ждать ответа, с: обычный запрос; карточка, график, отчёт; то, что идёт через агента другого сервера;
    // подсчёт мусора и apt update
    private const int Wait = 20, WaitPage = 60, WaitAgent = 90, WaitLong = 200;

    /// <summary>Версия приложения для заголовка User-Agent.</summary>
    public static string Version { get; set; } = "dev";

    // Без переадресаций: токен не должен уйти на другой адрес
    private static readonly HttpClient Http = new(new SocketsHttpHandler
    {
        ConnectTimeout = TimeSpan.FromSeconds(10),
        AllowAutoRedirect = false,
        PooledConnectionLifetime = TimeSpan.FromMinutes(5),
        AutomaticDecompression = DecompressionMethods.None,
    })
    { Timeout = Timeout.InfiniteTimeSpan };

    public string Url => conn.Url;

    /// <summary>Для Saved(): время самого старого из прочитанных ответов.</summary>
    public DateTimeOffset SavedAt { get; private set; } = DateTimeOffset.MaxValue;

    /// <summary>Тот же бот, но ответы — последние сохранённые на ПК, без сети (нет такого — NotSaved).</summary>
    public BotApi Saved() => new(conn, offline, savedOnly: true);

    public async Task<byte[]> Bytes(string path, bool post = false, int wait = Wait, CancellationToken ct = default)
    {
        if (savedOnly)
        {
            if (post || offline == null) throw new NotSaved();
            var r = offline.Get(path);
            if (r.At < SavedAt) SavedAt = r.At;
            return r.Body;
        }
        using var req = new HttpRequestMessage(post ? HttpMethod.Post : HttpMethod.Get, conn.Url + "/api/v1" + path);
        req.Headers.Authorization = new("Bearer", conn.Token);
        req.Headers.TryAddWithoutValidation("User-Agent", "Monitor-Windows/" + Version);
        if (post) req.Content = new ByteArrayContent([]);
        using var limit = CancellationTokenSource.CreateLinkedTokenSource(ct);
        limit.CancelAfter(TimeSpan.FromSeconds(wait));
        try
        {
            using var resp = await Http.SendAsync(req, limit.Token).ConfigureAwait(false);
            var body = await resp.Content.ReadAsByteArrayAsync(limit.Token).ConfigureAwait(false);
            if (resp.IsSuccessStatusCode) return body;
            var code = (int)resp.StatusCode;
            // «Отозван» — только ответ самого бота (JSON с error), а не страница прокси
            var msg = ErrorText(body);
            var denied = code == 401 && msg != null;
            if (denied) onDenied?.Invoke();
            throw new ApiError(code == 401 && !denied ? "Ответил не бот, а прокси или страница входа в сеть. Проверьте интернет на ПК."
                : Explain(code, msg ?? ""), code, denied);
        }
        catch (OperationCanceledException) when (!ct.IsCancellationRequested)
        {
            // Соединиться не вышло за ConnectTimeout (так бывает с выключенным Tailscale): до ожидания ответа не дошло
            throw new ApiError(limit.IsCancellationRequested ? $"Сервер не ответил за {wait} с." : $"Нет связи с сервером. {Hint}");
        }
        catch (Exception e) when (e is HttpRequestException or IOException)
        {
            throw new ApiError($"Нет связи с сервером ({e.InnerException?.Message ?? e.Message}). {Hint}");
        }
    }

    private string Hint => conn.Url.StartsWith("https://") ? "Есть ли интернет на ПК и включён ли Funnel на сервере?"
                                                           : "Включён ли Tailscale на этом ПК?";

    private static string? ErrorText(byte[] body)
    {
        try
        {
            using var d = JsonDocument.Parse(body);
            return d.RootElement.TryGetProperty("error", out var e) ? e.GetString() : null;
        }
        catch (Exception e) when (e is JsonException or InvalidOperationException) { return null; }
    }

    public async Task<T> Get<T>(string path, bool post = false, int wait = Wait, bool keep = true,
        CancellationToken ct = default) where T : class
    {
        var b = await Bytes(path, post, wait, ct).ConfigureAwait(false);
        T res;
        try { res = Json.Read<T>(b) ?? throw new JsonException("пусто"); }
        catch (JsonException e) { throw new ApiError("Непонятный ответ сервера: " + e.Message, -1); }
        if (!post && keep && !savedOnly) offline?.Put(path, b);
        return res;
    }

    /// <summary>Повторить, если ответа не было. Только для запросов, повтор которых бот узнаёт.</summary>
    public static async Task<T> RetryNet<T>(Func<Task<T>> call, int times = 3, int pauseMs = 1500, CancellationToken ct = default)
    {
        for (var i = 1; ; i++)
        {
            try { return await call().ConfigureAwait(false); }
            catch (ApiError e) when (e.Code == 0 && i < times) { await Task.Delay(pauseMs, ct).ConfigureAwait(false); }
        }
    }

    private static string E(string s) => Uri.EscapeDataString(s);

    public Task<Ping> Ping(CancellationToken ct = default) => Get<Ping>("/ping", keep: false, ct: ct);
    public Task<LinkResp> Link(CancellationToken ct = default) => Get<LinkResp>("/link", post: true, ct: ct);
    public Task Logout(CancellationToken ct = default) => Bytes("/logout", post: true, wait: 8, ct: ct);
    public Task<ServersResp> Servers(CancellationToken ct = default) => Get<ServersResp>("/servers", ct: ct);
    public Task<Card> Card(string id, CancellationToken ct = default) => Get<Card>($"/servers/{E(id)}", wait: WaitPage, ct: ct);
    public Task<Procs> Procs(string id, string by, CancellationToken ct = default) =>
        Get<Procs>($"/servers/{E(id)}/procs?by={by}", wait: WaitAgent, ct: ct);
    public Task<Logs> LogTargets(string id, CancellationToken ct = default) => Get<Logs>($"/servers/{E(id)}/logs", ct: ct);
    public Task<Logs> Logs(string id, string name, int tail, bool keep = true, CancellationToken ct = default) =>
        Get<Logs>($"/servers/{E(id)}/logs?name={E(name)}&tail={tail}", wait: WaitAgent, keep: keep, ct: ct);
    public Task<SpeedTargets> SpeedTargets(string id, CancellationToken ct = default) =>
        Get<SpeedTargets>($"/servers/{E(id)}/speed", ct: ct);

    /// <summary>Тест скорости на сервере: около 30 с, до 140 МБ трафика.</summary>
    public Task<SpeedResult> Speed(string id, int target, CancellationToken ct = default) =>
        Get<SpeedResult>($"/servers/{E(id)}/speed?target={target}", post: true, wait: WaitLong, ct: ct);
    public Task<UpdatesResp> Updates(string id, CancellationToken ct = default) =>
        Get<UpdatesResp>($"/servers/{E(id)}/updates", wait: WaitAgent, ct: ct);
    public Task<Banned> Banned(string id, CancellationToken ct = default) =>
        Get<Banned>($"/servers/{E(id)}/banned", wait: WaitAgent, ct: ct);
    public Task<Fleet> Fleet(CancellationToken ct = default) => Get<Fleet>("/updates", wait: WaitAgent, ct: ct);
    public Task<AlertsResp> Alerts(CancellationToken ct = default) => Get<AlertsResp>("/alerts", ct: ct);
    public Task<IncidentsResp> Incidents(int n = 100, CancellationToken ct = default) =>
        Get<IncidentsResp>($"/incidents?n={n}", ct: ct);
    public Task<ReportResp> Report(string period, CancellationToken ct = default) =>
        Get<ReportResp>($"/report?period={period}", wait: WaitPage, ct: ct);
    public Task<Hosting> Hosting(string what, CancellationToken ct = default) =>
        Get<Hosting>($"/hosting?what={what}", wait: WaitPage, ct: ct);
    public Task<EventsResp> Events(long? after, CancellationToken ct = default) =>
        Get<EventsResp>("/events" + (after == null ? "" : $"?after={after}"), keep: false, ct: ct);

    // ---------- действия ----------

    /// <summary>Вместо имени сервера в Prepare: установка обновлений сразу на всех.</summary>
    public const string AllServers = "*";

    public Task<ActionsInfo> Actions(string id, CancellationToken ct = default) => Get<ActionsInfo>($"/servers/{E(id)}/actions", ct: ct);

    /// <summary>Почему с этого ПК нельзя управлять, или null (можно либо пока неизвестно — тогда ответит сам бот).</summary>
    public async Task<string?> WhyNoActions(CancellationToken ct = default)
    {
        try { return (await Actions("local", ct).ConfigureAwait(false)).Why; }
        catch (Exception e) when (e is ApiError or NotSaved) { return null; }
    }

    /// <summary>apt update на сервере (null — на всех), затем список перечитывают как обычно.</summary>
    public Task RefreshUpdates(string? id, CancellationToken ct = default) =>
        Bytes((id == null ? "" : $"/servers/{E(id)}") + "/updates?refresh=1", wait: WaitLong, ct: ct);

    public Task<Prepared> Prepare(string server, string kind, string arg = "", CancellationToken ct = default) =>
        Get<Prepared>($"/actions/prepare?server={E(server)}&kind={kind}&arg={E(arg)}", post: true, wait: WaitLong, ct: ct);

    /// <summary>Подтвердить. Ответ потерялся — спрашиваем ещё раз: бот узнаёт повтор и второй раз действие не запускает.</summary>
    public Task<Confirmed> Confirm(string token, bool step2 = false) =>
        RetryNet(() => Get<Confirmed>($"/actions/confirm?token={E(token)}" + (step2 ? "&step=2" : ""), post: true));

    public Task Cancel(string token) => Bytes($"/actions/cancel?token={E(token)}", post: true);

    /// <summary>Дождаться итога: действие идёт на сервере в фоне (очистка, обновление образа — минуты). null — связь
    /// пропала надолго (сервер или бот перезапускается).</summary>
    public async Task<Job?> WaitJob(string id, int pauseMs = 2000, CancellationToken ct = default)
    {
        var until = DateTime.UtcNow.AddMinutes(50);
        for (var fails = 0; fails < 5 && DateTime.UtcNow < until;)
        {
            await Task.Delay(pauseMs, ct).ConfigureAwait(false);
            try
            {
                var j = await Get<Job>($"/actions/job?id={E(id)}", keep: false, ct: ct).ConfigureAwait(false);
                if (j.State == "done") return j;
                fails = 0;
            }
            catch (ApiError) { fails++; }
        }
        return null;
    }

    /// <summary>«Принял» (ack), «На час» (snooze), ackall, mute, maint. Возвращает строку для человека.</summary>
    public async Task<string> AlertOp(string op, string? key = null, string? sec = null, CancellationToken ct = default)
    {
        var query = string.Join("&", new[] { key == null ? null : "key=" + E(key), sec == null ? null : "sec=" + sec }.Where(x => x != null));
        return (await Get<OpNote>($"/alerts/{op}" + (query == "" ? "" : "?" + query), post: true, ct: ct).ConfigureAwait(false)).Note;
    }

    public async Task<byte[]> Chart(string id, string period, CancellationToken ct = default)
    {
        var path = $"/servers/{E(id)}/chart?period={period}";
        var png = await Bytes(path, wait: WaitPage, ct: ct).ConfigureAwait(false);
        if (png.Length < 8 || png[0] != 0x89) throw new ApiError("Не удалось показать график.", -1);
        if (!savedOnly) offline?.Put(path, png);
        return png;
    }

    private static string Explain(int code, string msg) => code switch
    {
        401 when msg.Contains("QR") =>
            "Ссылка устарела: через интернет она действует 10 минут. Отправьте боту /app full ПК ещё раз.",
        401 when msg.Contains("Tailscale only") => "Этот токен работает только через Tailscale. Подключите ПК новой ссылкой.",
        401 => "Сервер не принял токен: подключите ПК заново (/app full ПК в боте).",
        403 when msg.Contains("read-only") => new ActionsInfo().Why!,
        403 when msg.Contains("actions are disabled") => new ActionsInfo(Allowed: true).Why!,
        403 when msg.Contains("funnel") => "Funnel на сервере выключен: в config.yaml бота нет api.funnel_url.",
        403 => $"Запрещено: {msg}",
        404 when msg == "no history yet" => "Истории для графика пока нет.",
        404 when msg == "not found" => "Бот на сервере старой версии и этого ещё не умеет. Обновите его: в Telegram " +
                                       "«Настройки → ⬆️ Обновление бота».",
        404 => $"Не найдено ({msg}).",
        429 when msg.Contains("requests") => "Слишком много запросов, подождите минуту.",
        429 => "Слишком много неверных попыток с этого адреса, подождите 10 минут.",
        400 or 409 or 410 or 502 when msg != "" => msg,
        _ => $"Ошибка сервера {code}" + (msg == "" ? "" : ": " + msg),
    };
}
