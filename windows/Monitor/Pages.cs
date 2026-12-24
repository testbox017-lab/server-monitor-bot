using System.IO;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using Monitor.Core;

namespace Monitor.Win;

public static class Pages
{
    /// <summary>Экран с выбором сверху (период, вид) и данными под ним.</summary>
    public static UIElement Choice<T>(IEnumerable<(T, string)> items, T first, Func<T, UIElement> view) where T : notnull
    {
        var body = new ContentControl { Content = view(first), Focusable = false };
        var chips = Ui.Chips(items, first, v => body.Content = view(v));
        var d = new DockPanel();
        DockPanel.SetDock(chips, Dock.Top);
        d.Children.Add(chips);
        d.Children.Add(body);
        return d;
    }

    /// <summary>Данные экрана и почему с этого ПК нельзя управлять (null — можно).</summary>
    public record Acting<T>(T Data, string? Why);

    /// <summary>Прочитать данные и сразу узнать, показывать ли кнопки действий.</summary>
    public static async Task<Acting<T>> WithAccess<T>(BotApi a, Task<T> data, CancellationToken ct)
    {
        var why = a.WhyNoActions(ct);
        return new(await data, await why);
    }

    public static UIElement Hint(string why) => Ui.Card(Ui.Text("👁 " + why, 13));

    /// <summary>Кнопка долгого запроса без подтверждения: пока он идёт — не нажать, ошибка — в note.</summary>
    public static Button Work(string text, string busy, ContentControl note, Func<Task> run)
    {
        Button? b = null;
        return b = Ui.Button(text, async () =>
        {
            b!.IsEnabled = false;
            note.Content = Ui.Small(busy);
            try
            {
                await run();
                note.Content = null;
            }
            catch (ApiError e) { note.Content = Ui.Error(e.Message); }
            finally { b.IsEnabled = true; }
        });
    }

    public static UIElement Alerts(BotApi api)
    {
        var note = new ContentControl { Focusable = false };
        Loader<Acting<AlertsResp>>? page = null;
        async void Op(string op, string? key = null, string? sec = null)
        {
            try { note.Content = Ui.Text(await api.AlertOp(op, key, sec), 13); }
            catch (ApiError e) { note.Content = Ui.Error(e.Message); }
            ((FrameworkElement)note.Content).Margin = new Thickness(0, 0, 18, 8);
            page!.Reload();
        }
        Button Do(string text, string op, string? key = null, string? sec = null) => Ui.Button(text, () => Op(op, key, sec));

        var ages = new List<Action>();   // «уже 5 мин» растёт и тогда, когда сами алерты не меняются
        page = new Loader<Acting<AlertsResp>>(api, (a, ct) => WithAccess(a, a.Alerts(ct), ct), x =>
        {
            ages.Clear();
            var (r, act) = (x.Data, x.Why == null);
            var list = r.Alerts ?? [];
            var items = new List<UIElement?>
            {
                r.MutedUntil == null ? null : Ui.Text($"🔕 Уведомления бота выключены до {Fmt.Time(r.MutedUntil)}"),
                r.MaintUntil == null ? null : Ui.Text($"🔧 Обслуживание до {Fmt.Time(r.MaintUntil)}"),
                r.QuietHours ? Ui.Text("🌙 Тихие часы: приходят только критичные алерты") : null,
                act ? Ui.Buttons([
                    .. r.MutedUntil != null ? new[] { Do("🔔 Включить уведомления", "mute", sec: "off") }
                        : [Do("🔕 Тишина 1 ч", "mute", sec: "3600"), Do("🔕 3 ч", "mute", sec: "10800"), Do("🌙 До утра", "mute", sec: "morning")],
                    r.MaintUntil != null ? Do("✅ Закончить обслуживание", "maint", sec: "off") : Do("🔧 Обслуживание 30 мин", "maint", sec: "1800"),
                    .. list.Count(a => !a.Acked) > 1 ? new[] { Do("✔ Принять все", "ackall") } : []]) : Hint(x.Why!),
            };
            if (list.Count == 0) items.Add(Ui.Title("✅ Активных алертов нет"));
            foreach (var a in list)
            {
                string Marks() => string.Join(" · ", new[]
                {
                    a.Since == null ? null : "уже " + Fmt.Ago(a.Since.Value, DateTimeOffset.Now),
                    a.Acked ? "✔ принято" : null, a.SnoozedUntil == null ? null : "💤 до " + Fmt.Time(a.SnoozedUntil),
                }.Where(m => m != null));
                var marks = Ui.Small(Marks());
                ages.Add(() => Ui.Set(marks, Marks()));
                var buttons = new List<Button>();
                if (act && !a.Acked) buttons.Add(Do("✔ Принял", "ack", a.Key));
                if (act && a.SnoozedUntil == null) buttons.Add(Do("💤 На час", "snooze", a.Key, "3600"));
                items.Add(Ui.Card(Ui.Column(6, Ui.BotText(a.Text), marks, buttons.Count == 0 ? null : Ui.Buttons([.. buttons])),
                    "SystemFillColorCriticalBackgroundBrush"));
            }
            if (act) items.Add(Ui.Small("«Принял» — не напоминать, пока проблема не исчезнет. Тишина и обслуживание действуют на весь бот: и в Telegram, и на телефоне."));
            return Ui.Column(10, [.. items]);
        }) { Same = () => ages.ForEach(a => a()) };
        var d = new DockPanel();
        DockPanel.SetDock(note, Dock.Top);
        d.Children.Add(note);
        d.Children.Add(page);
        return d;
    }

