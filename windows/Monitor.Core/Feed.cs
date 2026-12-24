namespace Monitor.Core;

public enum FeedState { Starting, Ok, OldBot, NoLink, Denied }

/// <summary>Опрос бота из трея: раз в 30 с спрашивает, что нового. Нет связи — реже (1, 2, 5 минут).</summary>
public class Feed(BotApi api, Func<long?> loadLast, Action<long> saveLast, Action<List<Note>> onNotes)
{
    public static readonly TimeSpan Every = TimeSpan.FromSeconds(30);
    private static readonly TimeSpan[] Slow = [TimeSpan.FromMinutes(1), TimeSpan.FromMinutes(2), TimeSpan.FromMinutes(5)];

    private readonly SemaphoreSlim _wake = new(0, 1);
    private Dictionary<string, AlertItem>? _alerts;   // для старого бота без /events: что было в прошлый раз
    private int _fails;

    public FeedState State { get; private set; } = FeedState.Starting;
    public string? Error { get; private set; }
    public DateTimeOffset? OkAt { get; private set; }

    /// <summary>Состояние могло поменяться (не из потока окна).</summary>
    public event Action? Changed;

    /// <summary>Спросить сейчас: ПК проснулся, «Проверить сейчас».</summary>
    public void Wake()
    {
        try { _wake.Release(); } catch (SemaphoreFullException) { }
    }

    public async Task Run(CancellationToken ct)
    {
        while (!ct.IsCancellationRequested)
        {
            await Step(ct).ConfigureAwait(false);
            if (State == FeedState.Denied) return;   // токен отозван: слать запросы дальше незачем
            await _wake.WaitAsync(Pause, ct).ConfigureAwait(false);
        }
    }

    public TimeSpan Pause => _fails == 0 ? Every : Slow[Math.Min(_fails, Slow.Length) - 1];

    /// <summary>Один опрос.</summary>
    public async Task Step(CancellationToken ct = default)
    {
        try
        {
            try { await Events(ct).ConfigureAwait(false); State = FeedState.Ok; }
            catch (ApiError e) when (e.Code == 404) { await Alerts(ct).ConfigureAwait(false); State = FeedState.OldBot; }
            _fails = 0;
            Error = null;
            OkAt = DateTimeOffset.Now;
        }
        catch (ApiError e)
        {
            Error = e.Message;
            _fails++;
            State = e.Code == 401 ? FeedState.Denied : FeedState.NoLink;
        }
        Changed?.Invoke();
    }

    private async Task Events(CancellationToken ct)
    {
        while (true)
        {
            var last = loadLast();
            var r = await api.Events(last, ct).ConfigureAwait(false);
            _alerts = null;
            if (last == null || r.Reset) { saveLast(r.Last); return; }
            var events = r.Events ?? [];
            if (events.Count == 0) return;
            onNotes(events.Select(Note.From).ToList());
            saveLast(events[^1].Id);   // после записи в историю: оборвётся здесь — повтор она отсеет по номеру
            if (!r.More) return;
        }
    }

    /// <summary>Бот без /events: сравниваем список активных алертов с прошлым.</summary>
    private async Task Alerts(CancellationToken ct)
    {
        var now = ((await api.Alerts(ct).ConfigureAwait(false)).Alerts ?? []).ToDictionary(a => a.Key);
        var was = _alerts;
        _alerts = now;
        if (was == null) return;
        var ts = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();
        var id = -ts * 1000;
        Note Make(AlertItem a, string cat, string head) => new(id--, ts / 1000.0, cat, head, Server: a.Server == "local" ? "" : a.Server,
            Srv: a.Server, Open: "alerts", Key: a.Key);
        var notes = now.Values.Where(a => !was.ContainsKey(a.Key)).Select(a => Make(a, "alert", TgHtml.Plain(a.Text)))
            .Concat(was.Values.Where(a => !now.ContainsKey(a.Key)).Select(a => Make(a, "ok", "✅ Снова в норме: " + TgHtml.Plain(a.Text))))
            .ToList();
        if (notes.Count > 0) onNotes(notes);
    }
}
