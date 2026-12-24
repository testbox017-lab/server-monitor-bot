using System.IO;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using Monitor.Core;
using Monitor.Tests;
using Monitor.Win;

// Monitor.Shots ПАПКА: открыть каждый экран с выдуманными данными, сохранить снимок. Любая ошибка экрана — код 1.
internal static class Shots
{
    private const string Card = "<b>🖥 server-1</b>\n⏱ Работает 12 дн 4 ч\n\n🟢 CPU: <b>14%</b> · нагрузка 0.42\n🟢 RAM: <b>47%</b> (3.6 из 7.6 ГБ)\n🔴 Диск /: <b>91%</b> (68 из 75 ГБ)\n\n<b>Службы</b>\n✅ docker\n✅ cron\n❌ nginx\n\n<b>Контейнеры</b>\n✅ shop-bot-1: running, healthy · CPU 0.3%, RAM 84 МБ\n✅ shop-db-1: running, healthy · CPU 0.1%, RAM 61 МБ\n⚠️ Портов из интернета: 1 (<code>22/tcp</code>)";

    private static readonly double Now = DateTimeOffset.UtcNow.ToUnixTimeSeconds();
    private static readonly List<string> Failed = [];
    private static volatile bool _allowed = true, _cancelled, _long;
    private static int _polls;

    [STAThread]
    private static int Main(string[] args)
    {
        Velopack.VelopackApp.Build().Run();   // как в самом приложении: без него нет UpdateManager
        var dir = Directory.CreateDirectory(args[0]).FullName;
        var data = Directory.CreateTempSubdirectory("monitor-shots").FullName;
        using var bot = new FakeBot { Answer = Answer, Png = Chart() };
        var app = new App();
        app.InitializeComponent();
        // цикла app.Run здесь нет, а экраны после await должны возвращаться в поток окна
        SynchronizationContext.SetSynchronizationContext(new DispatcherSynchronizationContext(app.Dispatcher));
        app.DispatcherUnhandledException += (_, e) => { Failed.Add(e.Exception.ToString()); e.Handled = true; };

        var shell = new Shell(app, data);
        shell.Start(showWindow: true);
        var w = shell.Window!;
        Shot(w, dir, "00-setup");
        w.Go("settings");   // без подключения: обновление и автозапуск должны быть доступны
        Shot(w, dir, "00-settings");
        shell.Use(new Connection(bot.Url, "mb_token_token"));
        shell.Notes.Add([
            new(1, Now - 7200, "alert", "🔴 Диск / занят на 91%", "Осталось 7 ГБ из 75.", "server-1", "local", "alerts", "disk:/"),
            new(2, Now - 3600, "ok", "✅ Контейнер shop-bot-1 снова работает", "", "server-2", "s2", "alerts", "ctr:x"),
            new(3, Now - 90000, "news", "🟢 CX33: можно заказать", "Локация fsn1", Open: "stock", Links: [new("🛒 Заказать", "https://example.com/")])]);
        foreach (var dark in new[] { false, true })
        {
            app.ThemeMode = dark ? ThemeMode.Dark : ThemeMode.Light;
            var suffix = dark ? "-dark" : "";
            foreach (var (id, _) in MainWindow.Sections)
            {
                w.Go(id);
                Shot(w, dir, id + suffix);
            }
            if (dark) break;
            foreach (var view in new[] { "procs", "logs", "updates", "banned", "speed", "actions" })
            {
                w.Go("servers", "local", view);
                Shot(w, dir, "server-" + view);
            }
            Kills(w, dir);
            w.Go("servers", "local", "logs");
            Wait(w);
            Find<LogsView>(w)!.Open("shop-bot-1");
            Shot(w, dir, "server-log");
            Follows(bot, w, dir);
            Dialogs(shell.Api!, w, dir);
            Buttons(shell, bot, w);
            shell.OpenNote(shell.Notes.Find(3)!);
            Shot(w, dir, "note");
            w.CloseBanner();
            Locks(shell, w, dir);
        }
        app.ThemeMode = ThemeMode.Light;
        _allowed = false;
        foreach (var id in new[] { "alerts", "allupd" })
        {
            w.Go(id);
            Shot(w, dir, id + "-readonly");
        }
        w.Go("servers", "local", "actions");
        Shot(w, dir, "server-actions-readonly");
        _long = true;
        KeepsPlace(shell, w, dir);
        if (shell.Feed!.State != FeedState.Ok) Failed.Add("Опрос бота: " + shell.Feed.State + " " + shell.Feed.Error);
        shell.Quit();
        foreach (var f in Failed) Console.WriteLine("FAIL " + f);
        Console.WriteLine($"Снимков: {Directory.GetFiles(dir, "*.png").Length}, ошибок: {Failed.Count}");
        return Failed.Count == 0 ? 0 : 1;
    }