    public static UIElement Incidents(BotApi api) => new Loader<IncidentsResp>(api, (a, ct) => a.Incidents(ct: ct), r =>
    {
        var list = r.Incidents ?? [];
        if (list.Count == 0) return Ui.Text("Журнал пуст");
        return Ui.Column(8, [.. list.OrderBy(i => i.Start).Select(i =>
        {
            var card = Ui.Card(Ui.Column(4, Ui.BotText(i.Text),
                Ui.Small($"{Fmt.Time(i.Start)} · " + (i.End == null ? "🔴 идёт" : i.End == i.Start ? "" : "✅ до " + Fmt.Time(i.End)))));
            card.Tag = (i.Key, i.Start);
            return card;
        })]);
    }, end: true);

    public static UIElement Report(BotApi api) => Choice([("d", "Сутки"), ("w", "Неделя"), ("m", "Месяц"), ("pm", "Прошлый месяц")], "d",
        p => new Loader<ReportResp>(api, (a, ct) => a.Report(p, ct),
            r => Ui.Column(12, [.. (r.Html ?? []).Select(h => Ui.Card(Ui.BotText(h)))])));

    public static UIElement Hosting(BotApi api, string what) => new Loader<Hosting>(api, (a, ct) => a.Hosting(what, ct), h =>
        Ui.Column(12, [.. (h.Links ?? []).Select(l => Ui.Button(l.Text, () => Ui.OpenUrl(l.Url), accent: true)),
            Ui.Card(Ui.BotText(h.Html)),
            what == "stock" ? Ui.Small("Список наблюдения меняется в Telegram: «📦 Тарифы».") : null]));

    public static UIElement Fleet(BotApi api)
    {
        Loader<Acting<Fleet>>? page = null;
        void Run(string server, string kind, string arg = "") { if (ActionDialog.Run(api, server, kind, arg)) page!.Reload(); }
        return page = new Loader<Acting<Fleet>>(api, (a, ct) => WithAccess(a, a.Fleet(ct), ct), x =>
        {
            var (f, act) = (x.Data, x.Why == null);
            var note = new ContentControl { Focusable = false };
            return Ui.Column(12, [Ui.Title(f.Summary),
                act ? Ui.Buttons([.. (f.Install ?? []).Select(i => Ui.Button(i.Label, () => Run(BotApi.AllServers, "apt", i.Mode), accent: true)),
                    Work("🔍 Проверить заново", "Проверяю, это до пары минут…", note, async () => { await api.RefreshUpdates(null); page!.Reload(); })]) : Hint(x.Why!),
                note,
                .. (f.Servers ?? []).Select(s => FleetCard(s, act, Run)),
                Ui.Small("Установка идёт на серверах в фоне 1–5 минут, итог по каждому придёт уведомлением и в Telegram. Сами серверы не перезагружаются.")]);
        });
    }

