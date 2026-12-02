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

    /// <summary>promise — сколько зёрен «не проба»: <see cref="Promise"/>, подмена — только в тестах (граница пробы без тысячи карт).</summary>
    public static int Run(string root, IReadOnlyList<string> args, TextWriter output, TextWriter error, string? reportDir, Generator? generate = null,
        int promise = Promise)
    {
        generate ??= MapGen.Generate;
        int seeds = promise;
        if (args.Count > 1 || (args.Count == 1 && (!int.TryParse(args[0], NumberStyles.None, CultureInfo.InvariantCulture, out seeds) || seeds <= 0)))
        {
            error.WriteLine(Usage);
            return 2;
        }
        if (CoreArgs.Tables(root, error) is not { } b) return 2;
        if (RetryLevel(root, error) is not { } retryLevel) return 2;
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
        var retries = new List<string>();
        int done = 0;
        bool full = true;
        foreach (string region in regions)
            foreach (var (name, cells) in CoreArgs.Sizes(b))
            {
                string where = (many ? region + ", " : "") + $"{name} {cells}×{cells}";
                var (honest, attempts) = Size(b, generate, region, cells, seeds, where, misses, retries);
                done += attempts.Count;
                full &= honest == seeds;
                sb.Append(CultureInfo.InvariantCulture, $"  {where}: честных {honest} из {seeds}; {Attempts(attempts)}\n");
            }
        List("мимо", misses, sb);
        List("не с первой", retries, sb);
        // каждое зерно каждого края и размера — честная карта: нечестная, пропущенная или ни одной — «мимо»;
        // честная не с первой попытки — уровень maps:retry из stand/checks.json
        bool honestAll = full && done > 0 && done == regions.Count * CoreArgs.Sizes(b).Count * seeds;
        var v = !honestAll ? Verdict.Miss : retries.Count == 0 ? Verdict.Ok : retryLevel;
        string verdict = v switch { Verdict.Miss => "мимо", Verdict.Edge => "на грани", _ => "в норме" }
            + (v != Verdict.Miss && seeds < promise ? $" (проба, не {RuWords.Count(promise, "зерно", "зерна", "зёрен")})" : "");
        sb.Append(CultureInfo.InvariantCulture, $"итог: карт {done}, нечестных {misses.Count}, не с первой {retries.Count} — {verdict}\n");
        output.Write(sb);
        if (reportDir is not null) Runs.Write(reportDir, Runs.Maps, sb.ToString());
        return v == Verdict.Miss ? 1 : 0;
    }

    /// <summary>Строки списка — не больше <see cref="ShowMisses"/>, остальные числом.</summary>
    static void List(string title, List<string> items, StringBuilder sb)
    {
        foreach (string m in items.Take(ShowMisses)) sb.Append("  ").Append(title).Append(": ").Append(m).Append('\n');
        if (items.Count > ShowMisses) sb.Append(CultureInfo.InvariantCulture, $"  {title}: и ещё {items.Count - ShowMisses}\n");
    }

    /// <summary>Уровень «не с первой попытки» (maps:retry) из stand/checks.json; файла или ключа нет — причина в error и null.</summary>
    static Verdict? RetryLevel(string root, TextWriter error)
    {
        var (checks, errors) = StandDataLoader.LoadChecks(n => File.ReadAllText(Path.Combine(root, "stand", n + ".json")));
        if (checks is not null) return checks.Levels.MapsRetry.ToVerdict();
        error.WriteLine("stand/checks.json не прочитан — нет уровня «не с первой попытки» (maps:retry): "
            + string.Join("; ", errors.Select(e => $"{e.File} {e.Path} {e.Text}".Trim())));
        return null;
    }

    /// <summary>Один край и размер: каждое зерно 1…seeds — карта генератора и её суд. Честных — и попытки генератора по каждой карте.</summary>
    static (int Honest, List<int> Attempts) Size(BalanceData b, Generator generate, string region, int cells, int seeds, string where, List<string> misses, List<string> retries)
    {
        int honest = 0;
        var attempts = new List<int>(seeds);
        for (int seed = 1; seed <= seeds; seed++)
        {
            var (map, report) = generate(b, (ulong)seed, cells, region);
            attempts.Add(report.Attempts);
            string? why = map.Size != cells ? $"карта {map.Size}×{map.Size}, а заказан размер {cells}×{cells}" : Judge(map, report, b);
            if (why is not null) misses.Add($"зерно {seed}, {where}: {why}");
            else
            {
                honest++;
                if (report.Attempts > 1) retries.Add($"зерно {seed}, {where}: честна с {report.Attempts}-й попытки; первая: {First(report)}");
            }
        }
        return (honest, attempts);
    }

    /// <summary>Что не сошлось в первой попытке — из отчёта генератора («попытка 1 не честна: …»).</summary>
    static string First(MapReport report)
    {
        const string Head = "попытка 1 не честна: ";
        return report.Repairs.FirstOrDefault(r => r.StartsWith(Head, StringComparison.Ordinal)) is { } r ? r[Head.Length..] : "отчёт генератора не говорит";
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
