using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Text;
using Monitor.Core;

namespace Monitor.Tests;

/// <summary>Бот на 127.0.0.1: отвечает тем, что вернёт Answer, и помнит запросы.</summary>
public sealed class FakeBot : IDisposable
{
    private readonly HttpListener _http = new();
    public readonly List<string> Requests = [];
    public Func<string, (int Code, string Body)> Answer = _ => (404, """{"error":"not found"}""");
    public byte[]? Png;   // ответ на запрос графика
    public string? LastAuth;

    public string Url { get; }
    public BotApi Api(Offline? offline = null, Action? denied = null) => new(new Connection(Url, "mb_token_token"), offline, onDenied: denied);

    public FakeBot()
    {
        var l = new TcpListener(IPAddress.Loopback, 0);
        l.Start();
        var port = ((IPEndPoint)l.LocalEndpoint).Port;
        l.Stop();
        Url = $"http://127.0.0.1:{port}";
        _http.Prefixes.Add(Url + "/");
        _http.Start();
        _ = Task.Run(Loop);
    }

    private async Task Loop()
    {
        while (_http.IsListening)
        {
            HttpListenerContext c;
            try { c = await _http.GetContextAsync(); } catch (Exception) { return; }
            var path = c.Request.HttpMethod + " " + c.Request.RawUrl!.Replace("/api/v1", "");
            lock (Requests) Requests.Add(path);
            LastAuth = c.Request.Headers["Authorization"];
            var (code, body) = Answer(path);
            c.Response.StatusCode = code;
            if (code is 301 or 302) c.Response.Headers["Location"] = body;
            var b = Encoding.UTF8.GetBytes(body);
            if (Png != null && path.Contains("/chart")) (b, c.Response.StatusCode) = (Png, 200);
            c.Response.ContentLength64 = b.Length;
            await c.Response.OutputStream.WriteAsync(b);
            c.Response.Close();
        }
    }

    public void Dispose() => _http.Close();
}

public sealed class TempDir : IDisposable
{
    public string Path { get; } = Directory.CreateTempSubdirectory("monitor-test").FullName;
    public string File(string name) => System.IO.Path.Combine(Path, name);
    public void Dispose() => Directory.Delete(Path, true);
}