    private static Border FleetCard(FleetServer s, bool act, Action<string, string, string> run)
    {
        // отложенные пакеты бот уже описал отдельными строками
        var named = (s.Packages ?? []).Where(p => s.HeldLines is not { Count: > 0 } || !p.Held || p.Security);
        var pkgs = named.Select(p => $"{(p.Security ? "🛡" : p.Held ? "⏸" : "•")} {p.Name}" +
            (p.New == "" ? "" : p.Old == "" ? $" {p.New}" : $" {p.Old} → {p.New}")).ToList();
        return Ui.Card(Ui.Column(6, [Ui.Text("🖥 " + s.Title, 15, bold: true), Ui.Text(s.State),
                pkgs.Count == 0 ? null : Expander($"Пакеты: {pkgs.Count}", string.Join("\n", pkgs)),
                .. (s.HeldLines ?? []).Select(l => Ui.Text(TgHtml.Plain(l))),
                s.Held > 0 && s.HeldLines is not { Count: > 0 } ? Ui.Small($"⏸ отложено Ubuntu или apt: {s.Held}") : null,
                s.Reboot ? Ui.Text("♻️ Нужна перезагрузка") : null,
                s.Note == null ? null : Ui.Error("Не удалось обновить списки пакетов: " + s.Note),
                s.ListsAt == null ? null : Ui.Small("Списки пакетов обновлены: " + Fmt.Time(s.ListsAt)),
                act && (s.CanReboot || s.Install is { Count: > 0 }) ? Ui.Buttons([.. (s.Install ?? []).Select(i => Ui.Button(i.Label, () => run(s.Id, "apt", i.Mode))),
                    .. s.CanReboot ? new[] { Ui.Button("🔄 Перезагрузить", () => run(s.Id, "reboot", "")) } : []]) : null]),
            s.Error == null && s.Security > 0 ? "SystemFillColorCautionBackgroundBrush" : "CardBackgroundFillColorDefaultBrush");
    }

    private static Expander Expander(string title, string text) => new() { Header = Ui.Text(title), Content = Ui.Text(text, 13), Padding = new Thickness(8) };
}

/// <summary>«Серверы»: слева список, справа — выбранный сервер.</summary>
public class ServersPage : UserControl, IPage
{
    private readonly BotApi _api;
    private readonly Loader<ServersResp> _list;
    private readonly ContentControl _detail = new() { Focusable = false };
    private readonly Dictionary<string, Button> _rows = [];
    private string _view = "card";

    public string? Selected { get; private set; }

