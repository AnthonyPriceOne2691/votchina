using System.Diagnostics;
using System.Runtime.InteropServices;

namespace Votchina.Tests;

/// <summary>
/// Ctrl-C в тестах скриптов доходит до sh (досмотр ctrlc 06.12). Прогон, запущенный через «&amp;» из sh без управления
/// заданиями, получает SIGINT «игнорировать», и это наследуют все потомки — через dotnet и Process.Start тоже: .NET на
/// игнорированный SIGINT своего обработчика не ставит, чтобы дети его не потеряли. Сигнал, игнорированный при входе,
/// неинтерактивный sh перехватить не может: trap 'exit 130' INT у stand.sh молчит, и тесты Ctrl-C краснели «ждали 130,
/// вышло 0» не по вине скрипта. Сброс — до первого скрипта теста (<see cref="StandScriptTests"/>), проба — перед каждым Ctrl-C.
/// </summary>
static class ShellSignals
{
    const int SigInt = 2;
    const nint SigDfl = 0, SigIgn = 1;

    [DllImport("libc", EntryPoint = "signal")]
    static extern nint Signal(int sig, nint handler);

    /// <summary>
    /// sh, запущенный сейчас из прогона, ставит ловушку INT: «trap 'exit 7' INT; trap» её печатает. sh, у которого INT
    /// игнорирован с входа, ловушку молча не ставит и печатает пусто (сверено с /bin/sh, bash 3.2: тогда и Ctrl-C его не
    /// останавливает). Ответ сразу — без сигнала и без ожидания.
    /// </summary>
    public static bool ShTrapsInt()
    {
        var psi = new ProcessStartInfo("/bin/sh", ["-c", "trap 'exit 7' INT; trap"]) { RedirectStandardOutput = true, RedirectStandardError = true };
        using var p = Process.Start(psi)!;
        var output = p.StandardOutput.ReadToEndAsync();
        var err = p.StandardError.ReadToEndAsync();
        Assert.True(p.WaitForExit(30_000) && output.Wait(30_000) && err.Wait(30_000), "проба ловушки INT: sh висит");
        Assert.Equal(0, p.ExitCode, "проба ловушки INT: " + err.Result);
        return output.Result.Contains("exit 7", StringComparison.Ordinal);
    }

    /// <summary>
    /// SIGINT у прогона «игнорировать» — вернуть обработку по умолчанию: скрипты, что тест запустит дальше, ловят Ctrl-C
    /// своей ловушкой. Не игнорирован — не трогаем: тогда на нём обработчик самого .NET.
    /// </summary>
    public static void LetShTrapInt()
    {
        if (!ShTrapsInt()) Signal(SigInt, SigDfl);
    }

    /// <summary>SIGINT «игнорировать», как у команды через «&amp;» в sh без управления заданиями, — для подсадки пробы.</summary>
    public static void IgnoreInt() => Signal(SigInt, SigIgn);
}
