using System.Windows;
using System.Windows.Interop;
using Monitor.Core;
using Windows.Security.Credentials.UI;

namespace Monitor.Win;

/// <summary>Windows Hello (лицо, отпечаток, PIN) перед действиями на сервере: за разблокированный ПК мог сесть кто угодно.
/// Удачная проверка действует пять минут.</summary>
public static class Hello
{
    private const long KeepMs = 5 * 60_000;
    private static long? _okAt;

    /// <summary>Почему Hello нельзя спросить, или null — можно.</summary>
    public static async Task<string?> Unavailable()
    {
        try
        {
            return await UserConsentVerifier.CheckAvailabilityAsync() switch
            {
                UserConsentVerifierAvailability.Available => null,
                UserConsentVerifierAvailability.DisabledByPolicy => "Windows Hello запрещён настройками этого ПК",
                UserConsentVerifierAvailability.DeviceBusy => "Windows Hello сейчас занят",
                _ => "Windows Hello на этом ПК не настроен",
            };
        }
        catch (Exception e)
        {
            Log.Write("Windows Hello: " + e.Message);
            return "Windows Hello не отвечает";
        }
    }

    /// <summary>Спросить, если это включено. null — можно продолжать, иначе — почему нет.</summary>
    public static async Task<string?> Check(Window owner, Settings s)
    {
        if (s.Hello == false || Environment.TickCount64 - _okAt < KeepMs) return null;
        if (await Unavailable() is { } no) return s.Hello == null ? null : no + ". Проверку можно выключить в «Настройках».";
        return await Ask(owner, "Подтвердите действие на сервере");
    }

    public static async Task<string?> Ask(Window owner, string message)
    {
        try
        {
            var r = await UserConsentVerifierInterop.RequestVerificationForWindowAsync(new WindowInteropHelper(owner).Handle, message);
            if (r != UserConsentVerificationResult.Verified) return "Windows Hello не подтвердил, что это вы.";
            _okAt = Environment.TickCount64;
            return null;
        }
        catch (Exception e)
        {
            Log.Write("Windows Hello: " + e.Message);
            return "Windows Hello не сработал: " + e.Message;
        }
    }
}