    public ServersPage(BotApi api, string? server = null, string? view = null)
    {
        (_api, _view, Selected) = (api, view ?? "card", server);
        Focusable = false;
        _list = new Loader<ServersResp>(api, (a, ct) => a.Servers(ct), List);
        var g = new Grid();
        g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(240) });
        g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
        Grid.SetColumn(_detail, 1);
        _detail.Margin = new Thickness(6, 0, 0, 0);
        g.Children.Add(_list);
        g.Children.Add(_detail);
        Content = g;
        if (server != null) Detail();
    }

    public void Reload()
    {
        _list.Reload();
        MainWindow.FindPage(_detail)?.Reload();
    }

    public void Auto()
    {
        _list.Reload();
        if (_view is "card" or "updates") MainWindow.FindPage(_detail)?.Reload();
    }

    private UIElement List(ServersResp r)
    {
        var list = r.Servers ?? [];
        if (Selected == null && list.Count > 0)
        {
            Selected = list[0].Id;
            Detail();
        }
        _rows.Clear();
        foreach (var s in list) _rows[s.Id] = Ui.CardButton(Row(s), s.Title, () => { Selected = s.Id; Detail(); });
        Mark();
        return Ui.Column(8, [.. _rows.Values]);
    }

    /// <summary>Рамка у выбранного сервера: на вкладках «Логи» и «Действия» его имени больше нигде нет.</summary>
    private void Mark()
    {
        foreach (var (id, row) in _rows)
        {
            row.BorderThickness = new Thickness(id == Selected ? 2 : 1);
            if (id == Selected) row.SetResourceReference(BorderBrushProperty, "AccentFillColorDefaultBrush");
            else row.ClearValue(BorderBrushProperty);
        }
    }

    private static StackPanel Row(ServerItem s)
    {
        string Pct(string name, double? v) => v == null ? "" : $"{name} {v:0}%";
        var nums = string.Join(" · ", new[] { Pct("CPU", s.Cpu), Pct("RAM", s.Ram), Pct("диск", s.Disk) }.Where(x => x != ""));
        return Ui.Column(3, Ui.Text($"{(s.NoLink ? "📡" : s.Alerts > 0 ? "🔴" : "🟢")} {s.Title}", 15, bold: true),
            nums == "" ? null : Ui.Text(nums, 13),
            s.NoLink ? Ui.Text("⚠️ нет связи" + (s.Error == null ? "" : ": " + s.Error), 13) : s.Alerts > 0 ? Ui.Text($"алертов: {s.Alerts}", 13) : null,
            s.Traffic is not { } t ? null : Ui.Small($"сутки ↓ {Fmt.Bytes(t.DayRx)} ↑ {Fmt.Bytes(t.DayTx)}\nмесяц ↓ {Fmt.Bytes(t.MonthRx)} ↑ {Fmt.Bytes(t.MonthTx)}"));
    }

    private void Detail()
    {
        var id = Selected!;
        Mark();
        _detail.Content = Pages.Choice([("card", "🖥 Карточка"), ("procs", "🔝 Процессы"), ("logs", "📜 Логи"), ("updates", "📦 Обновления"),
            ("banned", "🚫 IP"), ("speed", "🚀 Скорость"), ("actions", "🧰 Действия")], _view, v => View(id, _view = v));
    }

    private UIElement View(string id, string view) => view switch
    {
        "procs" => Pages.Choice([("cpu", "По CPU"), ("mem", "По памяти")], "cpu",
            by => Processes(id, by)),
        "logs" => new LogsView(_api, id),
        "updates" => Updates(id),
        "banned" => Banned(id),
        "speed" => Speed(id),
        "actions" => Actions(id),
        _ => new CardView(_api, id),
    };

    /// <summary>«🔝 Процессы»: таблица с кнопкой у тех, которые можно остановить.</summary>
    private UIElement Processes(string id, string by)
    {
        Loader<Pages.Acting<Procs>>? page = null;
        return page = new Loader<Pages.Acting<Procs>>(_api, (a, ct) => Pages.WithAccess(a, a.Procs(id, by, ct), ct), x =>
        {
            var (items, act) = (x.Data.Items ?? [], x.Why == null);
            if (items.Count == 0)
                return Ui.Column(10, Ui.Card(Ui.BotText(x.Data.Html, wide: true)), act && x.Data.Items == null
                    ? Ui.Small("Чтобы останавливать процессы отсюда, обновите бота: в Telegram «Настройки → ⬆️ Обновление бота».") : null);
            var g = new Grid();
            g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            for (var i = 0; i < 4; i++) g.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            void Cell(FrameworkElement e, int col)
            {
                e.VerticalAlignment = VerticalAlignment.Center;
                if (col > 0) e.HorizontalAlignment = HorizontalAlignment.Right;
                e.Margin = new Thickness(col == 0 ? 0 : 20, 3, 0, 3);
                Grid.SetRow(e, g.RowDefinitions.Count - 1);
                Grid.SetColumn(e, col);
                g.Children.Add(e);
            }
            g.RowDefinitions.Add(new RowDefinition());
            foreach (var (name, col) in new[] { ("Процесс", 0), ("CPU", 1), ("RAM", 2), ("PID", 3) }) Cell(Ui.Small(name), col);
            foreach (var p in items)
            {
                g.RowDefinitions.Add(new RowDefinition { MinHeight = 38 });
                Cell(Ui.Text(p.Name, wrap: false), 0);
                Cell(Ui.Text($"{p.Cpu:0.0}%", bold: by == "cpu"), 1);
                Cell(Ui.Text($"{p.Mem:0.0}%", bold: by == "mem"), 2);
                Cell(Ui.Text(p.Pid.ToString()), 3);
                if (!act || p.Kill == null) continue;
                var stop = Ui.Button("Остановить", () => { if (ActionDialog.Run(_api, id, "kill", p.Kill)) page!.Reload(); });
                System.Windows.Automation.AutomationProperties.SetName(stop, $"Остановить: {p.Name}, PID {p.Pid}");
                Cell(stop, 4);
            }
            return Ui.Column(10, Ui.Card(g), act ? Ui.Small("Без кнопки — системные процессы: их бот не останавливает.") : Pages.Hint(x.Why!));
        });
    }

    private UIElement Updates(string id)
    {
        Loader<Pages.Acting<UpdatesResp>>? page = null;
        return page = new Loader<Pages.Acting<UpdatesResp>>(_api, (a, ct) => Pages.WithAccess(a, a.Updates(id, ct), ct), x =>
        {
            var note = new ContentControl { Focusable = false };
            return Ui.Column(10, x.Why != null ? Pages.Hint(x.Why) : Ui.Buttons([
                    .. (x.Data.Install ?? []).Select(i => Ui.Button(i.Label, () => { if (ActionDialog.Run(_api, id, "apt", i.Mode)) page!.Reload(); }, accent: true)),
                    Pages.Work("🔍 Проверить заново", "Выполняю apt update, это до пары минут…", note, async () => { await _api.RefreshUpdates(id); page!.Reload(); })]),
                note, Ui.Card(Ui.BotText(x.Data.Html)));
        });
    }

    private UIElement Banned(string id)
    {
        Loader<Pages.Acting<Banned>>? page = null;
        void Run(string kind, string ip) { if (ActionDialog.Run(_api, id, kind, ip)) page!.Reload(); }
        return page = new Loader<Pages.Acting<Banned>>(_api, (a, ct) => Pages.WithAccess(a, a.Banned(id, ct), ct), x =>
        {
            var (b, act) = (x.Data, x.Why == null);
            var ips = b.Ips ?? [];
            var ip = new TextBox { Width = 260, ToolTip = "IPv4 или IPv6" };
            System.Windows.Automation.AutomationProperties.SetName(ip, "IP-адрес");
            var ban = Ui.Button("🚫 Заблокировать", () => { if (ip.Text.Trim() != "") Run("ban", ip.Text.Trim()); });
            return Ui.Column(8, Ui.Title((b.Source == "fail2ban" ? "🚫 Заблокировано fail2ban сейчас: " : "🚫 Заблокировано ботом (ufw): ") + ips.Count),
                b.Error == null ? null : Ui.Error(b.Error),
                act ? Ui.Column(4, Ui.Small("Заблокировать адрес"), Ui.Row(8, ip, ban)) : Pages.Hint(x.Why!),
                ips.Count == 0 ? b.Error == null ? Ui.Text("Список пуст.") : null
                    : !act ? Ui.Card(Ui.BotText("<code>" + string.Join("\n", ips.Select(System.Net.WebUtility.HtmlEncode)) + "</code>"))
                    : Ui.Card(Ui.Column(6, [.. ips.Select(i => Line(i, Ui.Button("Снять", () => Run("unban", i))))])),
                b.Source == "fail2ban" ? Ui.Small("Баны fail2ban снимаются сами через время, заданное на сервере.") : null);
        });
    }

    /// <summary>«🚀 Скорость»: выбор цели, затем около 30 с замера на сервере.</summary>
    private UIElement Speed(string id) => new Loader<Pages.Acting<SpeedTargets>>(_api, (a, ct) => Pages.WithAccess(a, a.SpeedTargets(id, ct), ct), x =>
    {
        if (x.Why != null) return Pages.Hint(x.Why);
        var result = new ContentControl { Focusable = false };
        var buttons = new List<Button>();
        async void Run(SpeedTarget t)
        {
            buttons.ForEach(b => b.IsEnabled = false);
            result.Content = Ui.Column(8, Ui.Text($"Меряю до {t.Name}…"), new System.Windows.Controls.ProgressBar { IsIndeterminate = true, Height = 4 });
            try { result.Content = Ui.Card(Ui.BotText((await _api.Speed(id, t.Index)).Html)); }
            catch (ApiError e) { result.Content = Ui.Error(e.Message); }
            finally { buttons.ForEach(b => b.IsEnabled = true); }
        }
        buttons.AddRange((x.Data.Targets ?? []).Select(t => Ui.Button("🎯 " + t.Name, () => Run(t))));
        return Ui.Column(10, Ui.Text("Пинг, загрузка и отдача с сервера до выбранной цели."), Ui.Small("Около 30 секунд, тратит до 140 МБ трафика сервера."),
            Ui.Buttons([.. buttons]), result);
    });

    /// <summary>«🧰 Действия»: каждое — вопрос от бота, подтверждение, итог (он же придёт в Telegram).</summary>
    private UIElement Actions(string id)
    {
        void Run(string kind, string arg = "") => ActionDialog.Run(_api, id, kind, arg);
        return new Loader<ActionsInfo>(_api, (a, ct) => a.Actions(id, ct), x =>
        {
            if (x.Why != null) return Pages.Hint(x.Why);
            var (ctrs, svcs) = (x.Containers ?? [], x.Services ?? []);
            return Ui.Column(12,
                ctrs.Count == 0 ? null : Ui.Card(Ui.Column(8, [Ui.Text("🐳 Контейнеры", 15, bold: true), .. ctrs.Select(c =>
                    Line(c, Ui.Button("Обновить образ", () => Run("img", c)), Ui.Button("Перезапустить", () => Run("ctr", c))))])),
                svcs.Count == 0 ? null : Ui.Card(Ui.Column(8, [Ui.Text("⚙️ Службы", 15, bold: true), .. svcs.Select(s =>
                    Line(s, Ui.Button("Перезапустить", () => Run("svc", s))))])),
                Ui.Card(Ui.Column(8, Ui.Text("🖥 Сервер", 15, bold: true),
                    Ui.Buttons(Ui.Button("🧹 Очистить от мусора", () => Run("clean")), Ui.Button("🔄 Перезагрузить сервер", () => Run("reboot"))))),
                Ui.Small("Перед каждым действием приложение спросит подтверждение. Итог придёт и в Telegram."));
        });
    }

    /// <summary>Имя слева, кнопки справа.</summary>
    private static DockPanel Line(string name, params Button[] buttons)
    {
        var d = new DockPanel();
        var right = Ui.Row(8, buttons);
        for (var i = 0; i < buttons.Length; i++) System.Windows.Automation.AutomationProperties.SetName(buttons[i], $"{((TextBlock)buttons[i].Content).Text}: {name}");
        DockPanel.SetDock(right, Dock.Right);
        d.Children.Add(right);
        var t = Ui.Text(name, wrap: false);
        t.VerticalAlignment = VerticalAlignment.Center;
        d.Children.Add(t);
        return d;
    }
}

