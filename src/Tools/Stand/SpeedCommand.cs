using System.Diagnostics;
using System.Globalization;
using System.Text;
using Votchina.Core;
using Votchina.Core.Balance;
using Votchina.Core.Sim;

namespace Votchina.Tools.Stand;

/// <summary>
/// Скорость ядра — проба плана «Скорость ядра» (этапы 0б–1; заявка ядра «карты, скорость, вход»): постоянные карты
/// (зёрна 1…N) × D суток на каждом размере карты, в одну нить — время и тиков в секунду. Это замер, а не проверка: время
/// зависит от машины и от того, холодная она или горячая (Air без вентилятора), поэтому вердикта нет, порог — в плане.
/// До замера — разгон (полсекунды, не в счёт): первый размер не платит за JIT. Итог — и в reports/latest/speed.txt.
/// </summary>
public static class SpeedCommand
{
    public const string Usage = "./stand.sh speed [карт] [суток] — по умолчанию 50 карт × 30 суток на каждом размере карты"; // не из таблиц: проба плана «Скорость ядра»

    /// <summary>reportDir — куда положить speed.txt; null — никуда (тесты).</summary>
    public static int Run(string root, IReadOnlyList<string> args, TextWriter output, TextWriter error, string? reportDir)
    {
        if (args.Count > 2 || !Positive(args, 0, 50, out int maps) || !Positive(args, 1, 30, out int days))
        {
            error.WriteLine(Usage);
            return 2;
        }
        if (CoreArgs.Tables(root, error) is not { } b) return 2;
        var sb = new StringBuilder();
        sb.Append(CultureInfo.InvariantCulture, $"скорость ядра · {DateTime.Now:dd.MM.yyyy HH:mm} · таблицы {b.Fingerprint} · ")
          .Append(CultureInfo.InvariantCulture, $"{RuWords.Count(maps, "карта", "карты", "карт")} × {RuWords.Count(days, "сутки", "суток", "суток")} на размер, одна нить\n");
        Warm(b);
        foreach (var (name, cells) in CoreArgs.Sizes(b))
            sb.Append(Measure(b, name, cells, maps, days)).Append('\n');
        output.Write(sb);
        if (reportDir is not null)
        {
            Directory.CreateDirectory(reportDir);
            File.WriteAllText(Path.Combine(reportDir, "speed.txt"), sb.ToString());
        }
        return 0;
    }

    static string Measure(BalanceData b, string name, int cells, int maps, int days)
    {
        var gen = new Stopwatch();
        var run = new Stopwatch();
        long ticks = 0;
        for (int seed = 1; seed <= maps; seed++)
        {
            gen.Start();
            var g = Game.New(b, new Settings((ulong)seed, cells, Season.Spring));
            gen.Stop();
            long n = checked((long)days * g.Clock.DayTicks);
            run.Start();
            g.Advance(n);
            run.Stop();
            ticks += n;
        }
        double perSecond = ticks / Math.Max(run.Elapsed.TotalSeconds, 1e-9);
        return $"  {name} {cells}×{cells}: {Ru.Num((gen.Elapsed + run.Elapsed).TotalSeconds, 2)} с — карты {Ru.Num(gen.Elapsed.TotalSeconds, 2)} с, " +
               $"ход {Ru.Num(run.Elapsed.TotalSeconds, 2)} с; тиков в секунду {Ru.Num(perSecond, 0)}";
    }

    /// <summary>
    /// Разгон до замера, не в счёт: полсекунды хода и карт всех размеров на зёрнах вне замера. За это время JIT доводит
    /// горячий код до второго уровня; сутки разгона не хватало — первый размер шёл вдвое медленнее остальных.
    /// </summary>
    static void Warm(BalanceData b)
    {
        var sw = Stopwatch.StartNew();
        for (ulong seed = 1_000_000; sw.Elapsed < TimeSpan.FromSeconds(0.5); seed++)
            foreach (var (_, cells) in CoreArgs.Sizes(b))
            {
                var g = Game.New(b, new Settings(seed, cells, Season.Spring));
                for (int d = 0; d < 30 && sw.Elapsed < TimeSpan.FromSeconds(0.5); d++) g.Advance(g.Clock.DayTicks);
            }
    }

    static bool Positive(IReadOnlyList<string> args, int i, int fallback, out int v)
    {
        v = fallback;
        return i >= args.Count || (int.TryParse(args[i], NumberStyles.None, CultureInfo.InvariantCulture, out v) && v > 0);
    }
}