    /// <summary>Пройти действие кнопками окна: вопрос → подтверждение → итог; у перезагрузки — второй вопрос и отмена.</summary>
    private static void Dialogs(BotApi api, MainWindow w, string dir)
    {
        var d = new ActionDialog(api, "local", "ctr", "shop-bot-1") { Owner = w };
        d.Show();
        Shot(d, dir, "dialog-ask");
        Click(d, "Да, выполнить");
        Shot(d, dir, "dialog-running");
        for (var i = 0; i < 3; i++) Wait(d);
        Shot(d, dir, "dialog-done");
        if (!d.Started) Failed.Add("Действие не началось");
        Click(d, "Закрыть");

        d = new ActionDialog(api, "local", "reboot") { Owner = w };
        d.Show();
        Wait(d);
        Click(d, "Да, дальше");
        Wait(d);
        if (Button(d, "Перезагрузить сейчас") is not { IsEnabled: false }) Failed.Add("Вторая кнопка перезагрузки доступна сразу");
        Wait(d);
        Shot(d, dir, "dialog-reboot");
        if (Button(d, "Перезагрузить сейчас") is not { IsEnabled: true }) Failed.Add("Вторая кнопка перезагрузки не включилась");
        Click(d, "Отмена");
        Wait(w);
        if (d.Started || !_cancelled) Failed.Add("Отмена перезагрузки не дошла до бота");
    }

    /// <summary>«Остановить» есть у обычного процесса, нет у системного, и спрашивает бота именно о нём.</summary>
    private static void Kills(MainWindow w, string dir)
    {
        w.Go("servers", "local", "procs");
        Wait(w);
        if (Button(w, "Остановить: systemd, PID 1") != null) Failed.Add("Кнопка у системного процесса");
        // окно вопроса модальное: снимок и отмена — по таймеру, пока оно открыто
        var asked = false;
        w.Dispatcher.BeginInvoke(async () =>
        {
            await Task.Delay(1500);
            if (Application.Current.Windows.OfType<ActionDialog>().FirstOrDefault() is not { } d) return;
            asked = Button(d, "Да, выполнить") != null;
            Shot(d, dir, "dialog-kill");
            d.Close();
        });
        Click(w, "Остановить: python3, PID 1203");
        if (!asked) Failed.Add("Остановка процесса: вопрос не появился");
        w.Go("servers", "s2", "procs");   // бот старой версии: только текст
        Shot(w, dir, "server-procs-oldbot");
    }

    /// <summary>Автообновление лога само спрашивает бота и держится низа.</summary>
    private static void Follows(FakeBot bot, MainWindow w, string dir)
    {
        int Asked() { lock (bot.Requests) return bot.Requests.Count(r => r.Contains("name=shop-bot-1")); }
        var box = Find<CheckBox>(Find<LogsView>(w)!)!;
        var was = Asked();
        box.IsChecked = true;
        box.RaiseEvent(new RoutedEventArgs(System.Windows.Controls.Primitives.ButtonBase.ClickEvent));
        for (var i = 0; i < 7; i++) Wait(w);
        if (Asked() < was + 2) Failed.Add("Лог не обновляется сам: запросов " + (Asked() - was));
        Shot(w, dir, "server-log-live");
    }