/// <summary>Карточка сервера и график над ней.</summary>
public class CardView : UserControl, IPage
{
    private readonly Loader<Card> _card;
    private readonly ChartView _chart;

    public CardView(BotApi api, string id)
    {
        Focusable = false;
        _chart = new ChartView(api, id);
        _card = new Loader<Card>(api, (a, ct) => a.Card(id, ct), c =>
        {
            (_chart.Parent as Panel)?.Children.Remove(_chart);   // график — тот же, меняется только текст
            return Ui.Column(12, _chart, Ui.Card(Ui.BotText(c.Html)));
        });
        Content = _card;
    }

    public void Reload()
    {
        _card.Reload();
        _chart.Reload();
    }
}

public class ChartView : UserControl
{
    private readonly BotApi _api;
    private readonly string _id;
    private readonly ContentControl _body = new() { Focusable = false, MinHeight = 120 };
    private string _period = "24h";
    private CancellationTokenSource? _cts;

    public ChartView(BotApi api, string id)
    {
        (_api, _id) = (api, id);
        Focusable = false;
        Content = Ui.Column(4, Ui.Chips([("1h", "1 час"), ("24h", "24 часа"), ("7d", "7 дней")], _period,
            p => { _period = p; _body.Content = null; Reload(); }), _body);
        Loaded += (_, _) => { if (_cts == null) Reload(); };
    }

