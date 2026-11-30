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

    [Test("проверка 30.11: прогонщик на битых таблицах выходит сразу, кодом 1")]
    public static void Runner_stops_on_broken_tables()
    {
        using var o = new StringWriter();
        int code = Program.Run(["Count_word_agrees"], n => n == "buildings" ? "{" : Repo.ReadBalance(n), Stand, o);
        Assert.Equal(1, code, "битые таблицы — 1, хотя выбранный тест сам зелёный: " + o);
        Assert.Contains("ТАБЛИЦЫ НЕ ГРУЗЯТСЯ", o.ToString(), "сказано, что не так");
        Assert.False(o.ToString().Contains("Тесты:", StringComparison.Ordinal), "тесты не шли");
        using var g = new StringWriter();
        Assert.Equal(0, Program.Run(["Count_word_agrees"], Repo.ReadBalance, Stand, g), "на целых таблицах тот же тест зелёный: " + g);
    }

    [Test("проверка 30.11: разные длинные тексты с одним началом — разные ключи без номера")]
    public static void Long_texts_with_one_start_get_their_own_keys()
    {
        var f = new List<Finding>();
        string start = new('ж', 60);
        Layer0.Schema(f, [new("laws.json", "", null, start + " — первое"), new("laws.json", "", null, start + " — второе")], "stand/");
        Assert.True(f.All(x => !x.Key.Contains('#', StringComparison.Ordinal)), "без номеров: " + string.Join(" | ", f.Select(x => x.Key)));
        Assert.Equal(2, f.Select(x => x.Key).Distinct(StringComparer.Ordinal).Count(), "ключи разные");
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
            string hash = Convert.ToHexStringLower(System.Security.Cryptography.SHA256.HashData(System.Text.Encoding.UTF8.GetBytes(text)))[..6];
            Assert.Equal("А1:stand/checks.json:" + (text.Length <= 60 ? text : text[..60] + "~" + hash), f.Key,
                "без пути в файле ключ — начало текста (у длинного — с хэшем всего текста), без номера: не сдвинется, когда соседнюю ошибку починят");
        }
        Assert.Equal(r.Findings.Count, r.Findings.Select(f => f.Key).Distinct(StringComparer.Ordinal).Count(), "во всём отчёте ключи без повторов");
        var s = Snapshot.Of(r);
        Assert.Contains("итог: изменений нет", Diff.Text(s, s, "до", "после"), "сверка отчёта с ним же — без отказа «в отчёте дважды»");
    }
}
