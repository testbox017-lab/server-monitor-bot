using System.ComponentModel;
using System.Windows;
using System.Windows.Controls;
using Monitor.Core;

namespace Monitor.Win;

/// <summary>Ход одного действия: бот проверяет его и задаёт вопрос → подтверждение (у перезагрузки — два) → итог.
/// Окно можно закрыть и раньше: начатое действие идёт на сервере, итог придёт уведомлением и в Telegram.</summary>
public class ActionDialog : Window
{
    /// <summary>Проверка перед действием (Windows Hello): null — можно, иначе — почему нет.</summary>
    public static Func<Window, Task<string?>>? Guard { get; set; }

    private readonly BotApi _api;
    private readonly ContentControl _body = new() { Focusable = false };
    private readonly StackPanel _buttons = new() { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right, Margin = new Thickness(0, 16, 0, 0) };
    private readonly CancellationTokenSource _closed = new();
    private string? _token;   // вопрос задан, но действие ещё не начато: при закрытии отменить

    /// <summary>Действие началось: данные на экране могли измениться.</summary>
    public bool Started { get; private set; }

    public ActionDialog(BotApi api, string server, string kind, string arg = "")
    {
        _api = api;
        Title = "Действие на сервере";
        (Width, MaxHeight, SizeToContent) = (560, 680, SizeToContent.Height);
        (ResizeMode, ShowInTaskbar) = (ResizeMode.NoResize, false);
        WindowStartupLocation = WindowStartupLocation.CenterOwner;
        FontFamily = SystemFonts.MessageFontFamily;
        var d = new DockPanel { Margin = new Thickness(20) };
        DockPanel.SetDock(_buttons, Dock.Bottom);
        d.Children.Add(_buttons);
        d.Children.Add(new ScrollViewer { Content = _body, VerticalScrollBarVisibility = ScrollBarVisibility.Auto, Focusable = false });
        Content = d;
        Busy(kind == "clean" ? "Считаю, что можно удалить. Это до пары минут…" : "Спрашиваю бота…", "Отмена");
        Loaded += async (_, _) => await Prepare(server, kind, arg);
    }

    /// <summary>Показать поверх главного окна. true — действие началось.</summary>
    public static bool Run(BotApi api, string server, string kind, string arg = "")
    {
        var d = new ActionDialog(api, server, kind, arg) { Owner = Application.Current.Windows.OfType<MainWindow>().FirstOrDefault() };
        d.ShowDialog();
        return d.Started;
    }

    private async Task Prepare(string server, string kind, string arg)
    {
        try
        {
            var p = await _api.Prepare(server, kind, arg, _closed.Token);
            if (p.Token == null) Result(Ui.BotText(p.Html));
            else Ask(p.Token, p.Html, second: false, p.TwoStep);
        }
        catch (ApiError e) { Result(Ui.Error(e.Message)); }
        catch (OperationCanceledException) { }
    }

    private void Ask(string token, string html, bool second, bool twoStep, string? error = null)
    {
        _token = token;
        var yes = Ui.Button(second ? "Перезагрузить сейчас" : twoStep ? "Да, дальше" : "Да, выполнить", () => Confirm(token, html, second, twoStep), accent: true);
        Set(error == null ? Ui.BotText(html) : Ui.Column(12, Ui.BotText(html), Ui.Error(error)), Cancel("Отмена"), yes);
        if (!second) return;
        // двойное нажатие первой кнопки не должно попасть по второй
        yes.IsEnabled = false;
        _ = Enable();
        async Task Enable()
        {
            await Task.Delay(1500);
            yes.IsEnabled = true;
        }
    }

    private async void Confirm(string token, string html, bool second, bool twoStep)
    {
        if (!second && Guard != null)
        {
            Busy("Подтвердите, что это вы…", "Отмена");
            var no = await Guard(this);
            if (_closed.IsCancellationRequested) return;   // вопрос боту уже отменён
            if (no != null)
            {
                Ask(token, html, second, twoStep, no);
                return;
            }
        }
        _token = null;
        Busy("Отправляю…", "Закрыть");
        try
        {
            var c = await _api.Confirm(token, second);   // закрытие окна запрос не прерывает: иначе неизвестно, началось ли
            if (c.Stage == 2)
            {
                if (_closed.IsCancellationRequested) await _api.Cancel(token);
                else Ask(token, second ? html : html + "\n\n" + c.Html, second: true, twoStep);   // имя сервера остаётся на виду
                return;
            }
            Started = true;
            if (_closed.IsCancellationRequested) return;
            if (c.Job == null) { Result(Ui.Error("Бот не вернул номер действия. Итог придёт в Telegram.")); return; }
            Busy("⏳ " + c.Desc + "…", "Скрыть", "Окно можно скрыть: действие продолжится, итог придёт уведомлением и в Telegram.");
            var j = await _api.WaitJob(c.Job, ct: _closed.Token);
            Result(j != null ? Ui.BotText(j.Html)
                : Ui.Text("Связь с ботом пропала: возможно, сервер или сам бот перезапускается. Итог придёт в Telegram."));
        }
        catch (ApiError e)
        {
            var unsure = e.Code <= 0 && (second || !twoStep);
            Started |= unsure;
            Result(Ui.Error(e.Message + (unsure ? "\n\nДействие могло уже начаться. Прежде чем повторять, проверьте итог в Telegram." : "")));
        }
        catch (OperationCanceledException) { }
    }

    private void Busy(string text, string close, string? hint = null) =>
        Set(Ui.Column(12, Ui.Text(text), new ProgressBar { IsIndeterminate = true, Height = 4 }, hint == null ? null : Ui.Small(hint)), Cancel(close));

    private void Result(UIElement body) => Set(body, Cancel("Закрыть"));

    private Button Cancel(string text)
    {
        var b = Ui.Button(text, Close);
        b.IsCancel = true;   // Esc
        return b;
    }

    private void Set(UIElement body, params Button[] buttons)
    {
        if (_closed.IsCancellationRequested) return;
        _body.Content = body;
        _buttons.Children.Clear();
        foreach (var b in buttons)
        {
            b.Margin = new Thickness(8, 0, 0, 0);
            _buttons.Children.Add(b);
        }
        buttons[0].Focus();   // Enter по привычке не должен запускать действие
    }

    protected override void OnClosing(CancelEventArgs e)
    {
        base.OnClosing(e);
        _closed.Cancel();
        if (_token is { } t) _ = CancelAsk(t);
        _token = null;
    }

    private async Task CancelAsk(string token)
    {
        try { await _api.Cancel(token); }
        catch (ApiError) { }   // вопрос и сам устареет через две минуты
    }
}
