using System.Globalization;
using System.Text;
using Votchina.Core;
using Votchina.Core.Balance;
using Votchina.Core.Maps;

namespace Votchina.Tools.Stand;

/// <summary>
/// Честность карт — проверка слоя 1 (заявка ядра «карты, скорость, вход»; механика 3.5 обещает 1000 зёрен × 3 размера,
/// а тесты ядра берут по 50): на каждой карте Honesty.Check ядра, и признак честности в отчёте генератора с ним сходится.
/// Нечестная карта — «мимо» с зерном, размером и строками честности, код 1. Отдельная команда: прогон — секунды, для
/// check «за секунды» долго. В отчёт — среднее и худшее число попыток генератора (MapReport.Attempts) и сколько карт
/// вышло не с первой. Итог — и в reports/latest/maps.txt, оттуда разделом в owner.md.
/// </summary>
public static class MapsCommand
{
    public const string Usage = "./stand.sh maps [зёрен] — по умолчанию 1000 зёрен на каждом размере карты, край north"; // не из таблиц: механика 3.5
    public const string Region = "north";

    /// <summary>Сколько строк «мимо» печатать подряд; остальные — числом.</summary>
    const int ShowMisses = 30;

    public static int Run(string root, IReadOnlyList<string> args, TextWriter output, TextWriter error, string? reportDir)
    {
        int seeds = 1000;
        if (args.Count > 1 || (args.Count == 1 && (!int.TryParse(args[0], NumberStyles.None, CultureInfo.InvariantCulture, out seeds) || seeds <= 0)))
        {
            error.WriteLine(Usage);
            return 2;
        }
        if (CoreArgs.Tables(root, error) is not { } b) return 2;
        var sb = new StringBuilder();
        sb.Append(CultureInfo.InvariantCulture, $"честность карт · {DateTime.Now:dd.MM.yyyy HH:mm} · таблицы {b.Fingerprint} · ")
          .Append(CultureInfo.InvariantCulture, $"{RuWords.Count(seeds, "зерно", "зерна", "зёрен")} на размер, край {Region}\n");
        var misses = new List<string>();
        int all = 0;
        foreach (var (name, cells) in CoreArgs.Sizes(b))
        {
            int honest = 0;
            var attempts = new List<int>(seeds);
            for (int seed = 1; seed <= seeds; seed++)
            {
                var (map, report) = MapGen.Generate(b, (ulong)seed, cells, Region);
                attempts.Add(report.Attempts);
                if (Judge(map, report, b) is { } why) misses.Add($"зерно {seed}, {name} {cells}×{cells}: {why}");
                else honest++;
            }
            all += seeds;
            sb.Append(CultureInfo.InvariantCulture, $"  {name} {cells}×{cells}: честных {honest} из {seeds}; {Attempts(attempts)}\n");
        }
        foreach (string m in misses.Take(ShowMisses)) sb.Append("  мимо: ").Append(m).Append('\n');
        if (misses.Count > ShowMisses) sb.Append(CultureInfo.InvariantCulture, $"  мимо: и ещё {misses.Count - ShowMisses}\n");
        sb.Append(CultureInfo.InvariantCulture, $"итог: карт {all}, нечестных {misses.Count} — {(misses.Count == 0 ? "в норме" : "мимо")}\n");
        output.Write(sb);
        if (reportDir is not null)
        {
            Directory.CreateDirectory(reportDir);
            File.WriteAllText(Path.Combine(reportDir, "maps.txt"), sb.ToString());
        }
        return misses.Count == 0 ? 0 : 1;
    }

    /// <summary>Попытки генератора на размере: среднее, худшее и сколько карт вышло не с первой.</summary>
    public static string Attempts(IReadOnlyCollection<int> attempts) =>
        $"попыток в среднем {Ru.Num(attempts.Count == 0 ? 0 : attempts.Average(), 2)}, худшее {(attempts.Count == 0 ? 0 : attempts.Max())}, не с первой — {attempts.Count(a => a > 1)}";

    /// <summary>
    /// Суд одной карты: честна — null; нет — что не так. Стенд проверяет сам, а не верит отчёту генератора: честность
    /// по Honesty.Check, и признак Honest в отчёте должен с ней сходиться (генератор назвал нечестную честной — тоже «мимо»).
    /// </summary>
    public static string? Judge(MapData map, MapReport report, BalanceData b)
    {
        var h = Honesty.Check(map, b);
        if (!h.Ok) return h.Misses + (report.Honest ? " (а генератор назвал её честной)" : "");
        return report.Honest ? null : "генератор назвал её нечестной, хотя строки честности сходятся";
    }
}
