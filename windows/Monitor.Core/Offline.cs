using System.Security.Cryptography;
using System.Text;

namespace Monitor.Core;

/// <summary>Ответа на этот запрос на ПК ещё нет.</summary>
public class NotSaved : Exception;

public record SavedReply(byte[] Body, DateTimeOffset At);

/// <summary>Последние удачные ответы бота на диске: экран сразу показывает их при открытии и остаётся с ними без связи.
/// Имена файлов зависят от токена: после нового подключения чужие данные не всплывут.</summary>
public class Offline(string dir, string account)
{
    private const int MaxFiles = 80;
    private static readonly TimeSpan MaxAge = TimeSpan.FromDays(7);
    private static readonly Lock Gate = new();
    private static int _epoch;
    private readonly int _born = _epoch;

    private string FileOf(string path) =>
        Path.Combine(dir, Convert.ToHexStringLower(SHA256.HashData(Encoding.UTF8.GetBytes(account + "\n" + path))));

    public void Put(string path, byte[] body)
    {
        lock (Gate)
        {
            if (_born != _epoch) return;   // ответ пришёл уже после выхода — на диске он не остаётся
            try
            {
                Directory.CreateDirectory(dir);
                Files.WriteAtomic(FileOf(path), body);
                foreach (var f in new DirectoryInfo(dir).GetFiles().OrderByDescending(f => f.LastWriteTimeUtc).Skip(MaxFiles))
                    f.Delete();
            }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
        }
    }

    public SavedReply Get(string path)
    {
        lock (Gate)
        {
            var f = new FileInfo(FileOf(path));
            if (!f.Exists || DateTime.UtcNow - f.LastWriteTimeUtc > MaxAge) throw new NotSaved();
            try { return new SavedReply(File.ReadAllBytes(f.FullName), f.LastWriteTimeUtc); }
            catch (IOException) { throw new NotSaved(); }
        }
    }

    /// <summary>Выход или новое подключение: стереть всё сохранённое.</summary>
    public static void Wipe(string dir)
    {
        lock (Gate)
        {
            _epoch++;
            try { if (Directory.Exists(dir)) Directory.Delete(dir, recursive: true); }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
        }
    }
}

public static class Files
{
    /// <summary>Через временный файл: оборвётся запись — прежний файл цел.</summary>
    public static void WriteAtomic(string path, byte[] body)
    {
        var tmp = path + ".tmp";
        File.WriteAllBytes(tmp, body);
        File.Move(tmp, path, overwrite: true);
    }
}
