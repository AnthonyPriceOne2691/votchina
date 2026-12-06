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
    string Coverage = "", string ThresholdsLine = "", IReadOnlyList<string>? RunLines = null, IReadOnlyList<Runs.RunFile>? RunFiles = null)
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
/// Остальной репозиторий для слоя 0: есть ли файл (путь от корня; решения судьи у законов) и сколько тестов-подсадок
/// [Probe("…")] у каждой проверки (законы с подсадкой). Probes — null, если сборки тестов нет: тогда не сверяется,
/// и сводка так и пишет. Тесты на чтении в памяти RepoView не дают.
/// </summary>
public sealed record RepoView(Func<string, bool> Exists, Func<IReadOnlyDictionary<string, int>?> Probes)
{
    public const string TestsDll = "artifacts/bin/Tests/release/Votchina.Tests.dll";

    public static RepoView Of(string root) => new(path => File.Exists(Path.Combine(root, path)), () => ProbesIn(TestsAssembly(root)));

    /// <summary>
    /// Сборка тестов: уже загруженная (слой 0 из тестов) или собранная (./stand.sh check собирает её до слоя 0). По тексту
    /// исходников искать нельзя (проверка 30.11): закомментированная строка засчитывалась, а [Probe("…"), Test] — нет.
    /// </summary>
    static System.Reflection.Assembly? TestsAssembly(string root)
    {
        var loaded = AppDomain.CurrentDomain.GetAssemblies().FirstOrDefault(a => a.GetName().Name == "Votchina.Tests");
        if (loaded is not null) return loaded;
        string dll = Path.Combine(root, TestsDll);
        try { return File.Exists(dll) ? System.Reflection.Assembly.LoadFrom(dll) : null; }
        catch (Exception e) when (e is BadImageFormatException or FileLoadException) { return null; }
    }