    /// <summary>Кнопка в уведомлении: подписанная доходит до бота, поддельная — нет.</summary>
    private static void Buttons(Shell shell, FakeBot bot, MainWindow w)
    {
        int Asked() { lock (bot.Requests) return bot.Requests.Count(r => r.StartsWith("POST /alerts/ack?key=disk")); }
        if (!shell.Settings.CanAct) Failed.Add("Кнопок в уведомлениях не будет: права не прочитаны");
        shell.Open([ToastXml.ActUri("ack", 1, "чужой ключ")]);
        Wait(w);
        if (Asked() != 0) Failed.Add("Сработала поддельная ссылка");
        shell.Open([ToastXml.ActUri("ack", 1, shell.Settings.ActSecret)]);
        Wait(w);
        if (Asked() != 1) Failed.Add("«Принял» из уведомления не дошло до бота");
    }

    /// <summary>Вход по Windows Hello: закрывается после трея, отказ не открывает, место на экране не теряется.</summary>
    private static void Locks(Shell shell, MainWindow w, string dir)
    {
        var (state, request, after) = (Hello.State, Hello.Request, MainWindow.LockAfter);
        string? answer = "Windows Hello не подтвердил, что это вы.";
        var asked = 0;
        Hello.State = () => Task.FromResult<(string?, bool)>((null, false));
        Hello.Request = (_, _) => { asked++; return Task.FromResult<string?>(answer); };
        var main = (UIElement)((Panel)w.Content).Children[0];
        void Expect(bool locked, int times, string when)
        {
            if (w.Locked != locked || main.IsVisible == locked || asked != times) Failed.Add($"Замок, {when}: закрыт {w.Locked}, экран виден {main.IsVisible}, вопросов {asked}");
        }
        shell.Settings.AppLock = true;
        w.Go("settings");
        Wait(w);
        Find<ScrollViewer>((DependencyObject)w.Page!)!.ScrollToEnd();
        Shot(w, dir, "settings-guard");
        w.Hide();
        Wait(w);
        shell.ShowWindow();
        Wait(w);
        Expect(false, 0, "вернулись сразу");
        MainWindow.LockAfter = TimeSpan.FromMilliseconds(300);
        w.Hide();
        Wait(w);
        if (!w.Locked) Failed.Add("Замок: окно в трее не закрылось");
        shell.ShowWindow();
        Shot(w, dir, "locked");
        Expect(true, 1, "отказ");
        shell.OpenNote(shell.Notes.Find(2)!);
        Wait(w);
        Expect(true, 1, "уведомление при закрытом окне");
        w.Go("settings");
        var page = w.Page;
        answer = null;
        Click(w, "Открыть");
        Wait(w);
        Expect(false, 2, "подтвердили");
        if (w.Page != page) Failed.Add("Замок: экран открыт заново");
        w.CloseBanner();
        w.WindowState = WindowState.Minimized;
        Wait(w);
        var d = w.Locked;
        Hello.State = () => Task.FromResult<(string?, bool)>(("занят", true));
        w.WindowState = WindowState.Normal;
        Wait(w);
        if (!d) Failed.Add("Замок: свёрнутое окно не закрылось");
        Expect(true, 2, "Hello занят");
        Hello.State = () => Task.FromResult<(string?, bool)>(("не настроен", false));
        Click(w, "Открыть");
        Wait(w);
        Expect(false, 2, "Hello убрали из Windows");
        shell.Settings.AppLock = false;
        (Hello.State, Hello.Request, MainWindow.LockAfter) = (state, request, after);
    }

