using System.Security.Cryptography;
using System.Text;
using System.Xml.Linq;

namespace Monitor.Core;

/// <summary>Что показать из пришедшей порции: сами уведомления или одно общее; Remove — какие убрать из центра.</summary>
public record ToastPlan(List<Note> Show, string? Summary, bool Silent, List<string> Remove)
{
    /// <summary>Больше стольких сразу (ПК проснулся) — одно общее уведомление.</summary>
    public const int MaxAtOnce = 3;

    /// <param name="notes">По порядку, старые первыми.</param>
    /// <param name="off">Выключенные виды: только в историю.</param>
    public static ToastPlan For(IReadOnlyList<Note> notes, ISet<string> off, bool paused)
    {
        // У одной проблемы важно последнее: тревога и её «✅» в одной порции — только «✅»
        var last = notes.Where((n, i) => n.Key == "" || !notes.Skip(i + 1).Any(x => x.Key == n.Key)).ToList();
        var show = paused ? [] : last.Where(n => !off.Contains(n.Cat)).ToList();
        // «✅» скрыто (вид выключен или пауза) — свою тревогу из центра уведомлений всё равно убирает
        var remove = last.Where(n => n.Cat == "ok" && n.Key != "" && !show.Contains(n)).Select(n => n.Tag).ToList();
        if (show.Count <= MaxAtOnce) return new(show, null, false, remove);
        var alarms = show.Count(n => n.Category.Alarm && n.Cat != "ok");
        var n = show.Count;
        var text = $"{n} {Fmt.Plural(n, "новое сообщение", "новых сообщения", "новых сообщений")}"
                   + (alarms > 0 ? $", тревог: {alarms}" : "");
        // «✅» внутри общего уведомления сам не покажется, а его прежняя тревога в центре уведомлений уже неправда
        remove.AddRange(show.Where(x => x.Cat == "ok" && x.Key != "").Select(x => x.Tag));
        return new([], text, show.All(x => x.Silent), remove);
    }
}

/// <summary>Вид уведомления. Sticky — не гаснет, пока его не закроют; Sound — Id из ToastXml.Sounds; Secret — подпись кнопок
/// «Принял» и «На час» (null — без них).</summary>
public record ToastLook(bool Sticky = false, string Sound = "", string? Secret = null);

public static class ToastXml
{
    /// <summary>Звуки Windows: их мелодии пользователь меняет в параметрах самой Windows.</summary>
    public static readonly (string Id, string Label)[] Sounds =
        [("", "Обычный"), ("IM", "Сообщение"), ("Mail", "Письмо"), ("Reminder", "Напоминание"), ("SMS", "СМС"), ("none", "Без звука")];

    /// <summary>Активная проблема из списка алертов: её можно принять или отложить. Ошибки в логах и события — нет.</summary>
    public static bool IsProblem(Note n) => n.Cat == "alert" && n.Key != "" && n.Open == "alerts";

    /// <summary>Протокол приложения: нажатие на уведомление открывает его экран. Ничего, кроме показа, по нему не делается.</summary>
    public const string Scheme = "monitorpc";

    private const int TextMax = 400;

    public static string Build(Note n, ToastLook? look = null)
    {
        look ??= new();
        var from = string.Join(" · ", new[] { n.Category.Icon + " " + n.Category.Label, n.Server }.Where(s => s != ""));
        var buttons = new List<XElement>();
        if (IsProblem(n) && look.Secret is { } key)
        {
            buttons.Add(Button("✔ Принял", ActUri("ack", n.Id, key)));
            buttons.Add(Button("💤 На час", ActUri("snooze", n.Id, key)));
        }
        var sticky = look.Sticky && IsProblem(n) && !n.Silent;
        // Без кнопки Windows может не посчитать уведомление напоминанием, и оно погаснет
        if (sticky) buttons.Add(new XElement("action", new XAttribute("activationType", "system"), new XAttribute("arguments", "dismiss"), new XAttribute("content", "Закрыть")));
        buttons.InsertRange(0, (n.Links ?? []).Take(Math.Min(3, 5 - buttons.Count)).Select(l => Button(Clean(l.Text), l.Url)));   // Windows: до пяти кнопок
        return Toast(OpenUri(n.Id), n.Head, n.Text, from, n.Silent ? "none" : look.Sound, buttons, sticky);
    }