    /// <summary>Сколько тестов ([Test]) несут [Probe(проверка)] — по каждой проверке; атрибуты читаются без запуска тестов.</summary>
    public static IReadOnlyDictionary<string, int>? ProbesIn(System.Reflection.Assembly? tests)
    {
        if (tests is null) return null;
        Type[] types;
        try { types = tests.GetTypes(); }
        catch (System.Reflection.ReflectionTypeLoadException e) { types = [.. e.Types.OfType<Type>()]; }
        const System.Reflection.BindingFlags All = System.Reflection.BindingFlags.Public | System.Reflection.BindingFlags.NonPublic
            | System.Reflection.BindingFlags.Static | System.Reflection.BindingFlags.Instance | System.Reflection.BindingFlags.DeclaredOnly;
        return types.SelectMany(t => t.GetMethods(All))
            .Select(m => m.GetCustomAttributesData())
            .Where(attrs => attrs.Any(a => a.AttributeType.Name == "TestAttribute"))
            .SelectMany(attrs => attrs.Where(a => a.AttributeType.Name == "ProbeAttribute").Select(a => a.ConstructorArguments[0].Value as string ?? ""))
            .GroupBy(x => x, StringComparer.Ordinal)
            .ToDictionary(g => g.Key, g => g.Count(), StringComparer.Ordinal);
    }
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
                findings.Add(new("А1", "А1", Verdict.Ok, "0а", "таблицы по схеме", TablesText(BalanceLoader.Files.Length, b.Entries.Count)));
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
        Steps.Run(findings, "З", "закон 17", () => findings.AddRange(TreeLaw.Run(b)));
    }

    /// <summary>
    /// Законы в сводке (пожелание судьи 30.11): запись закона легко принять за проверку, поэтому видно, у скольких есть
    /// подсадка [Probe("закон N")] в тестах — а она проходит, только если код закона краснеет на нарушении.
    /// </summary>
    static Finding Laws(LawsFile laws, RepoView? repo)
    {
        var probes = repo?.Probes();
        if (probes is null)
            return new("З", "З", Verdict.Info, "0а", "законы stand/laws.json", $"законов {laws.Laws.Length}; подсадки в тестах не сверялись — нет сборки тестов");
        // подсадок у закона столько, сколько записано в probes: тест на каждую, а не один на всех
        int Have(Law l) => probes.GetValueOrDefault($"закон {l.N}");
        var bare = laws.Laws.Where(l => Have(l) == 0).OrderBy(l => l.N).ToList();
        var few = laws.Laws.Where(l => Have(l) > 0 && Have(l) < l.Probes.Length).OrderBy(l => l.N).ToList();
        var notes = new List<string>();
        if (bare.Count > 0) notes.Add($"без кода и подсадки: {string.Join(", ", bare.Select(l => l.N))}");
        if (few.Count > 0) notes.Add($"подсадок меньше записанных: {string.Join(", ", few.Select(l => $"{l.N} — {Have(l)} из {l.Probes.Length}"))}");
        string text = $"законов {laws.Laws.Length}, со всеми подсадками в тестах {laws.Laws.Length - bare.Count - few.Count}" +
                      (notes.Count > 0 ? $" ({string.Join("; ", notes)})" : "");
        return new("З", "З", Verdict.Info, "0а", "законы stand/laws.json", text);
    }

    /// <summary>
    /// Строка «проверено» («Контур»: сводка пишет, сколько проверено): каждая справочная сводка проверки (ключ — код
    /// проверки) — здесь, со своим словом; тест держит, что ни одна не пропала (проверка 02.12, порча R3: без «анахронизмы:»).
    /// </summary>
    static string Coverage(BalanceData? d, StandData? sd, Paper? paper, List<Finding> findings) => d is null
        ? "таблицы не загрузились"
        : $"таблиц {BalanceLoader.Files.Length}, чисел {d.Entries.Count}, товаров {d.Goods.Goods.Length}, ролей {d.Roles.Roles.Length}, построек {d.Buildings.Buildings.Length}" +
          (sd is null ? "" : $"; ориентиров {sd.Targets.Targets.Length}, выводов документов {sd.Claims.Claims.Length}") +
          (paper is null ? "" : $"; метрик {paper.Metrics.Count}") +
          Info(findings, "К3", "слова в документах") + Info(findings, "К5", "анахронизмы") + Info(findings, "К4", "таблицы в документах") +
          Info(findings, "К1", "реестр возможностей") + Info(findings, "К2", "реестр вопросов") + Info(findings, "З", "законы");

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

    /// <summary>Текст А1 «таблицы по схеме»: «14 файлов, чисел 241» — число файлов со словом в нужном падеже.</summary>
    public static string TablesText(int files, int numbers) => $"{RuWords.Count(files, "файл", "файла", "файлов")}, чисел {numbers}";

    /// <summary>
    /// Счёт справочной находки в строку «проверено» («Контур»: сводка пишет, сколько проверено). Пункты строки делит «; »,
    /// поэтому внутри сводки он — «, »: иначе хвост сводки читается отдельным пунктом (досмотр 06.12: «; этап проекта 0а»
    /// у К2; «; прощено оборотами» у К3 и К5 — не понять, чей).
    /// </summary>
    static string Info(List<Finding> findings, string key, string label) =>
        findings.FirstOrDefault(x => x.Key == key && x.Verdict == Verdict.Info) is { } i ? $"; {label}: {i.Text.Replace("; ", ", ", StringComparison.Ordinal)}" : "";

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
    public static int Run(string root, bool quiet) => Run(root, quiet, Console.Out);

    /// <summary>output — куда сводка: тест гоняет команду на временной папке и читает её (строка отпечатков порогов).</summary>
    public static int Run(string root, bool quiet, TextWriter output)
    {
        Report.Clear(root); // старый отчёт не должен пережить упавший прогон
        var res = Layer0.Run(root);
        var runs = Runs.Read(Path.Combine(root, "reports", "latest")); // файлы прогонов — по разу: и строка шапки, и раздел owner.md
        res = res with { ThresholdsLine = Thresholds.Status(root), RunLines = Runs.Lines(runs, res.TablesHash, Runs.Code()), RunFiles = runs };
        var paths = Report.Write(root, res);
        output.WriteLine(Report.Digest(res));
        if (!quiet)
        {
            output.WriteLine();
            foreach (string p in paths) output.WriteLine("отчёт: " + Path.GetRelativePath(root, p));
        }
        return res.DataBroken ? 1 : 0;
    }
}
