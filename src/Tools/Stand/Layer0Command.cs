using System.Diagnostics;
using System.Globalization;
using System.Security.Cryptography;
using System.Text;
using Votchina.Core;
using Votchina.Core.Balance;

namespace Votchina.Tools.Stand;

/// <summary>
/// Итог слоя 0. GateStage и CurrentStage — из stand/checks.json (stage_gate); файл не прочитан — ворота на всех этапах:
/// сломанный файл порогов может сделать стенд только строже, но не мягче.
/// </summary>
public sealed record Layer0Result(List<Finding> Findings, Paper? Paper, string TablesHash, double Seconds, string GateStage, string CurrentStage,
    string Coverage = "", string ThresholdsLine = "")
{
    public IEnumerable<Finding> Gate(string stage) => Findings.Where(x => x.UpTo(stage));
    /// <summary>Находки, которые держат этап: этапы до ворот включительно.</summary>
    public IEnumerable<Finding> InGate => Gate(GateStage);
    /// <summary>
    /// Красный стенд: таблицы сломаны (А1–А4), порядок данных нарушен на ближайших этапах (А5, А7) или шаг проверки упал (Т0):
    /// стенд что-то не досчитал, а код выхода 0 выдал бы это за проверенное (проверка 30.11: null в списке давал Т0 и 0).
    /// </summary>
    public bool DataBroken => Findings.Any(x => x.Verdict == Verdict.Miss &&
        (x.Check is "А1" or "А2" or "А3" or "А4" or "Т0" || (x.Check is "А5" or "А7" && x.UpTo(GateStage))));
}

/// <summary>
/// Остальной репозиторий для слоя 0: есть ли файл (путь от корня; решения судьи у законов) и какие подсадки [Probe("…")]
/// есть в тестах (законы с подсадкой). Тесты на чтении в памяти его не дают — тогда это не сверяется, и сводка так и пишет.
/// </summary>
public sealed record RepoView(Func<string, bool> Exists, Func<IReadOnlySet<string>> Probes)
{
    static readonly System.Text.RegularExpressions.Regex ProbeRx = new(@"\[Probe\(""([^""]+)""\)\]");

    public static RepoView Of(string root) => new(
        path => File.Exists(Path.Combine(root, path)),
        () => Directory.EnumerateFiles(Path.Combine(root, "tests"), "*.cs", SearchOption.AllDirectories)
            .SelectMany(f => ProbeRx.Matches(File.ReadAllText(f)).Select(m => m.Groups[1].Value))
            .ToHashSet(StringComparer.Ordinal));
}

/// <summary>Слой 0 стенда: сверка таблиц и бумажная модель. Секунды, без запуска ядра.</summary>
public static class Layer0
{
    public static Layer0Result Run(string root) =>
        Run(name => File.ReadAllText(Path.Combine(root, "balance", name + ".json")),
            name => File.ReadAllText(Path.Combine(root, "stand", name + ".json")),
            name => File.Exists(Path.Combine(root, "docs", name)) ? File.ReadAllLines(Path.Combine(root, "docs", name)) : null,
            RepoView.Of(root));

    /// <summary>Тесты подменяют чтение файлов и подсаживают ошибки. Без readDoc сверка слов в документах не идёт, без repo — законы.</summary>
    public static Layer0Result Run(Func<string, string> readBalance, Func<string, string> readStand, Func<string, string[]?>? readDoc = null, RepoView? repo = null)
    {
        var sw = Stopwatch.StartNew();
        var findings = new List<Finding>();
        var load = BalanceLoader.Load(readBalance);
        Schema(findings, load.Errors, "");
        var (sd, checks, sdErrors) = StandDataLoader.Load(readStand, repo?.Exists);
        Schema(findings, sdErrors, "stand/");
        if (sd is not null) findings.Add(Laws(sd.Laws, repo));

        Paper? paper = null;
        if (load.Data is { } b)
        {
            if (load.Errors.Count == 0)
                findings.Add(new("А1", "А1", Verdict.Ok, "0а", "таблицы по схеме", $"{RuWords.Count(BalanceLoader.Files.Length, "файл", "файла", "файлов")}, чисел {b.Entries.Count}"));
            TableChecks(b, readStand, readDoc, checks, findings);
            if (sd is not null && Structural(findings))
                findings.Add(new("Т0", "Т0:skipped", Verdict.Miss, "0а", "бумажная модель не считалась",
                    "таблицы сломаны (А1–А4, неизвестный этап А5 или сбой проверок А и Б): сначала починить их"));
            else if (sd is not null)
                paper = PaperAndBands(b, sd, findings);
        }

        findings = findings
            .OrderBy(x => Stages.IsKnown(x.Stage) ? Stages.Index(x.Stage) : -1)
            .ThenBy(x => x.Check, StringComparer.Ordinal)
            .ThenBy(x => x.Key, StringComparer.Ordinal)
            .ToList();
        sw.Stop();
        string gate = checks?.StageGate.Gate ?? Stages.Order[^1];
        string current = checks?.StageGate.Current ?? "?";
        return new(findings, paper, Hash(readBalance), sw.Elapsed.TotalSeconds, gate, current, Coverage(load.Data, sd, paper, findings));
    }