    /// <summary>Новые уведомления — внизу: история открывается с конца и держится его, а читающего старое не сдвигает.</summary>
    private static void KeepsPlace(Shell shell, MainWindow w, string dir)
    {
        // 300 записей — предел истории: каждая новая вытесняет самую старую сверху
        shell.Notes.Add(Enumerable.Range(1000, 300).Select(i => new Note(i, Now - 2000 + i, "alert", "Сообщение " + i)));
        w.Go("notes");
        Shot(w, dir, "notes-end");
        var scroll = Find<ScrollViewer>((DependencyObject)w.Page!)!;
        bool AtEnd() => scroll.ScrollableHeight > 0 && Math.Abs(scroll.VerticalOffset - scroll.ScrollableHeight) < 1;
        double Top(string name) => Button(scroll, name) is { } b ? b.TranslatePoint(new Point(), scroll).Y : double.NaN;
        if (!AtEnd()) Failed.Add($"История открылась не внизу: {scroll.VerticalOffset} из {scroll.ScrollableHeight}");
        if (!(Top("Сообщение 1299") > Top("Сообщение 1298"))) Failed.Add("Новое уведомление не ниже старого");
        shell.Notes.Add([new(2000, Now, "alert", "Самое новое")]);
        w.Auto();
        Wait(w);
        if (!AtEnd() || !(Top("Самое новое") < scroll.ViewportHeight)) Failed.Add("Новое уведомление внизу не показано");
        scroll.ScrollToVerticalOffset(7000);
        Wait(w);
        var (was, name) = (scroll.Content, Enumerable.Range(1000, 300).Select(i => "Сообщение " + i).First(n => Top(n) > 0));
        var top = Top(name);
        w.Auto();
        if (scroll.Content != was) Failed.Add("История перерисована, хотя нового нет");
        shell.Notes.Add([new(2001, Now + 1, "alert", "Ещё новее")]);
        w.Auto();
        Wait(w);
        if (scroll.Content == was || !(Math.Abs(Top(name) - top) < 1)) Failed.Add($"Прокрутка истории сбилась: {top} → {Top(name)}");
        w.Go("incidents");
        Shot(w, dir, "incidents-end");
        scroll = Find<ScrollViewer>((DependencyObject)w.Page!)!;
        if (!AtEnd()) Failed.Add($"Журнал открылся не внизу: {scroll.VerticalOffset} из {scroll.ScrollableHeight}");
    }

    private static Button? Button(DependencyObject root, string name) =>
        root is Button b && System.Windows.Automation.AutomationProperties.GetName(b) == name ? b
            : LogicalTreeHelper.GetChildren(root).OfType<DependencyObject>().Select(c => Button(c, name)).FirstOrDefault(x => x != null);

    private static void Click(Window d, string name)
    {
        if (Button(d, name) is { } b) b.RaiseEvent(new RoutedEventArgs(System.Windows.Controls.Primitives.ButtonBase.ClickEvent));
        else Failed.Add("Нет кнопки: " + name);
    }

    private static T? Find<T>(DependencyObject root) where T : class
    {
        if (root is T t) return t;
        return LogicalTreeHelper.GetChildren(root).OfType<DependencyObject>().Select(Find<T>).FirstOrDefault(x => x != null);
    }

    /// <summary>Дать экрану загрузиться и нарисоваться.</summary>
    private static void Wait(Window w)
    {
        var frame = new DispatcherFrame();
        var t = new DispatcherTimer(TimeSpan.FromMilliseconds(900), DispatcherPriority.ApplicationIdle, (_, _) => frame.Continue = false, w.Dispatcher);
        Dispatcher.PushFrame(frame);
        t.Stop();
    }

    private static void Shot(Window w, string dir, string name)
    {
        Wait(w);
        var root = (FrameworkElement)w.Content;
        var bmp = new RenderTargetBitmap((int)w.ActualWidth, (int)w.ActualHeight, 96, 96, PixelFormats.Pbgra32);
        var v = new DrawingVisual();
        using (var c = v.RenderOpen())
        {
            var all = new Rect(0, 0, w.ActualWidth, w.ActualHeight);
            c.DrawRectangle(w.Background is SolidColorBrush { Color.A: 255 } b ? b : new SolidColorBrush(name.EndsWith("-dark") ? Color.FromRgb(32, 32, 32) : Color.FromRgb(243, 243, 243)), null, all);
            c.DrawRectangle(new VisualBrush(root) { Stretch = Stretch.None, AlignmentX = AlignmentX.Left, AlignmentY = AlignmentY.Top }, null, new Rect(0, 0, root.ActualWidth, root.ActualHeight));
        }
        bmp.Render(v);
        var enc = new PngBitmapEncoder();
        enc.Frames.Add(BitmapFrame.Create(bmp));
        using var f = File.Create(Path.Combine(dir, name + ".png"));
        enc.Save(f);
    }

