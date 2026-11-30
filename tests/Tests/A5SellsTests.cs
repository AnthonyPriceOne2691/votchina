using System.Text.Json.Nodes;
using Votchina.Tools.Stand;

namespace Votchina.Tests;

/// <summary>
/// А5:sells — уровень из stand/checks.json (решение судьи 2026-11-30-товар-у-гостей-не-раньше-этапа): ступень продаёт товар
/// позднего этапа — по правилу 15.1 так можно, гости повезут его с этапа товара. Подсадка — товар этапа 6 в списке торжка
/// и уровень в файле, подменённый в памяти: «справочно» даёт «справочно», «мимо» — «мимо». Иначе вернуть «мимо» нечем проверить.
/// </summary>
public static class A5SellsTests
{
    static string Stand(string name) => File.ReadAllText(Path.Combine(Repo.Root, "stand", name + ".json"));

    static Layer0Result Run(string? level)
    {
        string Balance(string n)
        {
            var root = JsonNode.Parse(Repo.ReadBalance(n))!;
            if (n == "trade")
                root["levels"]!.AsArray().OfType<JsonObject>().First(l => (string?)l["building"] == "torzhok")["sells"]!.AsArray().Add("weapon");
            else if (n == "goods")
                root["goods"]!.AsArray().OfType<JsonObject>().First(g => (string?)g["id"] == "weapon")["stage"] = "6";
            else return Repo.ReadBalance(n);
            return root.ToJsonString();
        }
        string Checks(string n)
        {
            if (n != "checks") return Stand(n);
            var root = JsonNode.Parse(Stand(n))!;
            var levels = root["levels"]!.AsObject();
            if (level is null) levels.Remove("А5:sells");
            else levels["А5:sells"] = level;
            return root.ToJsonString();
        }
        return Layer0.Run(Balance, Checks);
    }

    [Probe("А5")]
    [Test("решение судьи 30.11: А5:sells — уровень из stand/checks.json")]
    public static void A5_sells_level_comes_from_the_file()
    {
        const string Key = "А5:sells:torzhok:weapon";
        foreach (var (level, want) in new[] { ("справочно", Verdict.Info), ("мимо", Verdict.Miss), ("на грани", Verdict.Edge) })
        {
            var f = Run(level).Findings.FirstOrDefault(x => x.Key == Key);
            Assert.Equal(want, f?.Verdict, $"уровень «{level}» в файле — «{level}» в находке");
        }
        Assert.Contains("с этапа 6", Run("справочно").Findings.First(x => x.Key == Key).Text, "сказано, с какого этапа гости повезут товар");
        var none = Run(null);
        Assert.True(none.Findings.Any(x => x.Verdict == Verdict.Miss && x.Key.StartsWith("А1:stand/checks.json", StringComparison.Ordinal)),
            "ключа нет — ошибка схемы stand/checks.json, а не тихое «мимо» из кода");
    }

    [Test("заявка геймдизайнера 30.11, часть 2: товар позже ступени помечен в таблице ступеней торга")]
    public static void Trade_levels_table_marks_late_goods()
    {
        var b = Votchina.Core.Balance.BalanceLoader.Load(n =>
        {
            if (n != "trade") return Repo.ReadBalance(n);
            var root = JsonNode.Parse(Repo.ReadBalance(n))!;
            root["levels"]!.AsArray().OfType<JsonObject>().First(l => (string?)l["building"] == "torzhok")["sells"]!.AsArray().Add("weapon");
            return root.ToJsonString();
        }).Data!;
        var rows = DocTables.Build("trade-levels", b)!;
        string torzhok = rows.First(r => r.StartsWith("| " + char.ToUpperInvariant(b.Building("torzhok")!.Name[0]), StringComparison.Ordinal));
        Assert.Contains($"{b.Good("weapon")!.Name} (с этапа {b.Good("weapon")!.Stage})", torzhok, "оружие у торжка — с пометкой своего этапа");
        Assert.False(torzhok.Contains($"{b.Good("salt")!.Name} (с этапа", StringComparison.Ordinal), "соль — того же этапа, без пометки");
    }
}