    public async void Reload()
    {
        _cts?.Cancel();
        var ct = (_cts = new CancellationTokenSource()).Token;
        if (_body.Content == null)
        {
            try { Show(await _api.Saved().Chart(_id, _period, ct)); }
            catch (Exception e) when (e is NotSaved or ApiError) { _body.Content = Ui.Small("Загружаю график…"); }
        }
        try
        {
            var png = await _api.Chart(_id, _period, ct);
            if (!ct.IsCancellationRequested) Show(png);
        }
        catch (ApiError e) { if (!ct.IsCancellationRequested && _body.Content is not Border) _body.Content = Ui.Small(e.Message); }
        catch (OperationCanceledException) { }
    }

    private void Show(byte[] png)
    {
        var img = new BitmapImage();
        img.BeginInit();
        img.CacheOption = BitmapCacheOption.OnLoad;
        img.StreamSource = new MemoryStream(png);
        img.EndInit();
        img.Freeze();
        var pic = new Image { Source = img, Stretch = Stretch.Uniform, StretchDirection = StretchDirection.DownOnly, HorizontalAlignment = HorizontalAlignment.Left };
        RenderOptions.SetBitmapScalingMode(pic, BitmapScalingMode.HighQuality);
        _body.Content = new Border { Child = pic, CornerRadius = new CornerRadius(8) };
    }
}

/// <summary>Логи: список контейнеров и служб, затем строки выбранного. Ctrl+F — поиск, Enter — дальше.</summary>
public class LogsView : UserControl, IPage
{
    private readonly BotApi _api;
    private readonly string _id;
    private readonly System.Windows.Threading.DispatcherTimer _timer = new() { Interval = TimeSpan.FromSeconds(5) };
    private readonly TextBlock _live = Ui.Small("");
    private TextBox? _text;

