using System.Globalization;
using System.Text;
using Votchina.Core;
using Votchina.Core.Balance;
using Votchina.Core.Maps;

namespace Votchina.Tools.Stand;

/// <summary>
/// Честность карт — проверка слоя 1 (заявка ядра «карты, скорость, вход»; механика 3.5 обещает 1000 зёрен × 3 размера,
/// а тесты ядра берут по 50): на каждой карте Honesty.Check ядра, признак честности в отчёте генератора с ним сходится,
/// и карта того размера, что заказан. Края — все из regions.json: второй край не пропустится молча.
/// Нечестная карта — «мимо» с краем, зерном, размером и строками честности, код 1. «В норме» — только когда на каждом
/// краю и размере честных столько же, сколько зёрен (проверка 30.11: итог считал задуманные карты, а не проверенные);
/// зёрен меньше 1000 — в итоге «проба». Отдельная команда: прогон — десятки секунд, для check «за секунды» долго.
/// В отчёт — среднее и худшее число попыток генератора (MapReport.Attempts) и сколько карт вышло не с первой.
/// Итог — и в reports/latest/maps.txt: оттуда строкой в шапке сводки (<see cref="Runs"/>) и разделом в owner.md.
/// </summary>
public static class MapsCommand
{
    /// <summary>Сколько зёрен на размер обещает механика 3.5.</summary>
    public const int Promise = 1000; // не из таблиц: механика 3.5, «проверка — на 1000 зёрен по трём размерам»

    public const string Usage = "./stand.sh maps [зёрен] — по умолчанию 1000 зёрен на каждом размере карты и каждом краю из regions.json"; // не из таблиц: механика 3.5

    /// <summary>Генератор карты: таблицы, зерно, клеток, край. Подмена — в тестах.</summary>
    public delegate (MapData Map, MapReport Report) Generator(BalanceData b, ulong seed, int cells, string region);

    /// <summary>Сколько строк «мимо» печатать подряд; остальные — числом.</summary>
    const int ShowMisses = 30;

    public static int Run(string root, IReadOnlyList<string> args, TextWriter output, TextWriter error, string? reportDir, Generator? generate = null)
    {
        generate ??= MapGen.Generate;
        int seeds = Promise;
        if (args.Count > 1 || (args.Count == 1 && (!int.TryParse(args[0], NumberStyles.None, CultureInfo.InvariantCulture, out seeds) || seeds <= 0)))
        {
            error.WriteLine(Usage);
            return 2;
        }
        if (CoreArgs.Tables(root, error) is not { } b) return 2;
        var regions = b.Regions.Regions.Select(r => r.Id).ToList();
        if (regions.Count == 0)
        {
            error.WriteLine("в balance/regions.json нет краёв — карт не построить, проверять нечего (проверка 30.11: пустой список давал «в норме»)");
            return 2;
        }
        bool many = regions.Count > 1;
        var sb = new StringBuilder();
        sb.Append(Runs.Header(Runs.Maps, b.Fingerprint))
          .Append(CultureInfo.InvariantCulture, $"{RuWords.Count(seeds, "зерно", "зерна", "зёрен")} на размер, {(many ? "края" : "край")} {string.Join(", ", regions)}\n");
        var misses = new List<string>();
        int done = 0;
        bool full = true;
        foreach (string region in regions)
            foreach (var (name, cells) in CoreArgs.Sizes(b))
            {
                string where = (many ? region + ", " : "") + $"{name} {cells}×{cells}";
                var (honest, attempts) = Size(b, generate, region, cells, seeds, where, misses);
                done += attempts.Count;
                full &= honest == seeds;
                sb.Append(CultureInfo.InvariantCulture, $"  {where}: честных {honest} из {seeds}; {Attempts(attempts)}\n");
            }
        foreach (string m in misses.Take(ShowMisses)) sb.Append("  мимо: ").Append(m).Append('\n');
        if (misses.Count > ShowMisses) sb.Append(CultureInfo.InvariantCulture, $"  мимо: и ещё {misses.Count - ShowMisses}\n");
        // каждое зерно каждого края и размера — честная карта: нечестная, пропущенная или ни одной — «мимо»
        bool ok = full && done > 0 && done == regions.Count * CoreArgs.Sizes(b).Count * seeds;
        string verdict = !ok ? "мимо" : seeds < Promise ? $"в норме (проба, не {Promise} зёрен)" : "в норме";
        sb.Append(CultureInfo.InvariantCulture, $"итог: карт {done}, нечестных {misses.Count} — {verdict}\n");
        output.Write(sb);
        if (reportDir is not null) Runs.Write(reportDir, Runs.Maps, sb.ToString());
        return ok ? 0 : 1;
    }

    /// <summary>Один край и размер: каждое зерно 1…seeds — карта генератора и её суд. Честных — и попытки генератора по каждой карте.</summary>
    static (int Honest, List<int> Attempts) Size(BalanceData b, Generator generate, string region, int cells, int seeds, string where, List<string> misses)
    {
        int honest = 0;
        var attempts = new List<int>(seeds);
        for (int seed = 1; seed <= seeds; seed++)
        {
            var (map, report) = generate(b, (ulong)seed, cells, region);
            attempts.Add(report.Attempts);
            string? why = map.Size != cells ? $"карта {map.Size}×{map.Size}, а заказан размер {cells}×{cells}" : Judge(map, report, b);
            if (why is not null) misses.Add($"зерно {seed}, {where}: {why}");
            else honest++;
        }
        return (honest, attempts);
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
