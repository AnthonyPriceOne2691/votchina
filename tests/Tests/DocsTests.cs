using System.Text.Json.Nodes;
using Votchina.Core.Balance;
using Votchina.Tools.Stand;

namespace Votchina.Tests;

/// <summary>
/// Таблицы чисел в документах собираются из balance/*.json (решено 29.11): ./stand.sh docs переписывает только
/// строки между метками, а К4 говорит «мимо», когда блок разошёлся с данными или метки не собрать.
/// </summary>
public static class DocsTests
{
    const string Doc = "механика ядра.md";

    static readonly string[] Tail = ["```", "<!-- stand:table buildings -->", "```", "Хвост без перевода строки"];

    static string Stand(string name) => File.ReadAllText(Path.Combine(Repo.Root, "stand", name + ".json"));

    static BalanceData Data(Func<string, string>? read = null) =>
        BalanceLoader.Load(read ?? Repo.ReadBalance).Data ?? throw new InvalidOperationException("таблицы не загрузились");

    /// <summary>Документ-проба: проза с чертой, все блоки со старым содержимым, метка внутри ``` и хвост без перевода строки.</summary>
    static string Sample()
    {
        var lines = new List<string> { "# Проба", "", "Текст до | с чертой.", "" };
        foreach (string name in DocTables.Names)
            lines.AddRange([$"<!-- stand:table {name} -->", "| старое | 1 |", "<!-- /stand:table -->", "", $"Проза после {name}."]);
        lines.AddRange(Tail);
        return string.Join("\n", lines);
    }

    static Layer0Result Run(string text, Func<string, string>? readBalance = null) =>
        Layer0.Run(readBalance ?? Repo.ReadBalance, Stand, name => name == Doc ? text.Split('\n') : null);

    static Finding? Get(Layer0Result r, string key) => r.Findings.FirstOrDefault(f => f.Key == key);

    static string K4(Layer0Result r) =>
        string.Join("; ", r.Findings.Where(f => f.Check == "К4" && f.Verdict == Verdict.Miss).Select(f => $"{f.Key}: {f.Text}"));

    static string BreadSummer55(string name)
    {
        string json = Repo.ReadBalance(name);
        if (name != "start") return json;
        var root = JsonNode.Parse(json)!;
        root["stock"]!["goods"]!["bread"]!["summer"] = 55;
        return root.ToJsonString();
    }

    [Probe("К4")]
    [Test]
    public static void K4_block_goes_stale_when_a_number_changes()
    {
        string fresh = DocBlocks.Render(Sample(), Data()).Text;
        Assert.Equal("", K4(Run(fresh)), "только что собранные таблицы не краснеют");
        var r = Run(fresh, BreadSummer55);
        var f = Get(r, $"К4:stale:{Doc}:start-stock");
        Assert.True(f is not null, "нет находки К4 по блоку start-stock. Есть: " + K4(r));
        Assert.Equal(Verdict.Miss, f!.Verdict, "хлеб летом 55 вместо 50 — блок устарел");
        Assert.Contains("в документе «50», в данных «55»", f.Text, "находка называет оба числа");
        Assert.True(Get(r, $"К4:stale:{Doc}:seasons") is null, "блоки, чьи числа не менялись, свежие");
    }

    [Test]
    public static void Docs_run_twice_gives_the_same_text()
    {
        var first = DocBlocks.Render(Sample(), Data());
        Assert.True(first.Changed(Sample()), "первый прогон заполнил блоки");
        Assert.Equal(DocTables.Names.Length, first.Blocks.Count, "блоков столько, сколько имён; метка в ``` — не блок");
        var second = DocBlocks.Render(first.Text, Data());
        Assert.Equal(first.Text, second.Text, "второй прогон ничего не меняет");
        Assert.True(second.Blocks.All(x => x.Fresh) && second.Problems.Count == 0, "после сборки все блоки свежие");
    }

    [Test]
    public static void Unpaired_or_unknown_marker_is_a_finding()
    {
        Assert.Equal(Verdict.Miss, Get(Run("<!-- stand:table seasons -->\n| старое |\n\nПроза."), $"К4:marker:{Doc}:seasons:unclosed")?.Verdict,
            "открытая метка без закрывающей");
        Assert.Equal(Verdict.Miss, Get(Run("Проза.\n<!-- /stand:table -->"), $"К4:marker:{Doc}:close:2")?.Verdict, "закрывающая метка без открывающей");
        Assert.Equal(Verdict.Miss, Get(Run("<!-- stand:table no-such -->\n<!-- /stand:table -->"), $"К4:marker:{Doc}:no-such")?.Verdict, "неизвестное имя блока");
        Assert.Equal(Verdict.Miss, Get(Run("<!-- stand:table seasons\n-->"), $"К4:marker:{Doc}:bad:1")?.Verdict, "метка не одной строкой");
        string open = "<!-- stand:table seasons -->\nПроза, которую нельзя потерять.\n";
        Assert.Equal(open, DocBlocks.Render(open, Data()).Text, "блок без закрывающей метки не переписывается");
    }

    [Test]
    public static void Text_outside_markers_is_left_alone()
    {
        string before = "Начало | с чертой\r\n| своя | таблица |\r\n\r\n```\r\n<!-- stand:table seasons -->\r\n```\r\n";
        string open = "<!-- stand:table buildings -->\r\n", close = "<!-- /stand:table -->\r\n";
        string after = "Хвост с пробелами   \r\n\tи без перевода строки";
        var r = DocBlocks.Render(before + open + "старое\r\n" + close + after, Data());
        Assert.True(r.Text.StartsWith(before + open, StringComparison.Ordinal), "текст до блока и метка не тронуты");
        Assert.True(r.Text.EndsWith(close + after, StringComparison.Ordinal), "метка и текст после блока не тронуты");
        Assert.False(r.Text.Contains("старое", StringComparison.Ordinal), "между метками — только сборка");
        Assert.False(r.Text.Replace("\r\n", "", StringComparison.Ordinal).Contains('\n', StringComparison.Ordinal), "в блоке переводы строки как у документа");
        Assert.Equal(1, r.Blocks.Count, "метка в ``` — не блок");
    }

    [Test("решение 29.11")]
    public static void Mechanics_doc_tables_come_from_data()
    {
        var r = DocBlocks.Render(File.ReadAllText(Path.Combine(Repo.Root, "docs", Doc)), Data());
        Assert.True(r.Problems.Count == 0, "метки в механике целы: " + string.Join("; ", r.Problems.Select(p => $"{p.Line}: {p.Title}")));
        foreach (string name in DocTables.Names)
            Assert.True(r.Blocks.Any(x => x.Name == name), $"в механике есть блок «{name}»");
    }
}