    public LogsView(BotApi api, string id)
    {
        (_api, _id) = (api, id);
        Focusable = false;
        _timer.Tick += (_, _) => Follow();
        Unloaded += (_, _) => _timer.Stop();
        Targets();
    }

    /// <summary>Автообновление. Пока читают строки выше или выделили текст — не трогать.</summary>
    private void Follow()
    {
        if (_text == null || Window.GetWindow(this) is not { IsVisible: true, WindowState: not WindowState.Minimized }) return;
        var reading = _text.SelectionLength > 0 || _text.VerticalOffset + _text.ViewportHeight < _text.ExtentHeight - 20;
        _live.Text = reading ? "⏸ пауза: прокрутите вниз и снимите выделение" : "";
        if (!reading && MainWindow.FindPage(Content as DependencyObject) is Loader<Logs> { Busy: false } l) l.Reload();
    }

    public void Reload() => MainWindow.FindPage(Content as DependencyObject)?.Reload();

    /// <summary>Esc: из лога — к списку. false — возвращаться некуда.</summary>
    public bool Back()
    {
        if (Content is IPage) return false;
        Targets();
        return true;
    }

    private void Targets()
    {
        _timer.Stop();
        Content = List();
    }

    private Loader<Logs> List() => new(_api, (a, ct) => a.LogTargets(_id, ct), r => (r.Targets ?? []).Count == 0
        ? Ui.Text("Логов для просмотра нет: бот не следит ни за одним контейнером или службой.")
        : Ui.Column(8, [.. r.Targets!.Select(t => Ui.Button((t.Kind == "svc" ? "⚙️ " : "🐳 ") + t.Name, () => Open(t.Name)))]));

    public void Open(string name)
    {
        var find = new TextBox { Width = 220, VerticalAlignment = VerticalAlignment.Top, ToolTip = "Ctrl+F, Enter — следующее" };
        System.Windows.Automation.AutomationProperties.SetName(find, "Поиск в логе");
        var note = Ui.Small("");
        note.VerticalAlignment = VerticalAlignment.Center;
        _text = null;
        find.KeyDown += (_, e) =>
        {
            if (e.Key != Key.Enter || _text is not { } text || find.Text == "") return;
            var from = text.SelectionLength > 0 ? text.SelectionStart + 1 : 0;
            var i = text.Text.IndexOf(find.Text, Math.Min(from, text.Text.Length), StringComparison.CurrentCultureIgnoreCase);
            if (i < 0) i = text.Text.IndexOf(find.Text, StringComparison.CurrentCultureIgnoreCase);   // по кругу
            note.Text = i < 0 ? "не найдено" : "";
            if (i < 0) return;
            text.Select(i, find.Text.Length);
            text.ScrollToLine(text.GetLineIndexFromCharacterIndex(i));
        };
        var view = Pages.Choice([(50, "50 строк"), (100, "100"), (300, "300")], 50, tail => new Loader<Logs>(_api, (a, ct) => a.Logs(_id, name, tail, keep: !_timer.IsEnabled, ct: ct), r =>
        {
            _text = new TextBox
            {
                Text = r.Text == "" ? "(пусто)" : r.Text, IsReadOnly = true, FontFamily = Ui.Mono, FontSize = 12.5, TextWrapping = TextWrapping.NoWrap,
                AcceptsReturn = true, IsInactiveSelectionHighlightEnabled = true, VerticalContentAlignment = VerticalAlignment.Top,
                HorizontalScrollBarVisibility = ScrollBarVisibility.Auto, VerticalScrollBarVisibility = ScrollBarVisibility.Auto,
            };
            var t = _text;
            t.Loaded += (_, _) => t.ScrollToEnd();   // свежие строки — внизу
            return t;
        }, fill: true));
        var head = Ui.Row(12, Ui.Button("← Все логи", Targets), Ui.Text("📜 " + name, 15, bold: true), Ui.Text("🔎"), find, note);
        _timer.Stop();
        _live.Text = "";
        var live = Ui.Check("Обновлять каждые 5 с", false, on =>
        {
            _live.Text = "";
            _timer.IsEnabled = on;
            if (on) Follow();
        });
        (_live.Parent as Panel)?.Children.Remove(_live);
        var follow = Ui.Row(12, live, _live);
        _live.VerticalAlignment = VerticalAlignment.Center;
        follow.Margin = new Thickness(0, 0, 0, 8);
        foreach (var i in new[] { 1, 2 }) ((FrameworkElement)head.Children[i]).VerticalAlignment = VerticalAlignment.Center;
        head.Margin = new Thickness(0, 0, 0, 10);
        var d = new DockPanel();
        DockPanel.SetDock(head, Dock.Top);
        DockPanel.SetDock(follow, Dock.Top);
        d.Children.Add(head);
        d.Children.Add(follow);
        d.Children.Add(view);
        d.CommandBindings.Add(new CommandBinding(ApplicationCommands.Find, (_, _) => { find.Focus(); find.SelectAll(); }));
        Content = d;
        Dispatcher.BeginInvoke(() => find.Focus());
    }
}

