using System.Xml.Linq;
using Monitor.Core;
using Xunit;

namespace Monitor.Tests;

public class ConnectTests
{
    private const string Both = "monitorbot://connect?url=http%3A%2F%2F100.64.0.1%3A8787&token=mb_abcdefghij&f=https%3A%2F%2Fsrv.tailnet.ts.net";

    [Fact]
    public void TakesFunnelOrTailscaleAddress()
    {
        Assert.Equal(new Connection("https://srv.tailnet.ts.net", "mb_abcdefghij"), ConnectLink.Parse(Both, false, out _));
        Assert.Equal(new Connection("http://100.64.0.1:8787", "mb_abcdefghij"), ConnectLink.Parse(Both, true, out _));
    }

    [Fact]
    public void FindsLinkInsideMessage() =>
        Assert.NotNull(ConnectLink.Parse("📱 Отсканируйте QR\n" + Both.Replace("&", "&amp;") + "\nСообщение удалится", false, out _));

    [Theory]
    [InlineData(null)]
    [InlineData("просто текст")]
    [InlineData("monitorbot://connect?url=http%3A%2F%2F1.2.3.4&token=mb_abcdefghij")]                 // нет адреса Funnel
    [InlineData("monitorbot://connect?f=http%3A%2F%2Fsrv.ts.net&token=mb_abcdefghij")]               // Funnel — только https
    [InlineData("monitorbot://connect?f=https%3A%2F%2Fsrv.ts.net&token=a%20b")]
    [InlineData("monitorbot://connect?f=https%3A%2F%2Fuser%40evil.example&token=mb_abcdefghij")]
    public void Rejects(string? text)
    {
        Assert.Null(ConnectLink.Parse(text, false, out var error));
        Assert.NotEqual("", error);
    }

    [Fact]
    public void TokenIsNotPrinted() => Assert.DoesNotContain("mb_", new Connection("https://x", "mb_secret").ToString());

    [Fact]
    public async Task ExchangesQrToken()
    {
        using var bot = new FakeBot { Answer = p => p == "POST /link" ? (200, """{"token":"mb_permanent_1","device":"ПК"}""") : (404, "{}") };
        var c = await ConnectLink.ConnectAsync(new Connection(bot.Url, "mb_from_qr_code"));
        Assert.Equal("mb_permanent_1", c.Token);
        Assert.Equal("Bearer mb_from_qr_code", bot.LastAuth);
    }
}

public class ApiTests
{
    [Fact]
    public async Task ReadsSnakeCaseAndIgnoresUnknown()
    {
        using var bot = new FakeBot { Answer = _ => (200, """{"servers":[{"id":"local","title":"s","cpu":12.5,"no_link":true,"new_field":1,"traffic":{"day_rx":5}}],"ts":1}""") };
        var s = (await bot.Api().Servers()).Servers!.Single();
        Assert.Equal(("local", 12.5, true, 5L), (s.Id, s.Cpu, s.NoLink, s.Traffic!.DayRx));
    }

    [Fact]
    public async Task DeniedOnlyByBotItself()
    {
        var denied = 0;
        using var bot = new FakeBot { Answer = _ => (401, "<html>proxy</html>") };
        var api = bot.Api(denied: () => denied++);
        Assert.Equal(401, (await Assert.ThrowsAsync<ApiError>(() => api.Servers())).Code);
        Assert.Equal(0, denied);
        bot.Answer = _ => (401, """{"error":"bad token"}""");
        await Assert.ThrowsAsync<ApiError>(() => api.Servers());
        Assert.Equal(1, denied);
    }

    [Fact]
    public async Task RedirectIsNotFollowed()   // токен не должен уйти на другой адрес
    {
        using var other = new FakeBot { Answer = _ => (200, "{}") };
        using var bot = new FakeBot { Answer = _ => (302, other.Url + "/x") };
        await Assert.ThrowsAsync<ApiError>(() => bot.Api().Servers());
        Assert.Empty(other.Requests);
    }

    [Fact]
    public async Task NoLinkIsCodeZero()
    {
        var bot = new FakeBot();
        var api = bot.Api();
        bot.Dispose();
        Assert.Equal(0, (await Assert.ThrowsAsync<ApiError>(() => api.Servers())).Code);
    }