    /// <summary>
    /// Ошибки схемы — находки А1 с путём и строкой. Ключ — файл и путь, без пути — файл и начало текста: две ошибки
    /// в одном файле — две находки, а не повтор ключа, с которым ./stand.sh diff не сверяет (проверка core/tree, 30.11).
    /// Номер — только при полном повторе: исправленная соседняя ошибка не сдвигает ключи остальных.
    /// </summary>
    public static void Schema(List<Finding> findings, IEnumerable<LoadError> errors, string dir)
    {
        var used = new HashSet<string>(findings.Select(x => x.Key), StringComparer.Ordinal);
        foreach (var e in errors)
        {
            // без пути — начало текста, а у длинного ещё короткий хэш всего текста: разные ошибки с одинаковым началом
            // не получают номер, который сдвинется, когда соседнюю починят (проверка 30.11)
            string at = $"А1:{dir}{e.File}" + (e.Path.Length > 0 ? ":" + e.Path : ":" + (e.Text.Length <= 60 ? e.Text : e.Text[..60] + "~" + Short(e.Text)));
            string key = at;
            for (int n = 2; !used.Add(key); n++) key = at + "#" + n.ToString(CultureInfo.InvariantCulture);
            findings.Add(new("А1", key, Verdict.Miss, "0а", $"{dir}{e.File}: не по схеме",
                $"{e.Path}{(e.Line is { } l ? $", строка {l}" : "")}: {e.Text}"));
        }
    }

    /// <summary>Проверки таблиц и реестров: порядок в данных, цепочки, согласованность. Уровни находок — из stand/checks.json.</summary>
    static void TableChecks(BalanceData b, Func<string, string> readStand, Func<string, string[]?>? readDoc, ChecksFile? checks, List<Finding> findings)
    {
        var lv = checks?.Levels;
        findings.AddRange(DataChecks.Run(b, lv));
        findings.AddRange(ChainChecks.Run(b, lv));
        findings.AddRange(ConsistencyChecks.Run(b, SafeRead(readStand), readDoc, checks));
        Steps.Run(findings, "К", "таблицы в документах", () => findings.AddRange(DocChecks.Run(b, readDoc, lv)));
    }

    /// <summary>
    /// Законы в сводке (пожелание судьи 30.11): запись закона легко принять за проверку, поэтому видно, у скольких есть
    /// подсадка [Probe("закон N")] в тестах — а она проходит, только если код закона краснеет на нарушении.
    /// </summary>
    static Finding Laws(LawsFile laws, RepoView? repo)
    {
        var probes = repo?.Probes();
        var bare = probes is null ? [] : laws.Laws.Where(l => !probes.Contains($"закон {l.N}")).OrderBy(l => l.N).ToList();
        string text = $"законов {laws.Laws.Length}" + (probes is null
            ? "; подсадки в тестах не сверялись"
            : $", с подсадкой в тестах {laws.Laws.Length - bare.Count}" + (bare.Count > 0 ? $" (без кода и подсадки: {string.Join(", ", bare.Select(l => l.N))})" : ""));
        return new("З", "З", Verdict.Info, "0а", "законы stand/laws.json", text);
    }

    /// <summary>Строка «проверено» («Контур»: сводка пишет, сколько проверено).</summary>
    static string Coverage(BalanceData? d, StandData? sd, Paper? paper, List<Finding> findings) => d is null
        ? "таблицы не загрузились"
        : $"таблиц {BalanceLoader.Files.Length}, чисел {d.Entries.Count}, товаров {d.Goods.Goods.Length}, ролей {d.Roles.Roles.Length}, построек {d.Buildings.Buildings.Length}" +
          (sd is null ? "" : $"; ориентиров {sd.Targets.Targets.Length}, выводов документов {sd.Claims.Claims.Length}") +
          (paper is null ? "" : $"; метрик {paper.Metrics.Count}") +
          Info(findings, "К3", "слова в документах") + Info(findings, "К4", "таблицы в документах") + Info(findings, "З", "законы");

