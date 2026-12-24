using System.IO;
using System.Net.NetworkInformation;
using System.Windows;
using Microsoft.Win32;
using Monitor.Core;

namespace Monitor.Win;

/// <summary>Приложение целиком: подключение, опрос бота, трей, окно. Живёт, пока не выбран «Выход».</summary>
public class Shell
{
    private readonly App _app;
    private readonly string _dir;
    private readonly string _offlineDir;
    private Tray? _tray;
    private CancellationTokenSource? _feedStop;
    private DateTime _alertsAt;
    private int _alerts;

    public Settings Settings { get; }
    public NoteStore Notes { get; }
    public Updates Updates { get; } = new();
    public BotApi? Api { get; private set; }
    public Feed? Feed { get; private set; }
    public MainWindow? Window { get; private set; }
    public bool Quitting { get; private set; }

    /// <summary>Почему показан экран подключения (токен отозван), или null.</summary>
    public string? SetupNotice { get; private set; }

    public Shell(App app, string dir)
    {
        (_app, _dir, _offlineDir) = (app, dir, Path.Combine(dir, "offline"));
        Settings = Settings.Load(dir);
        Notes = new NoteStore(Path.Combine(dir, "notes.json"));
    }

    public void Start(bool showWindow)
    {
        try { WinSetup.Register(); }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or System.Security.SecurityException) { Log.Write("Реестр: " + e.Message); }
        ActionDialog.Guard = w => Hello.Check(w, Settings);
        _tray = new Tray(this);
        Connect();
        if (Api == null && Settings.Url != null)
            SetupNotice = "Сохранённый токен не читается (другой пользователь Windows или перенос на другой ПК). Подключите ПК заново.";
        if (showWindow) ShowWindow();
        SystemEvents.PowerModeChanged += (_, e) => { if (e.Mode == PowerModes.Resume) Feed?.Wake(); };
        NetworkChange.NetworkAvailabilityChanged += (_, e) => { if (e.IsAvailable) Feed?.Wake(); };
        _ = DailyUpdateCheck();
    }

    // ---------- подключение ----------

    public void Connect()
    {
        _feedStop?.Cancel();
        (Api, Feed) = (null, null);
        if (Settings.Connection() is not { } c) return;
        Api = new BotApi(c, new Offline(_offlineDir, c.Token), onDenied: () => UiThread(() => Denied(c)));
        var stop = _feedStop = new CancellationTokenSource();
        Feed = new Feed(Api, () => Settings.LastEvent, v =>
        {
            if (stop.IsCancellationRequested) return;   // ответ прежнему подключению: номер уже не наш
            Settings.LastEvent = v;
            Settings.Save();
        }, notes =>
        {
            if (stop.IsCancellationRequested) return;
            var fresh = Notes.Add(notes);
            UiThread(() => Arrived(fresh));
        });
        var feed = Feed;
        feed.Changed += () => UiThread(() => { if (Feed == feed) FeedChanged(); });
        _ = Task.Run(async () =>
        {
            while (!stop.IsCancellationRequested)
            {
                try { await feed.Run(stop.Token); return; }
                catch (OperationCanceledException) { return; }
                catch (Exception e) { Log.Write("Опрос бота: " + e); }   // неожиданная ошибка не должна оставить без уведомлений
                await Task.Delay(Feed.Every);
            }
        });
    }

    /// <summary>Подключили ссылкой из бота.</summary>
    public void Use(Connection c)
    {
        Offline.Wipe(_offlineDir);
        Settings.SetConnection(c);
        SetupNotice = null;
        _alertsAt = default;
        Connect();
        Window?.Go("servers");
        FeedChanged();
    }

    private void Denied(Connection c)
    {
        if (Api == null || Settings.Connection() != c) return;
        // История и настройки остаются: нужна только новая ссылка
        SetupNotice = "Бот не принимает токен этого ПК: доступ отозван или устройство с этим именем подключили заново. " +
                      "Подключите ПК новой ссылкой — история и настройки сохранятся.";
        Forget();
        Balloon("Нет доступа к боту", "Токен отозван: откройте «Монитор» и подключите ПК заново.");
    }

    /// <summary>Отключить ПК: бот отзывает токен, на диске не остаётся ни токена, ни данных. false — бот не ответил.</summary>
    public async Task<bool> Logout()
    {
        var revoked = false;
        _feedStop?.Cancel();
        Api = null;   // запрос, который получит отказ уже после отзыва токена, — не «доступ отозван» (см. Denied)
        if (Settings.Connection() is { } c)
        {
            try { await new BotApi(c).Logout(); revoked = true; }
            catch (ApiError e) { revoked = e.Denied; }   // уже отозван — закрывать нечего
        }
        SetupNotice = null;
        Forget();
        Notes.Clear();
        try { Toaster.Clear(); } catch (Exception e) { Log.Write("Уведомления не убраны: " + e.Message); }
        return revoked;
    }

    private void Forget()
    {
        _feedStop?.Cancel();
        (Api, Feed, _alerts) = (null, null, 0);
        Settings.SetConnection(null);
        Offline.Wipe(_offlineDir);
        Window?.Go("servers");
        FeedChanged();
    }

    // ---------- новое от бота ----------

    private void Arrived(List<Note> notes)
    {
        if (notes.Count == 0) return;
        try { Toaster.Show(ToastPlan.For(notes, Settings.CatsOff, Settings.Paused), Settings.Look); }
        catch (Exception e)
        {
            Log.Write("Уведомление Windows не показано: " + e.Message);
            var n = notes[^1];
            if (!Settings.Paused && !Settings.CatsOff.Contains(n.Cat)) Balloon(n.Head, n.Text);
        }
        _alertsAt = default;
        if (Window is { IsVisible: true }) Window.Auto();
    }

    private async void FeedChanged()
    {
        Window?.ShowState();
        _tray?.Update(_alerts, Feed?.State);
        if (Feed?.State is not (FeedState.Ok or FeedState.OldBot) || Api is not { } api || DateTime.UtcNow - _alertsAt < TimeSpan.FromMinutes(5)) return;
        _alertsAt = DateTime.UtcNow;
        try
        {
            var n = (await api.Alerts()).Alerts?.Count ?? 0;
            if (Api != api) return;
            _alerts = n;
            var can = await CanAct(api);
            if (Api != api) return;
            if (can is { } c && c != Settings.CanAct)
            {
                Settings.CanAct = c;
                Settings.Save();
            }
            _tray?.Update(_alerts, Feed?.State);
        }
        catch (ApiError) { _alertsAt = default; }
    }

    /// <summary>Можно ли с этого ПК принимать алерты; null — бот не ответил.</summary>
    private static async Task<bool?> CanAct(BotApi api)
    {
        try { return (await api.Actions("local")).Why == null; }
        catch (ApiError e) { return e.Code == 404 ? false : null; }
    }

    public string StateText => Feed == null ? "Не подключено" : Feed.State switch
    {
        FeedState.Starting => "Подключаюсь…",
        FeedState.Ok => "🟢 На связи",
        FeedState.OldBot => "🟡 Обновите бота: уведомления приходят только об алертах",
        FeedState.Denied => "🔴 Нет доступа",
        _ => "🔴 Нет связи" + (Feed.OkAt is { } t ? " с " + Fmt.Time(t) : ""),
    } + (Settings.Paused ? $"\n🔕 Пауза до {Fmt.Time(Settings.PauseUntil!.Value)}" : "");

    public void CheckNow()
    {
        _alertsAt = default;
        Feed?.Wake();
    }

    public void Pause(DateTimeOffset? until)
    {
        Settings.PauseUntil = until;
        Settings.Save();
        FeedChanged();
    }

    private void Balloon(string title, string text) => _tray?.Balloon(title, text);

    // ---------- окно ----------

    public void ShowWindow()
    {
        if (Window == null)
        {
            Window = new MainWindow(this);
            OfferUpdate();   // нашли, пока окна ещё не было (запуск вместе с Windows)
        }
        Window.Show();
        if (Window.WindowState == WindowState.Minimized) SystemCommands.RestoreWindow(Window);   // развёрнутое — снова развёрнутым
        Window.Activate();
    }

    public void HiddenToTray()
    {
        if (Settings.TrayHintShown) return;
        Settings.TrayHintShown = true;
        Settings.Save();
        Balloon("«Монитор» работает в трее", "Уведомления будут приходить дальше. Выйти совсем: правой кнопкой по значку → «Выход».");
    }

    /// <summary>Нажатие на уведомление: ссылка monitorpc://… из командной строки. Чужие ссылки не понимаем.</summary>
    public void Open(string[] args)
    {
        if (args.Select(a => ToastXml.ParseAct(a, Settings.ActSecret)).FirstOrDefault(x => x != null) is { } act)
        {
            Act(act.Op, act.Id);
            return;
        }
        if (args.Select(ToastXml.ParseOpen).FirstOrDefault(x => x != null) is not { } link) return;
        ShowWindow();
        if (Api == null) return;
        if (link.Id is { } id && Notes.Find(id) is { } note) OpenNote(note);
        else Window!.Go("notes");
    }

    /// <summary>«Принял» или «На час» в уведомлении. Итог — на его месте и без звука.</summary>
    private async void Act(string op, long id)
    {
        if (Api is not { } api || Notes.Find(id) is not { } n) { ShowWindow(); return; }   // историю очистили или ПК отключили
        Note result;
        try
        {
            // повтор безопасен: принять или отложить дважды — то же самое
            var note = await BotApi.RetryNet(() => api.AlertOp(op, n.Key, op == "snooze" ? "3600" : null));
            result = n with { Text = "✔ " + note, Open = "", Links = null };   // Open пуст — без кнопок
        }
        catch (ApiError e)
        {
            // связи не было — кнопки остаются, иначе повторять незачем
            result = n with { Text = "⚠️ Не получилось: " + e.Message, Open = e.Code <= 0 ? n.Open : "" };
        }
        if (Api != api) return;
        try { Toaster.Show(ToastXml.Build(result with { Silent = true }, Settings.Look(n)), n.Tag); }
        catch (Exception e)
        {
            Log.Write("Итог кнопки не показан: " + e.Message);
            Balloon(n.Head, result.Text);
        }
        if (Window is { IsVisible: true }) Window.Auto();
    }

    /// <summary>Перейти туда, куда ведёт сообщение бота.</summary>
    public void OpenNote(Note n)
    {
        ShowWindow();
        if (n.Open is "card" or "logs" or "updates" or "banned" && n.Srv != "") Window!.Go("servers", n.Srv, n.Open);
        else if (n.Open is "alerts" or "report" or "billing" or "stock" or "news") Window!.Go(n.Open);
        else if (Window!.Page is NotesPage) Window.Auto();   // уже там — место в списке не терять
        else Window.Go("notes");
        Window!.ShowNote(n);
    }

    private async Task DailyUpdateCheck()
    {
        while (!Quitting)
        {
            var next = TimeSpan.FromHours(24);
            try { if (Updates.Progress == null && await Updates.Check()) OfferUpdate(); }
            catch (Exception e)
            {
                Log.Write("Проверка обновлений: " + e.Message);
                next = TimeSpan.FromMinutes(30);   // сразу после входа в Windows сети ещё может не быть
            }
            await Task.Delay(next);
        }
    }

    private void OfferUpdate()
    {
        if (Updates.Found is { } f) Window?.ShowUpdate(f.TargetFullRelease.Version.ToString());
    }

    public void Quit()
    {
        if (Quitting) return;
        Quitting = true;
        _feedStop?.Cancel();
        Window?.Close();
        _tray?.Dispose();   // иначе значок остаётся в трее, пока по нему не проведут мышью
        _app.Shutdown();
    }

    private void UiThread(Action a) => _app.Dispatcher.BeginInvoke(a);
}
