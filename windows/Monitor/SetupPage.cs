using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Controls;
using Monitor.Core;

namespace Monitor.Win;

/// <summary>Подключение ссылкой из бота (/app full ПК). Камеры для QR-кода на ПК нет — ссылка под ним копируется нажатием.</summary>
public class SetupPage : UserControl
{
    public SetupPage(Shell shell)
    {
        Focusable = false;
        var status = new ContentControl { Focusable = false };
        var tailscale = new CheckBox { Content = Ui.Text("Подключаться через Tailscale (он должен быть включён на этом ПК)") };
        Button? paste = null;
        paste = Ui.Button("📋 Вставить ссылку", async () =>
        {
            var text = ClipText();
            var c = ConnectLink.Parse(text, tailscale.IsChecked == true, out var error);
            if (c == null) { status.Content = Ui.Error(error); return; }
            paste!.IsEnabled = false;
            status.Content = Ui.Text($"Подключаюсь к {c.Url}…");
            try
            {
                var done = await ConnectLink.ConnectAsync(c);
                if (ClipText() == text) try { Clipboard.Clear(); } catch (COMException) { }   // в буфере остался токен
                shell.Use(done);
            }
            catch (ApiError e) { status.Content = Ui.Error(e.Message); }
            finally { paste.IsEnabled = true; }
        }, accent: true);
        var body = Ui.Column(12,
            shell.SetupNotice == null ? null : Ui.Error(shell.SetupNotice),
            Ui.Title("Подключение к боту"),
            Ui.Text("1. В Telegram, в личном чате с ботом, отправьте команду:"),
            Ui.BotText("<code>/app full ПК</code>"),
            Ui.Small("Так с ПК можно и управлять: перезапускать, чистить, ставить обновления. Только смотреть — /app add ПК."),
            Ui.Text("2. Бот пришлёт QR-код. Нажмите на ссылку под ним (monitorbot://…): она скопируется."),
            Ui.Text("3. Вернитесь сюда и нажмите кнопку. Ссылка действует несколько минут и только один раз."),
            paste, status, tailscale,
            Ui.Small("ПК — отдельное устройство: дайте ему своё имя. Команда с именем телефона отключила бы телефон. " +
                     "Без галочки приложение ходит к боту через интернет (Tailscale Funnel, HTTPS), ставить ничего не нужно."));
        body.MaxWidth = 680;
        body.HorizontalAlignment = HorizontalAlignment.Left;
        body.Margin = new Thickness(0, 0, 18, 20);
        Content = new ScrollViewer { Content = body, VerticalScrollBarVisibility = ScrollBarVisibility.Auto, Focusable = false };
    }

    private static string ClipText()
    {
        try { return Clipboard.GetText(); }
        catch (COMException) { return ""; }   // буфер занят другой программой
    }
}
