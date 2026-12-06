using System.Diagnostics;
using System.Globalization;

namespace Votchina.Tests;

/// <summary>
/// Процессы по pid для тестов скриптов (досмотр ctrlc 06.12). Убить того, кто уже вышел, — понятный красный, а не
/// ArgumentException из Process.GetProcessById. Дети процесса — чтобы убрать сирот и ждать их выхода событием, а не
/// паузой: «ничего не случилось» после паузы под нагрузкой не краснеет, а слепнет.
/// </summary>
static class Procs
{
    /// <summary>Процесс с этим pid ещё жив.</summary>
    public static bool Alive(int pid)
    {
        try
        {
            using var p = Process.GetProcessById(pid);
            return !p.HasExited;
        }
        catch (ArgumentException)
        {
            return false;
        }
    }

    /// <summary>Убить pid (SIGKILL). Процесса уже нет — красный: тест ждал его живым.</summary>
    public static void Kill(int pid, string what)
    {
        Process? p = null;
        try { p = Process.GetProcessById(pid); }
        catch (ArgumentException) { }
        Assert.True(p is not null, $"{what}: pid {pid} уже вышел, а тест ждал его живым");
        using (p) p!.Kill();
    }

    /// <summary>Убрать, если ещё жив, — уборка после теста; кто уже вышел, тот и убран.</summary>
    public static void KillIfAlive(int pid)
    {
        try
        {
            using var p = Process.GetProcessById(pid);
            p.Kill();
        }
        catch (ArgumentException) { }
    }

    /// <summary>Прямые дети pid (/usr/bin/pgrep -P); нет детей — пусто.</summary>
    public static int[] Children(int pid)
    {
        using var p = Process.Start(new ProcessStartInfo("/usr/bin/pgrep", ["-P", pid.ToString(CultureInfo.InvariantCulture)]) { RedirectStandardOutput = true })!;
        var output = p.StandardOutput.ReadToEndAsync();
        Assert.True(p.WaitForExit(30_000) && output.Wait(30_000), $"pgrep -P {pid} висит");
        return [.. output.Result.Split('\n', StringSplitOptions.RemoveEmptyEntries).Select(s => int.Parse(s, CultureInfo.InvariantCulture))];
    }

    /// <summary>Ждать условия не дольше ms — событие, а не пауза: проверка раз в 20 мс, по сроку — красный с причиной.</summary>
    public static void Until(Func<bool> ok, int ms, string what)
    {
        var sw = Stopwatch.StartNew();
        while (!ok())
        {
            Assert.True(sw.ElapsedMilliseconds < ms, what);
            Thread.Sleep(20);
        }
    }
}
