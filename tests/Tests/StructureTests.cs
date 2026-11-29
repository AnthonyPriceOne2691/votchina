using System.Reflection;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;
using System.Xml.Linq;
using Votchina.Core;
using Votchina.Tools.Stand;

namespace Votchina.Tests;

/// <summary>Устройство проекта по «Контуру»: направление зависимостей, сеть закрыта, форма кода, подсадки у проверок.</summary>
public static class StructureTests
{
    static readonly string[] CodeDirs = ["src", "tests"];

    static IEnumerable<string> Projects() =>
        Directory.EnumerateFiles(Repo.Root, "*.csproj", SearchOption.AllDirectories)
            .Where(p => !p.Contains($"{Path.DirectorySeparatorChar}artifacts{Path.DirectorySeparatorChar}", StringComparison.Ordinal))
            .Order(StringComparer.Ordinal);

    static List<string> Refs(string project, string item) =>
        XDocument.Load(project).Descendants(item).Select(e => (string?)e.Attribute("Include") ?? "").ToList();

    [Test]
    public static void Core_knows_nothing_but_the_platform()
    {
        var names = typeof(Fx).Assembly.GetReferencedAssemblies().Select(a => a.Name ?? "").ToList();
        var foreign = names.Where(n => !n.StartsWith("System", StringComparison.Ordinal) && n is not "netstandard" and not "mscorlib").ToList();
        Assert.True(foreign.Count == 0, "Core ссылается только на System.*, а не на: " + string.Join(", ", foreign));
        string core = Projects().Single(p => p.EndsWith("Core.csproj", StringComparison.Ordinal));
        Assert.Equal(0, Refs(core, "ProjectReference").Count, "Core не ссылается на другие проекты (ни Godot, ни стенд)");
    }

    [Test]
    public static void Tools_depend_only_on_core()
    {
        string tools = Projects().Single(p => p.EndsWith("Tools.csproj", StringComparison.Ordinal));
        var refs = Refs(tools, "ProjectReference").Select(r => Path.GetFileName(r.Replace('\\', '/'))).ToList();
        Assert.True(refs.SequenceEqual(["Core.csproj"]), "стенд ссылается только на Core: " + string.Join(", ", refs));
    }

    [Test("CLAUDE.md, «Безопасность»")]
    public static void No_packages_from_the_network()
    {
        foreach (string p in Projects())
            Assert.Equal(0, Refs(p, "PackageReference").Count, $"{Path.GetFileName(p)}: пакет NuGet только после «да» владельца");
        var cfg = XDocument.Load(Path.Combine(Repo.Root, "nuget.config"));
        var sources = cfg.Descendants("packageSources").Single();
        Assert.True(sources.Elements("clear").Any() && !sources.Elements("add").Any(), "в nuget.config источники пакетов закрыты");
    }

    [Test]
    public static void Files_fit_one_reading()
    {
        int max = (int)JsonNode.Parse(File.ReadAllText(Path.Combine(Repo.Root, "stand", "code_form.json")))!["max_file_lines"]!;
        var files = CodeDirs
            .SelectMany(d => Directory.EnumerateFiles(Path.Combine(Repo.Root, d), "*.cs", SearchOption.AllDirectories))
            .Where(f => !f.Contains($"{Path.DirectorySeparatorChar}obj{Path.DirectorySeparatorChar}", StringComparison.Ordinal))
            .ToList();
        Assert.True(files.Count > 10, $"файлов найдено {files.Count} — проверка что-то смотрит");
        foreach (string f in files)
        {
            int lines = File.ReadLines(f).Count();
            Assert.True(lines <= max, $"{Path.GetRelativePath(Repo.Root, f)}: {lines} строк, предел {max} (stand/code_form.json)");
        }
    }

    [Test]
    public static void Every_red_check_has_a_probe()
    {
        var probes = typeof(StructureTests).Assembly.GetTypes()
            .SelectMany(t => t.GetMethods(BindingFlags.Public | BindingFlags.Static))
            .SelectMany(m => m.GetCustomAttributes<ProbeAttribute>())
            .Select(p => p.Check)
            .ToHashSet(StringComparer.Ordinal);
        var missing = CheckRegistry.Red.Where(c => !probes.Contains(c)).ToList();
        Assert.True(missing.Count == 0, "проверки без подсадки: " + string.Join(", ", missing));

        // и наоборот: всё, что стенд сегодня говорит «мимо», записано в реестре
        var real = Layer0.Run(Repo.Root).Findings.Where(f => f.Verdict == Verdict.Miss).Select(f => f.Check).Distinct();
        var unlisted = real.Where(c => !CheckRegistry.Red.Contains(c)).ToList();
        Assert.True(unlisted.Count == 0, "проверки, которых нет в реестре: " + string.Join(", ", unlisted));
    }

    /// <summary>Файлы, где «на грани» законно: суд по полосе, перевод уровня из файла, подписи и счёт отчёта.</summary>
    static readonly string[] EdgeAllowed = ["BandChecks.cs", "CheckRules.cs", "Findings.cs", "Report.cs"];

