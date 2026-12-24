using Velopack;
using Velopack.Sources;

namespace Monitor.Win;

/// <summary>Обновление из постоянного выпуска win-latest на GitHub (без api.github.com: там лимит запросов).</summary>
public class Updates
{
    public const string Source = AppInfo.Repo + "/releases/download/win-latest/";

    private readonly UpdateManager _manager = new(new SimpleWebSource(Source));

    public UpdateInfo? Found { get; private set; }
    public DateTimeOffset? CheckedAt { get; private set; }
    public bool Installed => _manager.IsInstalled;

    /// <summary>Есть ли новая версия. Сеть может не ответить — исключение.</summary>
    public async Task<bool> Check()
    {
        if (!Installed) return false;
        Found = await _manager.CheckForUpdatesAsync();
        CheckedAt = DateTimeOffset.Now;
        return Found != null;
    }

    /// <summary>Скачать (контрольную сумму сверяет Velopack), закрыть приложение, поставить и открыть снова.</summary>
    public async Task Install(Action<int> progress, Action beforeExit)
    {
        var info = Found ?? throw new InvalidOperationException("Нет обновления");
        await _manager.DownloadUpdatesAsync(info, progress);
        beforeExit();
        _manager.ApplyUpdatesAndRestart(info.TargetFullRelease);
    }
}