    public static string Summary(string text, bool silent, string sound = "") =>
        Toast($"{Scheme}://open?screen=notes", "🔔 " + text, "Нажмите, чтобы посмотреть все", "", silent ? "none" : sound, []);

    private static XElement Button(string text, string url) =>
        new("action", new XAttribute("activationType", "protocol"), new XAttribute("content", text), new XAttribute("arguments", url));

    // ---------- «Принял» и «На час» ----------

    /// <summary>Ссылка кнопки. Открыть monitorpc:// может и чужая страница, поэтому действие подписано ключом этого ПК.</summary>
    public static string ActUri(string op, long id, string secret) => $"{Scheme}://act?op={op}&id={id}&sig={Sign(op, id, secret)}";

    private static string Sign(string op, long id, string secret) =>
        Convert.ToHexStringLower(HMACSHA256.HashData(Encoding.UTF8.GetBytes(secret), Encoding.UTF8.GetBytes($"{op} {id}")));

    /// <summary>Похоже на ссылку кнопки; подпись проверяет ParseAct.</summary>
    public static bool IsAct(string? uri) => Uri.TryCreate(uri, UriKind.Absolute, out var u) && u.Scheme == Scheme && u.Host == "act";

    public static (string Op, long Id)? ParseAct(string? uri, string secret)
    {
        if (secret == "" || !IsAct(uri)) return null;
        var q = new Uri(uri!).Query.TrimStart('?').Split('&').Select(p => p.Split('=', 2)).Where(p => p.Length == 2)
            .GroupBy(p => p[0]).ToDictionary(g => g.Key, g => g.First()[1]);
        if (q.GetValueOrDefault("op") is not ("ack" or "snooze") || !long.TryParse(q.GetValueOrDefault("id"), out var id)) return null;
        return CryptographicOperations.FixedTimeEquals(Encoding.UTF8.GetBytes(Sign(q["op"], id, secret)), Encoding.UTF8.GetBytes(q.GetValueOrDefault("sig") ?? ""))
            ? (q["op"], id) : null;
    }

    public static string OpenUri(long id) => $"{Scheme}://open?id={id}";

    private static string Toast(string launch, string head, string text, string from, string sound, List<XElement> buttons, bool sticky = false)
    {
        if (text.Length > TextMax) text = text[..(TextMax - 1)] + "…";
        var binding = new XElement("binding", new XAttribute("template", "ToastGeneric"),
            new XElement("text", Clean(head)), text == "" ? null : new XElement("text", Clean(text)),
            from == "" ? null : new XElement("text", new XAttribute("placement", "attribution"), Clean(from)));
        var toast = new XElement("toast", new XAttribute("activationType", "protocol"), new XAttribute("launch", launch),
            new XElement("visual", binding));
        if (sticky) toast.Add(new XAttribute("scenario", "reminder"));
        if (buttons.Count > 0) toast.Add(new XElement("actions", buttons));
        if (sound == "none") toast.Add(new XElement("audio", new XAttribute("silent", "true")));
        else if (sound != "") toast.Add(new XElement("audio", new XAttribute("src", "ms-winsoundevent:Notification." + sound)));
        return toast.ToString(SaveOptions.DisableFormatting);
    }

    /// <summary>Знаки, недопустимые в XML (управляющие, половинки эмодзи после обрезки), — убрать.</summary>
    private static string Clean(string s)
    {
        var b = new System.Text.StringBuilder(s.Length);
        for (var i = 0; i < s.Length; i++)
        {
            if (i + 1 < s.Length && char.IsSurrogatePair(s[i], s[i + 1])) { b.Append(s[i]).Append(s[++i]); continue; }
            if (System.Xml.XmlConvert.IsXmlChar(s[i])) b.Append(s[i]);
        }
        return b.ToString();
    }

    /// <summary>Разобрать ссылку приложения. Она приходит извне: понимаем только «открыть уведомление» и «историю».</summary>
    public static (long? Id, string? Screen)? ParseOpen(string? uri)
    {
        if (!Uri.TryCreate(uri, UriKind.Absolute, out var u) || u.Scheme != Scheme || u.Host != "open") return null;
        foreach (var p in u.Query.TrimStart('?').Split('&'))
        {
            if (p.StartsWith("id=") && long.TryParse(p[3..], out var id)) return (id, null);
            if (p == "screen=notes") return (null, "notes");
        }
        return (null, null);
    }
}
