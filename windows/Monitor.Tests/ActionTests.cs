using Monitor.Core;
using Xunit;

namespace Monitor.Tests;

public class ActionTests
{
    [Fact]
    public async Task PreparesConfirmsAndWaits()
    {
        var asked = 0;
        using var bot = new FakeBot
        {
            Answer = p => p switch
            {
                "POST /actions/prepare?server=s2&kind=ctr&arg=shop%20bot" => (200, """{"token":"t1","html":"<b>server-2</b>?","two_step":false}"""),
                "POST /actions/confirm?token=t1" => (200, """{"job":"t1","state":"running","desc":"перезапуск"}"""),
                "GET /actions/job?id=t1" => ++asked < 3 ? (200, """{"state":"running","ok":null,"html":""}""") : (200, """{"state":"done","ok":true,"html":"✅"}"""),
                _ => (404, "{}"),
            },
        };
        var api = bot.Api();
        var p = await api.Prepare("s2", "ctr", "shop bot");
        Assert.Equal(("t1", false), (p.Token, p.TwoStep));
        var c = await api.Confirm(p.Token!);
        Assert.Equal(("t1", 0), (c.Job, c.Stage));
        Assert.Equal(new Job("done", true, "✅"), await api.WaitJob(c.Job!, pauseMs: 1));
    }

    [Fact]
    public async Task RebootNeedsSecondStep()
    {
        using var bot = new FakeBot { Answer = p => p.EndsWith("&step=2") ? (200, """{"job":"t"}""") : (200, """{"stage":2,"html":"Точно?"}""") };
        Assert.Equal((2, null), await Step(false));
        Assert.Equal((0, "t"), await Step(true));
        async Task<(int, string?)> Step(bool second) { var c = await bot.Api().Confirm("t", second); return (c.Stage, c.Job); }
    }

    [Fact]
    public async Task LostLinkIsNotEndless()   // сервер ушёл в перезагрузку
    {
        using var bot = new FakeBot { Answer = _ => (404, """{"error":"no such job"}""") };
        Assert.Null(await bot.Api().WaitJob("t", pauseMs: 1));
        Assert.Equal(5, bot.Requests.Count);
    }

    [Fact]
    public async Task RefusedActionIsNotRepeated()
    {
        using var bot = new FakeBot { Answer = _ => (410, """{"error":"устарело"}""") };
        var e = await Assert.ThrowsAsync<ApiError>(() => bot.Api().Confirm("t"));
        Assert.Equal(("устарело", 1), (e.Message, bot.Requests.Count));
    }

    [Theory]
    [InlineData("""{"enabled":true,"allowed":true}""", null)]
    [InlineData("""{"enabled":true,"allowed":false}""", "/app full")]
    [InlineData("""{"enabled":false,"allowed":true}""", "config.yaml")]
    public async Task ExplainsWhyNoActions(string body, string? part)
    {
        using var bot = new FakeBot { Answer = _ => (200, body) };
        var why = await bot.Api().WhyNoActions();
        if (part == null) Assert.Null(why); else Assert.Contains(part, why);
    }

    [Fact]
    public async Task ReadOnlyTokenIsExplained()
    {
        using var bot = new FakeBot { Answer = _ => (403, """{"error":"this token is read-only: /app full NAME"}""") };
        Assert.Contains("/app full", (await Assert.ThrowsAsync<ApiError>(() => bot.Api().AlertOp("ackall"))).Message);
    }

    [Fact]
    public async Task AlertOperations()
    {
        using var bot = new FakeBot { Answer = _ => (200, """{"ok":true,"note":"Принято"}""") };
        Assert.Equal("Принято", await bot.Api().AlertOp("snooze", "s3|ctr:a&b", "3600"));
        await bot.Api().AlertOp("mute", sec: "off");
        Assert.Equal(["POST /alerts/snooze?key=s3%7Cctr%3Aa%26b&sec=3600", "POST /alerts/mute?sec=off"], bot.Requests);
    }

    [Fact]
    public async Task SpeedTest()
    {
        using var bot = new FakeBot { Answer = p => p.StartsWith("GET") ? (200, """{"targets":[{"index":0,"name":"Cloudflare"}]}""") : (200, """{"ok":true,"html":"1 Гбит/с"}""") };
        var t = (await bot.Api().SpeedTargets("s2")).Targets!.Single();
        Assert.Equal("1 Гбит/с", (await bot.Api().Speed("s2", t.Index)).Html);
        Assert.Equal(["GET /servers/s2/speed", "POST /servers/s2/speed?target=0"], bot.Requests);
    }

    [Fact]
    public async Task ProcessesAndKill()
    {
        using var bot = new FakeBot { Answer = p => p.StartsWith("GET") ? (200, """{"html":"x","items":[{"pid":7,"name":"node","cpu":1.5,"mem":2,"kill":"7-90"},{"pid":1,"name":"systemd","kill":null}]}""") : (200, """{"token":"t"}""") };
        var items = (await bot.Api().Procs("s2", "cpu")).Items!;
        Assert.Equal(new ProcItem(7, "node", 1.5, 2, "7-90"), items[0]);
        Assert.Null(items[1].Kill);
        await bot.Api().Prepare("s2", "kill", items[0].Kill!);
        Assert.Equal("POST /actions/prepare?server=s2&kind=kill&arg=7-90", bot.Requests[1]);
        bot.Answer = _ => (200, """{"html":"x"}""");   // бот старой версии
        Assert.Null((await bot.Api().Procs("s2", "cpu")).Items);
    }

    [Fact]
    public async Task ActionsNeverRunFromSavedData()
    {
        using var dir = new TempDir();
        using var bot = new FakeBot { Answer = _ => (200, "{}") };
        var saved = bot.Api(new Offline(dir.Path, "t")).Saved();
        await Assert.ThrowsAsync<NotSaved>(() => saved.Prepare("local", "reboot"));
        Assert.Empty(bot.Requests);
    }
}
