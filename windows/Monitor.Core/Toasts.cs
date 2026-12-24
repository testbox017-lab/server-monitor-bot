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

public static class ToastXml
{
    /// <summary>Протокол приложения: нажатие на уведомление открывает его экран. Ничего, кроме показа, по нему не делается.</summary>
    public const string Scheme = "monitorpc";

    private const int TextMax = 400;

    public static string Build(Note n)
    {
        var from = string.Join(" · ", new[] { n.Category.Icon + " " + n.Category.Label, n.Server }.Where(s => s != ""));
        return Toast(OpenUri(n.Id), n.Head, n.Text, from, n.Silent, n.Links);
    }

    public static string Summary(string text, bool silent) =>
        Toast($"{Scheme}://open?screen=notes", "🔔 " + text, "Нажмите, чтобы посмотреть все", "", silent, null);

    public static string OpenUri(long id) => $"{Scheme}://open?id={id}";

    private static string Toast(string launch, string head, string text, string from, bool silent, List<Link>? links)
    {
        if (text.Length > TextMax) text = text[..(TextMax - 1)] + "…";
        var binding = new XElement("binding", new XAttribute("template", "ToastGeneric"),
            new XElement("text", Clean(head)), text == "" ? null : new XElement("text", Clean(text)),
            from == "" ? null : new XElement("text", new XAttribute("placement", "attribution"), Clean(from)));
        var toast = new XElement("toast", new XAttribute("activationType", "protocol"), new XAttribute("launch", launch),
            new XElement("visual", binding));
        var buttons = (links ?? []).Take(3).Select(l => new XElement("action", new XAttribute("activationType", "protocol"),
            new XAttribute("content", Clean(l.Text)), new XAttribute("arguments", l.Url))).ToList();
        if (buttons.Count > 0) toast.Add(new XElement("actions", buttons));
        if (silent) toast.Add(new XElement("audio", new XAttribute("silent", "true")));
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