    [Test("решение судьи 29.11: пороги в коде можно поменять без судьи")]
    public static void Soft_levels_are_not_chosen_in_code()
    {
        var files = Directory.EnumerateFiles(Path.Combine(Repo.Root, "src", "Tools", "Stand"), "*.cs").Order(StringComparer.Ordinal).ToList();
        Assert.True(files.Count > 5, $"файлов стенда {files.Count} — проверка что-то смотрит");
        var hits = files.Where(f => !EdgeAllowed.Contains(Path.GetFileName(f)))
            .SelectMany(f => File.ReadAllLines(f).Select((line, i) => (File: Path.GetFileName(f), Line: line, N: i + 1)))
            .Where(x => SetsEdge(x.Line))
            .Select(x => $"{x.File}:{x.N}")
            .ToList();
        Assert.True(hits.Count == 0, "уровень «на грани» выбран в коде — вынеси его в stand/checks.json (levels), решает судья: " + string.Join(", ", hits));
        Assert.True(SetsEdge("f.Add(new(\"Б9\", key, Verdict.Edge, st, t, x));"), "проверка ловит уровень, выбранный в коде");
        Assert.False(SetsEdge("if (x.Verdict == Verdict.Edge || y is Verdict.Miss or Verdict.Edge) n++;"), "сравнение — не выбор уровня");
    }

    /// <summary>«Verdict.Edge» как значение, а не в сравнении («==», «is», «or») и не ветка switch по вердикту.</summary>
    static bool SetsEdge(string line) =>
        Regex.Matches(line, @"Verdict\.Edge(?!\w)").Any(m =>
            !Regex.IsMatch(line[..m.Index], @"(==|!=|\bis|\bor|\band|\bnot)\s*$") &&
            !line[(m.Index + m.Length)..].TrimStart().StartsWith("=>", StringComparison.Ordinal));

    [Test("решение судьи 29.11: пороги из кода — в файлы")]
    public static void Miss_levels_have_probes()
    {
        var (_, checks, errors) = StandDataLoader.Load(n => File.ReadAllText(Path.Combine(Repo.Root, "stand", n + ".json")));
        Assert.True(checks is not null, "stand/checks.json читается: " + string.Join("; ", errors.Select(e => $"{e.File} {e.Path}: {e.Text}")));
        var levels = checks!.Levels.All().ToList();
        Assert.True(levels.Count > 10, $"уровней {levels.Count} — проверка что-то смотрит");
        var noProbe = levels.Where(x => x.Level == Level.Miss).Select(x => x.Key.Split(':')[0]).Distinct()
            .Where(c => !CheckRegistry.Red.Contains(c)).ToList();
        Assert.True(noProbe.Count == 0, "уровень «мимо» у проверки без подсадки — добавь её в CheckRegistry.Red и напиши подсадку: " + string.Join(", ", noProbe));
    }

    [Test("решение судьи 29.11: «12–24 ч» в описании осталось, когда приход стал 12–18 ч")]
    public static void Stand_texts_take_numbers_from_tables()
    {
        var files = Directory.EnumerateFiles(Path.Combine(Repo.Root, "src", "Tools", "Stand"), "*.cs").Order(StringComparer.Ordinal).ToList();
        Assert.True(files.Count > 5, $"файлов стенда {files.Count} — проверка что-то смотрит");
        var hits = files.SelectMany(f => File.ReadAllLines(f)
            .SelectMany((line, i) => HandNumbers(line).Select(h => $"{Path.GetFileName(f)}:{i + 1} «{h}»"))).ToList();
        Assert.True(hits.Count == 0, "число из таблиц вписано в текст руками — возьми его из данных: " + string.Join("; ", hits));
        Assert.Equal(1, HandNumbers("Put(x, \"двое строят; первый пришедший (12–24 ч)\");").Count, "проверка ловит вписанное руками");
        Assert.Equal(0, HandNumbers("Put(x, $\"строители ({n}) ставят; пришедший ({Ru.Range(a, b, 0)} ч)\");").Count, "число из данных — не находка");
    }

    static readonly Regex Hole = new(@"\{[^{}]*\}");
    static readonly Regex Quoted = new(@"""([^""\\]|\\.)*""");
    static readonly Regex HandNumber = new(
        @"\d+(?:[,.]\d+)?(?:–\d+(?:[,.]\d+)?)?\s?(?:ч|сут\w*|мин\w*|мер\w*|клет\w*|кун\w*)(?!\w)|(?<!\w)(?:семер\w*|двое|трое|четверо)(?!\w)",
        RegexOptions.IgnoreCase | RegexOptions.CultureInvariant);

    /// <summary>Числа с единицей и «семеро», «двое» в строках кода; дыры интерполяции не считаются — там число из данных.
    /// Число не из таблиц (24 часа в сутках) помечается в той же строке комментарием «// не из таблиц: почему».</summary>
    static List<string> HandNumbers(string line)
    {
        if (line.Contains("// не из таблиц", StringComparison.Ordinal)) return [];
        string prev;
        do { prev = line; line = Hole.Replace(line, ""); } while (line != prev);
        return Quoted.Matches(line).Select(m => HandNumber.Match(m.Value)).Where(x => x.Success).Select(x => x.Value).ToList();
    }
}