    /// <summary>Таблицы сломаны так, что считать по ним нельзя: схема и ссылки (А1–А4), неизвестный этап, сбой проверок А и Б.</summary>
    static bool Structural(List<Finding> findings) => findings.Any(x => x.Verdict == Verdict.Miss &&
        (x.Check is "А1" or "А2" or "А3" or "А4" || x.Key.StartsWith("А5:unknown", StringComparison.Ordinal)
         || x.Key.StartsWith("Т0:А:", StringComparison.Ordinal) || x.Key.StartsWith("Т0:Б:", StringComparison.Ordinal)));

    /// <summary>Бумажная модель и суд по ней; сбой любого шага — находка Т0, а не падение стенда.</summary>
    static Paper? PaperAndBands(BalanceData b, StandData sd, List<Finding> findings)
    {
        Paper? paper = null;
        var c = sd.Checks;
        Steps.Run(findings, "Т", "бумажная модель", () => paper = Paper.Compute(b, sd.Assumptions, c));
        if (paper is { } p)
        {
            findings.AddRange(p.Findings);
            Steps.Run(findings, "С", "старт", () => findings.AddRange(StartChecks.Run(b, p, c)));
            Steps.Run(findings, "О", "ориентиры", () => findings.AddRange(BandChecks.Targets(sd.Targets, p, c.TargetEdge.Rule)));
            Steps.Run(findings, "В", "выводы", () => findings.AddRange(BandChecks.Claims(sd.Claims, p, c.ClaimEdge.D)));
        }
        Accept(findings, sd.Accepted, c.Levels);
        return paper;
    }

    /// <summary>Счёт справочной находки в строку «проверено» («Контур»: сводка пишет, сколько проверено).</summary>
    static string Info(List<Finding> findings, string key, string label) =>
        findings.FirstOrDefault(x => x.Key == key && x.Verdict == Verdict.Info) is { } i ? $"; {label}: {i.Text}" : "";

    static Func<string, string?> SafeRead(Func<string, string> read) => name =>
    {
        try { return read(name); }
        catch (FileNotFoundException) { return null; }
        catch (DirectoryNotFoundException) { return null; }
    };

    static void Accept(List<Finding> findings, AcceptedFile accepted, Levels lv)
    {
        // Повтор ключа в файле владельца — не падение стенда, а находка.
        foreach (var dup in accepted.Accepted.GroupBy(a => a.Key, StringComparer.Ordinal).Where(g => g.Count() > 1))
            findings.Add(new("А2", $"А2:accepted-dup:{dup.Key}", lv.Of(l => l.AcceptedDup), "0а", $"stand/accepted.json: ключ {dup.Key} записан {RuWords.Count(dup.Count(), "раз", "раза", "раз")}", "оставить одну запись"));
        var keys = accepted.Accepted.GroupBy(a => a.Key, StringComparer.Ordinal).ToDictionary(g => g.Key, g => g.First(), StringComparer.Ordinal);
        for (int i = 0; i < findings.Count; i++)
            if (keys.TryGetValue(findings[i].Key, out var a) && findings[i].Verdict is Verdict.Miss or Verdict.Edge or Verdict.NoNumber)
                findings[i] = findings[i] with { Verdict = Verdict.Accepted, Text = $"{findings[i].Text}. Принято {a.Date}: {a.Why}" };
    }

    /// <summary>Короткий отпечаток текста для ключа: первые 6 знаков SHA-256.</summary>
    static string Short(string text) => Convert.ToHexStringLower(SHA256.HashData(Encoding.UTF8.GetBytes(text)))[..6];

    /// <summary>Отпечаток таблиц: первые 8 знаков SHA-256 по всем balance/*.json.</summary>
    public static string Hash(Func<string, string> readBalance)
    {
        var sb = new StringBuilder();
        foreach (string name in BalanceLoader.Files)
        {
            string text;
            try { text = readBalance(name); }
            catch (IOException) { text = ""; }
            sb.Append(name).Append('\n').Append(text.Replace("\r\n", "\n", StringComparison.Ordinal)).Append('\n');
        }
        return Convert.ToHexStringLower(SHA256.HashData(Encoding.UTF8.GetBytes(sb.ToString())))[..8];
    }
}

public static class Layer0Command
{
    public static int Run(string root, bool quiet)
    {
        Report.Clear(root); // старый отчёт не должен пережить упавший прогон
        var res = Layer0.Run(root) with { ThresholdsLine = Thresholds.Status(root) };
        var paths = Report.Write(root, res);
        Console.WriteLine(Report.Digest(res));
        if (!quiet)
        {
            Console.WriteLine();
            foreach (string p in paths) Console.WriteLine("отчёт: " + Path.GetRelativePath(root, p));
        }
        return res.DataBroken ? 1 : 0;
    }
}
