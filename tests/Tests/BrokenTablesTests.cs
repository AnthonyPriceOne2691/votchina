using System.Text.Json.Nodes;
using Votchina.Core.Balance;
using Votchina.Tools.Stand;

namespace Votchina.Tests;

/// <summary>
/// Сломанные таблицы — одна понятная строка, а не сотня падений (проверка core/tree, 30.11): прогонщик сначала
/// читает balance/ и stand/; ключ А1 — с путём, и две ошибки в одном файле не ломают ./stand.sh diff.
/// </summary>
public static class BrokenTablesTests
{
    static string Stand(string name) => File.ReadAllText(Path.Combine(Repo.Root, "stand", name + ".json"));

    [Test("проверка core/tree 30.11: таблицы не грузятся — их ошибки по строке, тесты не идут")]
    public static void Runner_names_broken_tables_first()
    {
        Assert.Equal(0, Program.Unloadable(Repo.ReadBalance, Stand).Count, "настоящие таблицы и данные стенда грузятся");
        var lines = Program.Unloadable(n => n == "buildings" ? Repo.ReadBalance(n).Replace("\"storage\":", "\"storag\":", StringComparison.Ordinal) : Repo.ReadBalance(n), Stand);
        Assert.Equal(1, lines.Count, "одна опечатка — одна строка: " + string.Join(" | ", lines));
        Assert.Contains("balance/buildings.json $.buildings[", lines[0], "файл и путь");
        Assert.Contains("«storag»", lines[0], "и что не так");
        var stand = Program.Unloadable(Repo.ReadBalance, n => n == "checks" ? "{" : Stand(n));
        Assert.True(stand.Count > 0 && stand[0].StartsWith("stand/checks.json", StringComparison.Ordinal), "и данные стенда: " + string.Join(" | ", stand));
    }

    [Test("проверка core/tree 30.11: полный повтор ошибки — номер, ключ не повторяется")]
    public static void Same_schema_error_twice_gets_a_number()
    {
        var f = new List<Finding>();
        LoadError e = new("laws.json", "", null, "повтор номера 15");
        Layer0.Schema(f, [e, e, e with { Path = "$.laws[1]" }], "stand/");
        Assert.Equal("А1:stand/laws.json:повтор номера 15|А1:stand/laws.json:повтор номера 15#2|А1:stand/laws.json:$.laws[1]",
            string.Join("|", f.Select(x => x.Key)), "ключи: текст, тот же текст с номером, путь");
    }

    [Test("проверка core/tree 30.11: две ошибки в одном файле — два ключа А1, сверка отчётов не отказывает")]
    public static void Two_schema_errors_in_one_file_have_two_keys()
    {
        var r = Layer0.Run(Repo.ReadBalance, n =>
        {
            if (n != "checks") return Stand(n);
            // две ошибки проверки порогов после чтения — обе без пути в файле
            var root = JsonNode.Parse(Stand(n))!;
            root["stage_gate"]!["gate"] = "2a";
            root["chain_ratio"]!["norm"] = new JsonObject { ["lo"] = 4, ["hi"] = 0.25 };
            return root.ToJsonString();
        });
        var keys = r.Findings.Where(f => f.Key.StartsWith("А1:stand/checks.json", StringComparison.Ordinal)).Select(f => f.Key).ToList();
        Assert.True(keys.Count >= 2, "две ошибки — две находки: " + string.Join(" | ", keys));
        Assert.Equal(keys.Count, keys.Distinct(StringComparer.Ordinal).Count(), "ключи разные: " + string.Join(" | ", keys));
        foreach (var f in r.Findings.Where(f => f.Key.StartsWith("А1:stand/checks.json", StringComparison.Ordinal)))
        {
            string text = f.Text[(f.Text.IndexOf(": ", StringComparison.Ordinal) + 2)..];
            Assert.Equal("А1:stand/checks.json:" + (text.Length <= 60 ? text : text[..60]), f.Key, "без пути в файле ключ — по началу текста, без номера: не сдвинется, когда соседнюю ошибку починят");
        }
        Assert.Equal(r.Findings.Count, r.Findings.Select(f => f.Key).Distinct(StringComparer.Ordinal).Count(), "во всём отчёте ключи без повторов");
        var s = Snapshot.Of(r);
        Assert.Contains("итог: изменений нет", Diff.Text(s, s, "до", "после"), "сверка отчёта с ним же — без отказа «в отчёте дважды»");
    }
}
