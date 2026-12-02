using System.Diagnostics;
using System.Globalization;
using System.Text;
using Votchina.Core;
using Votchina.Core.Balance;
using Votchina.Core.Maps;
using Votchina.Core.Sim;

namespace Votchina.Tools.Stand;

/// <summary>
/// Скорость ядра — проба плана «Скорость ядра» (этапы 0б–1; заявка ядра «карты, скорость, вход»): постоянные карты
/// (зёрна 1…N) × D суток на каждом размере карты, в одну нить — время и тиков в секунду, лучшее из нескольких повторов
/// (разброс замера на студии — до двух раз). Это замер, а не суд: время зависит от машины, холодная она или горячая (Air
/// без вентилятора), поэтому вердикта по времени нет, а порог — строкой из плана. Нечестная карта — «мимо» и код 1:
/// иначе замер спрятал бы поломку генератора. До замера — разгон полсекунды, не в счёт. Итог — и в reports/latest/speed.txt;
/// последний такой файл целиком идёт в owner.md разделом «Скорость ядра — последний замер».
/// </summary>
public static class SpeedCommand
{
    public const string Usage = "./stand.sh speed [карт] [суток] [повторов] — по умолчанию 50 карт × 30 суток, 3 повтора на каждом размере карты"; // не из таблиц: проба плана «Скорость ядра»

    /// <summary>Проба плана («Скорость ядра»): карт, суток и повторов по умолчанию; меньше — в итоге «проба».</summary>
    public const int Maps = 50, Days = 30, Repeats = 3; // не из таблиц: проба плана «Скорость ядра»

    /// <summary>Замер одного повтора на размере: таблицы, клеток, карт, суток, куда писать нечестные карты.</summary>
    public delegate Sample Measurer(BalanceData b, int cells, int maps, int days, List<string> dishonest);

    /// <summary>reportDir — куда положить speed.txt; null — никуда (тесты). measure — подмена замера в тестах: с ней разгона нет, греть нечего.</summary>
    public static int Run(string root, IReadOnlyList<string> args, TextWriter output, TextWriter error, string? reportDir, Measurer? measure = null)
    {
        bool real = measure is null;
        measure ??= Measure;
        if (args.Count > 3 || !Positive(args, 0, Maps, out int maps) || !Positive(args, 1, Days, out int days) || !Positive(args, 2, Repeats, out int repeats))
        {
            error.WriteLine(Usage);
            return 2;
        }
        if (CoreArgs.Tables(root, error) is not { } b) return 2;
        var sb = new StringBuilder();
        sb.Append(Runs.Header(Runs.Speed, b.Fingerprint))
          .Append(CultureInfo.InvariantCulture, $"{RuWords.Count(maps, "карта", "карты", "карт")} × {RuWords.Count(days, "сутки", "суток", "суток")} на размер, одна нить, ")
          .Append(CultureInfo.InvariantCulture, $"лучшее из {RuWords.Count(repeats, "повтора", "повторов", "повторов")}\n")
          .Append("  порог плана: ").Append(PlanLine(root)).Append('\n');
        if (real) Warm(b);
        var dishonest = new List<string>();
        var totals = new List<string>();
        foreach (var (name, cells) in CoreArgs.Sizes(b))
        {
            var best = Best(Enumerable.Range(0, repeats).Select(_ => measure(b, cells, maps, days, dishonest)).ToList());
            double perSecond = best.Ticks / Math.Max(best.Run.TotalSeconds, 1e-9);
            sb.Append(CultureInfo.InvariantCulture, $"  {name} {cells}×{cells}: {Ru.Num((best.Gen + best.Run).TotalSeconds, 2)} с — карты {Ru.Num(best.Gen.TotalSeconds, 2)} с, ")
              .Append(CultureInfo.InvariantCulture, $"ход {Ru.Num(best.Run.TotalSeconds, 2)} с; тиков в секунду {Ru.Num(perSecond, 0)}\n");
            totals.Add($"{name} {Ru.Num((best.Gen + best.Run).TotalSeconds, 2)} с");
        }
        var bad = dishonest.Distinct(StringComparer.Ordinal).ToList();
        foreach (string d in bad) sb.Append("  мимо: ").Append(d).Append('\n');
        // строка итога — для шапки сводки (Runs): время по размерам, объём замера (меньше пробы плана — «проба»), карты
        bool probe = maps < Maps || days < Days || repeats < Repeats;
        sb.Append(CultureInfo.InvariantCulture, $"итог: {string.Join(", ", totals)}; {RuWords.Count(maps, "карта", "карты", "карт")} × {RuWords.Count(days, "сутки", "суток", "суток")}, ")
          .Append(CultureInfo.InvariantCulture, $"лучшее из {repeats}{(probe ? $" — проба, не {Maps} × {Days} × {Repeats}" : "")}; ")
          .Append(bad.Count == 0 ? "карты честные\n" : $"нечестных карт {bad.Count} — мимо\n");
        output.Write(sb);
        if (reportDir is not null) Runs.Write(reportDir, Runs.Speed, sb.ToString());
        return dishonest.Count == 0 ? 0 : 1;
    }