    private static byte[] Chart()
    {
        var v = new DrawingVisual();
        using (var c = v.RenderOpen())
        {
            c.DrawRectangle(Brushes.White, null, new Rect(0, 0, 1000, 420));
            var g = new StreamGeometry();
            using (var x = g.Open())
            {
                x.BeginFigure(new Point(20, 300), false, false);
                for (var i = 0; i < 960; i += 8) x.LineTo(new Point(20 + i, 300 - 80 * Math.Sin(i / 90.0) - i % 40), true, true);
            }
            c.DrawGeometry(null, new Pen(Brushes.SteelBlue, 2), g);
        }
        var bmp = new RenderTargetBitmap(1000, 420, 96, 96, PixelFormats.Pbgra32);
        bmp.Render(v);
        var enc = new PngBitmapEncoder();
        enc.Frames.Add(BitmapFrame.Create(bmp));
        using var m = new MemoryStream();
        enc.Save(m);
        return m.ToArray();
    }

    private static readonly List<Install> Labels = [new("security", "🛡 Безопасность (1)"), new("all", "⬆️ Установить все (3)")];

    private static OpNote Cancelled()
    {
        _cancelled = true;
        return new();
    }

    private static (int, string) Answer(string request)
    {
        var path = request.Split(' ')[1].Split('?')[0];
        object? body = path switch
        {
            "/ping" => new Ping(true, "server-1", "ПК", "0123456789abcdef"),
            "/events" => new EventsResp([], 3),
            "/servers" => new ServersResp([
                new("local", "server-1", true, Now, 14, 47, 91, 1, Traffic: new(5L << 30, 2L << 30, 90L << 30, 41L << 30)),
                new("s2", "server-2", false, Now, 6, 38, 22, 0, Traffic: new(1L << 30, 3L << 28, 30L << 30, 11L << 30)),
                new("s3", "server-3", false, Now, NoLink: true, Error: "timeout")]),
            "/servers/local" or "/servers/s2" => new Card("local", "server-1", Card),
            "/servers/local/procs" => new Procs("<b>🔝 Процессы по CPU</b>\n<pre>  PID  CPU%   RAM  ИМЯ\n 1203  12.4  310M  python3 bot.py --config /etc/very/long/path/config.yaml\n  881   3.1   84M  postgres\n    1   0.0   12M  systemd</pre>", [
                new(1203, "python3", 12.4, 4.1, "1203-1766500000"), new(881, "postgres", 3.1, 1.1, "881-1766500000"),
                new(1204, "очень-длинное-имя-процесса-которое-не-помещается-в-строку-таблицы-и-обрезается", 0.2, 0.4, "1204-1"), new(1, "systemd", 0, 0.2)]),
            "/servers/s2/procs" => new Procs("<b>🔝 Процессы по CPU</b>\n<pre>  CPU%  RAM%    PID  Имя\n   1.0   0.5    881  postgres</pre>"),
            "/servers/local/logs" when request.Contains("name=") => new Logs(Name: "shop-bot-1", Text: string.Join("\n", Enumerable.Range(1, 60).Select(i => $"2026-12-24 06:{i:00}:00 INFO запрос {i} обработан за {i * 7 % 90} мс"))),
            "/servers/local/logs" => new Logs([new("shop-bot-1"), new("shop-db-1"), new("docker", "svc")]),
            "/servers/local/actions" => new ActionsInfo(true, _allowed, ["shop-bot-1", "shop-db-1"], ["cron", "docker"]),
            "/actions/prepare" when request.Contains("kind=reboot") => new Prepared("t2", "🖥 <b>server-1</b>\nПерезагрузить сервер?\nСервер и все контейнеры будут недоступны 1–2 минуты.", true),
            "/actions/prepare" when request.Contains("kind=kill&arg=1203-1766500000") => new Prepared("t3", "🖥 <b>server-1</b>\n⛔ Остановить процесс <b>python3</b> (PID 1203)?\n<code>python3 bot.py --config config.yaml</code>\n\nПроцесс получит просьбу завершиться и может закрыться не сразу. Службу или контейнер сервер может запустить снова сам."),
            "/actions/prepare" => new Prepared("t1", "🖥 <b>server-1</b>\nПерезапустить контейнер shop-bot-1?\nБот внутри будет недоступен несколько секунд."),
            "/actions/confirm" when request.Contains("t2") => new Confirmed(Stage: 2, Html: "⚠️ <b>Точно перезагрузить сервер?</b> Это второе и последнее подтверждение."),
            "/actions/confirm" => new Confirmed("t1", "перезапуск контейнера shop-bot-1"),
            "/actions/job" => ++_polls < 2 ? new Job("running") : new Job("done", true, "✅ перезапуск контейнера shop-bot-1\n<pre>shop-bot-1</pre>"),
            "/actions/cancel" => Cancelled(),
            "/servers/local/speed" => new SpeedTargets([new(0, "Cloudflare"), new(1, "Hetzner FSN"), new(2, "OVH")]),
            "/alerts/ack" => new OpNote("Принято: напоминаний не будет, пока проблема не исчезнет"),
            "/servers/local/updates" => new UpdatesResp("<b>📦 Обновления пакетов</b>\nМожно поставить: 3, из них безопасности: 1\n\n🛡 openssl 3.0.1 → 3.0.2\n• curl 8.1 → 8.2", Labels),
            "/servers/local/banned" => new Banned(["203.0.113.7", "198.51.100.23"], "ufw"),
            "/updates" => new Fleet([
                new("local", "server-1", All: 3, Security: 1, ListsAt: Now - 4000, Packages: [new("openssl", "3.0.1", "3.0.2", true), new("curl", "8.1", "8.2"), new("tzdata", "a", "b")], Install: Labels),
                new("s2", "server-2", ListsAt: Now - 5000, Reboot: true, CanReboot: true), new("s3", "server-3", "timeout")],
                [new("security", "🛡 Безопасность на всех (1)"), new("all", "⬆️ Всё на всех (3)")]),
            "/alerts" => new AlertsResp([
                new("disk:/", "local", "🔴 Диск / занят на <b>91%</b> (порог 85%)", Now - 7200),
                new("s3|link", "s3", "[server-3] 📡 Нет связи с сервером", Now - 600, true)], QuietHours: true),
            "/incidents" => new IncidentsResp(_long
                ? [.. Enumerable.Range(0, 50).Select(i => new Incident("ctr:" + i, "s2", $"Контейнер shop-bot-{i} остановлен", Now - i * 9000, Now - i * 9000 + 300))]
                : [
                new("disk:/", "local", "Диск / занят на 91%", Now - 7200), new("ctr:x", "s2", "Контейнер shop-bot-1 остановлен", Now - 9000, Now - 8700)]),
            "/report" => new ReportResp("d", ["<b>📋 Отчёт за сутки</b>\n\n<b>server-1</b>\n🟡 Обратить внимание: диск / 91%\nCPU среднее 11%, пик 64%\n<pre>метрика  сред.  пик\nCPU       11%   64%\nRAM       45%   52%</pre>", "<b>server-2</b>\n✅ Всё в порядке"]),
            "/hosting" => new Hosting("stock", "<b>📦 Тарифы</b>\n🟢 CX33 — есть: Falkenstein\n🔴 VPS-3 — нет в наличии\n<a href=\"https://example.com/\">Страница тарифа</a>", [new("🛒 Заказать CX33", "https://example.com/")]),
            _ => null,
        };
        return body == null ? (404, """{"error":"not found"}""") : (200, System.Text.Encoding.UTF8.GetString(Json.Write(body)));
    }
}
