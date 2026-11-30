using Votchina.Core.Balance;
using Votchina.Tools.Stand;

namespace Votchina.Tests;

/// <summary>stand/laws.json — законы «всегда верно» (механика §22): файл судьи под отпечатками, схема ловит ошибки записи.</summary>
public static class LawsTests
{
    static string Stand(string name) => File.ReadAllText(Path.Combine(Repo.Root, "stand", name + ".json"));

    [Test("решения судьи 30.11: законы 15 и 16 — в stand/laws.json, файл судьи")]
    public static void Laws_file_is_the_judges_and_reads()
    {
        Assert.True(Thresholds.Files.Contains("stand/laws.json"), "файл законов — под отпечатками судьи");
        var (data, _, errors) = StandDataLoader.Load(Stand);
        Assert.True(errors.Count == 0, "stand/laws.json по схеме: " + string.Join("; ", errors.Select(e => e.ToString())));
        foreach (var law in data!.Laws.Laws)
            Assert.True(File.Exists(Path.Combine(Repo.Root, law.Decision)), $"закон {law.N}: решение судьи {law.Decision} есть");
    }

    [Test("решения судьи 30.11: схема законов ловит ошибки записи")]
    public static void Law_schema_catches_mistakes()
    {
        const string ok = """{"id":"entrances-reachable","n":15,"name":"вход достижим по суше","text":"все входы в одной области суши","when":"на каждом снимке прогона","stage":"1","decision":"stand/judge/decisions/2026-11-30-вход-достижим-по-суше.md","probes":["кольцо вокруг избы"]}""";
        static int N(params string[] laws) => Problems("{\"laws\":[" + string.Join(",", laws) + "]}");
        Assert.Equal(0, N(ok), "образец без ошибок");
        Assert.Equal(0, N(), "пустой список — можно: законы вносит судья");
        var bad = new (string What, string Json)[]
        {
            ("id не латиницей", ok.Replace("entrances-reachable", "вход", StringComparison.Ordinal)),
            ("номер ноль", ok.Replace("\"n\":15", "\"n\":0", StringComparison.Ordinal)),
            ("этап латиницей", ok.Replace("\"stage\":\"1\"", "\"stage\":\"1a\"", StringComparison.Ordinal)),
            ("решение не из папки судьи", ok.Replace("stand/judge/decisions/", "docs/", StringComparison.Ordinal)),
            ("закон без подсадки", ok.Replace("[\"кольцо вокруг избы\"]", "[]", StringComparison.Ordinal)),
            ("пустой текст", ok.Replace("все входы в одной области суши", " ", StringComparison.Ordinal)),
            ("нет поля probes", ok.Replace(",\"probes\":[\"кольцо вокруг избы\"]", "", StringComparison.Ordinal)),
        };
        foreach (var (what, json) in bad)
        {
            Assert.False(json == ok, what + ": подмена не сработала");
            Assert.True(N(json) > 0, what);
        }
        Assert.True(N(ok, ok.Replace("\"n\":15", "\"n\":16", StringComparison.Ordinal)) > 0, "id дважды");
        Assert.True(N(ok, ok.Replace("entrances-reachable", "order-importance", StringComparison.Ordinal)) > 0, "номер дважды");
    }

    static int Problems(string json)
    {
        var errors = new List<LoadError>();
        var f = BalanceLoader.ReadFile<LawsFile>("laws", _ => json, errors);
        return errors.Count + (f?.Problems().Count() ?? 0);
    }
}