    [Fact]
    public async Task KeepsLastReplyForOffline()
    {
        using var dir = new TempDir();
        using var bot = new FakeBot { Answer = _ => (200, """{"id":"ovh","title":"t","html":"<b>x</b>"}""") };
        var api = bot.Api(new Offline(dir.File("o"), "a"));
        await Assert.ThrowsAsync<NotSaved>(() => api.Saved().Card("ovh"));
        await api.Card("ovh");
        var saved = api.Saved();
        Assert.Equal("<b>x</b>", (await saved.Card("ovh")).Html);
        Assert.True(DateTimeOffset.Now - saved.SavedAt < TimeSpan.FromMinutes(1));
        await Assert.ThrowsAsync<NotSaved>(() => bot.Api(new Offline(dir.File("o"), "другой токен")).Saved().Card("ovh"));
        Offline.Wipe(dir.File("o"));
        await Assert.ThrowsAsync<NotSaved>(() => api.Saved().Card("ovh"));
        await api.Card("ovh");   // ответ после выхода на диск не попадает
        Assert.False(Directory.Exists(dir.File("o")));
    }
}

public class HtmlTests
{
    [Fact]
    public void StylesNestAndEntitiesDecode() => Assert.Equal(
        [new Span("a ", TextStyle.Bold), new Span("b", TextStyle.Bold | TextStyle.Italic), new Span(" <&> \n"), new Span("x  y", TextStyle.Code)],
        TgHtml.Parse("<b>a <i>b</i></b> &lt;&amp;&gt; \n<pre>x  y</pre>"));

    [Fact]
    public void OnlyHttpsLinks()
    {
        Assert.Equal([new Span("ok", Url: "https://a.b/?x=1&y=2"), new Span(" bad")],
            TgHtml.Parse("<a href=\"https://a.b/?x=1&amp;y=2\">ok</a> <a href=\"file:///c:/x.exe\">bad</a>"));
    }

    [Fact]
    public void BrokenHtmlStaysReadable() => Assert.Equal("a < b и c", TgHtml.Plain("a < b</i> <b>и c"));
}

public class NoteTests
{
    private static Note N(long id, string cat = "alert", string key = "", bool silent = false) =>
        new(id, 1000 + id, cat, "h" + id, Key: key, Silent: silent);

    [Fact]
    public void OkReplacesItsAlarm()
    {
        Assert.Equal(N(1, key: "ovh|disk:/").Tag, N(2, "ok", "ovh|disk:/").Tag);
        Assert.True(N(1, key: new string('я', 500)).Tag.Length <= 64);
        var p = ToastPlan.For([N(1, key: "k"), N(2, "ok", "k")], new HashSet<string>(), false);
        Assert.Equal([2], p.Show.Select(n => n.Id));
        Assert.Empty(p.Remove);
    }

    [Fact]
    public void HiddenOkStillRemovesAlarm()
    {
        Assert.Equal([N(2, "ok", "k").Tag], ToastPlan.For([N(2, "ok", "k")], new HashSet<string> { "ok" }, false).Remove);
        var paused = ToastPlan.For([N(1), N(2, "ok", "k")], new HashSet<string>(), true);
        Assert.Empty(paused.Show);
        Assert.Single(paused.Remove);
    }

    [Fact]
    public void ManyBecomeOne()
    {
        var p = ToastPlan.For([N(1), N(2), N(3), N(4, "report"), N(5, "ok", "z")], new HashSet<string>(), false);
        Assert.Empty(p.Show);
        Assert.Equal("5 новых сообщений, тревог: 3", p.Summary);
        Assert.Null(ToastPlan.For([N(1), N(2), N(3), N(4, "report")], new HashSet<string> { "report" }, false).Summary);
    }

    [Fact]
    public void ManyWithOkRemoveSolvedAlarms()   // иначе решённая тревога остаётся в центре уведомлений
    {
        var p = ToastPlan.For([N(1), N(2), N(3), N(4, "ok", "k"), N(5, "ok")], new HashSet<string>(), false);
        Assert.NotNull(p.Summary);
        Assert.Equal([N(4, "ok", "k").Tag], p.Remove);
    }

    [Fact]
    public void XmlIsSafeAndClickable()
    {
        var n = N(7) with { Head = "Диск </text> & \u0001", Text = new string('я', 399) + "😀😀", Silent = true, Links = [new("🛒 Заказать", "https://a.b/?x=1&y=2")] };
        var x = XElement.Parse(ToastXml.Build(n));
        Assert.Equal("Диск </text> & ", x.Descendants("text").First().Value);
        Assert.Equal("monitorpc://open?id=7", x.Attribute("launch")!.Value);
        Assert.Equal("https://a.b/?x=1&y=2", x.Descendants("action").Single().Attribute("arguments")!.Value);
        Assert.Equal("true", x.Element("audio")!.Attribute("silent")!.Value);
    }