    /// <summary>Один повтор замера на размере: время карт, время хода, тиков.</summary>
    public readonly record struct Sample(TimeSpan Gen, TimeSpan Run, long Ticks);

    /// <summary>Лучший повтор — с наименьшим общим временем: разброс на студии до двух раз, лучший ближе к машине без помех.</summary>
    public static Sample Best(IEnumerable<Sample> samples) => samples.MinBy(m => m.Gen + m.Run);

    /// <summary>Настоящий замер: зёрна 1…maps, у каждой карты days суток хода.</summary>
    public static Sample Measure(BalanceData b, int cells, int maps, int days, List<string> dishonest)
    {
        var gen = new Stopwatch();
        var run = new Stopwatch();
        long ticks = 0;
        for (int seed = 1; seed <= maps; seed++)
        {
            gen.Start();
            Game g;
            try { g = Game.New(b, new Settings((ulong)seed, cells, Season.Spring)); }
            catch (DishonestMapException e)
            {
                gen.Stop();
                dishonest.Add($"карта по зерну {seed}, {cells}×{cells} нечестная — {e.Message}");
                continue;
            }
            gen.Stop();
            long n = checked((long)days * g.Clock.DayTicks);
            run.Start();
            g.Advance(n);
            run.Stop();
            ticks += n;
        }
        return new(gen.Elapsed, run.Elapsed, ticks);
    }

    /// <summary>Порог из плана — строка таблицы «| Скорость ядра | … |»: число живёт в документе, а не в коде.</summary>
    static string PlanLine(string root)
    {
        string plan = Path.Combine(root, "docs", "план.md");
        string? row = File.Exists(plan) ? File.ReadLines(plan).FirstOrDefault(l => l.StartsWith("| Скорость ядра |", StringComparison.Ordinal)) : null;
        string[] cells = row?.Split('|', StringSplitOptions.TrimEntries | StringSplitOptions.RemoveEmptyEntries) ?? [];
        return cells.Length >= 3 ? $"{cells[2]} (план, «Скорость ядра», этапы {cells[1]})" : "не найден — в плане нет строки «| Скорость ядра |»";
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
                Game g;
                try { g = Game.New(b, new Settings(seed, cells, Season.Spring)); }
                catch (DishonestMapException) { continue; } // разгон: нечестное зерно вне замера пропускаем
                for (int d = 0; d < 30 && sw.Elapsed < TimeSpan.FromSeconds(0.5); d++) g.Advance(g.Clock.DayTicks);
            }
    }

    static bool Positive(IReadOnlyList<string> args, int i, int fallback, out int v)
    {
        v = fallback;
        return i >= args.Count || (int.TryParse(args[i], NumberStyles.None, CultureInfo.InvariantCulture, out v) && v > 0);
    }
}