/// <summary>«Уведомления»: всё, что пришло на этот ПК, с фильтром по видам. Новые — внизу, как в чате.</summary>
public class NotesPage : UserControl, IPage
{
    private readonly NoteStore _store;
    private readonly Action<Note> _open;
    private readonly ScrollViewer _scroll = Ui.EndScroll();
    private readonly ContentControl _chips = new() { Focusable = false };   // над списком: он открывается с конца
    private string _cat = "";
    private (long, double, int, DateTime)? _shown;

    public NotesPage(NoteStore store, Action<Note> open)
    {
        (_store, _open) = (store, open);
        Focusable = false;
        var d = new DockPanel();
        DockPanel.SetDock(_chips, Dock.Top);
        d.Children.Add(_chips);
        d.Children.Add(_scroll);
        Content = d;
        Reload();
    }

    /// <summary>Раз в минуту: перерисовать, только если пришло новое, и с того же места.</summary>
    public void Auto()
    {
        if (_shown != State(_store.All)) Reload();
    }

    private static (long, double, int, DateTime) State(List<Note> all) =>
        (all.Count == 0 ? 0 : all[0].Id, all.Count == 0 ? 0 : all[0].Ts, all.Count, DateTime.Today);

    public void Reload()
    {
        var all = _store.All;
        _shown = State(all);
        var cats = Cat.All.Select(c => (c.Id, $"{c.Icon} {c.Label} {all.Count(n => n.Cat == c.Id)}")).Where(c => all.Any(n => n.Cat == c.Id));
        var shown = all.Where(n => _cat == "" || n.Cat == _cat).OrderBy(n => n.Ts).ThenBy(n => n.Id).ToList();
        var items = new List<UIElement?>();
        _chips.Content = all.Count == 0 ? null : Ui.Chips([("", $"Все {all.Count}"), .. cats], _cat, c => { _cat = c; Reload(); _scroll.ScrollToEnd(); });
        if (all.Count > 0) items.Add(Ui.Button("🗑 Очистить историю", () =>
        {
            if (MessageBox.Show("Удалить с этого ПК всю историю уведомлений? В Telegram и на телефоне она останется.", AppInfo.Title,
                MessageBoxButton.OKCancel, MessageBoxImage.Question) != MessageBoxResult.OK) return;
            _cat = "";
            _store.Clear();
            Reload();
        }));
        if (shown.Count == 0) items.Add(Ui.Text(all.Count == 0 ? "Пока ничего не пришло. Здесь будут сообщения бота, по видам." : "Таких уведомлений нет."));
        foreach (var day in shown.GroupBy(n => Fmt.At(n.Ts).Date))
        {
            items.Add(Ui.Text(day.Key.ToString("d MMMM, dddd", new System.Globalization.CultureInfo("ru")), bold: true));
            items.AddRange(day.Select(n =>
            {
                var card = Ui.CardButton(NoteText(n, 3), n.Head, () => _open(n));
                card.Tag = (n.Id, n.Ts);
                return card;
            }));
        }
        var body = Ui.Column(8, [.. items]);
        body.Margin = new Thickness(0, 0, 18, 20);
        Ui.Redraw(_scroll, () => _scroll.Content = body);
    }

    public static StackPanel NoteText(Note n, int lines)
    {
        var text = n.Text == "" ? null : Ui.Text(n.Text, 13);
        if (text != null)
        {
            text.MaxHeight = lines * 18;
            text.TextTrimming = TextTrimming.CharacterEllipsis;
        }
        return Ui.Column(2, Ui.Small(string.Join(" · ", new[] { n.Category.Icon + " " + n.Category.Label, Fmt.Time(n.Ts), n.Server }.Where(x => x != ""))),
            Ui.Text(n.Head, bold: true), text);
    }
}