    private static readonly Note Problem = N(7, key: "ovh|disk:/") with { Open = "alerts" };

    private static List<string> Actions(string xml) => XElement.Parse(xml).Descendants("action").Select(a => a.Attribute("content")!.Value).ToList();

    [Fact]
    public void ProblemHasButtonsAndStays()
    {
        var x = XElement.Parse(ToastXml.Build(Problem, new(true, "IM", "s")));
        Assert.Equal("reminder", x.Attribute("scenario")!.Value);
        Assert.Equal("ms-winsoundevent:Notification.IM", x.Element("audio")!.Attribute("src")!.Value);
        Assert.Equal(["✔ Принял", "💤 На час", "Закрыть"], Actions(x.ToString()));
        Assert.Equal(["Закрыть"], Actions(ToastXml.Build(Problem, new(true))));                       // токен только для просмотра
        Assert.Null(XElement.Parse(ToastXml.Build(Problem with { Silent = true }, new(true, "IM", "s"))).Attribute("scenario"));
        foreach (var n in new[] { Problem with { Cat = "ok" }, Problem with { Open = "logs" }, Problem with { Key = "" } })
            Assert.Empty(Actions(ToastXml.Build(n, new(true, "", "s"))));
        var links = Enumerable.Range(0, 5).Select(i => new Link("l" + i, "https://a.b/")).ToList();
        Assert.Equal(5, Actions(ToastXml.Build(Problem with { Links = links }, new(true, "", "s"))).Count);
    }

    [Fact]
    public void OnlySignedButtonsWork()   // ссылку monitorpc:// может открыть любая страница
    {
        var uri = ToastXml.ActUri("ack", 7, "секрет");
        Assert.Equal(("ack", 7L), ToastXml.ParseAct(uri, "секрет"));
        Assert.Null(ToastXml.ParseAct(uri, "другой"));
        Assert.Null(ToastXml.ParseAct(uri, ""));
        Assert.Null(ToastXml.ParseAct(uri.Replace("id=7", "id=8"), "секрет"));
        Assert.Null(ToastXml.ParseAct(uri.Replace("op=ack", "op=snooze"), "секрет"));
        Assert.Null(ToastXml.ParseAct("monitorpc://act?op=ack&id=7", "секрет"));
        Assert.Null(ToastXml.ParseAct(ToastXml.ActUri("reboot", 7, "секрет"), "секрет"));
        Assert.Null(ToastXml.ParseOpen(uri));
        Assert.False(ToastXml.IsAct("monitorpc://open?id=7"));
    }

    [Fact]
    public void OpensOnlyOwnLinks()
    {
        Assert.Equal((7L, null), ToastXml.ParseOpen("monitorpc://open?id=7"));
        Assert.Equal((null, "notes"), ToastXml.ParseOpen("monitorpc://open/?screen=notes"));
        Assert.Null(ToastXml.ParseOpen("monitorpc://reboot?id=7"));
        Assert.Null(ToastXml.ParseOpen("https://open?id=7"));
        Assert.Null(ToastXml.ParseOpen("--tray"));
    }

    [Fact]
    public void HistorySurvivesRestartWithoutDuplicates()
    {
        using var dir = new TempDir();
        var s = new NoteStore(dir.File("notes.json"));
        Assert.Equal(2, s.Add([N(1), N(2)]).Count);
        Assert.Equal([3], s.Add([N(2), N(3)]).Select(n => n.Id));
        Assert.Equal([3, 2, 1], new NoteStore(dir.File("notes.json")).All.Select(n => n.Id));
        File.WriteAllText(dir.File("notes.json"), "{битый");
        Assert.Empty(new NoteStore(dir.File("notes.json")).All);
        Assert.Equal("{битый", File.ReadAllText(dir.File("notes.json.bad")));
    }

    [Fact]
    public async Task BusyFileIsNotTakenForEmpty()   // антивирус держит файл: история не должна стереться
    {
        using var dir = new TempDir();
        new NoteStore(dir.File("notes.json")).Add([N(1)]);
        var hold = new FileStream(dir.File("notes.json"), FileMode.Open, FileAccess.ReadWrite, FileShare.None);
        var read = Task.Run(() => new NoteStore(dir.File("notes.json")).All);
        await Task.Delay(300);
        hold.Dispose();
        Assert.Single(await read);
    }
}

public class FeedTests
{
    private long? _last;
    private readonly List<Note> _got = [];

