using System.Text.Json;

namespace Monitor.Core;

/// <summary>Вид уведомления (push.CATS в боте): свой переключатель, звук и фильтр в истории.</summary>
public record Cat(string Id, string Icon, string Label, bool Alarm)
{
    public static readonly Cat[] All =
    [
        new("alert", "🚨", "Тревоги", true),
        new("ok", "✅", "Восстановление", true),
        new("security", "🔐", "Безопасность", true),
        new("backup", "💾", "Бэкапы", true),
        new("update", "⬆️", "Обновления", false),
        new("report", "📋", "Отчёты и сводки", false),
        new("news", "📣", "Хостинги, оплата, тарифы", false),
        new("action", "🧰", "Действия", false),
    ];

    public static Cat Of(string? id) => All.FirstOrDefault(c => c.Id == id) ?? All[0];
}

/// <summary>Одно уведомление. Id — номер в ленте бота; у найденных по списку алертов (старый бот) — отрицательный.</summary>
public record Note(long Id, double Ts, string Cat, string Head, string Text = "", string Server = "", string Srv = "",
    string Open = "", string Key = "", bool Silent = false, List<Link>? Links = null)
{
    public Cat Category => Core.Cat.Of(Cat);

    /// <summary>Метка уведомления Windows: у одной проблемы одна и та же, поэтому «✅» заменяет свою тревогу. До 64 знаков.</summary>
    public string Tag => Key == "" ? "n" + Id : TagOf(Key);

    public static string TagOf(string key) =>
        "k" + Convert.ToHexStringLower(System.Security.Cryptography.SHA256.HashData(System.Text.Encoding.UTF8.GetBytes(key)))[..40];

    public static Note From(BotEvent e) => new(e.Id, e.Ts, Core.Cat.Of(e.Cat).Id, e.Head ?? "", e.Text ?? "", e.Server ?? "",
        e.Srv ?? "", e.Open ?? "", e.Key ?? "", e.Silent, (e.Links ?? []).Where(l => TgHtml.IsWebLink(l.Url)).ToList());
}

/// <summary>История уведомлений на ПК (последние Max), новые сверху.</summary>
public class NoteStore(string path)
{
    private const int Max = 300;
    private readonly Lock _gate = new();
    private List<Note>? _list;

    private List<Note> Load()
    {
        if (_list != null) return _list;
        try { _list = Json.Read<List<Note>>(File.ReadAllBytes(path)) ?? []; }
        catch (Exception e) when (e is IOException or JsonException or UnauthorizedAccessException) { _list = []; }
        return _list;
    }

    public List<Note> All { get { lock (_gate) return [.. Load()]; } }

    public Note? Find(long id) { lock (_gate) return Load().FirstOrDefault(n => n.Id == id); }

    /// <summary>Добавить и вернуть только те, которых ещё не было.</summary>
    public List<Note> Add(IEnumerable<Note> notes)
    {
        lock (_gate)
        {
            var list = Load();
            var known = list.Select(n => (n.Id, n.Ts)).ToHashSet();   // не только номер: базу бота могли завести заново
            var fresh = notes.Where(n => known.Add((n.Id, n.Ts))).ToList();
            if (fresh.Count == 0) return fresh;
            _list = list.Concat(fresh).OrderByDescending(n => n.Ts).Take(Max).ToList();
            Save();
            return fresh;
        }
    }

    public void Clear() { lock (_gate) { _list = []; Save(); } }

    private void Save()
    {
        try
        {
            Directory.CreateDirectory(Path.GetDirectoryName(path)!);
            Files.WriteAtomic(path, Json.Write(_list));
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
    }
}
