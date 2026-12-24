using System.Text.RegularExpressions;

namespace Monitor.Core;

/// <summary>Адрес API бота и токен устройства.</summary>
public record Connection(string Url, string Token)
{
    public override string ToString() => $"Connection({Url})";   // токен не должен попасть в журнал
}

/// <summary>Ссылка из бота (/app add): monitorbot://connect?url=…&amp;token=…[&amp;f=…]. f — публичный адрес Tailscale Funnel,
/// url — адрес в сети Tailscale.</summary>
public static partial class ConnectLink
{
    [GeneratedRegex("monitorbot://connect\\?[^\\s<>\"]+")]
    private static partial Regex LinkRe();

    [GeneratedRegex("^[A-Za-z0-9_\\-]{10,200}$")]
    private static partial Regex TokenRe();

    public static bool ValidToken(string? t) => t != null && TokenRe().IsMatch(t);

    /// <summary>Найти ссылку в скопированном тексте (могли скопировать всё сообщение). viaTailscale — ходить по адресу
    /// Tailscale; иначе через Funnel. Null и причина — подключиться нельзя.</summary>
    public static Connection? Parse(string? text, bool viaTailscale, out string error)
    {
        error = "";
        var m = LinkRe().Match(text ?? "");
        if (!m.Success)
        {
            error = "В буфере обмена нет ссылки из бота. Отправьте боту /app full ПК и нажмите на ссылку под QR-кодом.";
            return null;
        }
        var q = new Dictionary<string, string>();
        var raw = m.Value.Replace("&amp;", "&");
        foreach (var part in raw[(raw.IndexOf('?') + 1)..].Split('&'))
        {
            var i = part.IndexOf('=');
            if (i > 0) q[part[..i]] = Uri.UnescapeDataString(part[(i + 1)..]);
        }
        if (!viaTailscale && !q.ContainsKey("f"))
        {
            error = "В ссылке нет адреса Funnel (api.funnel_url в config.yaml бота). Можно подключиться через Tailscale, " +
                    "если он стоит на этом ПК.";
            return null;
        }
        var url = NormalizeUrl(q.GetValueOrDefault(viaTailscale ? "url" : "f"), httpsOnly: !viaTailscale);
        var token = q.GetValueOrDefault("token");
        if (url == null || !ValidToken(token))
        {
            error = "Ссылка повреждена: скопируйте её из Telegram ещё раз.";
            return null;
        }
        return new Connection(url, token!);
    }

    /// <summary>http(s)://хост[:порт] без завершающего «/»; null — не адрес.</summary>
    public static string? NormalizeUrl(string? raw, bool httpsOnly)
    {
        var s = (raw ?? "").Trim().TrimEnd('/');
        if (!Uri.TryCreate(s, UriKind.Absolute, out var u) || u.Host == "" || u.UserInfo != "") return null;
        return u.Scheme == "https" || (u.Scheme == "http" && !httpsOnly) ? s : null;
    }

    /// <summary>Подключиться: токен из QR-кода сразу меняется на постоянный (бот удаляет сообщение с QR). Старый бот без
    /// /link — токен остаётся, проверяем /ping.</summary>
    public static async Task<Connection> ConnectAsync(Connection c, CancellationToken ct = default)
    {
        var api = new BotApi(c);
        try
        {
            var r = await BotApi.RetryNet(() => api.Link(ct), ct: ct);
            if (ValidToken(r.Token)) return c with { Token = r.Token };
        }
        catch (ApiError e) when (e.Code == 404) { }
        await api.Ping(ct);
        return c;
    }
}