    private Feed Make(FakeBot bot) => new(bot.Api(), () => _last, v => _last = v, _got.AddRange);

    [Fact]
    public async Task FirstTimeOnlyNumberThenNew()
    {
        using var bot = new FakeBot();
        var feed = Make(bot);
        bot.Answer = p => p == "GET /events" ? (200, """{"events":[],"last":41,"more":false,"reset":false}""") : (500, "{}");
        await feed.Step();
        Assert.Equal((41L, FeedState.Ok), (_last!.Value, feed.State));
        Assert.Empty(_got);
        bot.Answer = p => p == "GET /events?after=41"
            ? (200, """{"events":[{"id":42,"ts":1.5,"silent":true,"head":"🔴 Диск","cat":"alert","key":"disk:/","links":[{"text":"x","url":"file:///x"}]}],"last":43,"more":true}""")
            : (200, """{"events":[{"id":43,"ts":2,"silent":false,"head":"ok","cat":"новый вид"}],"last":43,"more":false}""");
        await feed.Step();
        Assert.Equal([42, 43], _got.Select(n => n.Id));
        Assert.True(_got[0].Silent);
        Assert.Empty(_got[0].Links!);
        Assert.Equal("alert", _got[1].Cat);
        Assert.Equal(43, _last);
    }

    [Fact]
    public async Task ResetStartsFromNewNumber()
    {
        _last = 900;
        using var bot = new FakeBot { Answer = _ => (200, """{"events":[],"last":3,"more":false,"reset":true}""") };
        await Make(bot).Step();
        Assert.Equal(3, _last);
    }

    [Fact]
    public async Task OldBotComparesAlerts()
    {
        var alerts = """{"alerts":[{"key":"a","server":"ovh","text":"было"}]}""";
        using var bot = new FakeBot();
        bot.Answer = p => p == "GET /alerts" ? (200, alerts) : (404, """{"error":"not found"}""");
        var feed = Make(bot);
        await feed.Step();
        Assert.Equal(FeedState.OldBot, feed.State);
        Assert.Empty(_got);
        alerts = """{"alerts":[{"key":"b","server":"local","text":"<b>новое</b>"}]}""";
        await feed.Step();
        Assert.Equal([("alert", "новое", "b"), ("ok", "✅ Снова в норме: было", "a")], _got.Select(n => (n.Cat, n.Head, n.Key)));
        Assert.NotEqual(_got[0].Id, _got[1].Id);
    }

    [Fact]
    public async Task SlowsDownWithoutLinkAndStopsWhenDenied()
    {
        using var bot = new FakeBot { Answer = _ => (500, "{}") };
        var feed = Make(bot);
        Assert.Equal(30, feed.Pause.TotalSeconds);
        var pauses = new List<double>();
        for (var i = 0; i < 4; i++) { await feed.Step(); pauses.Add(feed.Pause.TotalMinutes); }
        Assert.Equal([1, 2, 5, 5], pauses);
        Assert.Equal(FeedState.NoLink, feed.State);
        bot.Answer = _ => (401, """{"error":"bad token"}""");
        feed.Wake();
        await feed.Run(CancellationToken.None).WaitAsync(TimeSpan.FromSeconds(10));
        Assert.Equal(FeedState.Denied, feed.State);
    }

    [Fact]
    public async Task ProxyPageDoesNotStopFeed()   // 401 от страницы входа в Wi-Fi: токен ещё годен
    {
        using var bot = new FakeBot { Answer = _ => (401, "<html>login</html>") };
        var feed = Make(bot);
        await feed.Step();
        Assert.Equal(FeedState.NoLink, feed.State);
        Assert.DoesNotContain("токен", feed.Error);
    }
}

public class FmtTests
{
    [Fact]
    public void Texts()
    {
        Assert.Equal("1.5 КБ", Fmt.Bytes(1536));
        Assert.Equal("2.0 ТБ", Fmt.Bytes(2L << 40));
        Assert.Equal(["1 я", "2 ю", "5 й", "11 й", "21 я", "112 й"], new[] { 1, 2, 5, 11, 21, 112 }.Select(n => $"{n} {Fmt.Plural(n, "я", "ю", "й")}"));
        var f = new Fleet([new(Id: "a", All: 3, Security: 1), new(Id: "b", Error: "x"), new(Id: "c")]);
        Assert.Equal("Ждут обновлений: 1 из 3 · Нет связи: 1".ToLower(), f.Summary.ToLower());
        Assert.Equal("Обновлений: 3, из них безопасности: 1", f.Servers![0].State);
    }
}
